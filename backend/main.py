"""FastAPI application entry point.

Run with:  uvicorn backend.main:app --reload
"""

from fastapi import FastAPI

from backend.api import health
from core.config import get_settings
from core.logging_config import setup_logging

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(title=settings.app_name, version="0.1.0")
    app.include_router(health.router, prefix=API_PREFIX)
    return app


app = create_app()
