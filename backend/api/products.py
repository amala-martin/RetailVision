"""Product catalogue (read-only for now)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.api.deps import get_model_state
from backend.db.session import get_db
from backend.schemas.product import ProductOut
from backend.services import freshness_service as service
from backend.services.freshness_service import ModelState

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProductOut])
def list_products(db: Session = Depends(get_db), state: ModelState = Depends(get_model_state)) -> list[dict]:
    """Active products, alphabetical. `model_supported` says whether the loaded model can identify the product."""
    return service.list_products(db, state)
