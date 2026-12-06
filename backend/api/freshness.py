"""Freshness check endpoints: analyse an uploaded image and read saved history."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from backend.api.deps import get_model_state
from backend.db.session import get_db
from backend.schemas.freshness import FreshnessAnalysisOut
from backend.services import freshness_service as service
from backend.services.freshness_service import AnalysisError, ModelState
from core.config import Settings, get_settings

router = APIRouter(prefix="/freshness", tags=["freshness"])

ERRORS = {
    404: {"description": "Unknown product, batch or analysis"},
    413: {"description": "Image larger than the upload limit"},
    422: {"description": "Not a valid JPEG/PNG/WEBP image, invalid form fields, or the photo is not recognised as a "
                         "supported product (detail starts with 'Unsupported or unrecognised product.')"},
    503: {"description": "Freshness model or database not available on the server"},
}


@router.post("/analyze", response_model=FreshnessAnalysisOut, status_code=status.HTTP_201_CREATED, responses=ERRORS)
def analyze(
    image: UploadFile = File(..., description="Produce photo (JPEG, PNG or WEBP). The photo is not stored."),
    product_id: int | None = Form(None, description="Optional product the user selected"),
    batch_id: int | None = Form(None, description="Optional stock batch photographed (sets the product)"),
    db: Session = Depends(get_db),
    state: ModelState = Depends(get_model_state),
    settings: Settings = Depends(get_settings),
) -> FreshnessAnalysisOut:
    """Validate the image, run the freshness model, save the result and return it.

    A plain `def` route: FastAPI runs it in a worker thread, so slow inference does not block the server.
    """
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = image.file.read(max_bytes + 1)  # never read more than the limit + 1 byte into memory
    try:
        return service.analyze_image(db, state, data, product_id, max_bytes, batch_id)
    except AnalysisError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc


@router.get("/analyses", response_model=list[FreshnessAnalysisOut])
def list_analyses(
    limit: int = Query(20, ge=1, le=100),
    product_id: int | None = Query(None),
    batch_id: int | None = Query(None, description="Quality history of one batch"),
    db: Session = Depends(get_db),
    state: ModelState = Depends(get_model_state),
) -> list[FreshnessAnalysisOut]:
    """Saved freshness checks, newest first (optionally for one product or batch)."""
    return service.list_analyses(db, state, limit, product_id, batch_id)


@router.get("/analyses/{analysis_id}", response_model=FreshnessAnalysisOut, responses={404: ERRORS[404]})
def get_analysis(
    analysis_id: int,
    db: Session = Depends(get_db),
    state: ModelState = Depends(get_model_state),
) -> FreshnessAnalysisOut:
    try:
        return service.get_analysis(db, state, analysis_id)
    except AnalysisError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
