"""GET /api/v1/pricing/{product_id} against the real app (SQLite test DB, stub model)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from backend.db.base import utc_now
from backend.models import FreshnessAnalysis, Product, StockBatch

URL = "/api/v1/pricing/{}"


def set_prices(db, product_id, selling="35.00", purchase="22.00"):
    product = db.get(Product, product_id)
    product.selling_price, product.purchase_price = Decimal(selling), Decimal(purchase)
    db.commit()


def add_batch(db, product_id, remaining="5", status="active", unit_cost=None, code=None):
    batch = StockBatch(batch_code=code or f"T-{product_id}-{remaining}-{status}-{unit_cost}",
                       product_id=product_id, quantity_received=Decimal("20"),
                       quantity_remaining=Decimal(remaining), received_date=date.today(), status=status,
                       entered_by="manual", unit_cost=None if unit_cost is None else Decimal(unit_cost))
    db.add(batch)
    db.commit()
    return batch


def add_check(db, product_id, score, *, condition="Mild", batch_id=None, age_hours=1):
    check = FreshnessAnalysis(
        product_id=product_id, batch_id=batch_id, model_version="v3", predicted_condition=condition,
        confidence=Decimal("0.5"), prob_fresh=Decimal("0.3"), prob_mild=Decimal("0.5"), prob_rotten=Decimal("0.2"),
        freshness_score=Decimal(str(score)), score_method="heuristic", image_sha256="0" * 64, image_size_bytes=10,
        created_at=utc_now() - timedelta(hours=age_hours))
    db.add(check)
    db.commit()
    return check


@pytest.fixture
def tomato(db_session, seeded_products):
    pid = seeded_products["Tomato"]
    set_prices(db_session, pid)
    return pid


def get(api_client, product_id):
    resp = api_client.get(URL.format(product_id))
    return resp.status_code, resp.json()


# ---------------------------------------------------------------- a full suggestion

def test_discount_suggestion_with_all_inputs(api_client, db_session, tomato):
    add_batch(db_session, tomato, remaining="12.5")
    add_check(db_session, tomato, 52)
    status, body = get(api_client, tomato)
    assert status == 200
    assert body["action"] == "discount" and body["discount_pct"] == 25.0
    assert body["recommended_price"] == 26.25 and body["current_selling_price"] == 35.0
    assert body["base_price"] == 35.0                       # dashboard price-card field
    assert body["purchase_cost"] == 22.0 and body["cost_source"] == "product purchase price"
    assert body["minimum_price"] == 24.2 and body["min_margin_pct"] == 10.0
    assert body["freshness_score"] == 52.0 and body["freshness_condition"] == "Semi-Fresh"
    assert body["freshness_checked_at"].endswith("Z")
    assert body["requires_approval"] is True and body["applied"] is False
    assert body["stock_quantity"] == 12.5 and body["active_batches"] == 1
    assert body["missing"] == ["stock_cover"]
    assert any("no sales history" in w for w in body["warnings"])


def test_margin_setting_limits_the_discount(api_client, db_session, tomato, monkeypatch):
    from core.config import get_settings

    monkeypatch.setattr(get_settings(), "pricing_min_margin_pct", Decimal("50"))  # minimum 33.00
    add_check(db_session, tomato, 30)                                              # 40% band -> 21.00
    _, body = get(api_client, tomato)
    assert body["recommended_price"] == 33.0 and body["limited_by_minimum_margin"] is True
    assert body["band_discount_pct"] == 40.0 and body["discount_pct"] == 5.7


# ---------------------------------------------------------------- 3. stock cover is never invented

def test_no_overstock_discount_without_sales_history(api_client, db_session, tomato):
    add_batch(db_session, tomato, remaining="20")  # lots of stock, but no sales rate to compare with
    add_check(db_session, tomato, 52)
    _, body = get(api_client, tomato)
    assert body["stock_cover_days"] is None and body["stock_cover_applied"] is False
    assert body["band_discount_pct"] == 25.0


# ---------------------------------------------------------------- 12. stock and cost from active batches

def test_stock_and_cost_come_from_active_batches_only(api_client, db_session, tomato):
    add_batch(db_session, tomato, remaining="5", unit_cost="20.00")
    add_batch(db_session, tomato, remaining="2.5", unit_cost="25.00")      # highest in-stock cost
    add_batch(db_session, tomato, remaining="9", status="depleted", unit_cost="40.00", code="DEP")
    add_batch(db_session, tomato, remaining="3", status="discarded", unit_cost="50.00", code="DIS")
    add_batch(db_session, tomato, remaining="0", unit_cost="45.00", code="EMPTY")  # active but empty: cost ignored
    add_check(db_session, tomato, 92)
    _, body = get(api_client, tomato)
    assert body["stock_quantity"] == 7.5 and body["active_batches"] == 3
    assert body["purchase_cost"] == 25.0 and body["cost_source"] == "stock batch unit cost"
    assert body["minimum_price"] == 27.5 and body["action"] == "keep_price"
    assert body["requires_approval"] is False


def test_check_on_discarded_batch_is_ignored(api_client, db_session, tomato):
    add_check(db_session, tomato, 85, age_hours=5)                                  # older, unlinked
    gone = add_batch(db_session, tomato, status="discarded", code="GONE")
    add_check(db_session, tomato, 10, batch_id=gone.id, age_hours=1)                 # newer, but batch discarded
    _, body = get(api_client, tomato)
    assert body["freshness_score"] == 85.0 and body["action"] == "keep_price"


def test_newest_check_is_used(api_client, db_session, tomato):
    add_check(db_session, tomato, 90, age_hours=10)
    newest = add_check(db_session, tomato, 45, age_hours=1)
    _, body = get(api_client, tomato)
    assert body["freshness_analysis_id"] == newest.id and body["freshness_score"] == 45.0


# ---------------------------------------------------------------- 6-8. missing information

def test_missing_product_is_404(api_client, seeded_products):
    status, body = get(api_client, 99999)
    assert status == 404 and body["detail"] == "Product 99999 does not exist."


def test_non_numeric_product_id_is_422(api_client):
    assert api_client.get("/api/v1/pricing/abc").status_code == 422


def test_missing_freshness_check_gives_warning_not_a_score(api_client, db_session, tomato):
    status, body = get(api_client, tomato)
    assert status == 200 and body["action"] == "insufficient_data"
    assert body["freshness_score"] is None and body["recommended_price"] is None
    assert "freshness_analysis" in body["missing"]
    assert any("No freshness check is saved" in w for w in body["warnings"])


def test_missing_purchase_cost_gives_no_price(api_client, db_session, tomato):
    set_prices(db_session, tomato, selling="35.00", purchase="0.00")  # 0.00 = not set
    add_check(db_session, tomato, 52)
    _, body = get(api_client, tomato)
    assert body["action"] == "insufficient_data" and body["recommended_price"] is None
    assert body["purchase_cost"] is None and body["minimum_price"] is None
    assert "purchase_cost" in body["missing"]


def test_batch_unit_cost_can_stand_in_for_missing_purchase_price(api_client, db_session, tomato):
    set_prices(db_session, tomato, selling="35.00", purchase="0.00")
    add_batch(db_session, tomato, remaining="4", unit_cost="20.00")
    add_check(db_session, tomato, 52)
    _, body = get(api_client, tomato)
    assert body["action"] == "discount" and body["purchase_cost"] == 20.0


def test_unset_selling_price_gives_no_price(api_client, db_session, seeded_products):
    pid = seeded_products["Banana"]                       # seeded with prices 0.00
    add_check(db_session, pid, 52)
    _, body = get(api_client, pid)
    assert body["action"] == "insufficient_data" and body["current_selling_price"] is None
    assert {"selling_price", "purchase_cost"} <= set(body["missing"])


def test_packaged_product_is_not_priced_by_freshness(api_client, db_session, seeded_products):
    pid = seeded_products["Biscuits"]                     # 15.00 / 10.00 in the fixture
    _, body = get(api_client, pid)
    assert body["action"] == "insufficient_data" and body["product_type"] == "packaged"
    assert any("fresh produce only" in w for w in body["warnings"])


def test_stale_freshness_check_is_not_used(api_client, db_session, tomato):
    check = add_check(db_session, tomato, 52, age_hours=72)   # older than the default 48 h
    _, body = get(api_client, tomato)
    assert body["action"] == "insufficient_data" and body["requires_approval"] is False
    assert body["recommended_price"] is None and body["discount_pct"] is None
    assert body["band_discount_pct"] is None
    assert body["freshness_score"] is None and body["freshness_condition"] is None  # old score not current
    assert body["freshness_analysis_id"] == check.id and body["freshness_checked_at"].endswith("Z")
    assert "freshness_analysis_stale" in body["missing"]
    assert any("72.0 hours old" in w and "new freshness check is required" in w for w in body["warnings"])


# ---------------------------------------------------------------- freshness age limit (service, fixed clock)

def _priced_at(db, pid, check, hours_after, **kw):
    from backend.services import pricing_service

    return pricing_service.recommend_for_product(db, pid, now=check.created_at + timedelta(hours=hours_after), **kw)


def test_check_exactly_at_the_age_limit_is_used(db_session, tomato):
    check = add_check(db_session, tomato, 52)
    body = _priced_at(db_session, tomato, check, 48)
    assert body["action"] == "discount" and body["freshness_score"] == 52.0
    assert "freshness_analysis_stale" not in body["missing"]


def test_check_just_older_than_the_age_limit_is_rejected(db_session, tomato):
    check = add_check(db_session, tomato, 52)
    body = _priced_at(db_session, tomato, check, 48 + 1 / 3600)  # one second over
    assert body["action"] == "insufficient_data" and body["recommended_price"] is None
    assert "freshness_analysis_stale" in body["missing"]


def test_configured_age_limit_is_used_not_48_hours(db_session, tomato, monkeypatch):
    from core.config import get_settings

    monkeypatch.setattr(get_settings(), "pricing_max_freshness_age_hours", 6)
    check = add_check(db_session, tomato, 52)
    assert _priced_at(db_session, tomato, check, 6)["action"] == "discount"
    over = _priced_at(db_session, tomato, check, 7)
    assert over["action"] == "insufficient_data" and "freshness_analysis_stale" in over["missing"]
    assert any("limit 6 h" in w for w in over["warnings"])


def test_timezone_aware_now_is_compared_in_utc(db_session, tomato):
    from datetime import timezone

    from backend.services import pricing_service

    check = add_check(db_session, tomato, 52)                     # stored as naive UTC
    ist = timezone(timedelta(hours=5, minutes=30))
    fresh_now = (check.created_at + timedelta(hours=47)).replace(tzinfo=timezone.utc).astimezone(ist)
    stale_now = (check.created_at + timedelta(hours=49)).replace(tzinfo=timezone.utc).astimezone(ist)
    assert pricing_service.recommend_for_product(db_session, tomato, now=fresh_now)["action"] == "discount"
    assert pricing_service.recommend_for_product(db_session, tomato, now=stale_now)["action"] == "insufficient_data"


def test_check_without_timestamp_is_treated_as_stale(db_session, tomato, monkeypatch):
    from backend.services import pricing_service

    # created_at is NOT NULL in the database, so an unsaved object stands in for a corrupt record.
    undated = FreshnessAnalysis(id=4242, product_id=tomato, model_version="v3", predicted_condition="Fresh",
                                freshness_score=Decimal("95"), created_at=None)
    monkeypatch.setattr(pricing_service, "latest_relevant_analysis", lambda db, pid: undated)
    body = pricing_service.recommend_for_product(db_session, tomato)
    assert body["action"] == "insufficient_data" and body["freshness_score"] is None
    assert "freshness_analysis_stale" in body["missing"]
    assert any("no timestamp" in w for w in body["warnings"])


# ---------------------------------------------------------------- check linked to another product's batch

def test_check_linked_to_another_products_batch_is_ignored(api_client, db_session, seeded_products):
    product_a, product_b = seeded_products["Tomato"], seeded_products["Orange"]
    set_prices(db_session, product_a)
    set_prices(db_session, product_b)
    batch_b = add_batch(db_session, product_b, remaining="5", code="B-ONLY")
    add_check(db_session, product_a, 85, age_hours=5)                           # older, valid for A
    wrong = add_check(db_session, product_a, 10, batch_id=batch_b.id, age_hours=1)  # newer, but B's batch
    _, body = get(api_client, product_a)
    assert body["freshness_analysis_id"] != wrong.id
    assert body["freshness_score"] == 85.0 and body["action"] == "keep_price"


def test_only_mismatched_check_means_no_freshness_data(api_client, db_session, seeded_products):
    product_a, product_b = seeded_products["Tomato"], seeded_products["Orange"]
    set_prices(db_session, product_a)
    batch_b = add_batch(db_session, product_b, remaining="5", code="B-ONLY")
    add_check(db_session, product_a, 10, batch_id=batch_b.id)
    _, body = get(api_client, product_a)
    assert body["action"] == "insufficient_data" and body["freshness_analysis_id"] is None
    assert "freshness_analysis" in body["missing"]


# ---------------------------------------------------------------- minimum-price protection (not a band)

def test_price_below_minimum_proposes_raise_but_changes_nothing(api_client, db_session, tomato):
    set_prices(db_session, tomato, selling="20.00", purchase="22.00")   # minimum 24.20
    add_check(db_session, tomato, 92)
    _, body = get(api_client, tomato)
    assert body["action"] == "raise_to_minimum" and body["recommended_price"] == 24.2
    assert body["requires_approval"] is True and body["applied"] is False
    db_session.expire_all()
    assert db_session.get(Product, tomato).selling_price == Decimal("20.00")   # stored price unchanged


def test_no_change_and_no_data_results_do_not_ask_for_approval(api_client, db_session, tomato):
    assert get(api_client, tomato)[1]["requires_approval"] is False          # insufficient_data
    add_check(db_session, tomato, 92)
    _, body = get(api_client, tomato)
    assert body["action"] == "keep_price" and body["requires_approval"] is False


# ---------------------------------------------------------------- 9. low freshness

def test_low_freshness_needs_human_review(api_client, db_session, tomato):
    add_batch(db_session, tomato, remaining="6")
    add_check(db_session, tomato, 12, condition="Rotten")
    _, body = get(api_client, tomato)
    assert body["action"] == "review_stock" and body["requires_approval"] is True
    assert body["recommended_price"] is None and body["discount_pct"] is None
    assert body["stock_quantity"] == 6.0  # stock is not removed


# ---------------------------------------------------------------- 10. nothing is changed

def test_endpoint_never_changes_prices_or_stock(api_client, db_session, tomato):
    batch = add_batch(db_session, tomato, remaining="6")
    add_check(db_session, tomato, 12, condition="Rotten")
    for _ in range(3):
        assert get(api_client, tomato)[1]["applied"] is False
    db_session.expire_all()
    product, batch = db_session.get(Product, tomato), db_session.get(StockBatch, batch.id)
    assert product.selling_price == Decimal("35.00") and product.purchase_price == Decimal("22.00")
    assert batch.quantity_remaining == Decimal("6") and batch.status == "active"
    assert db_session.query(FreshnessAnalysis).count() == 1


def test_database_failure_is_503(api_client, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from backend.services import pricing_service

    def broken(db, product_id):
        raise OperationalError("SELECT", {}, Exception("connection lost to secret-host"))

    monkeypatch.setattr(pricing_service, "recommend_for_product", broken)
    resp = api_client.get(URL.format(1))
    assert resp.status_code == 503 and "secret-host" not in resp.text


# ---------------------------------------------------------------- dashboard client compatibility

def test_dashboard_client_reads_live_pricing(dashboard, live_backend, db_session, seeded_products):
    pid = seeded_products["Tomato"]
    set_prices(db_session, pid)
    add_check(db_session, pid, 71)
    result = dashboard.api_client.get_pricing(pid)
    assert result["recommended_price"] == 31.5 and result["base_price"] == 35.0 and result["discount_pct"] == 10.0
    assert ("GET", f"{dashboard.config.API_BASE_URL}/api/v1/pricing/{pid}", dashboard.config.API_TIMEOUT_SECONDS) \
        in live_backend


# ---------------------------------------------------------------- hardening (pre-merge audit)

@pytest.mark.parametrize("bad_id", ["0", "-1", "2147483648", "99999999999999999999999"])
def test_product_id_outside_the_database_int_range_is_422(api_client, bad_id):
    resp = api_client.get(URL.format(bad_id))
    assert resp.status_code == 422


def test_largest_valid_product_id_is_a_normal_404(api_client, seeded_products):
    assert api_client.get(URL.format(2147483647)).status_code == 404


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_pricing_route_is_get_only(api_client, tomato, method):
    assert getattr(api_client, method)(URL.format(tomato)).status_code == 405


def test_query_count_per_request_is_constant(api_client, db_session, engine, tomato):
    from sqlalchemy import event

    statements = []
    listener = lambda *args: statements.append(args[2])  # noqa: E731  (conn, cursor, statement, ...)
    def count_for(n_batches, n_checks):
        for i in range(n_batches):
            add_batch(db_session, tomato, remaining=str(i + 1), code=f"Q-{n_batches}-{i}")
        for _ in range(n_checks):
            add_check(db_session, tomato, 52)
        statements.clear()
        event.listen(engine, "before_cursor_execute", listener)
        try:
            assert get(api_client, tomato)[0] == 200
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len([s for s in statements if s.lstrip().upper().startswith("SELECT")])

    few, many = count_for(1, 1), count_for(20, 20)
    assert 2 <= few == many <= 3, statements  # product, active batches, latest check: no query per batch or check


def test_identical_requests_give_identical_answers(api_client, db_session, tomato):
    add_batch(db_session, tomato)
    add_check(db_session, tomato, 52)
    assert get(api_client, tomato) == get(api_client, tomato)


def test_every_action_has_the_same_response_fields(api_client, db_session, seeded_products):
    from backend.schemas.pricing import PricingRecommendationOut

    cases = {"Tomato": (52, "35.00", "22.00"), "Orange": (92, "35.00", "10.00"),
             "Banana": (92, "20.00", "22.00"), "Papaya": (12, "40.00", "20.00"),
             "Cucumber": (None, "30.00", "15.00")}
    actions = set()
    for name, (score, selling, cost) in cases.items():
        pid = seeded_products[name]
        set_prices(db_session, pid, selling=selling, purchase=cost)
        if score is not None:
            add_check(db_session, pid, score)
        _, body = get(api_client, pid)
        assert set(body) == set(PricingRecommendationOut.model_fields), name
        actions.add(body["action"])
    assert actions == {"discount", "keep_price", "raise_to_minimum", "review_stock", "insufficient_data"}


def test_future_dated_check_is_used_but_flagged(db_session, tomato):
    from backend.services import pricing_service

    check = add_check(db_session, tomato, 52)
    body = pricing_service.recommend_for_product(db_session, tomato, now=check.created_at - timedelta(hours=2))
    assert body["action"] == "discount"
    assert any("dated in the future" in w for w in body["warnings"])


def test_inactive_product_is_priced_but_flagged(api_client, db_session, tomato):
    product = db_session.get(Product, tomato)
    product.is_active = False
    db_session.commit()
    add_check(db_session, tomato, 52)
    _, body = get(api_client, tomato)
    assert body["action"] == "discount" and "This product is inactive." in body["warnings"]


def test_packaged_product_ignores_a_freshness_check(api_client, db_session, seeded_products):
    pid = seeded_products["Biscuits"]
    add_check(db_session, pid, 92, condition="Fresh")
    _, body = get(api_client, pid)
    assert body["action"] == "insufficient_data" and body["freshness_score"] is None
    assert body["freshness_analysis_id"] is None and "freshness_analysis" in body["missing"]


def test_check_without_a_product_is_not_used(api_client, db_session, tomato):
    batch = add_batch(db_session, tomato)
    add_check(db_session, None, 92, condition="Fresh", batch_id=batch.id)   # product_id NULL
    _, body = get(api_client, tomato)
    assert body["action"] == "insufficient_data" and body["freshness_analysis_id"] is None


def test_rule_input_error_is_a_clear_422(api_client, db_session, tomato, monkeypatch):
    from backend.services import pricing_service
    from pricing.rules import PricingInputError

    def bad(*args, **kwargs):
        raise PricingInputError("current selling price is too large to calculate with.")

    monkeypatch.setattr(pricing_service, "recommend_price", bad)
    add_check(db_session, tomato, 52)
    status, body = get(api_client, tomato)
    assert status == 422 and body["detail"] == "Cannot suggest a price: current selling price is too large to calculate with."


def test_conflicting_price_and_freshness_review_wins(api_client, db_session, tomato):
    set_prices(db_session, tomato, selling="20.00", purchase="22.00")      # below minimum AND rotten
    add_check(db_session, tomato, 12, condition="Rotten")
    _, body = get(api_client, tomato)
    assert body["action"] == "review_stock" and body["recommended_price"] is None
    assert body["requires_approval"] is True and "below the minimum 24.20" in body["reason"]


# ---------------------------------------------------------------- M1: rotten stock is never hidden by missing prices

@pytest.mark.parametrize("selling, purchase, not_set", [
    ("0.00", "0.00", ["selling price", "purchase cost"]),   # no price, no cost
    ("35.00", "0.00", ["purchase cost"]),                    # price but no cost
    ("0.00", "22.00", ["selling price"]),                    # cost but no price
])
def test_rotten_product_with_missing_prices_still_needs_review(api_client, db_session, tomato, selling, purchase, not_set):
    set_prices(db_session, tomato, selling=selling, purchase=purchase)
    add_batch(db_session, tomato, remaining="6")
    add_check(db_session, tomato, 12, condition="Rotten")
    status, body = get(api_client, tomato)
    assert status == 200 and body["action"] == "review_stock" and body["requires_approval"] is True
    assert body["recommended_price"] is None and body["discount_pct"] is None and body["price_change"] is None
    assert body["applied"] is False and body["freshness_score"] == 12.0 and body["freshness_condition"] == "Rotten"
    assert "Freshness score 12.0 is below 20." in body["reason"]                 # the rotten-stock warning
    assert "also not set: " + ", ".join(not_set) + "." in body["reason"]
    for item in not_set:                                                         # still reported as missing
        assert item.replace(" ", "_") in body["missing"]
    assert "freshness_analysis" not in body["missing"]


def test_rotten_product_with_both_prices_needs_review(api_client, db_session, tomato):
    add_check(db_session, tomato, 12, condition="Rotten")
    _, body = get(api_client, tomato)
    assert body["action"] == "review_stock" and body["requires_approval"] is True
    assert body["recommended_price"] is None and body["price_change"] is None and body["minimum_price"] == 24.2
    assert body["missing"] == ["stock_cover"]


def test_stale_rotten_check_does_not_trigger_review(api_client, db_session, tomato):
    set_prices(db_session, tomato, selling="0.00", purchase="0.00")
    add_check(db_session, tomato, 12, condition="Rotten", age_hours=72)
    _, body = get(api_client, tomato)
    assert body["action"] == "insufficient_data" and body["requires_approval"] is False
    assert body["freshness_score"] is None and "freshness_analysis_stale" in body["missing"]


@pytest.mark.parametrize("score", [92, 20])          # 20 is the lowest score that is NOT reviewed
def test_fresh_enough_product_with_missing_prices_is_insufficient_data(api_client, db_session, tomato, score):
    set_prices(db_session, tomato, selling="0.00", purchase="22.00")
    add_check(db_session, tomato, score)
    _, body = get(api_client, tomato)
    assert body["action"] == "insufficient_data" and body["requires_approval"] is False
    assert "selling_price" in body["missing"] and body["freshness_score"] == float(score)


def test_price_change_is_reported_for_every_priced_action(api_client, db_session, tomato):
    add_check(db_session, tomato, 52)
    assert get(api_client, tomato)[1]["price_change"] == -8.75                    # 35.00 -> 26.25
    set_prices(db_session, tomato, selling="24.21")
    _, body = get(api_client, tomato)
    assert body["action"] == "discount" and body["price_change"] == -0.01 and body["discount_pct"] == 0.0


def test_packaged_product_uses_two_selects(api_client, engine, seeded_products):
    from sqlalchemy import event

    statements = []
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        assert get(api_client, seeded_products["Biscuits"])[0] == 200
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len([s for s in statements if s.lstrip().upper().startswith("SELECT")]) == 2, statements
