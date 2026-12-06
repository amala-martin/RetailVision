"""Product catalogue management.

Changes happen only through explicit POST/PATCH calls; nothing is changed automatically.
Products are deactivated (is_active=false), never deleted, so history stays linked.
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.api.deps import get_model_state
from backend.db.session import get_db
from backend.schemas.product import ProductCreate, ProductOut, ProductUpdate
from backend.services import inventory_service as service
from backend.services.freshness_service import ModelState

router = APIRouter(prefix="/products", tags=["products"])
ERRORS = {404: {"description": "Unknown product"}, 409: {"description": "Duplicate name or SKU"}}


@router.get("", response_model=list[ProductOut])
def list_products(include_inactive: bool = Query(False), db: Session = Depends(get_db),
                  state: ModelState = Depends(get_model_state)) -> list[dict]:
    """Products, alphabetical. `model_supported` says whether the loaded model can identify the product."""
    return service.list_products(db, state, include_inactive)


@router.get("/{product_id}", response_model=ProductOut, responses=ERRORS)
def get_product(product_id: int, db: Session = Depends(get_db),
                state: ModelState = Depends(get_model_state)) -> dict:
    return service.product_to_dict(service.get_product(db, product_id), state)


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED, responses=ERRORS)
def create_product(data: ProductCreate, db: Session = Depends(get_db),
                   state: ModelState = Depends(get_model_state)) -> dict:
    return service.product_to_dict(service.create_product(db, data), state)


@router.patch("/{product_id}", response_model=ProductOut, responses=ERRORS)
def update_product(product_id: int, data: ProductUpdate, db: Session = Depends(get_db),
                   state: ModelState = Depends(get_model_state)) -> dict:
    """Change only the fields sent (e.g. set real prices, SKU, reorder point, default shelf life)."""
    return service.product_to_dict(service.update_product(db, product_id, data), state)
