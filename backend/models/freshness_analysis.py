"""One saved freshness check: prediction metadata only. The uploaded photo is never stored."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db.base import Base
from backend.models.product import Product

CONDITIONS = ("Fresh", "Mild", "Rotten")  # the model's own class names; "Mild" is displayed as Semi-Fresh


def utc_now() -> datetime:
    """Naive UTC timestamp (identical on MySQL and SQLite; the API adds the UTC marker)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _probability_check(column: str) -> CheckConstraint:
    return CheckConstraint(f"{column} >= 0 AND {column} <= 1", name=f"{column}_range")


class FreshnessAnalysis(Base):
    __tablename__ = "freshness_analyses"
    __table_args__ = (
        # `condition` is a reserved word in MySQL, hence `predicted_condition`.
        CheckConstraint("predicted_condition IN ('Fresh', 'Mild', 'Rotten')", name="predicted_condition_valid"),
        _probability_check("confidence"),
        _probability_check("prob_fresh"),
        _probability_check("prob_mild"),
        _probability_check("prob_rotten"),
        CheckConstraint("freshness_score >= 0 AND freshness_score <= 100", name="freshness_score_range"),
        CheckConstraint("image_size_bytes > 0", name="image_size_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False, index=True)
    # Product the user selected (optional). The model's own guess is `suggested_product`.
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True, index=True)
    # Optional link to the stock batch that was photographed, so quality can be tracked per batch over time.
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("stock_batches.id"), nullable=True, index=True)

    model_version: Mapped[str] = mapped_column(String(20), nullable=False)
    predicted_condition: Mapped[str] = mapped_column(String(10), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    prob_fresh: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    prob_mild: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    prob_rotten: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    freshness_score: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)  # experimental heuristic
    score_method: Mapped[str] = mapped_column(String(60), nullable=False)
    suggested_product: Mapped[str | None] = mapped_column(String(100), nullable=True)
    product_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)

    image_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    image_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    product: Mapped[Product | None] = relationship(lazy="joined")
