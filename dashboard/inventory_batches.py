"""Live-mode stock batch management for the Inventory page.

Every change is an explicit user action (receive stock, stock count, discard, product settings);
nothing is changed automatically. Alerts are computed by the backend from batch dates.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

import api_client
import components

EXPIRING_WITHIN_DAYS = 3


def _fmt(q) -> str:
    return f"{float(q or 0):g}"


def _alert_lines(alerts: list[dict]) -> list[str]:
    return [f"**{a['product_name']}** — batch `{a['batch_code']}`, {_fmt(a['quantity_remaining'])} {a['unit']}: "
            f"{a['reason']}" for a in alerts]


def _render_summary(summary: dict) -> None:
    units = ", ".join(f"{_fmt(v)} {u}" for u, v in summary["stock_by_unit"].items()) or "0"
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        components.render_kpi_card("Stock on hand", units)
    with c2:
        components.render_kpi_card("Products in stock", f"{summary['products_in_stock']} / {summary['products_tracked']}")
    with c3:
        components.render_kpi_card(f"Expiring ≤ {summary['expiring_within_days']} days",
                                   str(len(summary["expiring_soon"])), tone="warning" if summary["expiring_soon"] else None)
    with c4:
        components.render_kpi_card("Expired batches", str(len(summary["expired"])),
                                   tone="critical" if summary["expired"] else None)

    for title, alerts, show in (("Expired — remove or discard", summary["expired"], st.error),
                                ("Expiring soon", summary["expiring_soon"], st.warning),
                                ("Freshness check needs attention", summary["freshness_attention"], st.warning)):
        if alerts:
            show(f"**{title}**\n\n" + "\n".join(f"- {line}" for line in _alert_lines(alerts)))
    if summary["low_stock"]:
        st.warning("**Low stock:** " + ", ".join(
            f"{r['name']} ({_fmt(r['quantity'])} {r['unit']}, reorder at {_fmt(r['reorder_point'])})"
            for r in summary["low_stock"]))
    for note in summary["notes"]:
        st.caption(note)


def _batch_table(batches: list[dict]) -> None:
    if not batches:
        st.info("No active stock batches. Receive stock below.")
        return
    rows = []
    for b in batches:
        fresh = b.get("latest_freshness")
        expiry = "—"
        if b.get("expiry_date"):
            expiry = components.format_date(b["expiry_date"]) + (" (est.)" if b.get("expiry_source") == "estimated" else "")
        rows.append({
            "Batch": b["batch_code"], "Product": b["product_name"],
            "Remaining": f"{_fmt(b['quantity_remaining'])} / {_fmt(b['quantity_received'])} {b['unit']}",
            "Received": components.format_date(b["received_date"]), "Expiry": expiry,
            "Days left": "—" if b.get("days_left") is None else str(int(b["days_left"])),
            "Expiry status": b["expiry_status"].replace("_", " "),
            "Latest freshness check": (f"{fresh['display_condition']} ({fresh['freshness_score']:.0f}, experimental)"
                                       if fresh else "not checked"),
            "Supplier": b.get("supplier") or "—",
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)


def _receive_form(products: list[dict]) -> None:
    with st.expander("Receive stock (new batch)", expanded=False):
        if not products:
            st.caption("No products in the catalogue.")
            return
        by_label = {f"{p['name']} ({p['unit']}, {p['type']})": p for p in products}
        with st.form("receive_batch", clear_on_submit=True):
            product = by_label[st.selectbox("Product", list(by_label))]
            quantity = st.number_input("Quantity received", min_value=0.0, step=0.5, format="%.3f")
            received = st.date_input("Received on", value=date.today(), max_value=date.today())
            has_expiry = st.checkbox("I know the expiry date (printed or agreed with supplier)")
            expiry = st.date_input("Expiry date", value=date.today(), min_value=received)
            supplier = st.text_input("Supplier (optional)", max_chars=120)
            unit_cost = st.number_input("Cost per unit (optional, 0 = not recorded)", min_value=0.0, step=1.0)
            notes = st.text_input("Notes (optional)", max_chars=255)
            st.caption("Without an expiry date, fresh produce gets an ESTIMATED expiry only if the product has a "
                       "default shelf life set (Product settings). Packaged goods need the printed date.")
            if st.form_submit_button("Save batch", type="primary"):
                if quantity <= 0:
                    st.error("Enter a quantity greater than 0.")
                    return
                result = api_client.receive_batch({
                    "product_id": product["id"], "quantity_received": round(quantity, 3),
                    "received_date": received.isoformat(),
                    "expiry_date": expiry.isoformat() if has_expiry else None,
                    "supplier": supplier.strip() or None, "unit_cost": unit_cost or None,
                    "notes": notes.strip() or None,
                })
                if result:
                    st.success(f"Saved batch {result['batch_code']} ({_fmt(result['quantity_received'])} {result['unit']}).")


def _adjust_form(batches: list[dict]) -> None:
    with st.expander("Stock count or discard a batch", expanded=False):
        if not batches:
            st.caption("No active batches.")
            return
        by_label = {f"{b['batch_code']} — {b['product_name']} ({_fmt(b['quantity_remaining'])} {b['unit']} left)": b
                    for b in batches}
        with st.form("adjust_batch"):
            batch = by_label[st.selectbox("Batch", list(by_label))]
            action = st.radio("Action", ["Set remaining quantity (after counting)", "Discard batch (spoiled/removed)"])
            remaining = st.number_input("Remaining quantity", min_value=0.0, step=0.5, format="%.3f")
            notes = st.text_input("Reason / notes", max_chars=255)
            if st.form_submit_button("Apply"):
                if action.startswith("Set"):
                    changes = {"quantity_remaining": round(remaining, 3)}
                else:
                    changes = {"status": "discarded"}
                if notes.strip():
                    changes["notes"] = notes.strip()
                result = api_client.update_batch(batch["id"], changes)
                if result:
                    st.success(f"Batch {result['batch_code']}: {_fmt(result['quantity_remaining'])} {result['unit']} "
                               f"remaining, status {result['status']}.")


def _product_settings(products: list[dict]) -> None:
    with st.expander("Product settings (prices, reorder point, shelf life)", expanded=False):
        if not products:
            return
        by_label = {p["name"]: p for p in products}
        product = by_label[st.selectbox("Product", list(by_label), key="settings_product")]
        if product["purchase_price"] == 0 and product["selling_price"] == 0:
            st.caption("Prices are 0.00 = not set yet.")
        with st.form("product_settings"):
            purchase = st.number_input("Purchase price per unit", min_value=0.0, value=float(product["purchase_price"]))
            selling = st.number_input("Selling price per unit", min_value=0.0, value=float(product["selling_price"]))
            sku = st.text_input("SKU (optional)", value=product.get("sku") or "", max_chars=40)
            reorder = st.number_input("Reorder point (0 = no low-stock alert)", min_value=0.0,
                                      value=float(product.get("reorder_point") or 0))
            shelf = st.number_input("Default shelf life in days after receipt (0 = unknown)", min_value=0, max_value=3650,
                                    value=int(product.get("default_shelf_life_days") or 0))
            st.caption("Shelf life is your own storage assumption; it only estimates expiry for batches "
                       "received without a known date.")
            if st.form_submit_button("Save settings"):
                result = api_client.update_product(product["id"], {
                    "purchase_price": round(purchase, 2), "selling_price": round(selling, 2),
                    "sku": sku.strip() or None, "reorder_point": round(reorder, 3) or None,
                    "default_shelf_life_days": int(shelf) or None,
                })
                if result:
                    st.success(f"Saved settings for {result['name']}.")


def render_batch_management() -> None:
    st.divider()
    st.header("Stock Batches")
    summary = api_client.get_inventory_summary(EXPIRING_WITHIN_DAYS)
    if summary:
        _render_summary(summary)
    batches = api_client.get_batches()
    _batch_table(batches)
    products = api_client.get_products()
    _receive_form(products)
    _adjust_form(batches)
    _product_settings(products)
