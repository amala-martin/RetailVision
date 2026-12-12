"""Product management, stock batches and derived inventory views.

Rules (DECISIONS.md D-37..D-41):
- Stock on hand = sum of `quantity_remaining` over ACTIVE batches. It is never stored separately.
- Expiry status is computed from dates at read time: expired (days_left < 0), expiring_soon
  (0..N days), ok, or unknown (no date). Nothing is auto-discarded or auto-changed.
- A missing expiry is ESTIMATED as received_date + product.default_shelf_life_days only when the
  retailer has set that shelf life; the batch is marked expiry_source="estimated". Packaged goods
  must have a printed expiry date.
- Changes to stock happen only through explicit API calls (create batch, PATCH batch).
"""

import logging
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import FreshnessAnalysis, Product, StockBatch
from backend.schemas.inventory import BatchCreate, BatchUpdate, ProductCreate, ProductUpdate
from backend.services.errors import ServiceError
from backend.services.freshness_service import DISPLAY_NAMES, FRESH_CATEGORIES, ModelState

logger = logging.getLogger(__name__)

DEFAULT_EXPIRING_WITHIN_DAYS = 3


def product_type(product: Product) -> str:
    return "fresh" if product.category.lower() in FRESH_CATEGORIES else "packaged"


def _f(value: Decimal | None, places: int = 3) -> float | None:
    return None if value is None else round(float(value), places)


# ---------------------------------------------------------------- products

def product_to_dict(p: Product, state: ModelState | None = None) -> dict:
    supported = ({n.lower() for n in (state.predictor.product_names or [])}
                 if state is not None and state.available else None)
    return {
        "id": p.id, "name": p.name, "category": p.category, "unit": p.unit, "type": product_type(p),
        "is_active": p.is_active,
        "model_supported": None if supported is None else p.name.lower() in supported,
        "sku": p.sku, "purchase_price": _f(p.purchase_price, 2), "selling_price": _f(p.selling_price, 2),
        "reorder_point": _f(p.reorder_point), "default_shelf_life_days": p.default_shelf_life_days,
    }


def list_products(db: Session, state: ModelState, include_inactive: bool = False) -> list[dict]:
    query = select(Product).order_by(Product.name)
    if not include_inactive:
        query = query.where(Product.is_active.is_(True))
    return [product_to_dict(p, state) for p in db.scalars(query)]


def get_product(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise ServiceError(404, f"Product {product_id} does not exist.")
    return product


def _ensure_unique(db: Session, name: str | None, sku: str | None, exclude_id: int | None = None) -> None:
    """Friendly 409s before the database unique constraints would reject the change."""
    if name is not None:
        q = select(Product.id).where(func.lower(Product.name) == name.lower())
        if db.scalar(q.where(Product.id != exclude_id) if exclude_id else q):
            raise ServiceError(409, f"A product named '{name}' already exists.")
    if sku is not None:
        q = select(Product.id).where(Product.sku == sku)
        if db.scalar(q.where(Product.id != exclude_id) if exclude_id else q):
            raise ServiceError(409, f"SKU '{sku}' is already used by another product.")


def create_product(db: Session, data: ProductCreate) -> Product:
    _ensure_unique(db, data.name, data.sku)
    product = Product(**data.model_dump())
    db.add(product)
    _commit(db)
    db.refresh(product)
    logger.info("Created product %s (%s)", product.id, product.name)
    return product


def update_product(db: Session, product_id: int, data: ProductUpdate) -> Product:
    product = get_product(db, product_id)
    changes = data.model_dump(exclude_unset=True)
    for required in ("name", "category", "unit", "purchase_price", "selling_price", "is_active"):
        if required in changes and changes[required] is None:
            raise ServiceError(422, f"'{required}' cannot be cleared.")
    _ensure_unique(db, changes.get("name"), changes.get("sku"), exclude_id=product_id)
    for field, value in changes.items():
        setattr(product, field, value)
    _commit(db)
    db.refresh(product)
    logger.info("Updated product %s: %s", product.id, sorted(changes))
    return product


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise  # app handler -> 409


# ---------------------------------------------------------------- batches

def expiry_info(expiry: date | None, today: date, within_days: int) -> tuple[int | None, str]:
    if expiry is None:
        return None, "unknown"
    days_left = (expiry - today).days
    if days_left < 0:
        return days_left, "expired"
    return days_left, "expiring_soon" if days_left <= within_days else "ok"


def _latest_checks(db: Session, column, ids: list[int]) -> dict[int, FreshnessAnalysis]:
    """Newest freshness analysis per product or batch id (one query)."""
    if not ids:
        return {}
    newest = (select(column.label("key"), func.max(FreshnessAnalysis.id).label("max_id"))
              .where(column.in_(ids)).group_by(column).subquery())
    rows = db.execute(select(newest.c.key, FreshnessAnalysis)
                      .join(FreshnessAnalysis, FreshnessAnalysis.id == newest.c.max_id)).all()
    return {key: analysis for key, analysis in rows}


def _check_counts(db: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    rows = db.execute(select(FreshnessAnalysis.batch_id, func.count()).where(FreshnessAnalysis.batch_id.in_(ids))
                      .group_by(FreshnessAnalysis.batch_id)).all()
    return dict(rows)


def _snapshot(a: FreshnessAnalysis | None) -> dict | None:
    if a is None:
        return None
    return {"analysis_id": a.id, "condition": a.predicted_condition,
            "display_condition": DISPLAY_NAMES[a.predicted_condition],
            "freshness_score": float(a.freshness_score), "model_version": a.model_version,
            "created_at": a.created_at}


def batches_to_dicts(db: Session, batches: list[StockBatch], today: date | None = None,
                     within_days: int = DEFAULT_EXPIRING_WITHIN_DAYS) -> list[dict]:
    today = today or date.today()
    ids = [b.id for b in batches]
    latest, counts = _latest_checks(db, FreshnessAnalysis.batch_id, ids), _check_counts(db, ids)
    out = []
    for b in batches:
        days_left, status = expiry_info(b.expiry_date, today, within_days)
        out.append({
            "id": b.id, "batch_code": b.batch_code, "product_id": b.product_id, "product_name": b.product.name,
            "product_type": product_type(b.product), "unit": b.product.unit,
            "quantity_received": _f(b.quantity_received), "quantity_remaining": _f(b.quantity_remaining),
            "quantity": _f(b.quantity_remaining), "unit_cost": _f(b.unit_cost, 2),
            "received_date": b.received_date, "manufactured_date": b.manufactured_date,
            "expiry_date": b.expiry_date, "expiry_source": b.expiry_source,
            "days_left": days_left, "expiry_status": status, "supplier": b.supplier, "status": b.status,
            "entered_by": b.entered_by, "notes": b.notes, "freshness_checks": counts.get(b.id, 0),
            "latest_freshness": _snapshot(latest.get(b.id)), "created_at": b.created_at, "updated_at": b.updated_at,
        })
    return out


def get_batch(db: Session, batch_id: int) -> StockBatch:
    batch = db.get(StockBatch, batch_id)
    if batch is None:
        raise ServiceError(404, f"Batch {batch_id} does not exist.")
    return batch


def list_batches(db: Session, product_id: int | None = None, status: str | None = "active",
                 product_kind: str | None = None, limit: int = 200) -> list[StockBatch]:
    query = select(StockBatch).join(StockBatch.product)
    if product_id is not None:
        query = query.where(StockBatch.product_id == product_id)
    if status is not None:
        query = query.where(StockBatch.status == status)
    if product_kind is not None:
        # Filter in SQL (same rule as product_type()) so LIMIT applies only after every filter.
        is_fresh = func.lower(Product.category).in_(FRESH_CATEGORIES)
        query = query.where(is_fresh if product_kind == "fresh" else ~is_fresh)
    return list(db.scalars(query.order_by(StockBatch.received_date.desc(), StockBatch.id.desc()).limit(limit)))


def create_batch(db: Session, data: BatchCreate, today: date | None = None) -> StockBatch:
    today = today or date.today()
    product = get_product(db, data.product_id)
    if not product.is_active:
        raise ServiceError(422, f"Product '{product.name}' is inactive; reactivate it before receiving stock.")
    received = data.received_date or today
    if received > today:
        raise ServiceError(422, "Received date cannot be in the future.")
    if data.manufactured_date and data.manufactured_date > received:
        raise ServiceError(422, "Manufactured date cannot be after the received date.")

    expiry, source = data.expiry_date, "label" if data.expiry_date else None
    if expiry is None and product_type(product) == "packaged":
        raise ServiceError(422, "Packaged products need the expiry date printed on the pack.")
    if expiry is None and product.default_shelf_life_days:
        expiry, source = received + timedelta(days=product.default_shelf_life_days), "estimated"
    if expiry is not None and expiry < received:
        raise ServiceError(422, "Expiry date cannot be before the received date.")
    if data.batch_code and db.scalar(select(StockBatch.id).where(StockBatch.batch_code == data.batch_code)):
        raise ServiceError(409, f"Batch code '{data.batch_code}' already exists.")

    batch = StockBatch(
        batch_code=data.batch_code or f"TMP-{uuid.uuid4().hex[:30]}", product_id=product.id,
        quantity_received=data.quantity_received, quantity_remaining=data.quantity_received,
        unit_cost=data.unit_cost, received_date=received, manufactured_date=data.manufactured_date,
        expiry_date=expiry, expiry_source=source, supplier=data.supplier, status="active",
        entered_by=data.entered_by, notes=data.notes,
    )
    db.add(batch)
    try:
        db.flush()  # assigns the id used in the readable code, in the same transaction
        if not data.batch_code:
            batch.batch_code = f"B{received:%y%m%d}-{batch.id:05d}"
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    db.refresh(batch)
    logger.info("Received batch %s: product %s, qty %s", batch.batch_code, product.id, batch.quantity_received)
    return batch


def update_batch(db: Session, batch_id: int, data: BatchUpdate) -> StockBatch:
    batch = get_batch(db, batch_id)
    changes = data.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is None:
        raise ServiceError(422, "'status' cannot be cleared.")
    if "quantity_remaining" in changes:
        qty = changes["quantity_remaining"]
        if qty is None:
            raise ServiceError(422, "'quantity_remaining' cannot be cleared.")
        if qty > batch.quantity_received:
            raise ServiceError(422, f"Remaining quantity cannot exceed the received quantity "
                                    f"({_f(batch.quantity_received)} {batch.product.unit}).")
    if "expiry_date" in changes:
        if changes["expiry_date"] is None and product_type(batch.product) == "packaged":
            raise ServiceError(422, "Packaged products need an expiry date.")
        if changes["expiry_date"] is not None and changes["expiry_date"] < batch.received_date:
            raise ServiceError(422, "Expiry date cannot be before the received date.")
        batch.expiry_source = "label" if changes["expiry_date"] is not None else None
    for field, value in changes.items():
        setattr(batch, field, value)
    # Consistency between quantity and status (explicit, documented rules):
    if batch.status == "active" and batch.quantity_remaining == 0:
        batch.status = "depleted"
    if changes.get("status") == "active" and batch.quantity_remaining == 0:
        raise ServiceError(422, "A batch with nothing remaining cannot be active.")
    _commit(db)
    db.refresh(batch)
    logger.info("Updated batch %s: %s", batch.batch_code, sorted(changes))
    return batch


# ---------------------------------------------------------------- inventory views

def inventory_rows(db: Session, today: date | None = None,
                   within_days: int = DEFAULT_EXPIRING_WITHIN_DAYS) -> list[dict]:
    today = today or date.today()
    products = list(db.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.name)))
    active = list(db.scalars(select(StockBatch).where(StockBatch.status == "active")))
    by_product: dict[int, list[StockBatch]] = defaultdict(list)
    for b in active:
        by_product[b.product_id].append(b)
    latest = _latest_checks(db, FreshnessAnalysis.product_id, [p.id for p in products])
    rows = []
    for p in products:
        batches = by_product.get(p.id, [])
        qty = sum((b.quantity_remaining for b in batches), Decimal("0"))
        expired = expiring = Decimal("0")
        nearest = None
        for b in batches:
            days_left, status = expiry_info(b.expiry_date, today, within_days)
            if b.quantity_remaining > 0 and days_left is not None:
                nearest = days_left if nearest is None else min(nearest, days_left)
            if status == "expired":
                expired += b.quantity_remaining
            elif status == "expiring_soon":
                expiring += b.quantity_remaining
        check = latest.get(p.id)
        reorder_set = p.reorder_point is not None
        rows.append({
            "product_id": p.id, "name": p.name, "type": product_type(p), "unit": p.unit,
            "quantity": _f(qty), "reorder_point": _f(p.reorder_point) if reorder_set else 0.0,
            "reorder_point_set": reorder_set, "low_stock": reorder_set and qty <= p.reorder_point,
            "active_batches": len(batches), "nearest_expiry_days": nearest,
            "expired_quantity": _f(expired), "expiring_soon_quantity": _f(expiring),
            "last_freshness_class": DISPLAY_NAMES[check.predicted_condition] if check else None,
            "last_freshness_score": float(check.freshness_score) if check else None,
            "last_freshness_at": check.created_at if check else None,
            "source": "batches",
            "updated_at": max((b.updated_at for b in batches), default=None),
        })
    return rows


def _alert(b: dict, reason: str) -> dict:
    return {"batch_id": b["id"], "batch_code": b["batch_code"], "product_name": b["product_name"],
            "quantity_remaining": b["quantity_remaining"], "unit": b["unit"], "days_left": b["days_left"],
            "reason": reason}


def inventory_summary(db: Session, today: date | None = None,
                      within_days: int = DEFAULT_EXPIRING_WITHIN_DAYS) -> dict:
    today = today or date.today()
    rows = inventory_rows(db, today, within_days)
    batches = [b for b in batches_to_dicts(db, list_batches(db, status="active", limit=10_000), today, within_days)
               if b["quantity_remaining"] > 0]
    stock_by_unit: dict[str, float] = defaultdict(float)
    for r in rows:
        stock_by_unit[r["unit"]] = round(stock_by_unit[r["unit"]] + r["quantity"], 3)
    expiring = [_alert(b, f"expires in {b['days_left']} day(s)" + (" (estimated)" if b["expiry_source"] == "estimated" else ""))
                for b in batches if b["expiry_status"] == "expiring_soon"]
    expired = [_alert(b, f"expired {-b['days_left']} day(s) ago" + (" (estimated)" if b["expiry_source"] == "estimated" else ""))
               for b in batches if b["expiry_status"] == "expired"]
    attention = [_alert(b, f"latest freshness check: {b['latest_freshness']['display_condition']} "
                           f"(score {b['latest_freshness']['freshness_score']:.0f}, experimental)")
                 for b in batches
                 if b["latest_freshness"] and b["latest_freshness"]["condition"] in ("Rotten", "Mild")]
    notes = []
    if any(not r["reorder_point_set"] for r in rows):
        notes.append("Some products have no reorder point, so low-stock alerts cannot be raised for them.")
    if any(b["expiry_status"] == "unknown" for b in batches):
        notes.append("Some batches have no expiry date (none printed and no default shelf life set).")
    notes.append("Freshness checks are model output (~50% held-out accuracy); confirm by inspecting the produce.")
    return {
        "as_of": today, "expiring_within_days": within_days, "products_tracked": len(rows),
        "products_in_stock": sum(1 for r in rows if r["quantity"] > 0), "stock_by_unit": dict(stock_by_unit),
        "low_stock": [r for r in rows if r["low_stock"]],
        "expiring_soon": sorted(expiring, key=lambda a: a["days_left"]),
        "expired": sorted(expired, key=lambda a: a["days_left"]),
        "freshness_attention": attention, "notes": notes,
    }
