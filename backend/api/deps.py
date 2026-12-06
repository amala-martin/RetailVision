"""Shared route dependencies."""

from fastapi import Request

from backend.services.freshness_service import ModelState


def get_model_state(request: Request) -> ModelState:
    """The model loaded at startup. Missing (e.g. lifespan not run) is treated as unavailable."""
    return getattr(request.app.state, "freshness_model", None) or ModelState(load_error="Model not loaded")
