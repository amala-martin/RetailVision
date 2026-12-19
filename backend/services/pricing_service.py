"""Price suggestions for one product, from the data RetailVision actually stores (D-48).

Inputs (read-only):
- products.selling_price (current price) and products.purchase_price; 0.00 means "not set";
- ACTIVE stock batches: stock = sum of quantity_remaining; their unit_cost, when entered;
- the latest freshness check for the product (unlinked, or linked to a still-active batch of the SAME
  product). A check older than PRICING_MAX_FRESHNESS_AGE_HOURS is not used: the result is
  insufficient_data ("freshness_analysis_stale") until the produce is checked again.

Not available, so never invented:
- stock cover (days of stock at the current sales rate): RetailVision has no sales history yet,
  so it is always null and the rules' overstock discount is never applied here.

Nothing is written: the suggestion never changes a price, stock or batch.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from backend.db.base import utc_now
from backend.models import FreshnessAnalysis, Product, StockBatch
from backend.services.errors import ServiceError
from backend.services.freshness_service import (
    DISPLAY_NAMES,
    EXCLUDED_NAMES,
    FRESH_CATEGORIES,
)
from core.config import get_settings
from pricing.rules import PricingInputError, freshness_discount, minimum_price, recommend_price, review_reasons

PRICE_NOT_SET = Decimal("0.00")
def product_type(product: Product) -> str:
    """Classify a product without changing inventory visibility rules."""
    category = (product.category or "").strip().lower()
    name = (product.name or "").strip().lower()

    if category in FRESH_CATEGORIES and name not in EXCLUDED_NAMES:
        return "fresh"

    return "packaged"
STOCK_COVER_NOTE = ("Stock cover (days of stock at the current sales rate) is unavailable because no sales "
                    "history is recorded yet, so no extra overstock discount was applied.")
ADVISORY_NOTE = ("Suggestion only: no price has been changed. The freshness score is an experimental "
                 "heuristic from a model with about 50% held-out accuracy.")


def _money(value: Decimal | None) -> float | None:
    return None if value is None else float(value.quantize(Decimal("0.01")))


def _pct(value: Decimal | None) -> float | None:
    return None if value is None else float(value.quantize(Decimal("0.1")))


def _naive_utc(value: datetime) -> datetime:
    """Stored timestamps are naive UTC (D-44); an aware value is converted to UTC first."""
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo is not None else value


def latest_relevant_analysis(db: Session, product_id: int) -> FreshnessAnalysis | None:
    """Newest check for the product that is unlinked, or linked to an ACTIVE batch of the same product.

    A check whose batch belongs to another product (inconsistent data) is never used.
    """
    query = (select(FreshnessAnalysis)
             .outerjoin(StockBatch, FreshnessAnalysis.batch_id == StockBatch.id)
             .where(FreshnessAnalysis.product_id == product_id,
                    or_(FreshnessAnalysis.batch_id.is_(None),
                        and_(StockBatch.status == "active", StockBatch.product_id == product_id)))
             .order_by(FreshnessAnalysis.created_at.desc(), FreshnessAnalysis.id.desc())
             .limit(1))
    return db.scalars(query).first()


def recommend_for_product(db: Session, product_id: int, now: datetime | None = None) -> dict:
    settings = get_settings()
    now = now or utc_now()
    product = db.get(Product, product_id)

    if product is None:
        raise ServiceError(404, f"Product {product_id} does not exist.")

    warnings: list[str] = []
    missing: list[str] = ["stock_cover"]

    batches = list(db.scalars(select(StockBatch).where(StockBatch.product_id == product.id,
                                                       StockBatch.status == "active")))
    stock = sum((b.quantity_remaining for b in batches), Decimal(0))
    batch_costs = [b.unit_cost for b in batches if b.quantity_remaining > 0 and b.unit_cost is not None]

    # Cost: the highest known cost (product purchase price or any in-stock batch's unit cost), so the
    # minimum margin protects every batch on the shelf.
    cost_options = [("product purchase price", product.purchase_price)] if product.purchase_price > 0 else []
    cost_options += [("stock batch unit cost", c) for c in batch_costs if c > 0]
    cost_source, cost = max(cost_options, key=lambda o: o[1]) if cost_options else (None, None)

    selling = product.selling_price if product.selling_price > PRICE_NOT_SET else None
    if selling is None:
        missing.append("selling_price")
        warnings.append("The product's selling price is not set; set it in product settings first.")
    if cost is None:
        missing.append("purchase_cost")
        warnings.append("The purchase cost is not set (product purchase price and batch unit costs are empty), "
                        "so the minimum price cannot be protected and no price is suggested.")
    if not product.is_active:
        warnings.append("This product is inactive.")
    if not batches or stock <= 0:
        warnings.append("No stock on hand in active batches.")

    is_fresh = product_type(product) == "fresh"
    analysis = latest_relevant_analysis(db, product.id) if is_fresh else None
    stale = False
    if not is_fresh:
        missing.append("freshness_analysis")
        warnings.append("Freshness-based pricing applies to fresh produce only; packaged goods need "
                        "expiry-based pricing, which is not built yet.")
    elif analysis is None:
        missing.append("freshness_analysis")
        warnings.append("No freshness check is saved for this product; run a Freshness Check first. "
                        "No score is assumed.")
    else:
        limit_h = settings.pricing_max_freshness_age_hours
        if analysis.created_at is None:  # cannot happen for a saved row (NOT NULL); never assume it is recent
            stale = True
            warnings.append("The latest freshness check has no timestamp, so its age is unknown. A new "
                            "freshness check is required before a price can be suggested.")
        else:
            age = _naive_utc(now) - _naive_utc(analysis.created_at)
            if age < timedelta(0):
                # Dated in the future: a clock problem. No cut-off is defined (D-48), so it is still used,
                # but flagged so a person can check it.
                warnings.append("The latest freshness check is dated in the future; check the server clock. "
                                "It is treated as just taken.")
            if age > timedelta(hours=limit_h):  # exactly at the limit is still accepted
                stale = True
                warnings.append(f"The latest freshness check is {age.total_seconds() / 3600:.1f} hours old "
                                f"(limit {limit_h} h), so its score is not used. A new freshness check is "
                                "required before a price can be suggested.")
        if stale:
            missing.append("freshness_analysis_stale")
    # A stale check is reported for diagnosis (id, time, model) but its score is not treated as current.
    scored = None if stale else analysis

    result = {
        "product_id": product.id, "product_name": product.name, "unit": product.unit,
        "product_type": product_type(product),
        "current_selling_price": _money(selling), "base_price": _money(selling),
        "purchase_cost": _money(cost), "cost_source": cost_source,
        "min_margin_pct": _pct(settings.pricing_min_margin_pct),
        "minimum_price": None if cost is None else _money(minimum_price(cost, settings.pricing_min_margin_pct)),
        "stock_quantity": float(stock.quantize(Decimal("0.001"))), "active_batches": len(batches),
        "freshness_score": None if scored is None else _pct(scored.freshness_score),
        "freshness_condition": None if scored is None else DISPLAY_NAMES.get(scored.predicted_condition,
                                                                             scored.predicted_condition),
        "freshness_analysis_id": None if analysis is None else analysis.id,
        "freshness_checked_at": None if analysis is None else analysis.created_at,
        "model_version": None if analysis is None else analysis.model_version,
        "stock_cover_days": None, "stock_cover_applied": False,
        "action": "insufficient_data", "band_discount_pct": None, "discount_pct": None,
        "recommended_price": None, "price_change": None, "limited_by_minimum_margin": False,
        "requires_approval": False,
        "applied": False, "reasons": [], "reason": "", "warnings": warnings, "missing": missing,
    }
    # Review precedence (D-51): a usable (not stale) score below the review threshold is flagged for a
    # person even when the price or cost is missing; it is never hidden as insufficient_data. The threshold
    # comes from the rules (freshness_discount returns None below it), not from a copy here.
    if scored is not None and (selling is None or cost is None):
        try:
            needs_review = freshness_discount(scored.freshness_score) is None
        except PricingInputError as exc:
            raise ServiceError(422, f"Cannot suggest a price: {exc}") from None
        if needs_review:
            not_set = [m.replace("_", " ") for m in missing if m in ("selling_price", "purchase_cost")]
            warnings.append(ADVISORY_NOTE)
            result.update({
                "action": "review_stock", "requires_approval": True,
                "reasons": [*review_reasons(scored.freshness_score),
                            "No price is suggested; also not set: " + ", ".join(not_set) + "."],
            })
            result["reason"] = " ".join(result["reasons"])
            return result

    if selling is None or cost is None or scored is None:
        result["reasons"] = ["Not enough information for a price suggestion: " + ", ".join(
            m.replace("_", " ") for m in missing if m != "stock_cover") + "."]
        result["reason"] = result["reasons"][0]
        return result

    try:
        rec = recommend_price(scored.freshness_score, selling, cost, settings.pricing_min_margin_pct,
                              stock_cover_days=None)
    except PricingInputError as exc:
        raise ServiceError(422, f"Cannot suggest a price: {exc}") from None
    warnings.append(STOCK_COVER_NOTE)
    warnings.append(ADVISORY_NOTE)
    result.update({
        "action": rec.action, "minimum_price": _money(rec.minimum_price),
        "band_discount_pct": _pct(rec.band_discount_pct), "discount_pct": _pct(rec.discount_pct),
        "recommended_price": _money(rec.recommended_price), "price_change": _money(rec.price_change),
        "limited_by_minimum_margin": rec.limited_by_minimum_margin,
        "stock_cover_applied": rec.stock_cover_applied, "requires_approval": rec.requires_approval,
        "reasons": list(rec.reasons), "reason": rec.reason,
    })
    return result
