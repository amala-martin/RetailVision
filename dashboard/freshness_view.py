"""Turns backend (or mock) freshness responses into what the Freshness Check page shows.

Pure functions with no Streamlit import, so they can be unit-tested. Both live and mock mode
go through `map_freshness_response`, so both modes display exactly the same structure.

Rules (see reports/project/NEXT_IMPLEMENTATION_PLAN.md §4.4):
- Model classes are Fresh / Mild / Rotten. "Mild" is shown as "Semi-Fresh", never "Near-expiry"
  (the model does not estimate time to expiry).
- `freshness_score` is an experimental heuristic, not a measurement.
- `confidence` is the model's top-class probability, not the chance that the prediction is correct.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

DISPLAY_NAMES = {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"}
DISPLAY_ORDER = ("Fresh", "Semi-Fresh", "Rotten")

# Products freshness model v2 can identify (models/freshness/v2/metadata.json). Used when the
# backend does not report `model_supported` (mock mode, or model not loaded).
MODEL_V2_PRODUCTS = ("Banana", "Bitter melon", "Cucumber", "Eggplant", "Orange", "Papaya", "Pineapple", "Tomato")

SCORE_NOTE = (
    "Experimental score = 100 × P(Fresh) + 50 × P(Semi-Fresh). "
    "It is a heuristic derived from the model's class probabilities, not a measured freshness value."
)
CONFIDENCE_NOTE = (
    "Top-class probability from the model. It is not the chance that the prediction is correct; "
    "even after calibration it is only a rough indication."
)
UNSUPPORTED_NOTE = (
    "Photos that do not look clearly like a supported product are rejected with no result. The check is "
    "imperfect: lookalike produce can still get a (meaningless) result, and a supported item in an unusual "
    "photo can be rejected."
)
UNSUPPORTED_PREFIX = "Unsupported or unrecognised product."  # start of the API's HTTP 422 detail


class FreshnessResponseError(ValueError):
    """The response does not follow the freshness API contract."""


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def format_local_time(value: datetime | None) -> str:
    return value.astimezone().strftime("%d %b %Y, %H:%M:%S") if value else "—"


def map_freshness_response(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate a freshness analysis (API contract §8) and convert it to the page's view model."""
    condition = raw.get("condition")
    if condition not in DISPLAY_NAMES:
        raise FreshnessResponseError(f"Unknown freshness condition {condition!r}")
    probs = raw.get("probabilities") or {}
    if set(probs) != set(DISPLAY_NAMES):
        raise FreshnessResponseError(f"Expected probabilities for {sorted(DISPLAY_NAMES)}, got {sorted(probs)}")
    if raw.get("freshness_score") is None:
        raise FreshnessResponseError("Missing freshness_score")

    created = _parse_time(raw.get("created_at"))
    model_version = str(raw.get("model_version", "unknown"))
    return {
        "id": raw.get("id"),
        "created_at": created,
        "created_at_local": format_local_time(created),
        "product_id": raw.get("product_id"),
        "product_name": raw.get("product_name"),
        "batch_id": raw.get("batch_id"),
        "condition": condition,
        "display_condition": DISPLAY_NAMES[condition],
        "confidence": float(raw.get("confidence", 0.0)),
        "probabilities": {DISPLAY_NAMES[k]: float(v) for k, v in probs.items()},
        "score": float(raw["freshness_score"]),
        "score_band": raw.get("score_band", ""),
        "score_method": raw.get("score_method", ""),
        "model_version": model_version,
        "suggested_product": raw.get("suggested_product"),
        "product_confidence": None if raw.get("product_confidence") is None else float(raw["product_confidence"]),
        "image_sha256": raw.get("image_sha256", ""),
        "image_size_bytes": raw.get("image_size_bytes"),
        "limitations": list(raw.get("limitations") or []),
        "is_demo": model_version.startswith("demo"),
    }


def product_disagrees(view: dict[str, Any]) -> bool:
    """True when the user selected a product and the model suggested a different one."""
    selected, suggested = view.get("product_name"), view.get("suggested_product")
    return bool(selected and suggested and selected.strip().lower() != suggested.strip().lower())


def is_model_supported(product: dict[str, Any]) -> bool:
    flag = product.get("model_supported")
    if flag is None:
        return product.get("name", "").lower() in {p.lower() for p in MODEL_V2_PRODUCTS}
    return bool(flag)


def supported_product_names(products: list[dict[str, Any]]) -> list[str]:
    """Supported names as reported by the backend, falling back to the model v2 list."""
    flagged = [p["name"] for p in products if p.get("model_supported") is True]
    return sorted(flagged) if flagged else list(MODEL_V2_PRODUCTS)


def history_rows(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows for the saved-history table."""
    return [
        {
            "Saved at": v["created_at_local"],
            "ID": v["id"],
            "Selected product": v["product_name"] or "—",
            "Batch": v.get("batch_id") or "—",
            "Condition": v["display_condition"],
            "Experimental score": round(v["score"], 1),
            "Top-class probability": f"{v['confidence'] * 100:.0f}%",
            "Model's product guess": v["suggested_product"] or "—",
            "Model": v["model_version"],
        }
        for v in views
    ]
