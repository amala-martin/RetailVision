"""Render dashboard pages with Streamlit's AppTest (no browser, no server)."""

import io

import pytest
from PIL import Image

from pathlib import Path

DASHBOARD_DIR = Path(__file__).resolve().parent.parent / "dashboard"

ALL_PAGES = ["app.py", *sorted(p.relative_to(DASHBOARD_DIR).as_posix() for p in (DASHBOARD_DIR / "pages").glob("*.py"))]
FRESHNESS_PAGE = "pages/1_Freshness_Check.py"


def run_page(page: str):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(DASHBOARD_DIR / page), default_timeout=60)
    at.session_state["logged_in"] = True
    at.session_state["username"] = "owner"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 90), (240, 200, 20)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.parametrize("page", ALL_PAGES)
def test_every_page_renders_in_mock_mode(dashboard, page):
    run_page(page)


def test_freshness_page_mock_mode_is_labelled_demo(dashboard):
    at = run_page(FRESHNESS_PAGE)
    assert any("Demo mode" in w.value for w in at.warning)
    assert any("Product identification supports only" in i.value for i in at.info)
    assert not at.error


def test_freshness_page_live_shows_saved_history(dashboard, live_backend, seeded_products):
    # Two checks saved through the real API, then the page is opened (= a browser refresh).
    for _ in range(2):
        assert dashboard.api_client.predict_freshness(png_bytes(), "p.png", seeded_products["Banana"]) is not None
    at = run_page(FRESHNESS_PAGE)
    assert not at.error, [e.value for e in at.error]
    assert not any("Demo mode" in w.value for w in at.warning)
    table = at.dataframe[0].value
    assert len(table) == 2
    assert set(table["Condition"]) == {"Semi-Fresh"}
    assert set(table["Selected product"]) == {"Banana"}
    options = at.selectbox[0].options
    assert "Banana (kg)" in options and len(options) == 9  # "Not specified" + 8 products


def test_freshness_page_live_backend_down_shows_error(dashboard, monkeypatch):
    monkeypatch.setattr(dashboard.config, "USE_MOCK", False)
    monkeypatch.setattr(dashboard.config, "API_BASE_URL", "http://127.0.0.1:1")  # nothing listens here
    at = run_page(FRESHNESS_PAGE)
    assert any("Could not connect" in e.value for e in at.error)


def upload_and_analyse(at, product_label: str):
    at.selectbox[0].select(product_label).run()
    at.file_uploader[0].upload("photo.png", png_bytes(), "image/png").run()
    next(b for b in at.button if b.label == "Analyse").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_freshness_page_live_upload_saves_and_displays(dashboard, live_backend, db_session, seeded_products):
    from backend.models import FreshnessAnalysis

    at = upload_and_analyse(run_page(FRESHNESS_PAGE), "Tomato (kg)")
    assert not at.error, [e.value for e in at.error]
    assert any(s.value.startswith("Saved as check #") for s in at.success)
    assert any("Semi-Fresh" in m.value for m in at.markdown)            # badge uses the display label
    assert not any("Near-expiry" in m.value for m in at.markdown)
    assert any("Experimental score" in c.value for c in at.caption)
    assert any("not the chance that the prediction is correct" in c.value for c in at.caption)
    assert any("differs from the selected product" in w.value for w in at.warning)  # stub guesses Orange
    assert db_session.query(FreshnessAnalysis).count() == 1
    assert len(at.dataframe[0].value) == 1


def test_freshness_page_mock_upload_is_demo_and_not_saved(dashboard, db_session):
    from backend.models import FreshnessAnalysis

    at = upload_and_analyse(run_page(FRESHNESS_PAGE), "Tomato (kg)")
    assert any("Demo result" in c.value for c in at.caption)
    assert not any(s.value.startswith("Saved as check") for s in at.success)
    assert db_session.query(FreshnessAnalysis).count() == 0
    assert len(at.dataframe[0].value) == 1


def test_overview_live_shows_not_connected_notes_not_errors(dashboard, live_backend):
    """Live mode with backend running: routes that are not built yet are a calm note, not a red error."""
    at = run_page("app.py")
    assert not at.error, [e.value for e in at.error]
    notes = [c.value for c in at.caption if c.value.startswith("Not connected yet")]
    assert len(notes) == 3  # sales analytics, alerts, business health (inventory + batches are connected now)
    assert any("Connected to the backend: **Freshness Check**" in c.value for c in at.sidebar.caption)
    assert any(s.value.startswith("Backend connected") for s in at.sidebar.success)
    kpis = " ".join(m.value for m in at.markdown)
    assert "Not available" in kpis and "All caught up" not in " ".join(s.value for s in at.success)


def test_freshness_page_live_unsupported_photo_warns_and_saves_nothing(dashboard, live_backend, db_session, seeded_products,
                                                                       stub_predictor, monkeypatch):
    from backend.models import FreshnessAnalysis

    monkeypatch.setattr(stub_predictor, "min_product_probability", 0.95)  # stub's Orange guess (~0.89) fails
    at = upload_and_analyse(run_page(FRESHNESS_PAGE), "Tomato (kg)")
    assert not at.error, [e.value for e in at.error]
    assert any(w.value.startswith("Unsupported or unrecognised product.") for w in at.warning)
    assert not any(s.value.startswith("Saved as check #") for s in at.success)
    assert db_session.query(FreshnessAnalysis).count() == 0


# ---------------------------------------------------------------- inventory (live)

INVENTORY_PAGE = "pages/3_Inventory.py"


def _api_batch(dashboard, product_id, **extra):
    from datetime import date

    body = {"product_id": product_id, "quantity_received": 10, "received_date": date.today().isoformat(), **extra}
    result = dashboard.api_client.receive_batch(body)
    assert result is not None
    return result


def test_inventory_page_live_shows_batches_and_alerts(dashboard, live_backend, seeded_products):
    from datetime import date, timedelta

    dashboard.api_client.update_product(seeded_products["Tomato"], {"reorder_point": 20})
    _api_batch(dashboard, seeded_products["Tomato"], quantity_received=12.5,
               expiry_date=(date.today() + timedelta(days=1)).isoformat())
    _api_batch(dashboard, seeded_products["Banana"])                      # no expiry known
    at = run_page(INVENTORY_PAGE)
    assert not at.error, [e.value for e in at.error]
    assert any(h.value == "Stock Batches" for h in at.header)
    batches_table = at.dataframe[1].value
    assert set(batches_table["Product"]) == {"Tomato", "Banana"}
    assert "12.5 / 12.5 kg" in set(batches_table["Remaining"])           # decimals kept, not truncated
    assert any("Expiring soon" in w.value for w in at.warning)
    assert any("Low stock" in w.value and "Tomato" in w.value for w in at.warning)
    assert not any(s.value == "Inline Quantity Edit" for s in at.subheader)  # per-product edit is demo-only


def test_inventory_page_live_receive_form_creates_batch(dashboard, live_backend, db_session, seeded_products):
    from backend.models import StockBatch

    at = run_page(INVENTORY_PAGE)
    qty = next(n for n in at.number_input if n.label == "Quantity received")
    qty.set_value(7.5)
    next(b for b in at.button if b.label == "Save batch").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    assert any(s.value.startswith("Saved batch B") for s in at.success)
    assert db_session.query(StockBatch).count() == 1


def test_no_packaged_page_and_no_packaged_rows(dashboard, live_backend, seeded_products):
    # Produce only (D-48): the Packaged Expiry page is gone, and the seeded non-produce row is not listed.
    assert not list((DASHBOARD_DIR / "pages").glob("*ackaged*"))
    _api_batch(dashboard, seeded_products["Banana"])
    at = run_page(INVENTORY_PAGE)
    assert not at.exception, [e.value for e in at.exception]
    assert "Biscuits" not in set(at.dataframe[0].value["Product"])
    assert "Type" not in at.dataframe[0].value.columns
    assert not any(r.label == "Filter by product type" for r in at.radio)  # Fresh / Packaged filter gone


def test_freshness_page_live_links_check_to_batch(dashboard, live_backend, db_session, seeded_products):
    from backend.models import FreshnessAnalysis

    batch = _api_batch(dashboard, seeded_products["Tomato"])
    at = run_page(FRESHNESS_PAGE)
    at.selectbox[0].select("Tomato (kg)").run()
    batch_select = next(s for s in at.selectbox if s.label.startswith("Which stock batch"))
    batch_select.select(next(o for o in batch_select.options if o.startswith(batch["batch_code"]))).run()
    at.file_uploader[0].upload("photo.png", png_bytes(), "image/png").run()
    next(b for b in at.button if b.label == "Analyse").click().run()
    assert not at.error, [e.value for e in at.error]
    assert any(f"Linked to batch #{batch['id']}" in s.value for s in at.success)

    assert db_session.query(FreshnessAnalysis).one().batch_id == batch["id"]


# ---------------------------------------------------------------- price card (mock and live /pricing shapes)

@pytest.fixture
def price_card(dashboard, monkeypatch):
    """Render components.render_price_card and return the HTML it would show."""
    import components

    shown = []
    monkeypatch.setattr(components.st, "markdown", lambda html, **kw: shown.append(html))

    def render(pricing, unit="kg"):
        shown.clear()
        components.render_price_card(pricing, unit=unit)
        assert len(shown) == 1
        return shown[0]
    return render


def test_price_card_insufficient_data_shows_no_price(price_card):
    html = price_card({"action": "insufficient_data", "base_price": None, "recommended_price": None,
                       "discount_pct": None, "requires_approval": False,
                       "reason": "Not enough information for a price suggestion: selling price."})
    assert "Not enough data" in html and "No price suggestion is available." in html
    assert "selling price" in html
    assert "₹" not in html and "OFF" not in html and "Regular Price" not in html


def test_price_card_review_stock_shows_no_price(price_card):
    html = price_card({"action": "review_stock", "base_price": 35.0, "recommended_price": None,
                       "discount_pct": None, "requires_approval": True,
                       "reason": "Freshness score 12.0 is below 20. Inspect this stock by hand."})
    assert "Needs human review" in html and "Inspect this stock by hand" in html
    assert "Current price: ₹35.00 / kg" in html
    assert "rv-new-price" not in html and "OFF" not in html


def test_price_card_missing_fields_do_not_invent_a_price(price_card):
    html = price_card({"base_price": 35.0})
    assert "No price suggestion" in html and "rv-new-price" not in html and "OFF" not in html


def test_price_card_normal_discount(price_card):
    html = price_card({"action": "discount", "base_price": 35.0, "recommended_price": 26.25,
                       "discount_pct": 25.0, "requires_approval": True, "reason": "Freshness score 52.0 -> 25% band."})
    assert "₹35.00 / kg" in html and "₹26.25 / kg" in html and "25% OFF" in html
    assert "a person must approve" in html


def test_price_card_keep_price(price_card):
    html = price_card({"action": "keep_price", "base_price": 35.0, "recommended_price": 35.0,
                       "discount_pct": 0.0, "requires_approval": False, "reason": "Keep the current price."})
    assert "₹35.00 / kg" in html and "Regular Price" in html
    assert "rv-old-price" not in html and "OFF" not in html and "must approve" not in html


def test_price_card_mock_shape_still_works(price_card):
    """Packaged Expiry (demo) passes only base/recommended/discount/reason."""
    html = price_card({"base_price": 20.0, "recommended_price": 17.0, "discount_pct": 15, "reason": "Expires soon."},
                      unit="pack")
    assert "₹20.00 / pack" in html and "₹17.00 / pack" in html and "15% OFF" in html


def test_price_card_renders_live_api_responses(price_card, dashboard, live_backend, db_session, seeded_products):
    from decimal import Decimal

    from backend.models import Product

    banana = seeded_products["Banana"]
    html = price_card(dashboard.api_client.get_pricing(banana))
    assert "Not enough data" in html and "OFF" not in html
    tomato = db_session.get(Product, seeded_products["Tomato"])
    tomato.selling_price, tomato.purchase_price = Decimal("35.00"), Decimal("22.00")
    db_session.commit()
    assert "Not enough data" in price_card(dashboard.api_client.get_pricing(tomato.id))


@pytest.mark.parametrize("pricing, shown, not_shown", [
    ({"action": "discount", "base_price": 24.21, "recommended_price": 24.20, "discount_pct": 0.0,
      "price_change": -0.01, "requires_approval": True}, ["₹0.01 OFF (<0.1%)", "₹24.21", "a person must approve"],
     ["Regular Price", "0% OFF"]),
    ({"action": "discount", "base_price": 24.30, "recommended_price": 24.20, "discount_pct": 0.4,
      "price_change": -0.10, "requires_approval": True}, ["0.4% OFF"], ["Regular Price", "0% OFF"]),
    ({"action": "discount", "base_price": 35.0, "recommended_price": 30.0, "requires_approval": True},
     ["Discount"], ["Regular Price", "% OFF"]),
    ({"action": "keep_price", "base_price": 35.0, "recommended_price": 35.0, "discount_pct": 0.0,
      "price_change": 0.0, "requires_approval": False}, ["Regular Price"], ["OFF", "rv-old-price"]),
    ({"action": "raise_to_minimum", "base_price": 20.0, "recommended_price": 24.2, "discount_pct": 0.0,
      "price_change": 4.2, "requires_approval": True}, ["Below minimum price", "₹24.20"], ["Regular Price", "OFF"]),
])
def test_price_card_badge_agrees_with_the_action(price_card, pricing, shown, not_shown):
    html = price_card(pricing)
    for text in shown:
        assert text in html, text
    for text in not_shown:
        assert text not in html, text
