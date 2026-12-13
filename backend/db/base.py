"""Declarative base shared by all ORM models.

UTC policy (DECISIONS.md D-44): every timestamp column is a DATETIME holding *naive UTC*.
- Python sets them with `utc_now()` (INSERT and UPDATE), so the value never depends on the
  database server's time zone.
- The `now()` server default is only a fallback for rows inserted outside the app. MySQL sessions
  opened by the app run with time_zone '+00:00' (backend/db/session.py), so it is UTC there too;
  SQLite's CURRENT_TIMESTAMP is always UTC.
- The API marks these values as UTC (backend/schemas/common.py: UTCDateTime).
Calendar dates (received/expiry/manufactured) are DATE columns and are not converted.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names keep Alembic migrations stable across MySQL and SQLite.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utc_now() -> datetime:
    """Current time as naive UTC, the storage form of every timestamp column (see module docstring)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, server_default=func.now(), onupdate=utc_now, nullable=False
    )
