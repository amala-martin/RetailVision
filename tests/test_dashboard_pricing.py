"""Price Suggestions page (dashboard/pages/7_Price_Suggestions.py) and dashboard/pricing_view.py.

Live-mode tests render the real page with Streamlit's AppTest; its `requests` calls are served by the
FastAPI app on the SQLite test database (fixture `live_backend`), so every figure comes from the real
pricing endpoint.
"""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from backend.db.base import utc_now
from backend.models import FreshnessAnalysis, Product, StockBatch

DASHBOARD_DIR = Path(__file__).resolve().parent.parent / "dashboard"
PAGE = "pages/7_Price_Suggestions.py"


def run_page():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(DASHBOARD_DIR / PAGE), default_timeout=60)
    at.session_state["logged_in"] = True
    at.session_state["username"] = "owner"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def set_prices(db, pid, selling="35.00", purchase="22.00"):
    product = db.get(Product, pid)
    product.selling_price, product.purchase_price = Decimal(selling), Decimal(purchase)
    db.commit()


def add_batch(db, pid, remaining="12.5"):
    db.add(StockBatch(batch_code=f"PB-{pid}-{remaining}", product_id=pid, quantity_received=Decimal("20"),
                      quantity_remaining=Decimal(remaining), received_date=date.today(), status="active",
                      entered_by="manual"))
    db.commit()


def add_check(db, pid, score, condition="Mild", age_hours=1):
    db.add(FreshnessAnalysis(
        product_id=pid, model_version="v3", predicted_condition=condition, confidence=Decimal("0.5"),
        prob_fresh=Decimal("0.3"), prob_mild=Decimal("0.5"), prob_rotten=Decimal("0.2"),
        freshness_score=Decimal(str(score)), score_method="heuristic", image_sha256="0" * 64, image_size_bytes=10,
        created_at=utc_now() - timedelta(hours=age_hours)))
    db.commit()


def table(at):
    return at.dataframe[0].value.set_index("Product")


def text(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [w.value for w in at.warning]
    return "\n".join(parts + [e.value for e in at.error] + [i.value for i in at.info])


@pytest.fixture
def tomato(db_session, seeded_products):
    pid = seeded_products["Tomato"]
    set_prices(db_session, pid)
    add_batch(db_session, pid)
    return pid


# ---------------------------------------------------------------- each suggestion state, from the real API

def test_discount_suggestion_is_shown_with_approval_required(dashboard, live_backend, db_session, tomato):
    add_check(db_session, tomato, 52)
    at = run_page()
    assert not at.error, [e.value for e in at.error]
    row = table(at).loc["Tomato"]
    assert row["Suggestion"] == "Discount proposed" and row["Approval"] == "Needs approval"
    assert row["Current price"] == "₹35.00" and row["Purchase cost"] == "₹22.00"
    assert row["Suggested price"] == "₹26.25" and row["Discount"] == "25%"
    assert row["Freshness"] == "52/100 · Semi-Fresh" and row["Stock"] == "12.5 kg"
    assert row["Checked"] != "—" and row["ID"] == tomato
    page = text(at)
    assert "Human approval required — not applied" in page and "25% OFF" in page
    assert "Freshness score 52.0 -> 25% band." in page                 # backend's own explanation


def test_keep_price(dashboard, live_backend, db_session, tomato):
    add_check(db_session, tomato, 92, condition="Fresh")
    row = table(run_page()).loc["Tomato"]
    assert row["Suggestion"] == "Keep current price" and row["Approval"] == "No change proposed"
    assert row["Suggested price"] == "₹35.00" and row["Discount"] == "0%"


def test_raise_to_minimum(dashboard, live_backend, db_session, tomato):
    set_prices(db_session, tomato, selling="20.00", purchase="22.00")     # minimum 24.20
    add_check(db_session, tomato, 92, condition="Fresh")
    at = run_page()
    row = table(at).loc["Tomato"]
    assert row["Suggestion"] == "Raise to minimum price" and row["Approval"] == "Needs approval"
    assert row["Suggested price"] == "₹24.20" and row["Current price"] == "₹20.00"
    assert "Below minimum price" in text(at)


def test_review_stock_shows_no_price(dashboard, live_backend, db_session, tomato):
    add_check(db_session, tomato, 12, condition="Rotten")
    at = run_page()
    row = table(at).loc["Tomato"]
    assert row["Suggestion"] == "Human review needed" and row["Approval"] == "Needs approval"
    assert row["Suggested price"] == "—" and row["Discount"] == "—"
    assert "Needs human review" in text(at) and "Inspect this stock by hand" in text(at)


def test_insufficient_data_lists_missing_prices(dashboard, live_backend, seeded_products):
    at = run_page()                                     # seeded products have prices 0.00 and no checks
    row = table(at).loc["Banana"]
    assert row["Suggestion"] == "Not enough data" and row["Approval"] == "Nothing to approve"
    assert row["Current price"] == "—" and row["Purchase cost"] == "—" and row["Suggested price"] == "—"
    assert row["Freshness"] == "Not checked" and row["Stock"] == "No batch"
    page = text(at)
    assert "0 kg (no active batches)" in page             # details keep the full wording
    assert "Missing information" in page and "Selling price is not set (0.00)" in page
    assert "No usable freshness check" in page and "Not enough data" in page
    assert "₹0.00" not in page                          # an unset price is never shown as a price


def test_missing_freshness_check(dashboard, live_backend, db_session, tomato):
    at = run_page()
    row = table(at).loc["Tomato"]
    assert row["Suggestion"] == "Not enough data" and row["Freshness"] == "Not checked"
    assert row["Current price"] == "₹35.00" and row["Suggested price"] == "—"


def test_stale_freshness_check_is_not_used(dashboard, live_backend, db_session, tomato):
    add_check(db_session, tomato, 52, age_hours=72)
    at = run_page()
    row = table(at).loc["Tomato"]
    assert row["Suggestion"] == "Not enough data" and row["Freshness"] == "Too old (not used)"
    assert row["Suggested price"] == "—" and row["Checked"] != "—"     # the old check's time is still shown
    assert "too old; check the produce again" in text(at)


def test_missing_stock_is_shown_as_none(dashboard, live_backend, db_session, seeded_products):
    pid = seeded_products["Orange"]
    set_prices(db_session, pid)
    add_check(db_session, pid, 52)
    at = run_page()
    row = table(at).loc["Orange"]
    assert row["Stock"] == "No batch" and row["Suggestion"] == "Discount proposed"
    assert "Stock (active batches):** 0 kg (no active batches)" in text(at)


def test_summary_counts_and_filters(dashboard, live_backend, db_session, tomato):
    add_check(db_session, tomato, 52)
    at = run_page()
    page = text(at)
    assert "Needs approval" in page and "No price totals are shown" in page
    at.selectbox(key="pricing_status").select("Needs approval").run()
    assert list(table(at).index) == ["Tomato"]
    at.selectbox(key="pricing_status").select("All").run()
    at.text_input(key="pricing_search").input("bisc").run()
    assert list(table(at).index) == ["Biscuits"]
    at.text_input(key="pricing_search").input("no such product").run()
    assert any("No products match" in i.value for i in at.info)


# ---------------------------------------------------------------- errors and empty states

def test_backend_unavailable_shows_error_and_no_table(dashboard, monkeypatch):
    monkeypatch.setattr(dashboard.config, "USE_MOCK", False)
    monkeypatch.setattr(dashboard.config, "API_BASE_URL", "http://127.0.0.1:1")  # nothing listens here
    at = run_page()
    assert any("Could not connect" in e.value for e in at.error)
    assert not at.dataframe and not any("No products in the catalogue" in i.value for i in at.info)


def test_pricing_error_for_one_product_shows_no_price(dashboard, live_backend, db_session, tomato, monkeypatch):
    from backend.services import pricing_service
    from backend.services.errors import ServiceError

    real = pricing_service.recommend_for_product

    def flaky(db, product_id):
        if product_id == tomato:
            raise ServiceError(404, f"Product {product_id} does not exist.")
        return real(db, product_id)

    monkeypatch.setattr(pricing_service, "recommend_for_product", flaky)
    at = run_page()
    assert any("HTTP 404" in e.value and "does not exist" in e.value for e in at.error)
    assert any("1 product(s) could not be loaded" in e.value for e in at.error)
    row = table(at).loc["Tomato"]
    assert row["Suggestion"] == "Could not load" and row["Suggested price"] == "—" and row["Current price"] == "—"
    assert table(at).loc["Banana"]["Suggestion"] == "Not enough data"  # the others still load


def test_server_error_is_reported(dashboard, live_backend, seeded_products, monkeypatch):
    from backend.services import pricing_service
    from backend.services.errors import ServiceError

    def broken(db, product_id):
        raise ServiceError(503, "Database unavailable.")

    monkeypatch.setattr(pricing_service, "recommend_for_product", broken)
    at = run_page()
    assert any("HTTP 503" in e.value for e in at.error)
    assert set(table(at)["Suggestion"]) == {"Could not load"}


def test_empty_catalogue(dashboard, live_backend):
    at = run_page()                                     # no products seeded
    assert any("No products in the catalogue yet" in i.value for i in at.info)
    assert not at.dataframe and not at.error


def test_demo_mode_shows_no_sample_suggestions(dashboard):
    at = run_page()
    assert any("only available in live mode" in i.value for i in at.info)
    assert not at.dataframe and "OFF" not in text(at)


# ---------------------------------------------------------------- read-only

def test_page_never_changes_prices_or_stock(dashboard, live_backend, db_session, tomato):
    add_check(db_session, tomato, 52)
    at = run_page()
    at.selectbox(key="pricing_status").select("Needs approval").run()
    assert not any(b.label.lower().startswith(("apply", "approve")) for b in at.button)
    assert {method for method, _, _ in live_backend} == {"GET"}
    db_session.expire_all()
    product = db_session.get(Product, tomato)
    assert product.selling_price == Decimal("35.00") and product.purchase_price == Decimal("22.00")
    batch = db_session.query(StockBatch).filter_by(product_id=tomato).one()
    assert batch.quantity_remaining == Decimal("12.5") and batch.status == "active"
    assert db_session.query(FreshnessAnalysis).count() == 1


# ---------------------------------------------------------------- pricing_view (pure)

@pytest.fixture
def view(dashboard):
    import pricing_view

    return pricing_view


def test_view_never_invents_values(view):
    assert view.money(None) == "—" and view.money(True) == "—" and view.money("x") == "—"
    assert view.percent(None) == "—" and view.money(26.25) == "₹26.25"
    row = view.table_row({"id": 3, "name": "Kiwi", "type": "fresh"}, None)
    assert row["Suggestion"] == "Could not load"
    assert all(row[k] == "—" for k in ("Current price", "Purchase cost", "Stock", "Suggested price", "Approval"))


def test_view_labels_and_counts(view):
    results = [
        {"action": "discount", "requires_approval": True},
        {"action": "raise_to_minimum", "requires_approval": True},
        {"action": "review_stock", "requires_approval": True},
        {"action": "keep_price", "requires_approval": False},
        {"action": "insufficient_data", "requires_approval": False, "missing": ["stock_cover", "selling_price"]},
        None,
    ]
    assert [view.approval_label(r) for r in results] == [
        "Needs approval", "Needs approval", "Needs approval", "No change proposed", "Nothing to approve", "—"]
    assert view.summary_counts(results) == {"Needs approval": 3, "Keep current price": 1, "Human review needed": 1,
                                            "Not enough data": 1, "Could not load": 1}
    assert view.missing_items(results[4]) == ["Selling price is not set (0.00)"]
    assert len(view.missing_items(results[4], include_stock_cover=True)) == 2


def test_view_freshness_text(view):
    assert view.freshness_text({"missing": ["freshness_analysis_stale"], "freshness_score": None}) == "Too old (not used)"
    assert view.freshness_text({"freshness_score": None, "product_type": "packaged"}) == "Not applicable (packaged goods)"
    assert view.freshness_text({"freshness_score": None, "product_type": "packaged"}, short=True) == "N/A (packaged)"
    assert view.stock_text({"stock_quantity": 0, "active_batches": 0, "unit": "kg"}, short=True) == "No batch"
    assert view.stock_text({"stock_quantity": 0, "active_batches": 0, "unit": "kg"}) == "0 kg (no active batches)"
    assert view.stock_text({"stock_quantity": 0, "active_batches": 2, "unit": "kg"}, short=True) == "0 kg"
    assert view.freshness_text({"freshness_score": 82.6, "freshness_condition": "Fresh"}) == "82.6/100 · Fresh"


# ---------------------------------------------------------------- table layout, filters and details (audit)

@pytest.fixture
def all_states(db_session, seeded_products):
    """One product per suggestion state (real API on the SQLite test DB)."""
    ids = seeded_products
    for name, score, selling, cost, batch in [
        ("Tomato", 52, "35.00", "22.00", "12.5"),    # discount
        ("Orange", 92, "35.00", "10.00", "5"),       # keep_price
        ("Banana", 92, "20.00", "22.00", "8"),       # raise_to_minimum
        ("Papaya", 12, "40.00", "20.00", "3"),       # review_stock
    ]:
        set_prices(db_session, ids[name], selling, cost)
        add_batch(db_session, ids[name], batch)
        add_check(db_session, ids[name], score, condition="Rotten" if score < 20 else "Mild")
    return ids


def test_table_columns_are_decision_first_without_a_type_column(dashboard, live_backend, all_states):
    import pricing_view

    at = run_page()
    assert list(at.dataframe[0].value.columns) == list(pricing_view.TABLE_ORDER)
    assert pricing_view.TABLE_ORDER[:6] == ("ID", "Product", "Suggestion", "Suggested price", "Discount", "Approval")
    assert "Type" not in pricing_view.TABLE_ORDER
    # Fits the ~1,028 px table area of a 1,500 px window (measured in headless Chrome); keep it that way.
    assert sum(width for _, _, width, _ in pricing_view.TABLE_COLUMNS) <= 1028
    assert table(at).loc["Biscuits"]["Freshness"] == "N/A (packaged)"


def test_type_filter(dashboard, live_backend, all_states):
    at = run_page()
    at.selectbox(key="pricing_type").select("Packaged").run()
    assert list(table(at).index) == ["Biscuits"]
    at.selectbox(key="pricing_type").select("Fresh").run()
    assert "Biscuits" not in table(at).index and len(table(at)) == 8


@pytest.mark.parametrize("status, expected", [
    ("Needs approval", {"Tomato", "Banana", "Papaya"}),
    ("Discount proposed", {"Tomato"}),
    ("Raise to minimum price", {"Banana"}),
    ("Keep current price", {"Orange"}),
    ("Human review needed", {"Papaya"}),
    ("Not enough data", {"Bitter melon", "Cucumber", "Eggplant", "Pineapple", "Biscuits"}),
])
def test_status_filter(dashboard, live_backend, all_states, status, expected):
    at = run_page()
    at.selectbox(key="pricing_status").select(status).run()
    assert set(table(at).index) == expected


def test_search_by_id(dashboard, live_backend, all_states):
    at = run_page()
    at.text_input(key="pricing_search").input(str(all_states["Banana"])).run()
    assert list(table(at).index) == ["Banana"]


def test_details_show_the_backend_figures(dashboard, live_backend, all_states):
    at = run_page()
    page = text(at)
    assert "**Minimum price:** ₹24.20 (cost + 10% minimum margin)" in page          # Tomato: 22 x 1.10
    assert "**Freshness band discount:** 25%; **actual discount:** 25%" in page
    assert "**Product type:** Packaged" in page and "Not applicable (packaged goods)" in page
    assert page.count("Human approval required — not applied") == 3                  # Tomato, Banana, Papaya
    assert "Freshness score 12.0 is below 20." in page


def test_filtering_and_details_stay_read_only(dashboard, live_backend, db_session, all_states):
    def state():
        db_session.expire_all()
        return ([(p.id, p.selling_price, p.purchase_price, p.is_active) for p in db_session.query(Product)],
                [(b.id, b.quantity_remaining, b.status) for b in db_session.query(StockBatch)],
                db_session.query(FreshnessAnalysis).count())

    before = state()
    at = run_page()
    for status in ("Needs approval", "Raise to minimum price", "All"):
        at.selectbox(key="pricing_status").select(status).run()
    at.selectbox(key="pricing_type").select("Fresh").run()
    at.text_input(key="pricing_search").input("tom").run()
    assert {method for method, _, _ in live_backend} == {"GET"}
    assert state() == before


# ---------------------------------------------------------------- M1 and L1 on the page

def kpis(at) -> dict[str, int]:
    import re

    found = {}
    for m in at.markdown:
        hit = re.search(r'rv-kpi-label">([^<]+)</div>\s*<div class="rv-kpi-value"[^>]*>(\d+)<', m.value)
        if hit:
            found[hit.group(1)] = int(hit.group(2))
    return found


def test_rotten_product_without_prices_is_shown_for_review(dashboard, live_backend, db_session, seeded_products):
    banana = seeded_products["Banana"]                         # prices 0.00 (not set)
    add_check(db_session, banana, 12, condition="Rotten")
    at = run_page()
    row = table(at).loc["Banana"]
    assert row["Suggestion"] == "Human review needed" and row["Approval"] == "Needs approval"
    assert row["Suggested price"] == "—" and row["Current price"] == "—" and row["Discount"] == "—"
    assert row["Freshness"] == "12/100 · Rotten"
    counts = kpis(at)
    assert counts["Human review needed"] == 1 and counts["Needs approval"] == 1
    assert counts["Not enough data"] == 8                     # the other 7 fresh products + Biscuits
    page = text(at)
    assert "Needs human review" in page and "Freshness score 12.0 is below 20." in page
    assert "Selling price is not set (0.00)" in page and "₹0.00" not in page
    at.selectbox(key="pricing_status").select("Human review needed").run()
    assert list(table(at).index) == ["Banana"]


def test_tiny_discount_is_never_shown_as_zero_or_regular_price(dashboard, live_backend, db_session, tomato):
    set_prices(db_session, tomato, selling="24.21", purchase="22.00")   # minimum 24.20
    add_check(db_session, tomato, 52)
    at = run_page()
    row = table(at).loc["Tomato"]
    assert row["Suggestion"] == "Discount proposed" and row["Discount"] == "<0.1%"
    assert row["Suggested price"] == "₹24.20" and row["Approval"] == "Needs approval"
    page = text(at)
    assert "₹0.01 OFF (<0.1%)" in page and "Regular Price" not in page
    assert "**Price change:** ₹0.01 lower" in page and "**actual discount:** <0.1% (limited by the minimum price)" in page


def test_view_discount_and_change_texts(view):
    assert view.discount_text({"action": "discount", "discount_pct": 0.0}) == "<0.1%"
    assert view.discount_text({"action": "discount", "discount_pct": 0.4}) == "0.4%"
    assert view.discount_text({"action": "keep_price", "discount_pct": 0.0}) == "0%"
    assert view.discount_text({"action": "review_stock", "discount_pct": None}) == "—"
    assert view.price_change_text({"price_change": -8.75}) == "₹8.75 lower"
    assert view.price_change_text({"price_change": 4.2}) == "₹4.20 higher"
    assert view.price_change_text({"price_change": 0.0}) == "no change"
    assert view.price_change_text({"price_change": None}) == "—"
