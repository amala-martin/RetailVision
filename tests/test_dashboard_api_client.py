"""Dashboard client: response mapping (pure) and mock/live behaviour of the freshness calls."""

import io

import pytest
from PIL import Image

from backend.models import FreshnessAnalysis


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 90), (240, 200, 20)).save(buf, format="PNG")
    return buf.getvalue()


def api_payload(**overrides) -> dict:
    data = {
        "id": 7, "created_at": "2026-12-05T10:00:00Z", "product_id": 3, "product_name": "Tomato",
        "condition": "Mild", "display_condition": "Semi-Fresh", "confidence": 0.6,
        "probabilities": {"Fresh": 0.2, "Mild": 0.6, "Rotten": 0.2}, "freshness_score": 50.0,
        "score_band": "Moderate", "score_method": "heuristic_expected_class_anchor_v1", "model_version": "v2",
        "suggested_product": "Orange", "product_confidence": 0.91, "image_sha256": "a" * 64,
        "image_size_bytes": 100, "limitations": ["Visible condition only."],
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------- mapping (pure)

def test_mild_is_displayed_as_semi_fresh_never_near_expiry(dashboard):
    view = dashboard.view.map_freshness_response(api_payload())
    assert view["condition"] == "Mild"
    assert view["display_condition"] == "Semi-Fresh"
    assert view["probabilities"] == {"Fresh": 0.2, "Semi-Fresh": 0.6, "Rotten": 0.2}
    assert "Near-expiry" not in repr(view)


def test_freshness_score_and_metadata_mapped(dashboard):
    view = dashboard.view.map_freshness_response(api_payload())
    assert view["score"] == 50.0 and view["score_band"] == "Moderate"
    assert view["suggested_product"] == "Orange" and view["product_confidence"] == 0.91
    assert view["limitations"] == ["Visible condition only."]
    assert view["created_at"].tzinfo is not None and view["created_at_local"] != "—"
    assert view["is_demo"] is False


@pytest.mark.parametrize("bad", [
    {"condition": "Near-expiry"},
    {"condition": "Spoiled"},
    {"probabilities": {"fresh": 0.2, "near_expiry": 0.6, "spoiled": 0.2}},   # old mock contract
    {"freshness_score": None},
])
def test_contract_violations_raise(dashboard, bad):
    with pytest.raises(dashboard.view.FreshnessResponseError):
        dashboard.view.map_freshness_response(api_payload(**bad))


def test_product_disagreement(dashboard):
    v = dashboard.view
    assert v.product_disagrees(v.map_freshness_response(api_payload()))  # Tomato vs Orange
    assert not v.product_disagrees(v.map_freshness_response(api_payload(suggested_product="tomato")))
    assert not v.product_disagrees(v.map_freshness_response(api_payload(product_name=None)))


def test_supported_products(dashboard):
    v = dashboard.view
    assert v.is_model_supported({"name": "Apple"}) is False           # mock catalogue, no flag
    assert v.is_model_supported({"name": "Banana"}) is True
    assert v.is_model_supported({"name": "Apple", "model_supported": True}) is True  # backend flag wins
    assert v.supported_product_names([{"name": "Tomato", "model_supported": True}]) == ["Tomato"]
    assert len(v.supported_product_names([])) == 8


def test_history_rows(dashboard):
    rows = dashboard.view.history_rows([dashboard.view.map_freshness_response(api_payload())])
    assert rows[0]["Condition"] == "Semi-Fresh" and rows[0]["Experimental score"] == 50.0
    assert rows[0]["ID"] == 7


def test_api_url_uses_prefix(dashboard):
    assert dashboard.api_client._url("/products").endswith("/api/v1/products")


# ---------------------------------------------------------------- mock mode

def test_mock_mode_same_structure_marked_demo(dashboard):
    view = dashboard.api_client.predict_freshness(png_bytes(), "a.png", 1)
    assert view["is_demo"] is True and view["model_version"] == "demo-mock"
    assert view["display_condition"] in ("Fresh", "Semi-Fresh", "Rotten")
    assert set(view["probabilities"]) == {"Fresh", "Semi-Fresh", "Rotten"}
    assert abs(sum(view["probabilities"].values()) - 1) < 0.01
    assert "DEMO MODE" in view["limitations"][0]
    history = dashboard.api_client.get_freshness_history()
    assert [h["id"] for h in history] == [view["id"]]


def test_mock_mode_does_not_touch_inventory_or_pricing(dashboard):
    before = [dict(r) for r in dashboard.mock_data.mock_get_inventory()]
    dashboard.api_client.predict_freshness(png_bytes(), "a.png", 1)
    assert dashboard.mock_data.mock_get_inventory() == before


# ---------------------------------------------------------------- live mode (real FastAPI app, stub model)

def test_live_analyze_saves_and_history_reads_back(dashboard, live_backend, db_session, seeded_products):
    view = dashboard.api_client.predict_freshness(png_bytes(), "photo.png", seeded_products["Tomato"], mime="image/png")
    assert view is not None and view["is_demo"] is False
    assert view["display_condition"] == "Semi-Fresh" and view["product_name"] == "Tomato"
    assert db_session.query(FreshnessAnalysis).count() == 1

    method, url, timeout = live_backend[0]
    assert (method, url) == ("POST", "http://127.0.0.1:8000/api/v1/freshness/analyze")
    assert timeout == dashboard.config.ANALYSE_TIMEOUT_SECONDS

    history = dashboard.api_client.get_freshness_history()
    assert [h["id"] for h in history] == [view["id"]]


def test_live_errors_show_backend_message(dashboard, live_backend, monkeypatch):
    shown = []
    monkeypatch.setattr(dashboard.api_client.st, "error", lambda msg: shown.append(msg))
    assert dashboard.api_client.predict_freshness(png_bytes(), "a.png", 999) is None
    assert "HTTP 404" in shown[-1] and "Product 999 does not exist" in shown[-1]

    assert dashboard.api_client.predict_freshness(b"not an image", "a.jpg", None) is None
    assert "HTTP 422" in shown[-1]


def test_live_products_from_backend(dashboard, live_backend, seeded_products):
    products = dashboard.api_client.get_products()
    # The seeded non-produce row ("Biscuits") is hidden by the backend (D-48).
    assert len(products) == 8 and all(p["model_supported"] for p in products)


def test_live_unsupported_photo_is_a_warning_not_an_error(dashboard, live_backend, stub_predictor,
                                                           db_session, monkeypatch):
    monkeypatch.setattr(stub_predictor, "min_product_probability", 0.95)  # stub's Orange guess (~0.89) fails
    warnings, errors = [], []
    monkeypatch.setattr(dashboard.api_client.st, "warning", lambda msg: warnings.append(msg))
    monkeypatch.setattr(dashboard.api_client.st, "error", lambda msg: errors.append(msg))
    assert dashboard.api_client.predict_freshness(png_bytes(), "mango.png", None) is None
    assert not errors
    assert warnings[-1].startswith("Unsupported or unrecognised product.") and "nothing was saved" in warnings[-1]
    assert db_session.query(FreshnessAnalysis).count() == 0