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


def _derive_condition_and_status(item: dict) -> tuple[str, str]:
    """Compute human-readable condition string and action status."""
    qty = int(item.get("quantity", 0))
    reorder = int(item.get("reorder_point", 0))
    item_type = item.get("type", "")

    if item_type == "fresh":
        f_class = item.get("last_freshness_class") or "Unknown"
        score = item.get("last_freshness_score")
        condition = f"{f_class} ({score}/100)" if score is not None else f_class
        if f_class == "Spoiled":
            return condition, "Expired"
        if f_class == "Near-expiry":
            return condition, "Near expiry"
    else:
        days_left = item.get("nearest_expiry_days")
        if days_left is None:
            condition = "No batches"
        elif int(days_left) < 0:
            condition = f"Expired ({abs(int(days_left))}d ago)"
            return condition, "Expired"
        else:
            condition = f"{int(days_left)} days to expiry"
            if int(days_left) <= 7:
                return condition, "Near expiry"

    if qty <= reorder:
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
                    "Quantity": int(row.get("quantity", 0)),
                    "Reorder Point": int(row.get("reorder_point", 0)),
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
            if status in ("Low stock", "Near expiry"):
                return ["background-color: #FEF3C7; color: #92400E; font-weight: 600;"] * len(row)
            return [""] * len(row)

        st.subheader("Current Stock")
        st.dataframe(df_inv.style.apply(_highlight_status_rows, axis=1), use_container_width=True, hide_index=True)

        # Inline quantity editing
        st.subheader("Inline Quantity Edit")
        st.caption("Edit quantities directly in the table below and click Save changes.")
        edited_df = st.data_editor(
            df_inv[["ID", "Product", "Type", "Quantity", "Reorder Point", "Status"]],
            disabled=["ID", "Product", "Type", "Reorder Point", "Status"],
            use_container_width=True,
            hide_index=True,
            key="inventory_editor",
        )
        if st.button("Save quantity changes", type="primary"):
            updates = 0
            for idx, ed_row in edited_df.iterrows():
                orig_qty = int(df_inv.loc[idx, "Quantity"])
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
    reorder_items = api_client.get_reorder()
    if not reorder_items:
        st.success("All items are above their reorder points.")
    else:
        for item in reorder_items:
            with st.container(border=True):
                c1, c2 = st.columns([3, 1])
                with c1:
                    st.write(
                        f"**{item['name']}** — Current stock: **{item['quantity']}** "
                        f"(Reorder point: {item['reorder_point']})"
                    )
                with c2:
                    components.render_status_badge("Restock needed", tone="warning")

    # Optional RFID tag registration
    with st.expander("Register RFID tag"):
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
