"""Shared schema types. See backend/db/base.py for the UTC policy (DECISIONS.md D-44)."""

from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def as_utc(value: datetime) -> datetime:
    """Timezone-aware UTC. Naive values are naive UTC by the storage policy; aware ones are converted."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


# A timestamp that always serialises unambiguously as UTC, e.g. "2026-12-13T04:30:27Z".
UTCDateTime = Annotated[datetime, AfterValidator(as_utc)]
