"""Product catalogue entry (one row per product type, e.g. 'Banana')."""

from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.base import Base, TimestampMixin


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("purchase_price >= 0", name="purchase_price_non_negative"),
        CheckConstraint("selling_price >= 0", name="selling_price_non_negative"),
        CheckConstraint("reorder_point IS NULL OR reorder_point >= 0", name="reorder_point_non_negative"),
        CheckConstraint("default_shelf_life_days IS NULL OR default_shelf_life_days > 0", name="shelf_life_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. fruit, vegetable
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="kg")
    # Monetary values use DECIMAL, never float, to avoid rounding errors.
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    selling_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Inventory settings (all optional; set by the retailer, never inferred by a model).
    sku: Mapped[str | None] = mapped_column(String(40), unique=True)
    reorder_point: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))  # low-stock alert at or below this
    # Typical shelf life after receipt under the shop's storage; used only to ESTIMATE a batch expiry
    # when no date is known. It is a retailer assumption, not a model prediction.
    default_shelf_life_days: Mapped[int | None] = mapped_column(Integer)
