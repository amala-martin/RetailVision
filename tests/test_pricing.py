"""Pure pricing rules (pricing/rules.py): no database, no network.

Adapted from Mariyam Varghese's tests/test_pricing.py (origin/main 81d2142), which compared the rules
with rows in a MySQL table at import time; these tests check each rule directly instead.
"""

from decimal import ROUND_HALF_UP, Decimal

import pytest

from pricing.rules import (
    PricingInputError,
    freshness_discount,
    minimum_price,
    recommend_price,
    to_decimal,
)

D = Decimal


def rec(score, price="35.00", cost="22.00", margin="0", cover=None):
    return recommend_price(score, price, cost, margin, stock_cover_days=cover)


# ---------------------------------------------------------------- 1. freshness bands (Mariyam's values)

@pytest.mark.parametrize("score, band", [
    (100, 0), (80, 0),
    (79.9, 10), (60, 10),
    (59.9, 25), (40, 25),
    (39.9, 40), (20, 40),
])
def test_every_freshness_band(score, band):
    assert freshness_discount(score) == D(band)


@pytest.mark.parametrize("score", [19.9, 5, 0])
def test_below_twenty_has_no_band(score):
    assert freshness_discount(score) is None


@pytest.mark.parametrize("score, price, action, discount", [
    (92, "35.00", "keep_price", "0.0"),
    (71, "31.50", "discount", "10.0"),
    (52, "26.25", "discount", "25.0"),
    (33, "21.00", "discount", "40.0"),
])
def test_recommended_price_per_band(score, price, action, discount):
    r = rec(score, cost="10.00")
    assert r.recommended_price == D(price)
    assert r.action == action and r.discount_pct == D(discount)
    assert r.requires_approval is (action != "keep_price")


# ---------------------------------------------------------------- 2-3. stock cover

def test_stock_cover_adds_ten_percent_when_reliable_data_is_given():
    r = rec(52, cost="10.00", cover=5)
    assert r.stock_cover_applied and r.band_discount_pct == D(35)
    assert r.recommended_price == D("22.75")  # Mariyam's demo: score 52, 5 days -> 35% off 35.00
    assert any("days of stock" in s for s in r.reasons)


@pytest.mark.parametrize("cover", [3, "2.5", 0])
def test_stock_cover_at_or_below_three_days_adds_nothing(cover):
    r = rec(52, cost="10.00", cover=cover)
    assert not r.stock_cover_applied and r.band_discount_pct == D(25)


def test_no_stock_cover_data_means_no_extra_discount():
    r = rec(52, cost="10.00", cover=None)
    assert not r.stock_cover_applied and r.recommended_price == D("26.25")
    assert not any("days of stock" in s for s in r.reasons)


# ---------------------------------------------------------------- 4. cost and minimum margin

def test_minimum_price_is_cost_plus_margin_rounded_up():
    assert minimum_price("22.00", "10") == D("24.20")
    assert minimum_price("10.01", "10") == D("11.02")   # 11.011 rounds UP, never below the margin
    assert minimum_price("22.00", "0") == D("22.00")


def test_discount_is_limited_by_minimum_margin():
    r = rec(33, price="35.00", cost="22.00", margin="10")  # 40% would give 21.00 < 24.20
    assert r.recommended_price == D("24.20") and r.limited_by_minimum_margin
    assert r.band_discount_pct == D(40) and r.discount_pct == D("30.9")
    assert any("minimum price 24.20" in s for s in r.reasons)


def test_never_below_cost_even_with_zero_margin():
    r = rec(20, price="35.00", cost="30.00", margin="0", cover=10)  # 50% would be 17.50
    assert r.recommended_price == D("30.00") and r.limited_by_minimum_margin


def test_current_price_below_minimum_suggests_raising_it():
    r = rec(92, price="20.00", cost="22.00", margin="10")
    assert r.action == "raise_to_minimum" and r.recommended_price == D("24.20")
    assert r.discount_pct == 0 and r.requires_approval


def test_money_is_decimal_and_rounded_to_cents():
    r = rec(52, price="9.99", cost="1.00")  # 9.99 x 0.75 = 7.4925
    assert isinstance(r.recommended_price, Decimal) and r.recommended_price == D("7.49")
    r = rec(71, price="0.10", cost="0.01")    # 0.1 x 0.9 exactly 0.09 (float would give 0.09000000000000001)
    assert r.recommended_price == D("0.09")


# ---------------------------------------------------------------- 5. invalid values

@pytest.mark.parametrize("kwargs, message", [
    ({"price": "-1"}, "current selling price must be greater than zero"),
    ({"price": "0"}, "current selling price must be greater than zero"),
    ({"price": None}, "current selling price is missing"),
    ({"price": "abc"}, "must be a number"),
    ({"price": "NaN"}, "finite"),
    ({"price": float("inf")}, "finite"),
    ({"cost": "0"}, "purchase cost must be greater than zero"),
    ({"cost": "-5"}, "purchase cost must be greater than zero"),
    ({"cost": None}, "purchase cost is missing"),
    ({"margin": "-1"}, "minimum margin"),
    ({"cover": "-2"}, "stock cover"),
])
def test_invalid_money_and_inputs_are_rejected(kwargs, message):
    args = {"score": 52, "price": "35.00", "cost": "22.00", "margin": "10", "cover": None, **kwargs}
    with pytest.raises(PricingInputError, match=message):
        rec(args["score"], args["price"], args["cost"], args["margin"], args["cover"])


@pytest.mark.parametrize("score", [-1, 100.1, "x", None, True])
def test_invalid_freshness_score_is_rejected(score):
    with pytest.raises(PricingInputError):
        rec(score)


def test_to_decimal_accepts_numbers_and_numeric_strings():
    assert to_decimal("12.50", "x") == D("12.50")
    assert to_decimal(3, "x") == D(3)
    assert to_decimal(0, "x", allow_zero=True) == 0


# ---------------------------------------------------------------- 9. low freshness needs a person

def test_low_freshness_requires_human_review_and_suggests_no_price():
    r = rec(12)
    assert r.action == "review_stock" and r.requires_approval
    assert r.recommended_price is None and r.discount_pct is None
    assert "nothing is removed automatically" in r.reason


# ---------------------------------------------------------------- approval policy (D-48)

@pytest.mark.parametrize("score, price, cost, action, needs_approval", [
    (92, "35.00", "10", "keep_price", False),       # no change proposed: nothing to approve
    (52, "35.00", "10", "discount", True),          # a lower price is proposed
    (92, "20.00", "22", "raise_to_minimum", True),  # a higher price is proposed (minimum-price protection)
    (12, "35.00", "10", "review_stock", True),      # a person must inspect the stock
])
def test_every_proposed_change_requires_approval(score, price, cost, action, needs_approval):
    r = recommend_price(score, D(price), D(cost), D("10"))
    assert r.action == action and r.requires_approval is needs_approval


# ---------------------------------------------------------------- hardening (pre-merge audit)

@pytest.mark.parametrize("kwargs, message", [
    ({"current_price": D("1e400")}, "current selling price is too large"),
    ({"cost": D("1e30")}, "minimum price is too large"),
    ({"stock_cover_days": D("1e30")}, "stock cover (days) is too large"),
])
def test_values_too_large_to_calculate_are_input_errors_not_crashes(kwargs, message):
    args = {"score": 52, "current_price": "35.00", "cost": "10.00", "min_margin_pct": "10", **kwargs}
    with pytest.raises(PricingInputError, match=message.replace("(", r"\(").replace(")", r"\)")):
        recommend_price(**args)


def test_negative_zero_is_plain_zero():
    assert str(to_decimal("-0", "x", allow_zero=True)) == "0"
    assert rec("-0.0").reasons[0] == "Freshness score 0.0 is below 20."


def test_review_takes_precedence_and_still_reports_a_price_below_minimum():
    r = recommend_price(12, "20.00", "22.00", "10")                  # minimum 24.20
    assert r.action == "review_stock" and r.recommended_price is None and r.requires_approval
    assert r.minimum_price == D("24.20")
    assert "current price 20.00 is below the minimum 24.20" in r.reason
    assert "below the minimum" not in recommend_price(12, "35.00", "22.00", "10").reason


def test_same_inputs_give_the_same_result_whatever_the_number_type():
    results = {recommend_price(s, p, c, m) for s, p, c, m in [
        (52, "35.00", "22.00", "10"), ("52", D("35"), 22, 10), (D("52.0"), 35.0, "22", "10.0")]}
    assert len(results) == 1                                          # frozen dataclass: equal and hashable


def test_overstock_plus_lowest_band_is_the_largest_discount():
    r = recommend_price(20, "100.00", "1.00", "0", stock_cover_days=10)
    assert r.band_discount_pct == D(50) and r.discount_pct == D("50.0") and r.recommended_price == D("50.00")


@pytest.mark.parametrize("score", [0, 19.9, 20, 39.9, 40, 59.9, 60, 79.9, 80, 100])
@pytest.mark.parametrize("price", ["0.01", "1.00", "9.99", "24.20", "24.21", "35.00", "1000.00"])
@pytest.mark.parametrize("cost", ["0.01", "10.00", "22.00", "999.99"])
@pytest.mark.parametrize("margin", ["0", "10", "50"])
def test_invariants_hold_for_every_combination(score, price, cost, margin):
    r = recommend_price(score, price, cost, margin)
    price_d = D(price)
    assert r.minimum_price >= D(cost)                                 # never below cost
    if r.action == "review_stock":
        assert r.recommended_price is None and r.discount_pct is None and r.requires_approval
        assert r.price_change is None
        return
    # The reported change agrees with the rounded prices, and the action follows its sign (L1).
    assert r.price_change == r.recommended_price - price_d
    assert r.action == {-1: "discount", 0: "keep_price", 1: "raise_to_minimum"}[(r.price_change > 0) - (r.price_change < 0)]
    if r.discount_pct > 0:
        assert r.price_change < 0                                     # never a positive % without a lower price
    if r.action != "raise_to_minimum":
        expected = ((price_d - r.recommended_price) / price_d * 100).quantize(D("0.1"), rounding=ROUND_HALF_UP)
        assert r.discount_pct == expected                             # % is the rounded actual change
    else:
        assert r.discount_pct == 0
    assert r.recommended_price >= r.minimum_price                     # minimum-price protection
    assert r.recommended_price == r.recommended_price.quantize(D("0.01"))  # whole cents
    if r.action == "raise_to_minimum":
        assert price_d < r.minimum_price and r.recommended_price == r.minimum_price and r.requires_approval
    else:
        assert r.recommended_price <= price_d                         # a discount never raises the price
        assert D(0) <= r.discount_pct <= r.band_discount_pct          # never more than the band asked for
        assert r.requires_approval is (r.action == "discount")
        assert (r.action == "keep_price") is (r.recommended_price == price_d)


# ---------------------------------------------------------------- near the minimum price (L1)

@pytest.mark.parametrize("score, price, cost, action, recommended, change, pct, limited", [
    (52, "24.21", "22.00", "discount", "24.20", "-0.01", "0.0", True),       # just above the minimum
    (52, "24.20", "22.00", "keep_price", "24.20", "0.00", "0.0", True),      # equal to the minimum
    (52, "24.30", "22.00", "discount", "24.20", "-0.10", "0.4", True),       # small reduction, shown as 0.4%
    (52, "35.00", "22.00", "discount", "26.25", "-8.75", "25.0", False),     # normal discount
    (92, "35.00", "22.00", "keep_price", "35.00", "0.00", "0.0", False),     # zero discount
    (92, "20.00", "22.00", "raise_to_minimum", "24.20", "4.20", "0", True),  # below the minimum
])
def test_price_change_and_discount_agree_near_the_minimum(score, price, cost, action, recommended, change, pct, limited):
    r = recommend_price(score, price, cost, "10")                         # minimum 24.20
    assert (r.action, r.recommended_price, r.price_change, r.discount_pct, r.limited_by_minimum_margin) == (
        action, D(recommended), D(change), D(pct), limited)
    assert r.requires_approval is (action != "keep_price")


def test_very_small_reduction_is_still_a_discount_with_a_rupee_change():
    r = recommend_price(52, "1000.00", "999.99", "0")
    assert r.action == "discount" and r.price_change == D("-0.01") and r.discount_pct == D("0.0")


def test_review_has_no_price_change_and_shared_reasons():
    from pricing.rules import review_reasons

    r = recommend_price(12, "35.00", "22.00", "10")
    assert r.price_change is None and r.reasons[:2] == review_reasons(12)
