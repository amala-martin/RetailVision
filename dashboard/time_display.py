"""Showing API timestamps in the shop's time zone (pure functions, no Streamlit import).

The API sends every timestamp as UTC (e.g. "2026-12-13T04:30:27Z"; DECISIONS.md D-44). This module
converts them to the display time zone (config.DISPLAY_TIMEZONE, default: this computer's local zone).
Calendar dates such as expiry or received dates have no time zone and are never converted.
"""

from __future__ import annotations

from datetime import datetime, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import config


def display_tz() -> tzinfo | None:
    """Configured display zone, or None for the local zone (also when the name is unknown)."""
    name = getattr(config, "DISPLAY_TIMEZONE", "")
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def parse_api_datetime(value: Any) -> datetime | None:
    """Parse an API timestamp into an aware datetime. Naive API values are UTC by policy."""
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def to_display(value: datetime) -> datetime:
    """Aware datetime converted to the display time zone."""
    return value.astimezone(display_tz())


def format_local_time(value: datetime | None) -> str:
    return to_display(value).strftime("%d %b %Y, %H:%M:%S") if value else "—"
