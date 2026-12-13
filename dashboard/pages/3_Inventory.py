"""Inventory page — Stock levels, inline quantity edits, restock list, and RFID pairing."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import api_client
import components
import config

st.set_page_config(
    page_title="Inventory — RetailVision",
    page_icon="📋",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()


def _qty(value) -> str:
    """Quantities can be decimal (e.g. 12.5 kg); show without trailing zeros."""
    return f"{float(value or 0):g}"


def _derive_condition_and_status(item: dict) -> tuple[str, str]:
    """Compute human-readable condition string and action status."""
    qty = float(item.get("quantity", 0) or 0)
    reorder = float(item.get("reorder_point", 0) or 0)
    item_type = item.get("type", "")
    days_left = item.get("nearest_expiry_days")

    if item_type == "fresh":
        f_class = item.get("last_freshness_class") or "Not checked"
        score = item.get("last_freshness_score")
        condition = f"{f_class} ({score:.0f}/100)" if score is not None else f_class
        if days_left is not None:
            condition += f", {'expired' if int(days_left) < 0 else f'{int(days_left)}d to expiry'}"
        if days_left is not None and int(days_left) < 0:
            return condition, "Expired"
        if f_class in ("Spoiled", "Rotten"):   # demo label / model label; model output, check by eye
            return condition, "Check quality"
        if f_class in ("Near-expiry", "Semi-Fresh") or (days_left is not None and int(days_left) <= 2):
            return condition, "Near expiry"
    else:
        if days_left is None:
            condition = "No batches"
        elif int(days_left) < 0:
            condition = f"Expired ({abs(int(days_left))}d ago)"
            return condition, "Expired"
        else:
            condition = f"{int(days_left)} days to expiry"
            if int(days_left) <= 7:
                return condition, "Near expiry"

    if item.get("reorder_point_set", True) and qty <= reorder:
        return condition, "Low stock"
    return condition, "OK"


@st.fragment(run_every=config.AUTO_REFRESH_SECONDS)
def render_inventory_page() -> None:
    """Render live inventory table, inline edits, restock list, and RFID registration."""
    st.title("Inventory Management")
    st.caption(f"Auto-refreshes every {config.AUTO_REFRESH_SECONDS}s")

    type_filter = st.radio("Filter by product type", ["All", "Fresh", "Packaged"], horizontal=True)

    inventory = api_client.get_inventory()
    if not inventory:
        st.info("No inventory records available.")
    else:
        filtered = [
            row
            for row in inventory
            if type_filter == "All" or row.get("type", "").lower() == type_filter.lower()
        ]

        rows_data = []
        for row in filtered:
            condition, status = _derive_condition_and_status(row)
            rows_data.append(
                {
                    "ID": int(row["product_id"]),
                    "Product": row["name"],
                    "Type": row["type"].capitalize(),
                    "Quantity": _qty(row.get("quantity", 0)) + (f" {row['unit']}" if row.get("unit") else ""),
                    "Reorder Point": _qty(row.get("reorder_point", 0)) if row.get("reorder_point_set", True) else "not set",
                    "Condition": condition,
                    "Status": status,
                    "Source": row.get("source", "manual"),
                    "Updated": components.format_date(row.get("updated_at")),
                }
            )

        df_inv = pd.DataFrame(rows_data)

        def _highlight_status_rows(row: pd.Series) -> list[str]:
            status = row["Status"]
            if status == "Expired":
                return ["background-color: #FFEBEE; color: #C62828; font-weight: 600;"] * len(row)
            if status in ("Low stock", "Near expiry", "Check quality"):
                return ["background-color: #FEF3C7; color: #92400E; font-weight: 600;"] * len(row)
            return [""] * len(row)

        st.subheader("Current Stock")
        st.dataframe(df_inv.style.apply(_highlight_status_rows, axis=1), use_container_width=True, hide_index=True)

        if not config.USE_MOCK:
            st.caption("Stock = remaining quantity of active batches. Change it per batch below "
                       "(receive stock, stock count, discard).")
            return_early = True
        else:
            return_early = False
    if inventory and not return_early:
        # Inline quantity editing (demo mode: one total per product)
        st.subheader("Inline Quantity Edit")
        st.caption("Edit quantities directly in the table below and click Save changes.")
        edited_df = st.data_editor(
            df_inv[["ID", "Product", "Type", "Quantity", "Reorder Point", "Status"]].assign(
                Quantity=lambda d: d["Quantity"].map(lambda q: int(float(str(q).split()[0])))),
            disabled=["ID", "Product", "Type", "Reorder Point", "Status"],
            use_container_width=True,
            hide_index=True,
            key="inventory_editor",
        )
        if st.button("Save quantity changes", type="primary"):
            updates = 0
            for idx, ed_row in edited_df.iterrows():
                orig_qty = int(float(str(df_inv.loc[idx, "Quantity"]).split()[0]))
                new_qty = int(ed_row["Quantity"])
                if new_qty != orig_qty:
                    res = api_client.update_inventory(int(ed_row["ID"]), new_qty)
                    if res is not None:
                        updates += 1
            if updates > 0:
                st.success(f"Updated stock quantity for {updates} product(s).")
                st.rerun()
            else:
                st.info("No quantity changes detected.")

    st.divider()

    # Needs restock section from /reorder
    st.subheader("Needs Restock")
    if not config.USE_MOCK:
        st.caption("Products at or below their reorder point. Products without a reorder point are not checked.")
    reorder_items = api_client.get_reorder()
    if reorder_items is None:
        pass  # the error is already shown; do not claim everything is stocked
    elif not reorder_items:
        st.success("All items are above their reorder points.")
    else:
        for item in reorder_items:
            with st.container(border=True):
                c1, c2 = st.columns([3, 1])
                with c1:
                    st.write(
                        f"**{item['name']}** — Current stock: **{_qty(item['quantity'])} {item.get('unit', '')}** "
                        f"(Reorder point: {_qty(item['reorder_point'])})"
                    )
                with c2:
                    components.render_status_badge("Restock needed", tone="warning")

    # Optional RFID tag registration
    with st.expander("Register RFID tag"):
        if not config.USE_MOCK:
            st.caption("RFID hardware is not connected yet (planned ESP32 + RFID reader); nothing to register.")
        unregistered = api_client.get_unregistered_rfid()
        products = api_client.get_products()
        if not unregistered:
            st.caption("No unregistered RFID tags detected.")
        elif not products:
            st.caption("Product catalogue unavailable for tag pairing.")
        else:
            prod_map = {f"{p['name']} ({p['type']})": p["id"] for p in products}
            for tag in unregistered:
                uid = tag["uid"]
                t1, t2, t3 = st.columns([2, 2, 1])
                with t1:
                    st.write(f"**UID:** `{uid}`")
                    st.caption(f"First seen: {components.format_date(tag.get('first_seen'))}")
                with t2:
                    chosen_prod = st.selectbox(
                        "Assign product",
                        list(prod_map.keys()),
                        key=f"rfid_prod_{uid}",
                        label_visibility="collapsed",
                    )
                with t3:
                    if st.button("Save", key=f"rfid_save_{uid}", use_container_width=True):
                        if api_client.register_rfid(uid, prod_map[chosen_prod]) is not None:
                            st.success(f"Registered tag {uid} to {chosen_prod}.")
                            st.rerun()


render_inventory_page()
if not config.USE_MOCK:
    from inventory_batches import render_batch_management

    render_batch_management()
else:
    st.divider()
    st.info("Stock batches, expiry alerts and receiving stock are available in live mode (with the backend).")
