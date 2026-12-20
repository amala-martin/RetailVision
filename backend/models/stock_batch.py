"""One received lot of a product (for example a delivery of 20 kg of tomatoes).

Stock on hand for a product is the sum of `quantity_remaining` over its active batches; it is
never stored separately, so there is a single source of truth. "Expired" and "expiring soon"
are derived from `expiry_date` at read time, not stored, so they can never be stale.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db.base import Base, TimestampMixin
from backend.models.product import Product

BATCH_STATUSES = ("active", "depleted", "discarded")
EXPIRY_SOURCES = ("label", "estimated")  # printed/known date vs received date + product shelf life
ENTRY_SOURCES = ("manual", "ocr", "rfid", "api")


class StockBatch(TimestampMixin, Base):
    __tablename__ = "stock_batches"
    __table_args__ = (
        CheckConstraint("quantity_received > 0", name="quantity_received_positive"),
        CheckConstraint("quantity_remaining >= 0", name="quantity_remaining_non_negative"),
        CheckConstraint("quantity_remaining <= quantity_received", name="remaining_not_above_received"),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="unit_cost_non_negative"),
        CheckConstraint("expiry_date IS NULL OR expiry_date >= received_date", name="expiry_not_before_received"),
        CheckConstraint("manufactured_date IS NULL OR manufactured_date <= received_date", name="mfg_not_after_received"),
        CheckConstraint(f"status IN {BATCH_STATUSES}", name="status_valid"),
        CheckConstraint(f"expiry_source IS NULL OR expiry_source IN {EXPIRY_SOURCES}", name="expiry_source_valid"),
        CheckConstraint(f"entered_by IN {ENTRY_SOURCES}", name="entered_by_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    # Quantities use DECIMAL in the product's unit (kg allows 2.5; pieces are whole numbers by convention).
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    quantity_remaining: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    received_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    manufactured_date: Mapped[date | None] = mapped_column(Date)  # optional; column kept from before the produce-only change (D-48)
    expiry_date: Mapped[date | None] = mapped_column(Date, index=True)
    expiry_source: Mapped[str | None] = mapped_column(String(10))
    supplier: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active", index=True)
    entered_by: Mapped[str] = mapped_column(String(10), nullable=False, default="manual")
    notes: Mapped[str | None] = mapped_column(String(255))

    product: Mapped[Product] = relationship(lazy="joined")