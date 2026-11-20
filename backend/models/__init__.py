"""ORM models. Import every model here so Alembic autogenerate can see it."""

from backend.models.product import Product

__all__ = ["Product"]
