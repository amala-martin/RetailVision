"""Configuration settings for the RetailVision Streamlit dashboard."""

import os

# Live mode (real FastAPI backend and database) is the default. Demo mode shows built-in sample
# data, clearly labelled on every page, and must be asked for: RETAILVISION_USE_MOCK=true.
# An unrecognised value falls back to live mode (never silently to sample data) and is reported.
MOCK_ENV_VAR = "RETAILVISION_USE_MOCK"
_TRUE_VALUES = {"true", "1", "yes", "on"}
_FALSE_VALUES = {"", "false", "0", "no", "off"}


def parse_use_mock(raw: str | None) -> tuple[bool, bool]:
    """Return (use_mock, recognised) for a RETAILVISION_USE_MOCK value."""
    value = (raw or "").strip().lower()
    if value in _TRUE_VALUES:
        return True, True
    return False, value in _FALSE_VALUES


USE_MOCK, MOCK_SETTING_RECOGNISED = parse_use_mock(os.getenv(MOCK_ENV_VAR))

# Base URL of the FastAPI backend (127.0.0.1 avoids IPv6 localhost fallback delay on Windows)
API_BASE_URL = os.getenv("RETAILVISION_API_URL", "http://127.0.0.1:8000").rstrip("/")

# Path prefix of all backend routes (FastAPI mounts its routers under /api/v1)
API_PREFIX = os.getenv("RETAILVISION_API_PREFIX", "/api/v1").rstrip("/")

# Request timeout (seconds) for live API calls
API_TIMEOUT_SECONDS = 3

# Image analysis needs longer: upload + inference (the model itself is preloaded when the backend starts)
ANALYSE_TIMEOUT_SECONDS = int(os.getenv("RETAILVISION_ANALYSE_TIMEOUT", "60"))

# Demo shop login credentials (single store owner / staff login for MSME shop)
LOGIN_CREDENTIALS = {
    "owner": "retail123",
    "staff": "shop123",
}

# Consistent status color palette
COLORS = {
    "primary": "#2E7D32",       # Primary green
    "good": "#2E7D32",          # Fresh / Healthy / OK / > 14 days
    "good_bg": "#E8F5E9",
    "warning": "#D97706",       # Near-expiry / At risk / Low stock / 3-14 days
    "warning_bg": "#FEF3C7",
    "critical": "#C62828",      # Spoiled / Critical / < 3 days
    "critical_bg": "#FFEBEE",
    "expired": "#424242",       # Dark grey for Expired
    "expired_bg": "#E0E0E0",
    "muted": "#5F6F65",
    "border": "#D5E0D7",
    "card_bg": "#FFFFFF",
}

# Time zone for showing API timestamps (the API always sends UTC). IANA name, e.g. "Asia/Kolkata";
# empty = this computer's local time zone. Calendar dates (expiry, received) are never converted.
DISPLAY_TIMEZONE = os.getenv("RETAILVISION_DISPLAY_TZ", "").strip()

# Auto-refresh interval in seconds for Overview and Inventory pages
AUTO_REFRESH_SECONDS = 30
