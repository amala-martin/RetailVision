"""Price suggestions. Read-only: nothing here changes a price, stock or batch."""

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from backend.db.session import get_db
from backend.schemas.pricing import PricingRecommendationOut
from backend.services import pricing_service

router = APIRouter(prefix="/pricing", tags=["pricing"])

MAX_ID = 2_147_483_647  # products.id is a signed 32-bit INT


@router.get("/{product_id}", response_model=PricingRecommendationOut,
            responses={404: {"description": "Unknown product"}})
def get_pricing(product_id: int = Path(ge=1, le=MAX_ID, description="Product id"),
                db: Session = Depends(get_db)) -> dict:
    """Suggested price for one product from its latest freshness check, cost and active stock.

    A suggestion only: `applied` is always false. `requires_approval` is true for every proposed change
    (discount, raise_to_minimum, review_stock) and false for keep_price and insufficient_data.
    """
    return pricing_service.recommend_for_product(db, product_id)
