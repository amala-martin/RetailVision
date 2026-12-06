"""FastAPI application entry point.

Run with:  uvicorn backend.main:app --reload
The freshness model is loaded and warmed up once at startup (about 15-20 s on CPU).
"""

from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from backend.api import freshness, health, products
from backend.services.freshness_service import load_default_predictor, load_model_state
from core.config import get_settings
from core.logging_config import setup_logging

API_PREFIX = "/api/v1"


def create_app(predictor_loader: Callable | None = None) -> FastAPI:
    """Build the app. `predictor_loader` returns a FreshnessPredictor; tests pass a stub."""
    settings = get_settings()
    setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # TensorFlow is only imported here (inside the predictor), not when the app module is imported.
        app.state.freshness_model = load_model_state(predictor_loader or load_default_predictor)
        yield

    app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(products.router, prefix=API_PREFIX)
    app.include_router(freshness.router, prefix=API_PREFIX)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    return app


app = create_app()
