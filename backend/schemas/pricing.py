"""Response schema for GET /pricing/{product_id} (a suggestion; nothing is changed)."""

from typing import Literal

from pydantic import BaseModel, Field

from backend.schemas.common import UTCDateTime

PricingAction = Literal["keep_price", "discount", "review_stock", "raise_to_minimum", "insufficient_data"]


class PricingRecommendationOut(BaseModel):
    """One read-only price suggestion. Nothing is ever applied (`applied` is always false).

    Approval: every proposed change (`discount`, `raise_to_minimum`, `review_stock`) has
    `requires_approval=true`. `keep_price` (no change proposed) and `insufficient_data` (nothing actionable)
    have `requires_approval=false`.
    """

    product_id: int
    product_name: str
    unit: str
    product_type: Literal["fresh", "packaged"]
    current_selling_price: float | None = Field(description="null when the selling price is not set (0.00)")
    base_price: float | None = Field(description="Same as current_selling_price (field name used by the dashboard)")
    purchase_cost: float | None = Field(description="Highest known cost: product purchase price or an in-stock "
                                                    "batch's unit cost; null when none is set")
    cost_source: str | None
    min_margin_pct: float = Field(description="Minimum margin over cost (setting PRICING_MIN_MARGIN_PCT)")
    minimum_price: float | None = Field(description="cost x (1 + margin/100); suggestions never go below it")
    stock_quantity: float = Field(description="Sum of quantity_remaining over active batches")
    active_batches: int
    freshness_score: float | None = Field(description="Latest usable check (experimental heuristic, 0-100); null "
                                                     "when there is none or it is older than the age limit")
    freshness_condition: str | None = Field(description="Condition of the latest usable check; null when stale")
    freshness_analysis_id: int | None = Field(description="Latest relevant check, also when it is stale "
                                                          "(for diagnosis)")
    freshness_checked_at: UTCDateTime | None = Field(description="Time of that check (UTC), also when stale")
    model_version: str | None
    stock_cover_days: float | None = Field(description="Always null for now: no sales history is recorded")
    stock_cover_applied: bool
    action: PricingAction = Field(description="raise_to_minimum is RetailVision's own minimum-price protection "
                                              "(not one of Mariyam's bands): the current price is below cost plus "
                                              "the minimum margin, so a higher price is proposed for approval")
    band_discount_pct: float | None = Field(description="Discount the freshness band asked for")
    discount_pct: float | None = Field(description="Actual discount off the current price after the minimum-price "
                                                   "limit, rounded to 0.1; null when no price is suggested")
    recommended_price: float | None
    price_change: float | None = Field(description="recommended_price - current_selling_price in rupees: negative "
                                                    "for a discount, 0 to keep, positive to raise; null when no "
                                                    "price is suggested. Use this, not discount_pct, to tell whether "
                                                    "the price goes down (a reduction under 0.05% shows as 0.0%)")
    limited_by_minimum_margin: bool
    requires_approval: bool = Field(description="True for every proposed change (discount, raise_to_minimum, "
                                                "review_stock): a person must approve it. False for keep_price "
                                                "(no change proposed) and insufficient_data (nothing actionable)")
    applied: bool = Field(description="Always false: this endpoint never changes a price")
    reasons: list[str]
    reason: str
    warnings: list[str]
    missing: list[str] = Field(description="Inputs that were unavailable, e.g. stock_cover, purchase_cost, "
                                           "freshness_analysis, freshness_analysis_stale")
