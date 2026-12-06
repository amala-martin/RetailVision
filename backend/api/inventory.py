"""Stock batches and inventory views (stock is derived from batches; see inventory_service)."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.db.session import get_db
from backend.schemas.inventory import BatchCreate, BatchOut, BatchUpdate, InventoryRow, InventorySummary
from backend.services import inventory_service as service

router = APIRouter(tags=["inventory"])
ERRORS = {404: {"description": "Unknown product or batch"}, 409: {"description": "Duplicate batch code"},
          422: {"description": "Invalid dates, quantities or fields"}}
WITHIN = Query(service.DEFAULT_EXPIRING_WITHIN_DAYS, ge=0, le=60,
               description="Batches expiring within this many days count as 'expiring soon'")


@router.get("/batches", response_model=list[BatchOut])
def list_batches(
    product_id: int | None = Query(None),
    status_filter: str | None = Query("active", alias="status", pattern="^(active|depleted|discarded|all)$"),
    product_type: str | None = Query(None, pattern="^(fresh|packaged)$"),
    expiring_within_days: int = WITHIN,
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Batches, newest received first. Default: active batches only (status=all for every batch)."""
    batches = service.list_batches(db, product_id, None if status_filter == "all" else status_filter,
                                   product_type, limit)
    return service.batches_to_dicts(db, batches, within_days=expiring_within_days)


@router.get("/batches/{batch_id}", response_model=BatchOut, responses=ERRORS)
def get_batch(batch_id: int, expiring_within_days: int = WITHIN, db: Session = Depends(get_db)) -> dict:
    return service.batches_to_dicts(db, [service.get_batch(db, batch_id)], within_days=expiring_within_days)[0]


@router.post("/batches", response_model=BatchOut, status_code=status.HTTP_201_CREATED, responses=ERRORS)
def create_batch(data: BatchCreate, db: Session = Depends(get_db)) -> dict:
    """Record received stock. Expiry: printed date, else estimated from the product's default shelf life."""
    return service.batches_to_dicts(db, [service.create_batch(db, data)])[0]


@router.patch("/batches/{batch_id}", response_model=BatchOut, responses=ERRORS)
def update_batch(batch_id: int, data: BatchUpdate, db: Session = Depends(get_db)) -> dict:
    """Explicit correction: remaining quantity (stock count), status (e.g. discarded), expiry, supplier, notes."""
    return service.batches_to_dicts(db, [service.update_batch(db, batch_id, data)])[0]


@router.get("/inventory", response_model=list[InventoryRow])
def inventory(expiring_within_days: int = WITHIN, db: Session = Depends(get_db)) -> list[dict]:
    """Stock per active product, derived from active batches, with the latest freshness check."""
    return service.inventory_rows(db, within_days=expiring_within_days)


@router.get("/inventory/summary", response_model=InventorySummary)
def inventory_summary(expiring_within_days: int = WITHIN, db: Session = Depends(get_db)) -> dict:
    """Totals and alerts: low stock, expiring soon, expired, and batches whose latest check needs attention."""
    return service.inventory_summary(db, within_days=expiring_within_days)
