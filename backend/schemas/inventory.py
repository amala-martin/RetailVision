"""Request/response schemas for products (management), stock batches and inventory views.

Quantities and money are returned as JSON numbers (floats rounded to 3 / 2 decimals) because the
dashboard does arithmetic on them; they are stored as DECIMAL in the database.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from backend.schemas.common import UTCDateTime

ExpiryStatus = Literal["expired", "expiring_soon", "ok", "unknown"]
BatchStatus = Literal["active", "depleted", "discarded"]
EntrySource = Literal["manual", "ocr", "rfid", "api"]

Quantity = Decimal  # validated per field below (> 0 or >= 0, max 9,999,999.999)
QTY_MAX = Decimal("9999999.999")
MONEY_MAX = Decimal("99999999.99")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())  # trim and collapse whitespace
    return value or None


PRODUCE_CATEGORIES = ("fruit", "vegetable")  # same set as freshness_service.FRESH_CATEGORIES


def _produce_category(value):
    """RetailVision tracks fresh produce only (D-48): the category must be fruit or vegetable."""
    if value is None:
        return None
    value = _clean_text(value) if isinstance(value, str) else value
    if not isinstance(value, str) or value.lower() not in PRODUCE_CATEGORIES:
        raise ValueError("category must be 'fruit' or 'vegetable' (RetailVision tracks fresh produce only)")
    return value.lower()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown fields are a client bug: reject, don't ignore


# ---------------------------------------------------------------- products

class ProductCreate(_Strict):
    name: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=50, description="'fruit' or 'vegetable'")
    unit: str = Field("kg", min_length=1, max_length=20)
    purchase_price: Decimal = Field(Decimal("0"), ge=0, le=MONEY_MAX, decimal_places=2)
    selling_price: Decimal = Field(Decimal("0"), ge=0, le=MONEY_MAX, decimal_places=2)
    sku: str | None = Field(None, min_length=1, max_length=40)
    reorder_point: Decimal | None = Field(None, ge=0, le=QTY_MAX, decimal_places=3)
    default_shelf_life_days: int | None = Field(None, gt=0, le=3650)

    _clean = field_validator("name", "unit", "sku", mode="before")(
        lambda v: _clean_text(v) if isinstance(v, str) else v)
    _category = field_validator("category", mode="before")(_produce_category)


class ProductUpdate(_Strict):
    """Only the fields sent are changed. Send null to clear an optional setting."""
    name: str | None = Field(None, min_length=1, max_length=100)
    category: str | None = Field(None, min_length=1, max_length=50)
    unit: str | None = Field(None, min_length=1, max_length=20)
    purchase_price: Decimal | None = Field(None, ge=0, le=MONEY_MAX, decimal_places=2)
    selling_price: Decimal | None = Field(None, ge=0, le=MONEY_MAX, decimal_places=2)
    sku: str | None = Field(None, min_length=1, max_length=40)
    reorder_point: Decimal | None = Field(None, ge=0, le=QTY_MAX, decimal_places=3)
    default_shelf_life_days: int | None = Field(None, gt=0, le=3650)
    is_active: bool | None = None

    _clean = field_validator("name", "unit", "sku", mode="before")(
        lambda v: _clean_text(v) if isinstance(v, str) else v)
    _category = field_validator("category", mode="before")(_produce_category)


class ProductOut(BaseModel):
    id: int
    name: str
    category: str
    unit: str
    is_active: bool
    model_supported: bool | None = Field(
        description="True if the loaded freshness model can identify this product; null if no model is loaded")
    sku: str | None = None
    purchase_price: float = Field(description="0 means 'not set yet' for products seeded without prices")
    selling_price: float
    reorder_point: float | None = None
    default_shelf_life_days: int | None = None


# ---------------------------------------------------------------- batches

class BatchCreate(_Strict):
    product_id: int = Field(gt=0)
    # `quantity` is accepted as an alias because the existing dashboard sends it.
    quantity_received: Decimal = Field(validation_alias=AliasChoices("quantity_received", "quantity"),
                                       gt=0, le=QTY_MAX, decimal_places=3)
    received_date: date | None = Field(None, description="Defaults to today; cannot be in the future")
    manufactured_date: date | None = Field(None, validation_alias=AliasChoices("manufactured_date", "mfg_date"))
    expiry_date: date | None = Field(
        None, description="Printed/known expiry. If omitted, estimated from the product's default shelf life "
                          "(if set).")
    unit_cost: Decimal | None = Field(None, ge=0, le=MONEY_MAX, decimal_places=2)
    supplier: str | None = Field(None, max_length=120)
    batch_code: str | None = Field(None, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._/-]+$",
                                   description="Your own lot code; generated if omitted")
    entered_by: EntrySource = "manual"
    notes: str | None = Field(None, max_length=255)

    _clean = field_validator("supplier", "notes", mode="before")(
        lambda v: _clean_text(v) if isinstance(v, str) else v)


class BatchUpdate(_Strict):
    """Explicit corrections by a user. Only the fields sent are changed."""
    quantity_remaining: Decimal | None = Field(None, ge=0, le=QTY_MAX, decimal_places=3)
    status: BatchStatus | None = None
    expiry_date: date | None = None
    unit_cost: Decimal | None = Field(None, ge=0, le=MONEY_MAX, decimal_places=2)
    supplier: str | None = Field(None, max_length=120)
    notes: str | None = Field(None, max_length=255)

    _clean = field_validator("supplier", "notes", mode="before")(
        lambda v: _clean_text(v) if isinstance(v, str) else v)


class FreshnessSnapshot(BaseModel):
    analysis_id: int
    condition: Literal["Fresh", "Mild", "Rotten"]
    display_condition: Literal["Fresh", "Semi-Fresh", "Rotten"]
    freshness_score: float = Field(description="Experimental heuristic score, not a measurement")
    model_version: str
    created_at: UTCDateTime


class BatchOut(BaseModel):
    id: int
    batch_code: str
    product_id: int
    product_name: str
    unit: str
    quantity_received: float
    quantity_remaining: float
    quantity: float = Field(description="Same as quantity_remaining (kept for the existing dashboard)")
    unit_cost: float | None
    received_date: date
    manufactured_date: date | None
    expiry_date: date | None
    expiry_source: Literal["label", "estimated"] | None = Field(
        description="'estimated' = received date + product default shelf life (an assumption, not a measurement)")
    days_left: int | None = Field(description="Days until expiry (negative = expired); null if no expiry known")
    expiry_status: ExpiryStatus
    supplier: str | None
    status: BatchStatus
    entered_by: EntrySource
    notes: str | None
    freshness_checks: int = Field(description="Number of saved freshness checks linked to this batch")
    latest_freshness: FreshnessSnapshot | None
    created_at: UTCDateTime
    updated_at: UTCDateTime


# ---------------------------------------------------------------- inventory views

class InventoryRow(BaseModel):
    """Per-product stock, derived from active batches. Field names match the existing dashboard."""
    product_id: int
    name: str
    unit: str
    quantity: float = Field(description="Sum of remaining quantity over active batches")
    reorder_point: float = Field(description="0 when not set; see reorder_point_set")
    reorder_point_set: bool
    low_stock: bool = Field(description="True when a reorder point is set and quantity is at or below it")
    active_batches: int
    nearest_expiry_days: int | None
    expired_quantity: float = Field(description="Remaining quantity in active batches past their expiry date")
    expiring_soon_quantity: float
    last_freshness_class: Literal["Fresh", "Semi-Fresh", "Rotten"] | None
    last_freshness_score: float | None
    last_freshness_at: UTCDateTime | None
    source: str = "batches"
    updated_at: UTCDateTime | None


class BatchAlert(BaseModel):
    batch_id: int
    batch_code: str
    product_name: str
    quantity_remaining: float
    unit: str
    days_left: int | None
    reason: str


class InventorySummary(BaseModel):
    as_of: date
    expiring_within_days: int
    products_tracked: int
    products_in_stock: int
    stock_by_unit: dict[str, float] = Field(description="Total remaining quantity per unit (kg and pieces are not added)")
    low_stock: list[InventoryRow]
    expiring_soon: list[BatchAlert]
    expired: list[BatchAlert]
    freshness_attention: list[BatchAlert] = Field(
        description="Active batches whose latest freshness check was Rotten or Semi-Fresh (model output; verify by eye)")
    notes: list[str]