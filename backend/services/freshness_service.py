"""Freshness check workflow: validate upload -> model inference -> save metadata -> response.

The model is loaded once at startup (see backend.main lifespan). If it cannot be loaded the
API still starts and analysis requests fail with HTTP 503. Uploaded images are never stored:
only their SHA-256 fingerprint, byte size and the prediction are saved.
"""

import hashlib
import io
import logging
import threading
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.models import FreshnessAnalysis, Product, StockBatch
from backend.services.errors import ServiceError
from backend.schemas.freshness import FreshnessAnalysisOut, Probabilities
from freshness.inference import DEFAULT_MODEL_VERSION, GENERAL_LIMITATIONS, FreshnessPredictor
from freshness.preprocessing import ImageValidationError
from freshness.scoring import score_band

logger = logging.getLogger(__name__)

DISPLAY_NAMES = {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"}
FRESH_CATEGORIES = {"fruit", "vegetable"}
# Packaged items that are not tracked (D-48). Matched on the product name, ignoring capitals.
# Add or correct names here if yours are spelled differently.
EXCLUDED_NAMES = ("noodles", "noodle", "biscuit", "biscuits", "chips")
MODEL_UNAVAILABLE_DETAIL = (
    "The freshness model is not available on the server, so images cannot be analysed right now. "
    "Ask the administrator to install the model files (see reports/freshness/MODEL_CARD.md) and restart the API."
)

UNSUPPORTED_PREFIX = "Unsupported or unrecognised product."
UNSUPPORTED_DETAIL = (
    f"{UNSUPPORTED_PREFIX} The photo does not look clearly like one of the supported products "
    "(Banana, Bitter melon, Cucumber, Eggplant, Orange, Papaya, Pineapple, Tomato), so no freshness result "
    "was given and nothing was saved. If it is a supported product, retake the photo with one item filling "
    "most of the frame, on a plain background, in good light."
)


class AnalysisError(ServiceError):
    """A freshness-check problem with a safe, user-facing message and an HTTP status."""


@dataclass
class ModelState:
    """Holds the single predictor shared by all requests."""

    predictor: FreshnessPredictor | None = None
    load_error: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def available(self) -> bool:
        return self.predictor is not None


def _warmup_image() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (224, 224), "white").save(buf, format="PNG")
    return buf.getvalue()


def load_default_predictor() -> FreshnessPredictor:
    """Load the default model version and run one warm-up prediction (first call is slow)."""
    from core.config import get_settings

    predictor = FreshnessPredictor(get_settings().models_dir / "freshness" / DEFAULT_MODEL_VERSION)
    predictor.predict(_warmup_image())
    return predictor


def load_model_state(loader) -> ModelState:
    try:
        predictor = loader()
    except Exception as exc:  # missing files, corrupt model, TF errors: the API must still start
        logger.error("Freshness model unavailable: %s", exc)
        return ModelState(load_error=str(exc))
    logger.info("Freshness model %s ready", predictor.version)
    return ModelState(predictor=predictor)


# --------------------------------------------------------------------------- analysis

def analyze_image(db: Session, state: ModelState, data: bytes, product_id: int | None,
                  max_bytes: int, batch_id: int | None = None) -> FreshnessAnalysisOut:
    """Run one freshness check and save it. Raises AnalysisError; nothing is saved on failure."""
    if len(data) > max_bytes:
        raise AnalysisError(413, f"Image is larger than the {max_bytes // (1024 * 1024)} MB upload limit.")
    if not data:
        raise AnalysisError(422, "The uploaded file is empty.")
    product = None
    if product_id is not None:
        product = db.get(Product, product_id)
        if product is None or product.name.lower() in EXCLUDED_NAMES:
            raise AnalysisError(404, f"Product {product_id} does not exist.")
    if batch_id is not None:
        batch = db.get(StockBatch, batch_id)
        if batch is None or batch.product.name.lower() in EXCLUDED_NAMES:
            raise AnalysisError(404, f"Batch {batch_id} does not exist.")
        if product is not None and batch.product_id != product.id:
            raise AnalysisError(422, f"Batch {batch.batch_code} is {batch.product.name}, not {product.name}.")
        product = batch.product  # the batch determines the product
    if not state.available:
        raise AnalysisError(503, MODEL_UNAVAILABLE_DETAIL)

    try:
        with state.lock:  # one inference at a time; Keras predict is not guaranteed thread-safe
            result = state.predictor.predict(data)
    except ImageValidationError as exc:
        raise AnalysisError(422, str(exc)) from exc
    except Exception as exc:
        logger.exception("Freshness inference failed")
        raise AnalysisError(500, "The image could not be analysed because of a server error.") from exc
    if result.product_recognised is False:
        # Not saved: a freshness result for produce the model does not know would be meaningless.
        logger.info("Rejected upload: not recognised as a supported product")
        raise AnalysisError(422, UNSUPPORTED_DETAIL)

    probs = result.probabilities
    row = FreshnessAnalysis(
        product_id=product.id if product else None,
        batch_id=batch_id,
        model_version=result.model_version,
        predicted_condition=result.condition,
        confidence=Decimal(str(result.confidence)),
        prob_fresh=Decimal(str(probs["Fresh"])),
        prob_mild=Decimal(str(probs["Mild"])),
        prob_rotten=Decimal(str(probs["Rotten"])),
        freshness_score=Decimal(str(result.freshness_score)),
        score_method=result.score_method,
        suggested_product=result.suggested_product,
        product_confidence=None if result.product_confidence is None else Decimal(str(result.product_confidence)),
        image_sha256=hashlib.sha256(data).hexdigest(),
        image_size_bytes=len(data),
    )
    try:
        db.add(row)
        db.commit()
        db.refresh(row)
    except SQLAlchemyError:
        db.rollback()  # leave the session clean; nothing is half-saved
        raise          # the app's database error handler returns HTTP 503 with a safe message
    logger.info("Saved freshness analysis %s (%s, %d bytes)", row.id, row.predicted_condition, row.image_size_bytes)
    return to_schema(row, state)


def list_analyses(db: Session, state: ModelState, limit: int, product_id: int | None = None,
                  batch_id: int | None = None) -> list[FreshnessAnalysisOut]:
    query = select(FreshnessAnalysis)
    if product_id is not None:
        query = query.where(FreshnessAnalysis.product_id == product_id)
    if batch_id is not None:
        query = query.where(FreshnessAnalysis.batch_id == batch_id)
    rows = db.scalars(
        query.order_by(FreshnessAnalysis.created_at.desc(), FreshnessAnalysis.id.desc()).limit(limit)
    ).unique()
    return [to_schema(r, state) for r in rows]


def get_analysis(db: Session, state: ModelState, analysis_id: int) -> FreshnessAnalysisOut:
    row = db.get(FreshnessAnalysis, analysis_id)
    if row is None:
        raise AnalysisError(404, f"Freshness analysis {analysis_id} does not exist.")
    return to_schema(row, state)


def to_schema(row: FreshnessAnalysis, state: ModelState) -> FreshnessAnalysisOut:
    score = float(row.freshness_score)
    # Limitations come from the model that made the prediction when it is still loaded.
    if state.predictor is not None and state.predictor.version == row.model_version:
        limitations = list(state.predictor.limitations)
    else:
        limitations = list(GENERAL_LIMITATIONS)
    return FreshnessAnalysisOut(
        id=row.id,
        created_at=row.created_at,
        product_id=row.product_id,
        product_name=row.product.name if row.product else None,
        batch_id=row.batch_id,
        condition=row.predicted_condition,
        display_condition=DISPLAY_NAMES[row.predicted_condition],
        confidence=float(row.confidence),
        probabilities=Probabilities(Fresh=float(row.prob_fresh), Mild=float(row.prob_mild), Rotten=float(row.prob_rotten)),
        freshness_score=score,
        score_band=score_band(score),
        score_method=row.score_method,
        model_version=row.model_version,
        suggested_product=row.suggested_product,
        product_confidence=None if row.product_confidence is None else float(row.product_confidence),
        image_sha256=row.image_sha256,
        image_size_bytes=row.image_size_bytes,
        limitations=limitations,
    )