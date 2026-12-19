"""Freshness-based price recommendation rules (pure functions, no database, no side effects).

Based on Mariyam Varghese's pricing module (origin/main, commit 81d2142, pricing/rules.py), adapted
to RetailVision (decision D-48):

    freshness score >= 80  ->  0% off
    60 - 79                -> 10% off
    40 - 59                -> 25% off
    20 - 39                -> 40% off
    below 20               -> no price: a person must inspect the stock (never removed automatically)
    stock cover > 3 days   -> +10% more, ONLY when a reliable stock-cover figure is supplied

Changes from the original:
- money is Decimal, never float;
- the price never goes below cost x (1 + minimum margin %), not merely below cost;
- "remove from sale" became "needs human review", because the score is an experimental heuristic
  from a model with ~50% held-out accuracy (reports/freshness/MODEL_CARD.md);
- inputs are validated (no negative, zero, NaN or missing values silently accepted).

The result is only a suggestion: nothing here changes a stored price.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

# (minimum score, discount %), checked from the top down. Same values as the original module.
DISCOUNT_BANDS: tuple[tuple[Decimal, Decimal], ...] = (
    (Decimal(80), Decimal(0)),
    (Decimal(60), Decimal(10)),
    (Decimal(40), Decimal(25)),
    (Decimal(20), Decimal(40)),
)
REVIEW_BELOW = Decimal(20)
OVERSTOCK_DAYS = Decimal(3)
OVERSTOCK_EXTRA = Decimal(10)
CENT = Decimal("0.01")
TENTH = Decimal("0.1")

Action = Literal["keep_price", "discount", "review_stock", "raise_to_minimum"]


class PricingInputError(ValueError):
    """An input value is missing, negative, zero where it must be positive, or not a number."""


@dataclass(frozen=True)
class Recommendation:
    action: Action
    current_price: Decimal
    recommended_price: Decimal | None      # None for review_stock: no price is suggested
    discount_pct: Decimal | None           # off the current price; None for review_stock
    band_discount_pct: Decimal | None      # what the freshness band (and stock cover) asked for
    minimum_price: Decimal                 # cost x (1 + minimum margin)
    limited_by_minimum_margin: bool
    stock_cover_applied: bool
    requires_approval: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)

    @property
    def reason(self) -> str:
        return " ".join(self.reasons)

    @property
    def price_change(self) -> Decimal | None:
        """Suggested minus current price, in whole cents: < 0 discount, 0 keep, > 0 raise; None for review.

        Derived from the two prices, so it always agrees with `action`. `discount_pct` is this change as a
        percentage rounded to 0.1, so a real reduction of less than 0.05% shows as 0.0%: use this amount
        (or `discount_pct > 0`) rather than the percentage to tell whether the price goes down.
        """
        return None if self.recommended_price is None else self.recommended_price - self.current_price


def to_decimal(value: object, name: str, *, allow_zero: bool = False) -> Decimal:
    """Convert to a finite Decimal; reject None, booleans, NaN/inf, negatives (and zero unless allowed)."""
    if value is None or isinstance(value, bool):
        raise PricingInputError(f"{name} is missing.")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise PricingInputError(f"{name} must be a number, got {value!r}.") from None
    if not number.is_finite():
        raise PricingInputError(f"{name} must be a finite number.")
    if number < 0 or (number == 0 and not allow_zero):
        raise PricingInputError(f"{name} must be {'zero or ' if allow_zero else ''}greater than zero, got {number}.")
    return number.copy_abs() if number == 0 else number  # "-0" -> 0


def _round(value: Decimal, step: Decimal, rounding: str, name: str) -> Decimal:
    """Round to `step`; a value too large for Decimal arithmetic is an input error, not a crash."""
    try:
        return value.quantize(step, rounding=rounding)
    except InvalidOperation:
        raise PricingInputError(f"{name} is too large to calculate with.") from None


def review_reasons(score: object) -> tuple[str, ...]:
    """Why a score below REVIEW_BELOW needs a person (shared with the service for missing-price cases)."""
    score_d = to_decimal(score, "freshness score", allow_zero=True)
    return (f"Freshness score {score_d.quantize(TENTH)} is below {REVIEW_BELOW}.",
            "Inspect this stock by hand; remove it from sale only if a person confirms it is unfit. "
            "The score is experimental, so nothing is removed automatically.")


def freshness_discount(score: object) -> Decimal | None:
    """Discount % for a 0-100 freshness score, or None when the score is below the review threshold."""
    value = to_decimal(score, "freshness score", allow_zero=True)
    if value > 100:
        raise PricingInputError(f"freshness score must be between 0 and 100, got {value}.")
    if value < REVIEW_BELOW:
        return None
    return next(discount for minimum, discount in DISCOUNT_BANDS if value >= minimum)


def minimum_price(cost: object, min_margin_pct: object) -> Decimal:
    """Lowest allowed selling price: cost x (1 + margin/100), rounded UP to the cent."""
    cost_d = to_decimal(cost, "purchase cost")
    margin = to_decimal(min_margin_pct, "minimum margin %", allow_zero=True)
    return _round(cost_d * (1 + margin / 100), CENT, ROUND_CEILING, "minimum price")


def recommend_price(score: object, current_price: object, cost: object, min_margin_pct: object,
                    stock_cover_days: object | None = None) -> Recommendation:
    """Suggest a price for produce with this freshness score. Never changes anything."""
    price = to_decimal(current_price, "current selling price")
    floor = minimum_price(cost, min_margin_pct)
    score_d = to_decimal(score, "freshness score", allow_zero=True)
    band = freshness_discount(score_d)
    score_text = f"Freshness score {score_d.quantize(TENTH)}"

    if band is None:
        # Review takes precedence over every price rule: no price is suggested for stock that may be unfit.
        reasons = list(review_reasons(score_d))
        if price < floor:
            reasons.append(f"Also, the current price {price} is below the minimum {floor} (cost plus minimum "
                           "margin); review the price if the stock stays on sale.")
        return Recommendation(
            action="review_stock", current_price=price, recommended_price=None, discount_pct=None,
            band_discount_pct=None, minimum_price=floor, limited_by_minimum_margin=False,
            stock_cover_applied=False, requires_approval=True, reasons=tuple(reasons))

    reasons = [f"{score_text} -> {band}% band."]
    discount, cover_applied = band, False
    if stock_cover_days is not None:
        cover = to_decimal(stock_cover_days, "stock cover (days)", allow_zero=True)
        cover_text = _round(cover, TENTH, ROUND_HALF_UP, "stock cover (days)")
        if cover > OVERSTOCK_DAYS:
            discount += OVERSTOCK_EXTRA
            cover_applied = True
            reasons.append(f"{cover_text} days of stock (> {OVERSTOCK_DAYS}) -> +{OVERSTOCK_EXTRA}%.")
        else:
            reasons.append(f"{cover_text} days of stock: no extra discount.")

    if price < floor:
        # Already selling below cost + minimum margin: suggest raising it, never a further discount.
        # RetailVision's own protection, not one of Mariyam's bands; a person must approve it.
        return Recommendation(
            action="raise_to_minimum", current_price=price, recommended_price=floor, discount_pct=Decimal(0),
            band_discount_pct=discount, minimum_price=floor, limited_by_minimum_margin=True,
            stock_cover_applied=cover_applied, requires_approval=True,
            reasons=(*reasons, f"The current price {price} is below the minimum {floor} "
                               "(cost plus minimum margin); review the price."))

    candidate = _round(price * (1 - discount / 100), CENT, ROUND_HALF_UP, "current selling price")
    limited = candidate < floor
    recommended = floor if limited else candidate
    actual = _round((price - recommended) / price * 100, TENTH, ROUND_HALF_UP, "current selling price")
    if limited:
        reasons.append(f"Limited to the minimum price {floor} (cost plus minimum margin), so {actual}% off.")
    # The action follows the rounded price change (whole cents), never the rounded percentage.
    action: Action = "discount" if recommended < price else "keep_price"
    # Approval policy (D-48): every proposed change (discount, raise_to_minimum, review_stock) needs a person;
    # keep_price proposes no change, so there is nothing to approve.
    if action == "keep_price":
        reasons.append("Keep the current price.")
    return Recommendation(
        action=action, current_price=price, recommended_price=recommended, discount_pct=actual,
        band_discount_pct=discount, minimum_price=floor, limited_by_minimum_margin=limited,
        stock_cover_applied=cover_applied, requires_approval=action != "keep_price", reasons=tuple(reasons))
