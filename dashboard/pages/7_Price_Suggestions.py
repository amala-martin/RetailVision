"""Price Suggestions page — read-only view of GET /api/v1/pricing/{product_id} for every product.

All figures come from the backend (pricing/rules.py, D-48); this page calculates nothing and has no
approve/apply action. Every proposed change is marked as needing a person's approval.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

import api_client
import components
import config
import pricing_view

st.set_page_config(
    page_title="Price Suggestions — RetailVision",
    page_icon="🏷️",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()


def _highlight(row: pd.Series) -> list[str]:
    if row["Approval"] == "Needs approval":
        return ["background-color: #FEF3C7; color: #92400E;"] * len(row)
    if row["Suggestion"] == "Could not load":
        return ["background-color: #FFEBEE; color: #C62828;"] * len(row)
    return [""] * len(row)


def _column_config() -> dict:
    """Short headers with tooltips and fixed widths; ID and Product stay pinned when the table scrolls."""
    return {column: st.column_config.Column(header, width=width, help=help_text,
                                            pinned=column in ("ID", "Product"))
            for column, header, width, help_text in pricing_view.TABLE_COLUMNS}


def _render_detail(product: dict, pricing: dict | None) -> None:
    title = f"{product.get('name', '')} (ID {product['id']}) — {pricing_view.action_label(pricing)}"
    with st.expander(title, expanded=False):
        if not pricing:
            st.error("The price suggestion for this product could not be loaded (see the message above). "
                     "No price is shown.")
            return
        left, right = st.columns([1, 1])
        with left:
            components.render_price_card(pricing, unit=pricing.get("unit", ""))
            if pricing.get("requires_approval"):
                components.render_status_badge("Human approval required — not applied", tone="warning")
            else:
                components.render_status_badge(pricing_view.approval_label(pricing), tone="")
        with right:
            st.markdown(
                f"- **Product type:** {str(pricing.get('product_type') or product.get('type') or '—').capitalize()}\n"
                f"- **Current selling price:** {pricing_view.money(pricing.get('current_selling_price'))}\n"
                f"- **Purchase cost:** {pricing_view.money(pricing.get('purchase_cost'))}"
                + (f" ({pricing['cost_source']})" if pricing.get("cost_source") else "") + "\n"
                f"- **Minimum price:** {pricing_view.money(pricing.get('minimum_price'))} "
                f"(cost + {pricing_view.percent(pricing.get('min_margin_pct'))} minimum margin)\n"
                f"- **Stock (active batches):** {pricing_view.stock_text(pricing)}\n"
                f"- **Freshness:** {pricing_view.freshness_text(pricing)}\n"
                f"- **Freshness checked:** {pricing_view.checked_at_text(pricing)}"
                + (f" (check #{pricing['freshness_analysis_id']}, model {pricing.get('model_version') or '—'})"
                   if pricing.get("freshness_analysis_id") else "") + "\n"
                f"- **Freshness band discount:** {pricing_view.percent(pricing.get('band_discount_pct'))}; "
                f"**actual discount:** {pricing_view.discount_text(pricing)}"
                + (" (limited by the minimum price)" if pricing.get("limited_by_minimum_margin") else "") + "\n"
                f"- **Price change:** {pricing_view.price_change_text(pricing)}"
            )
        if pricing.get("reasons"):
            st.markdown("**Why:**\n" + "\n".join(f"- {r}" for r in pricing["reasons"]))
        missing = pricing_view.missing_items(pricing)
        if missing:
            st.warning("**Missing information:**\n" + "\n".join(f"- {m}" for m in missing))
        for warning in pricing.get("warnings") or []:
            st.caption(f"⚠️ {warning}")


def render_pricing_page() -> None:
    st.title("Price Suggestions")
    st.caption("Suggested selling prices for fresh produce, from each product's latest freshness check, its "
               "purchase cost and the minimum margin. Discount bands: score ≥80 keep price, 60–79 10% off, "
               "40–59 25% off, 20–39 40% off, below 20 human review.")
    st.info(pricing_view.READ_ONLY_NOTE)

    if config.USE_MOCK:
        st.info(pricing_view.DEMO_NOTE)
        return

    products = api_client.get_products()
    if not products:
        if api_client.get_backend_status().get("state") in ("connected", "degraded"):
            st.info("No products in the catalogue yet. Add products first; there is nothing to price.")
        # Otherwise the connection error is already shown above; no empty-state message that could mislead.
        return

    with st.spinner("Loading price suggestions…"):
        results = {int(p["id"]): api_client.get_pricing(int(p["id"])) for p in products}

    counts = pricing_view.summary_counts(list(results.values()))
    cols = st.columns(4)
    tones = {"Needs approval": "warning", "Human review needed": "critical"}
    for col, label in zip(cols, ("Needs approval", "Keep current price", "Human review needed", "Not enough data")):
        with col:
            components.render_kpi_card(label, str(counts[label]), tone=tones.get(label))
    st.caption(f"Counts of products by suggestion ({len(products)} products). No price totals are shown because "
               "many products may still lack prices, costs or freshness checks.")
    if counts["Could not load"]:
        st.error(f"{counts['Could not load']} product(s) could not be loaded; they show no price.")

    f1, f2, f3 = st.columns([2, 1, 1])
    with f1:
        search = st.text_input("Search product (name or ID)", key="pricing_search")
    with f2:
        product_type = st.selectbox("Product type", ["All", "Fresh", "Packaged"], key="pricing_type")
    with f3:
        status = st.selectbox("Suggestion", list(pricing_view.STATUS_FILTERS), key="pricing_status")

    shown = [p for p in products if pricing_view.matches(p, results[int(p["id"])], search, product_type, status)]
    if not shown:
        st.info("No products match these filters.")
        return

    table = pd.DataFrame([pricing_view.table_row(p, results[int(p["id"])]) for p in shown],
                         columns=list(pricing_view.TABLE_ORDER))
    st.subheader("Suggestions")
    st.dataframe(table.style.apply(_highlight, axis=1), width="stretch", hide_index=True,
                 column_order=pricing_view.TABLE_ORDER, column_config=_column_config())
    st.caption("“—” means the value is not available. " + pricing_view.MISSING_LABELS["stock_cover"] + ", so the "
               "extra overstock discount is never applied. " + pricing_view.SCORE_NOTE)

    st.subheader("Details")
    for product in shown:
        _render_detail(product, results[int(product["id"])])


render_pricing_page()
