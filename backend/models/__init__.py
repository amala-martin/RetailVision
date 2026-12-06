"""ORM models. Import every model here so Alembic autogenerate can see it."""

from backend.models.freshness_analysis import FreshnessAnalysis
from backend.models.product import Product
from backend.models.stock_batch import StockBatch

__all__ = ["FreshnessAnalysis", "Product", "StockBatch"]
