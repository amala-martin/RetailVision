"""Sales & Forecast page — Revenue analytics, product demand forecast, and sales entry."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import api_client
import components
import config

st.set_page_config(
    page_title="Sales & Forecast — RetailVision",
    page_icon="📈",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()

st.title("Sales & Demand Forecast")

today = date.today()
default_start = today - timedelta(days=29)

date_range = st.date_input(
    "Select date range",
    value=(default_start, today),
    max_value=today,
)

if isinstance(date_range, tuple) and len(date_range) == 2:
    start_dt, end_dt = date_range
else:
    start_dt, end_dt = default_start, today

analytics = api_client.get_sales_analytics(start_dt.isoformat(), end_dt.isoformat())

if analytics:
    daily_rev = analytics.get("daily_revenue", [])
    total_rev = sum(float(r.get("revenue", 0.0)) for r in daily_rev)
    wastage_pct = analytics.get("wastage_pct", 0.0)

    k1, k2 = st.columns(2)
    with k1:
        components.render_kpi_card("Period Revenue", components.format_inr(total_rev))
    with k2:
        components.render_kpi_card(
            "Wastage %",
            f"{float(wastage_pct):.1f}%",
            tone="warning" if float(wastage_pct) > 5.0 else "good",
        )

    st.subheader("Daily Revenue Trend")
    if daily_rev:
        df_rev = pd.DataFrame(daily_rev)
        fig_rev = px.line(
            df_rev,
            x="date",
            y="revenue",
            markers=True,
            labels={"date": "Date", "revenue": "Revenue (₹)"},
        )
        fig_rev.update_traces(line_color=config.COLORS["primary"], line_width=2.5)
        fig_rev.update_layout(height=320, margin=dict(l=10, r=10, t=15, b=10), yaxis_tickprefix="₹")
        st.plotly_chart(fig_rev, use_container_width=True)
    else:
        st.info("No sales recorded in this date range.")

    top_col, slow_col = st.columns(2)
    with top_col:
        st.subheader("Top 5 Products")
        top_list = analytics.get("top_products", [])[:5]
        if top_list:
            df_top = pd.DataFrame(top_list).sort_values("revenue", ascending=True)
            fig_top = px.bar(
                df_top,
                x="revenue",
                y="name",
                orientation="h",
                text="qty",
                labels={"revenue": "Revenue (₹)", "name": "Product", "qty": "Qty"},
            )
            fig_top.update_traces(marker_color=config.COLORS["good"])
            fig_top.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10), xaxis_tickprefix="₹")
            st.plotly_chart(fig_top, use_container_width=True)
        else:
            st.caption("No product sales data.")

    with slow_col:
        st.subheader("Slowest 5 Products")
        slow_list = analytics.get("slow_products", [])[:5]
        if slow_list:
            df_slow = pd.DataFrame(slow_list).sort_values("revenue", ascending=False)
            fig_slow = px.bar(
                df_slow,
                x="revenue",
                y="name",
                orientation="h",
                text="qty",
                labels={"revenue": "Revenue (₹)", "name": "Product", "qty": "Qty"},
            )
            fig_slow.update_traces(marker_color=config.COLORS["warning"])
            fig_slow.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10), xaxis_tickprefix="₹")
            st.plotly_chart(fig_slow, use_container_width=True)
        else:
            st.caption("No product sales data.")

st.divider()
st.subheader("7-Day Demand Forecast")

products = api_client.get_products()
if products:
    prod_map = {f"{p['name']} ({p['unit']})": p for p in products}
    chosen_label = st.selectbox("Select product to forecast", list(prod_map.keys()))
    chosen_prod = prod_map[chosen_label]

    forecast_data = api_client.get_forecast(chosen_prod["id"], days=7)
    if forecast_data:
        hist = forecast_data.get("history", [])
        f_xgb = forecast_data.get("forecast", [])
        f_base = forecast_data.get("baseline", [])

        fig_f = go.Figure()
        if hist:
            fig_f.add_trace(
                go.Scatter(
                    x=[h["date"] for h in hist],
                    y=[h["qty"] for h in hist],
                    mode="lines+markers",
                    name="History (Actual)",
                    line=dict(color=config.COLORS["primary"], width=2.5),
                )
            )
        if f_xgb:
            # Connect last historical point cleanly to forecast start
            bridge_x = ([hist[-1]["date"]] if hist else []) + [x["date"] for x in f_xgb]
            bridge_y = ([hist[-1]["qty"]] if hist else []) + [x["qty"] for x in f_xgb]
            fig_f.add_trace(
                go.Scatter(
                    x=bridge_x,
                    y=bridge_y,
                    mode="lines+markers",
                    name="XGBoost Forecast",
                    line=dict(color="#1565C0", width=2.5, dash="dash"),
                )
            )
        if f_base:
            bridge_bx = ([hist[-1]["date"]] if hist else []) + [x["date"] for x in f_base]
            bridge_by = ([hist[-1]["qty"]] if hist else []) + [x["qty"] for x in f_base]
            fig_f.add_trace(
                go.Scatter(
                    x=bridge_bx,
                    y=bridge_by,
                    mode="lines",
                    name="Moving-Avg Baseline",
                    line=dict(color=config.COLORS["warning"], width=2, dash="dot"),
                )
            )

        fig_f.update_layout(
            height=340,
            margin=dict(l=10, r=10, t=20, b=10),
            xaxis_title="Date",
            yaxis_title=f"Quantity ({chosen_prod['unit']})",
        )
        st.plotly_chart(fig_f, use_container_width=True)

        mae1, mae2 = st.columns(2)
        with mae1:
            components.render_kpi_card("XGBoost MAE", f"{forecast_data.get('mae_xgb', 0):.2f} units", tone="good")
        with mae2:
            components.render_kpi_card("Baseline MAE", f"{forecast_data.get('mae_baseline', 0):.2f} units")

st.divider()
st.subheader("Record Sale or Upload CSV")

add_col, csv_col = st.columns(2)
with add_col:
    st.markdown("**Add Single Sale**")
    if not products:
        st.caption("Product list unavailable.")
    else:
        with st.form("add_sale_form"):
            sale_prod_label = st.selectbox("Product", list(prod_map.keys()), key="sale_prod_select")
            sel_p = prod_map[sale_prod_label]
            sale_qty = st.number_input("Quantity", min_value=1, value=2, step=1)
            sale_price = st.number_input(
                "Unit Price (₹)", min_value=1.0, step=1.0,
                # live products carry selling_price; demo products carry base_price
                value=max(1.0, float(sel_p.get("selling_price") or sel_p.get("base_price") or 1.0)),
            )
            sale_disc = st.number_input("Discount (%)", min_value=0.0, max_value=90.0, value=0.0, step=5.0)
            submitted_sale = st.form_submit_button("Add sale", type="primary", use_container_width=True)

        if submitted_sale:
            rec = api_client.record_sale(
                product_id=sel_p["id"],
                qty=int(sale_qty),
                unit_price=float(sale_price),
                discount_pct=float(sale_disc),
            )
            if rec:
                st.success(
                    f"Recorded sale: {sale_qty} × {sel_p['name']} ({components.format_inr(rec['revenue'], 2)})."
                )
                st.rerun()

with csv_col:
    st.markdown("**Bulk Upload Sales CSV**")
    template_df = pd.DataFrame(
        [
            {"product_id": 1, "qty": 5, "unit_price": 40.0, "discount_pct": 0},
            {"product_id": 4, "qty": 10, "unit_price": 20.0, "discount_pct": 10},
        ]
    )
    st.download_button(
        "Download CSV Template",
        data=template_df.to_csv(index=False).encode("utf-8"),
        file_name="retailvision_sales_template.csv",
        mime="text/csv",
    )
    csv_file = st.file_uploader("Upload filled sales CSV", type=["csv"], key="sales_csv")
    if csv_file is not None:
        df_csv = pd.read_csv(csv_file)
        st.dataframe(df_csv.head(5), use_container_width=True, hide_index=True)
        if st.button("Import CSV Sales", type="primary"):
            imported = api_client.upload_sales_csv(df_csv)
            if imported > 0:
                st.success(f"Imported {imported} sales rows.")
                st.rerun()
