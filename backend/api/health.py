"""Liveness/readiness endpoint: database connectivity and which freshness model is loaded."""

import logging

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.api.deps import get_model_state
from backend.db.session import get_db
from backend.services.freshness_service import ModelState

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health")
def health(db: Session = Depends(get_db), state: ModelState = Depends(get_model_state)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except SQLAlchemyError:
        # Log details server-side only; never leak connection info to clients.
        logger.exception("Database health check failed")
        db_status = "unavailable"
    model = state.predictor.version if state.available else "unavailable"
    healthy = db_status == "ok" and state.available
    return {"status": "ok" if healthy else "degraded", "database": db_status, "freshness_model": model}
