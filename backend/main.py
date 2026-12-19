"""FastAPI application entry point.

Run with:  uvicorn backend.main:app --reload
The freshness model is loaded and warmed up once at startup (about 15-20 s on CPU).
"""

import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.api import freshness, health, inventory, pricing, products
from backend.services.errors import ServiceError
from backend.services.freshness_service import load_default_predictor, load_model_state
from core.config import get_settings
from core.logging_config import setup_logging

API_PREFIX = "/api/v1"
MYSQL_CHECK_VIOLATION = 3819
DATABASE_UNAVAILABLE_DETAIL = "The database is unavailable right now, so the request could not be completed. Please try again."
logger = logging.getLogger(__name__)


def create_app(predictor_loader: Callable | None = None) -> FastAPI:
    """Build the app. `predictor_loader` returns a FreshnessPredictor; tests pass a stub."""
    settings = get_settings()
    setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # TensorFlow is only imported here (inside the predictor), not when the app module is imported.
        app.state.freshness_model = load_model_state(predictor_loader or load_default_predictor)
        yield

    app = FastAPI(title=settings.app_name, version="0.3.0", lifespan=lifespan)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(products.router, prefix=API_PREFIX)
    app.include_router(freshness.router, prefix=API_PREFIX)
    app.include_router(inventory.router, prefix=API_PREFIX)
    app.include_router(pricing.router, prefix=API_PREFIX)

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
        # A uniqueness/foreign-key/check rule in the database rejected the change (e.g. duplicate SKU).
        logger.warning("Integrity error on %s %s: %s", request.method, request.url.path, exc.orig)
        return JSONResponse(status_code=409, content={"detail": "The change conflicts with existing data "
                                                                "(for example a duplicate name, SKU or batch code)."})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        if getattr(getattr(exc, "orig", None), "args", (None,))[0] == MYSQL_CHECK_VIOLATION:
            return await integrity_error(request, exc)  # MySQL reports CHECK failures as OperationalError
        # Details (host, SQL) are logged server-side only, never returned to the client.
        logger.error("Database error on %s %s: %s", request.method, request.url.path, exc.__class__.__name__,
                     exc_info=exc)
        return JSONResponse(status_code=503, content={"detail": DATABASE_UNAVAILABLE_DETAIL})

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    return app


app = create_app()
