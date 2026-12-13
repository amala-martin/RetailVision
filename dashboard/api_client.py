"""API client for RetailVision dashboard.

Routes each endpoint to mock_data when config.USE_MOCK is True (demo mode, opt-in), or to the
FastAPI backend via requests when False (live mode, the default). Every call is wrapped in
try/except so network or server failures show a friendly st.error without crashing. A failed live
call never falls back to sample data: it shows the error and returns an empty result or None.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import requests
import streamlit as st

import config
import freshness_view
import mock_data


def _url(path: str) -> str:
    """Full backend URL: base + /api/v1 prefix + path."""
    return f"{config.API_BASE_URL}{config.API_PREFIX}{path}"


def _backend_detail(exc: requests.exceptions.HTTPError) -> str | None:
    """The backend's own error message (FastAPI `detail`), if it sent a readable one."""
    try:
        detail = exc.response.json().get("detail") if exc.response is not None else None
    except ValueError:
        return None
    return detail if isinstance(detail, str) else None


def _is_missing_route(exc: Exception) -> bool:
    """True when the backend has no such route at all (FastAPI's generic 404 "Not Found").

    A 404 with a specific message (e.g. "Product 999 does not exist.") is a real error and is not matched.
    """
    return (
        isinstance(exc, requests.exceptions.HTTPError)
        and exc.response is not None
        and exc.response.status_code == 404
        and _backend_detail(exc) == "Not Found"
    )


def _friendly_error(action: str, exc: Exception) -> None:
    """Display a clear, non-technical error banner when an API call fails."""
    if isinstance(exc, requests.exceptions.ConnectionError):
        st.error(
            f"Could not connect to RetailVision backend at `{config.API_BASE_URL}` "
            f"while {action}. Please check that the FastAPI server is running. "
            f"No data is shown until it is reachable (demo data is never substituted)."
        )
    elif isinstance(exc, requests.exceptions.Timeout):
        st.error(f"Request timed out while {action}. Please try again in a moment.")
    elif _is_missing_route(exc):
        # The backend is running but this feature has no API yet (only some phases are built).
        # This is expected, not a failure, so it is shown as a quiet note instead of an error.
        st.caption(f"Not connected yet: {action} has no backend in this version.")
    elif isinstance(exc, requests.exceptions.HTTPError) and (_backend_detail(exc) or "").startswith(
        freshness_view.UNSUPPORTED_PREFIX
    ):
        # The model declined the photo: an expected outcome for the user to act on, not a server fault.
        st.warning(_backend_detail(exc))
    elif isinstance(exc, requests.exceptions.HTTPError):
        status = exc.response.status_code if exc.response is not None else "unknown"
        detail = _backend_detail(exc)
        st.error(f"Backend returned HTTP {status} while {action}." + (f" {detail}" if detail else ""))
    else:
        st.error(f"Something went wrong while {action}: {exc}")


def _get_json(path: str, params: dict[str, Any] | None = None) -> Any:
    url = _url(path)
    resp = requests.get(url, params=params, timeout=config.API_TIMEOUT_SECONDS)
    resp.raise_for_status()
    return resp.json()


def _post_json(path: str, payload: dict[str, Any] | None = None) -> Any:
    url = _url(path)
    resp = requests.post(url, json=payload or {}, timeout=config.API_TIMEOUT_SECONDS)
    resp.raise_for_status()
    return resp.json()


def _put_json(path: str, payload: dict[str, Any]) -> Any:
    url = _url(path)
    resp = requests.put(url, json=payload, timeout=config.API_TIMEOUT_SECONDS)
    resp.raise_for_status()
    return resp.json()


def _patch_json(path: str, payload: dict[str, Any]) -> Any:
    resp = requests.patch(_url(path), json=payload, timeout=config.API_TIMEOUT_SECONDS)
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Cached GET loaders (TTL = 30s)
# ---------------------------------------------------------------------------

@st.cache_data(ttl=10, show_spinner=False)
def _cached_health(base_url: str) -> dict[str, Any]:
    return _get_json("/health")


def get_backend_status() -> dict[str, Any]:
    """Connection state for the mode banner: demo | connected | degraded | unreachable | error.

    Never raises and shows nothing itself; the caller decides how to display it.
    """
    if config.USE_MOCK:
        return {"state": "demo", "message": "Demo mode: no backend is used."}
    try:
        health = _cached_health(config.API_BASE_URL)
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
        return {"state": "unreachable", "message": f"Backend not reachable at {config.API_BASE_URL}."}
    except requests.exceptions.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "unknown"
        return {"state": "error", "message": f"Backend health check returned HTTP {status}."}
    except Exception:  # e.g. not JSON: something else is listening on that port
        return {"state": "error", "message": f"Unexpected reply from {config.API_BASE_URL}; is it the RetailVision API?"}
    database, model = health.get("database", "unknown"), health.get("freshness_model", "unknown")
    if health.get("status") == "ok":
        return {"state": "connected", "database": database, "model": model,
                "message": f"Backend connected · database {database} · freshness model {model}"}
    return {"state": "degraded", "database": database, "model": model,
            "message": f"Backend running with problems · database {database} · freshness model {model}"}


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_products(use_mock: bool, base_url: str) -> list[dict[str, Any]]:
    if use_mock:
        return mock_data.mock_get_products()
    return _get_json("/products")


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_inventory(use_mock: bool, base_url: str) -> list[dict[str, Any]]:
    if use_mock:
        return mock_data.mock_get_inventory()
    return _get_json("/inventory")


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_batches(use_mock: bool, base_url: str, product_type: str | None = None) -> list[dict[str, Any]]:
    if use_mock:
        # Demo batches are packaged goods only.
        return [] if product_type == "fresh" else mock_data.mock_get_batches()
    params = {"product_type": product_type} if product_type else None
    return _get_json("/batches", params)


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_pricing(product_id: int, use_mock: bool, base_url: str) -> dict[str, Any]:
    if use_mock:
        return mock_data.mock_get_pricing(product_id)
    return _get_json(f"/pricing/{int(product_id)}")


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_sales_analytics(
    date_from: str | None, date_to: str | None, use_mock: bool, base_url: str
) -> dict[str, Any]:
    if use_mock:
        return mock_data.mock_get_sales_analytics(date_from, date_to)
    params: dict[str, str] = {}
    if date_from:
        params["from"] = date_from
    if date_to:
        params["to"] = date_to
    return _get_json("/analytics/sales", params=params)


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_forecast(product_id: int, days: int, use_mock: bool, base_url: str) -> dict[str, Any]:
    if use_mock:
        return mock_data.mock_get_forecast(product_id, days)
    return _get_json(f"/forecast/{int(product_id)}", params={"days": int(days)})


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_reorder(use_mock: bool, base_url: str) -> list[dict[str, Any]]:
    if use_mock:
        return mock_data.mock_get_reorder()
    # Live: low stock comes from GET /inventory (stock derived from batches vs. each product's reorder point).
    return [
        {"product_id": r["product_id"], "name": r["name"], "quantity": r["quantity"],
         "reorder_point": r["reorder_point"], "unit": r.get("unit", "")}
        for r in _get_json("/inventory") if r.get("low_stock")
    ]


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_expenses(use_mock: bool, base_url: str) -> list[dict[str, Any]]:
    if use_mock:
        return mock_data.mock_get_expenses()
    return _get_json("/expenses")


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_business_health(use_mock: bool, base_url: str) -> dict[str, Any]:
    if use_mock:
        return mock_data.mock_get_business_health()
    return _get_json("/business-health")


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_alerts(use_mock: bool, base_url: str) -> list[dict[str, Any]]:
    if use_mock:
        return mock_data.mock_get_alerts()
    return _get_json("/alerts")


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get_unregistered_rfid(use_mock: bool, base_url: str) -> list[dict[str, Any]]:
    if use_mock:
        return mock_data.mock_get_unregistered_rfid()
    return _get_json("/rfid/unregistered")


# ---------------------------------------------------------------------------
# Public endpoint functions (one per API contract endpoint)
# ---------------------------------------------------------------------------

def _image_mime(filename: str, mime: str | None) -> str:
    if mime and mime.startswith("image/"):
        return mime
    ext = (filename or "").rsplit(".", 1)[-1].lower()
    return {"png": "image/png", "webp": "image/webp"}.get(ext, "image/jpeg")


def predict_freshness(
    image_bytes: bytes, filename: str, product_id: int | None, mime: str | None = None,
    batch_id: int | None = None,
) -> dict[str, Any] | None:
    """POST /freshness/analyze (multipart image, optional product_id).

    Returns the page view model from freshness_view.map_freshness_response (same shape in mock
    and live mode), or None after showing an error.
    """
    try:
        if config.USE_MOCK:
            raw = mock_data.mock_predict_freshness(product_id, image_bytes)
        else:
            files = {"image": (filename, image_bytes, _image_mime(filename, mime))}
            data = {"product_id": str(int(product_id))} if product_id is not None else {}
            if batch_id is not None:
                data["batch_id"] = str(int(batch_id))
            resp = requests.post(
                _url("/freshness/analyze"), files=files, data=data, timeout=config.ANALYSE_TIMEOUT_SECONDS
            )
            resp.raise_for_status()
            raw = resp.json()
        st.cache_data.clear()
        return freshness_view.map_freshness_response(raw)
    except Exception as exc:
        _friendly_error("analysing produce freshness", exc)
        return None


def get_freshness_history(limit: int = 20) -> list[dict[str, Any]] | None:
    """GET /freshness/analyses?limit= (saved checks, newest first), as page view models.

    Not cached, so a page refresh always shows what is stored. Returns None after showing an error.
    """
    try:
        if config.USE_MOCK:
            raws = mock_data.mock_get_freshness_history(limit)
        else:
            resp = requests.get(
                _url("/freshness/analyses"), params={"limit": int(limit)}, timeout=config.API_TIMEOUT_SECONDS
            )
            resp.raise_for_status()
            raws = resp.json()
        return [freshness_view.map_freshness_response(r) for r in raws]
    except Exception as exc:
        _friendly_error("loading saved freshness checks", exc)
        return None


def get_pricing(product_id: int) -> dict[str, Any] | None:
    """GET /pricing/{product_id}."""
    try:
        return _cached_get_pricing(int(product_id), config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading price recommendation", exc)
        return None


def scan_expiry(image_bytes: bytes, filename: str) -> dict[str, Any] | None:
    """POST /expiry/scan (multipart image)."""
    try:
        if config.USE_MOCK:
            return mock_data.mock_scan_expiry()
        url = _url("/expiry/scan")
        files = {"image": (filename, image_bytes, "image/jpeg")}
        resp = requests.post(url, files=files, timeout=config.API_TIMEOUT_SECONDS)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        _friendly_error("scanning packet expiry date", exc)
        return None


def get_batches(product_type: str | None = None) -> list[dict[str, Any]]:
    """GET /batches (active batches) sorted by days_left; batches without an expiry date sort last."""
    try:
        batches = _cached_get_batches(config.USE_MOCK, config.API_BASE_URL, product_type)
        return sorted(batches, key=lambda b: 9999 if b.get("days_left") is None else b["days_left"])
    except Exception as exc:
        _friendly_error("loading stock batches", exc)
        return []


def create_batch(
    product_id: int,
    expiry_date: str,
    quantity: int,
    entered_by: str = "manual",
    mfg_date: str | None = None,
) -> dict[str, Any] | None:
    """POST /batches."""
    try:
        payload: dict[str, Any] = {
            "product_id": int(product_id),
            "expiry_date": expiry_date,
            "quantity": int(quantity),
            "entered_by": entered_by,
        }
        if mfg_date:
            payload["mfg_date"] = mfg_date

        if config.USE_MOCK:
            result = mock_data.mock_create_batch(
                product_id=int(product_id),
                expiry_date=expiry_date,
                quantity=int(quantity),
                entered_by=entered_by,
                mfg_date=mfg_date,
            )
        else:
            result = _post_json("/batches", payload)
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("saving packaged batch", exc)
        return None


LIVE_ONLY_NOTE = "Batch management needs the backend: start the dashboard in live mode (unset RETAILVISION_USE_MOCK)."


def receive_batch(payload: dict[str, Any]) -> dict[str, Any] | None:
    """POST /batches with the full batch fields (produce or packaged). Live mode only."""
    if config.USE_MOCK:
        st.info(LIVE_ONLY_NOTE)
        return None
    try:
        result = _post_json("/batches", {k: v for k, v in payload.items() if v not in (None, "")})
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("saving the received batch", exc)
        return None


def update_batch(batch_id: int, changes: dict[str, Any]) -> dict[str, Any] | None:
    """PATCH /batches/{id}: explicit stock count, discard, expiry or notes correction. Live mode only."""
    if config.USE_MOCK:
        st.info(LIVE_ONLY_NOTE)
        return None
    try:
        result = _patch_json(f"/batches/{int(batch_id)}", changes)
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("updating the batch", exc)
        return None


def update_product(product_id: int, changes: dict[str, Any]) -> dict[str, Any] | None:
    """PATCH /products/{id}: prices, SKU, reorder point, default shelf life. Live mode only."""
    if config.USE_MOCK:
        st.info(LIVE_ONLY_NOTE)
        return None
    try:
        result = _patch_json(f"/products/{int(product_id)}", changes)
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("updating the product", exc)
        return None


def get_inventory_summary(expiring_within_days: int = 3) -> dict[str, Any] | None:
    """GET /inventory/summary (live only; None in demo mode or on error). Not cached: alerts should be current."""
    if config.USE_MOCK:
        return None
    try:
        return _get_json("/inventory/summary", {"expiring_within_days": int(expiring_within_days)})
    except Exception as exc:
        _friendly_error("loading the inventory summary", exc)
        return None


def get_products() -> list[dict[str, Any]]:
    """GET /products."""
    try:
        return _cached_get_products(config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading product catalogue", exc)
        return []


def get_inventory() -> list[dict[str, Any]]:
    """GET /inventory."""
    try:
        return _cached_get_inventory(config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading inventory", exc)
        return []


def update_inventory(product_id: int, quantity: int) -> dict[str, Any] | None:
    """PUT /inventory/{product_id} body {quantity}."""
    try:
        if config.USE_MOCK:
            result = mock_data.mock_update_inventory(int(product_id), int(quantity))
        else:
            result = _put_json(f"/inventory/{int(product_id)}", {"quantity": int(quantity)})
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("updating inventory quantity", exc)
        return None


def record_sale(
    product_id: int,
    qty: int,
    unit_price: float,
    discount_pct: float = 0.0,
) -> dict[str, Any] | None:
    """POST /sales body {product_id, qty, unit_price, discount_pct}."""
    try:
        payload = {
            "product_id": int(product_id),
            "qty": int(qty),
            "unit_price": float(unit_price),
            "discount_pct": float(discount_pct),
        }
        if config.USE_MOCK:
            result = mock_data.mock_record_sale(**payload)
        else:
            result = _post_json("/sales", payload)
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("recording sale", exc)
        return None


def upload_sales_csv(df: pd.DataFrame) -> int:
    """Upload multiple sales from a DataFrame (product_id, qty, unit_price, discount_pct)."""
    try:
        required_cols = {"product_id", "qty", "unit_price"}
        missing = required_cols - set(df.columns)
        if missing:
            st.error(f"CSV is missing required columns: {', '.join(sorted(missing))}")
            return 0

        count = 0
        for _, row in df.iterrows():
            pid = int(row["product_id"])
            qty = int(row["qty"])
            price = float(row["unit_price"])
            disc = float(row["discount_pct"]) if "discount_pct" in df.columns and pd.notna(row["discount_pct"]) else 0.0
            sale_date = (
                str(row["date"]) if "date" in df.columns and pd.notna(row["date"]) else None
            )

            if config.USE_MOCK:
                mock_data.mock_record_sale(
                    product_id=pid,
                    qty=qty,
                    unit_price=price,
                    discount_pct=disc,
                    sale_date=sale_date,
                )
            else:
                _post_json(
                    "/sales",
                    {
                        "product_id": pid,
                        "qty": qty,
                        "unit_price": price,
                        "discount_pct": disc,
                    },
                )
            count += 1
        st.cache_data.clear()
        return count
    except Exception as exc:
        _friendly_error("uploading sales CSV", exc)
        return 0


def get_sales_analytics(
    date_from: str | None = None, date_to: str | None = None
) -> dict[str, Any] | None:
    """GET /analytics/sales?from=&to=."""
    try:
        return _cached_get_sales_analytics(date_from, date_to, config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading sales analytics", exc)
        return None


def get_forecast(product_id: int, days: int = 7) -> dict[str, Any] | None:
    """GET /forecast/{product_id}?days=7."""
    try:
        return _cached_get_forecast(int(product_id), int(days), config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading demand forecast", exc)
        return None


def get_reorder() -> list[dict[str, Any]] | None:
    """Low-stock products. None after a failure (shown as an error), so it is not mistaken for "all stocked"."""
    try:
        return _cached_get_reorder(config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading reorder suggestions", exc)
        return None


def get_expenses() -> list[dict[str, Any]]:
    """GET /expenses."""
    try:
        return _cached_get_expenses(config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading expenses", exc)
        return []


def add_expense(month: str, category: str, amount: float) -> dict[str, Any] | None:
    """POST /expenses."""
    try:
        payload = {"month": month, "category": category, "amount": float(amount)}
        if config.USE_MOCK:
            result = mock_data.mock_add_expense(**payload)
        else:
            result = _post_json("/expenses", payload)
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("saving expense", exc)
        return None


def get_business_health() -> dict[str, Any] | None:
    """GET /business-health."""
    try:
        return _cached_get_business_health(config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading business health", exc)
        return None


def get_alerts() -> list[dict[str, Any]] | None:
    """GET /alerts. None after a failure, so it is not mistaken for "no open alerts"."""
    try:
        return _cached_get_alerts(config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading alerts", exc)
        return None


def resolve_alert(alert_id: int) -> dict[str, Any] | None:
    """POST /alerts/{id}/resolve."""
    try:
        if config.USE_MOCK:
            result = mock_data.mock_resolve_alert(int(alert_id))
        else:
            result = _post_json(f"/alerts/{int(alert_id)}/resolve")
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("resolving alert", exc)
        return None


def get_unregistered_rfid() -> list[dict[str, Any]]:
    """GET /rfid/unregistered."""
    try:
        return _cached_get_unregistered_rfid(config.USE_MOCK, config.API_BASE_URL)
    except Exception as exc:
        _friendly_error("loading unregistered RFID tags", exc)
        return []


def register_rfid(uid: str, product_id: int) -> dict[str, Any] | None:
    """POST /rfid/register {uid, product_id}."""
    try:
        payload = {"uid": uid, "product_id": int(product_id)}
        if config.USE_MOCK:
            result = mock_data.mock_register_rfid(**payload)
        else:
            result = _post_json("/rfid/register", payload)
        st.cache_data.clear()
        return result
    except Exception as exc:
        _friendly_error("registering RFID tag", exc)
        return None
