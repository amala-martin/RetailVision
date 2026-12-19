"""Freshness inference: image bytes -> condition, model confidence and heuristic score.

The model classifies visible condition only. Models with a product head also suggest
which supported product the photo shows; the caller should still confirm it. Nothing
here estimates shelf life or can see internal or microbial spoilage.

Usage:  python -m freshness.inference path/to/image.jpg [more images...]
"""

import json
import logging
import sys
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from core.config import get_settings
from freshness import CLASS_NAMES
from freshness.model_store import KNOWN_ARTIFACTS, check_file
from freshness.preprocessing import load_image, to_model_input
from freshness.scoring import METHOD, freshness_score, score_band

logger = logging.getLogger(__name__)

DEFAULT_MODEL_VERSION = "v3"
GENERAL_LIMITATIONS = (
    "Classifies visible surface condition only; internal spoilage and food safety are not assessed.",
    "The freshness score is an experimental heuristic derived from class probabilities, not a measurement.",
)
LIMITATIONS = (
    "Trained on 13 produce items from one lab dataset (FruQ-DB); accuracy on other produce, "
    "backgrounds, lighting or cameras is unverified.",
    *GENERAL_LIMITATIONS,
)


def limitations_for(metadata: dict) -> tuple[str, ...]:
    """Coverage statement built from the model's own training metadata."""
    trained_on = metadata.get("trained_on", {})
    if "dataset" in trained_on:  # v1 metadata format
        return LIMITATIONS
    trained = sorted({p for info in trained_on.values() for p in info.get("products", [])})
    supported = metadata.get("product_names")
    if supported:
        # The product head defines what is supported; the freshness head may have seen more produce
        # (e.g. v3: 15 items for freshness, 8 recognised products). Listing only the training set
        # would wrongly suggest those extra items are supported.
        coverage = (f"Supported products: {', '.join(sorted(supported))}. Other produce is unsupported "
                    f"and its results are unreliable. (The freshness classifier was trained on "
                    f"{', '.join(sorted(trained_on))} images of {len(trained)} produce types.)")
    else:
        coverage = (f"Trained on {', '.join(sorted(trained_on))} images of: {', '.join(trained)}. "
                    "Other produce is unsupported and its results are unreliable.")
    notes = [coverage]
    check = metadata.get("unsupported_check")
    if check:
        ev = check.get("evaluation", {})
        caught = ev.get("caught_unseen_unsupported")
        notes.append(
            "Photos the model does not confidently recognise as a supported product are rejected. "
            + (f"In testing this caught {caught:.0%} of unseen unsupported fruit; " if caught is not None else "")
            + "lookalike produce can still slip through, and non-produce photos were not tested.")
    if metadata.get("freshness_temperature"):
        notes.append("Probabilities are calibrated (temperature scaling) on held-out data, but are still "
                     "an estimate, not the chance the result is correct for this photo.")
    return (*notes, *GENERAL_LIMITATIONS)


class ModelNotAvailableError(RuntimeError):
    """Raised when the trained model files are missing or unreadable."""


@dataclass(frozen=True)
class FreshnessResult:
    condition: str                    # model class name: Fresh / Mild / Rotten
    display_condition: str            # user-facing name, e.g. Mild -> Semi-Fresh
    confidence: float                 # probability of the predicted class (0-1)
    probabilities: dict[str, float]
    freshness_score: float            # 0-100, heuristic
    score_band: str
    score_method: str
    model_version: str
    suggested_product: str | None = None      # product head output; the user should confirm it
    product_confidence: float | None = None
    # False: the photo does not look like a supported product, so condition/score are not meaningful.
    # None: this model version has no unsupported-product check.
    product_recognised: bool | None = None
    limitations: tuple[str, ...] = field(default=LIMITATIONS)

    def to_dict(self) -> dict:
        return asdict(self)


class FreshnessPredictor:
    def __init__(self, model_dir: Path):
        model_path, meta_path = model_dir / "model.keras", model_dir / "metadata.json"
        if not model_path.is_file() or not meta_path.is_file():
            raise ModelNotAvailableError(
                f"Freshness model not found in {model_dir}. Model weights are not stored in Git: install a "
                "verified copy with 'python -m freshness.model_store fetch --file <path to model.keras>' "
                "(or --url), or rebuild it with 'python -m freshness.stability export --version v3'. "
                "See README 'Model files'."
            )
        import tensorflow as tf

        self.metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        if tuple(self.metadata["class_names"]) != CLASS_NAMES:
            raise ModelNotAvailableError(f"Model classes {self.metadata['class_names']} do not match {CLASS_NAMES}")
        self.version = self.metadata["version"]
        artifact = KNOWN_ARTIFACTS.get(self.version)
        if artifact is not None:  # a distributed version: refuse a damaged or different file
            check = check_file(model_path, artifact)
            if not check.ok:
                raise ModelNotAvailableError(
                    f"Freshness model {self.version} failed verification: {check.message} "
                    "Re-install it with 'python -m freshness.model_store fetch --force --file <path>' (or --url)."
                )
        else:
            logger.warning("Model version %s has no recorded checksum; loading it unverified.", self.version)
        self.display_names = self.metadata.get("display_names", {})
        self.product_names = self.metadata.get("product_names")
        self.limitations = limitations_for(self.metadata)
        check = self.metadata.get("unsupported_check") or {}
        self.min_product_probability = check.get("min_product_probability")
        self._model = tf.keras.models.load_model(model_path)
        if self.product_names and len(self._model.outputs) != 2:
            raise ModelNotAvailableError("Metadata lists products but the model has no product output")
        logger.info("Loaded freshness model %s from %s", self.version, model_dir)

    def predict(self, image: bytes | str | Path) -> FreshnessResult:
        """Validate and classify one image. Raises ImageValidationError for bad input."""
        batch = to_model_input(load_image(image))[np.newaxis]
        outputs = self._model.predict(batch, verbose=0)
        product, product_conf = None, None
        if self.product_names:
            fresh_out, prod_out = outputs
            prod = prod_out[0].astype(np.float64)
            product = self.product_names[int(prod.argmax())]
            product_conf = round(float(prod.max() / prod.sum()), 4)
        else:
            fresh_out = outputs
        probs = fresh_out[0].astype(np.float64)
        probs = probs / probs.sum()
        idx = int(probs.argmax())
        condition = CLASS_NAMES[idx]
        score = round(freshness_score(probs), 1)
        return FreshnessResult(
            condition=condition,
            display_condition=self.display_names.get(condition, condition),
            confidence=round(float(probs[idx]), 4),
            probabilities={c: round(float(p), 4) for c, p in zip(CLASS_NAMES, probs)},
            freshness_score=score,
            score_band=score_band(score),
            score_method=METHOD,
            model_version=self.version,
            suggested_product=product,
            product_confidence=product_conf,
            product_recognised=(None if self.min_product_probability is None or product_conf is None
                                else product_conf >= self.min_product_probability),
            limitations=self.limitations,
        )


@lru_cache
def get_predictor(version: str = DEFAULT_MODEL_VERSION) -> FreshnessPredictor:
    """Load once per process; the model takes a few seconds to load."""
    return FreshnessPredictor(get_settings().models_dir / "freshness" / version)


def main() -> None:
    import os

    # Hide TensorFlow C++ info notices (e.g. CPU flags). The oneDNN notice still prints in TF 2.21.
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    from core.logging_config import setup_logging
    from freshness.preprocessing import ImageValidationError

    setup_logging("WARNING")
    logging.getLogger("tensorflow").setLevel(logging.ERROR)  # "no GPU on Windows" notice
    predictor = get_predictor()
    for path in sys.argv[1:]:
        try:
            result = predictor.predict(Path(path))
            if result.product_recognised is False:
                print(path, f"UNSUPPORTED: not recognised as a supported product "
                            f"(best guess {result.suggested_product} {result.product_confidence:.0%})")
            else:
                print(path, json.dumps(result.to_dict(), indent=2))
        except ImageValidationError as exc:
            print(path, "REJECTED:", exc)


if __name__ == "__main__":
    main()
