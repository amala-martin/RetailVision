"""Turns `GET /pricing/{product_id}` responses into what the Price Suggestions page shows.

Pure functions with no Streamlit import, so they can be unit-tested. No pricing is calculated
here: every price, discount and score comes from the API (`pricing/rules.py` on the backend).
Missing values are shown as missing, never filled in.

Read-only: nothing here (or on the page) changes a price, stock or batch.
"""

from __future__ import annotations

from typing import Any

import time_display

ACTION_LABELS = {
    "discount": "Discount proposed",
    "raise_to_minimum": "Raise to minimum price",
    "keep_price": "Keep current price",
    "review_stock": "Human review needed",
    "insufficient_data": "Not enough data",
}
# Badge tones used by components.render_status_badge.
ACTION_TONES = {
    "discount": "warning",
    "raise_to_minimum": "warning",
    "keep_price": "good",
    "review_stock": "critical",
    "insufficient_data": "",
}
MISSING_LABELS = {
    "selling_price": "Selling price is not set (0.00)",
    "purchase_cost": "Purchase cost is not set (product purchase price and batch unit costs are empty)",
    "freshness_analysis": "No usable freshness check for this product",
    "freshness_analysis_stale": "The latest freshness check is too old; check the produce again",
    "stock_cover": "Stock cover (days of stock) is unknown: no sales history yet",
}
STATUS_FILTERS = {
    "All": None,
    "Needs approval": lambda r: bool(r.get("requires_approval")),
    "Discount proposed": lambda r: r.get("action") == "discount",
    "Raise to minimum price": lambda r: r.get("action") == "raise_to_minimum",
    "Keep current price": lambda r: r.get("action") == "keep_price",
    "Human review needed": lambda r: r.get("action") == "review_stock",
    "Not enough data": lambda r: r.get("action") == "insufficient_data",
    "Could not load": lambda r: r.get("action") is None,
}
NOT_SET = "—"
READ_ONLY_NOTE = (
    "Suggestions only. This page never changes a price, stock or batch. Every proposed change needs a "
    "person's approval; to change a price, edit it yourself in Inventory → Product settings."
)
SCORE_NOTE = ("Freshness scores are an experimental heuristic from a model with about 50% held-out accuracy; "
              "treat suggestions as advice.")
DEMO_NOTE = ("Price suggestions come from the backend's pricing rules and saved freshness checks, so they are "
             "only available in live mode. Demo mode shows no sample suggestions.")


def action_label(pricing: dict[str, Any] | None) -> str:
    if not pricing:
        return "Could not load"
    return ACTION_LABELS.get(pricing.get("action"), str(pricing.get("action") or "Unknown"))


def approval_label(pricing: dict[str, Any] | None) -> str:
    """Approval indicator only: there is no approve/apply action in this version."""
    if not pricing:
        return NOT_SET
    if pricing.get("requires_approval"):
        return "Needs approval"
    if pricing.get("action") == "keep_price":
        return "No change proposed"
    return "Nothing to approve"


def money(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return NOT_SET
    try:
        return f"₹{float(value):,.2f}"
    except (TypeError, ValueError):
        return NOT_SET


def percent(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return NOT_SET
    try:
        return f"{float(value):g}%"
    except (TypeError, ValueError):
        return NOT_SET


def discount_text(pricing: dict[str, Any]) -> str:
    """Discount %, never "0%" for a real discount: a reduction under 0.05% rounds to 0.0, so it shows "<0.1%"."""
    pct = pricing.get("discount_pct")
    if pricing.get("action") == "discount" and pct is not None and not isinstance(pct, bool):
        try:
            if float(pct) < 0.1:
                return "<0.1%"
        except (TypeError, ValueError):
            return NOT_SET
    return percent(pct)


def price_change_text(pricing: dict[str, Any]) -> str:
    """Suggested minus current price in rupees, from the API's `price_change`."""
    change = pricing.get("price_change")
    if change is None or isinstance(change, bool):
        return NOT_SET
    try:
        value = float(change)
    except (TypeError, ValueError):
        return NOT_SET
    if value < 0:
        return f"{money(-value)} lower"
    return f"{money(value)} higher" if value > 0 else "no change"


def stock_text(pricing: dict[str, Any], short: bool = False) -> str:
    """Stock in active batches. `short` is the table form; the details show the full wording."""
    qty, batches = pricing.get("stock_quantity"), pricing.get("active_batches")
    if qty is None:
        return NOT_SET
    unit = pricing.get("unit") or ""
    text = f"{float(qty):g} {unit}".strip()
    if batches:
        return text
    return "No batch" if short else f"{text} (no active batches)"


def freshness_text(pricing: dict[str, Any], short: bool = False) -> str:
    if "freshness_analysis_stale" in (pricing.get("missing") or []):
        return "Too old (not used)"
    score, condition = pricing.get("freshness_score"), pricing.get("freshness_condition")
    if score is None:
        if pricing.get("product_type") == "packaged":
            return "N/A (packaged)" if short else "Not applicable (packaged goods)"
        return "Not checked"
    return f"{float(score):g}/100" + (f" · {condition}" if condition else "")


def checked_at_text(pricing: dict[str, Any], short: bool = False) -> str:
    """Time of the freshness check in the display time zone; `short` drops the seconds (table form)."""
    parsed = time_display.parse_api_datetime(pricing.get("freshness_checked_at"))
    if parsed is None:
        return NOT_SET
    if short:
        return time_display.to_display(parsed).strftime("%d %b %Y %H:%M")
    return time_display.format_local_time(parsed)


def missing_items(pricing: dict[str, Any], include_stock_cover: bool = False) -> list[str]:
    """Plain-language list of missing inputs. Stock cover is always missing, so it is hidden by default."""
    return [MISSING_LABELS.get(m, m.replace("_", " ")) for m in (pricing.get("missing") or [])
            if include_stock_cover or m != "stock_cover"]


# Table columns, decision first: (column, header, width in px, tooltip). The widths add up to 1,010 px, which
# fits the ~1,028 px table width of a 1,500 px window with the sidebar open (checked in headless Chrome);
# narrower windows scroll sideways with ID and Product pinned. Product type is not a column: the Freshness
# column says "N/A (packaged)" for packaged goods, the type filter selects by it, and the details show it.
TABLE_COLUMNS: tuple[tuple[str, str, int, str], ...] = (
    ("ID", "ID", 40, "Product id"),
    ("Product", "Product", 100, "Product name"),
    ("Suggestion", "Suggestion", 150, "What the pricing rules suggest (see Details for the reasons)"),
    ("Suggested price", "Suggested", 75, "Suggested selling price; — when no price is suggested"),
    ("Discount", "Off", 45, "Discount off the current price after the minimum-price limit"),
    ("Approval", "Approval", 130, "Every proposed change needs a person's approval; nothing is applied here"),
    ("Current price", "Price now", 75, "Current selling price; — when not set (0.00)"),
    ("Purchase cost", "Cost", 65, "Highest known cost: product purchase price or an in-stock batch's unit cost"),
    ("Freshness", "Freshness", 130, "Latest usable freshness check (experimental score / condition)"),
    ("Checked", "Checked", 120, "Time of the latest freshness check (shown even when it is too old to use)"),
    ("Stock", "Stock", 80, "Remaining quantity in active batches"),
)
TABLE_ORDER = tuple(column for column, *_ in TABLE_COLUMNS)


def table_row(product: dict[str, Any], pricing: dict[str, Any] | None) -> dict[str, Any]:
    """One table row (keys = TABLE_ORDER). When the suggestion could not be loaded, nothing but the
    product's id and name is shown."""
    if not pricing:
        row = dict.fromkeys(TABLE_ORDER, NOT_SET)
        row.update({"ID": int(product["id"]), "Product": product.get("name", ""), "Suggestion": "Could not load"})
        return row
    return {
        "ID": int(product["id"]),
        "Product": product.get("name", ""),
        "Suggestion": action_label(pricing),
        "Suggested price": money(pricing.get("recommended_price")),
        "Discount": discount_text(pricing),
        "Approval": approval_label(pricing),
        "Current price": money(pricing.get("current_selling_price")),
        "Purchase cost": money(pricing.get("purchase_cost")),
        "Freshness": freshness_text(pricing, short=True),
        "Checked": checked_at_text(pricing, short=True),
        "Stock": stock_text(pricing, short=True),
    }


def summary_counts(results: list[dict[str, Any] | None]) -> dict[str, int]:
    """Counts by outcome. Counts only; no price totals or averages (most inputs may be missing)."""
    loaded = [r for r in results if r]
    return {
        "Needs approval": sum(1 for r in loaded if r.get("requires_approval")),
        "Keep current price": sum(1 for r in loaded if r.get("action") == "keep_price"),
        "Human review needed": sum(1 for r in loaded if r.get("action") == "review_stock"),
        "Not enough data": sum(1 for r in loaded if r.get("action") == "insufficient_data"),
        "Could not load": len(results) - len(loaded),
    }


def matches(product: dict[str, Any], pricing: dict[str, Any] | None, search: str, product_type: str,
            status: str) -> bool:
    """Search by name or ID, product type (All/Fresh/Packaged) and suggestion status."""
    term = search.strip().lower()
    if term and term not in str(product.get("name", "")).lower() and term != str(product.get("id")):
        return False
    if product_type != "All" and str(product.get("type", "")).lower() != product_type.lower():
        return False
    test = STATUS_FILTERS.get(status)
    if test is None:
        return True
    return test(pricing or {"action": None})
