"""Expenses page — Monthly expense entry, category breakdown, and % of revenue."""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.express as px
import streamlit as st

import api_client
import components
import config

st.set_page_config(
    page_title="Expenses — RetailVision",
    page_icon="💸",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()

st.title("Monthly Expenses")
st.write("Track shop overheads and monitor expenses as a share of monthly revenue.")

# Add expense form
st.subheader("Add Expense")
with st.form("add_expense_form"):
    c1, c2, c3 = st.columns(3)
    with c1:
        exp_month = st.text_input("Month (YYYY-MM)", value=date.today().strftime("%Y-%m"))
    with c2:
        exp_category = st.selectbox("Category", ["rent", "wages", "other"])
    with c3:
        exp_amount = st.number_input("Amount (₹)", min_value=1.0, value=1500.0, step=100.0)
    submitted = st.form_submit_button("Save expense", type="primary", use_container_width=True)

if submitted:
    clean_month = exp_month.strip()
    if len(clean_month) != 7 or clean_month[4] != "-":
        st.error("Please enter month in YYYY-MM format (e.g. 2026-11).")
    else:
        res = api_client.add_expense(clean_month, exp_category, float(exp_amount))
        if res:
            st.success(
                f"Saved {exp_category} expense of {components.format_inr(exp_amount)} for {clean_month}."
            )
            st.rerun()

st.divider()

expenses = api_client.get_expenses()
if not expenses:
    st.info("No expense records available.")
else:
    df_exp = pd.DataFrame(expenses)
    df_exp["category_label"] = df_exp["category"].str.capitalize()

    # Stacked bar chart by category per month
    st.subheader("Monthly Expenses by Category")
    df_grouped = (
        df_exp.groupby(["month", "category_label"], as_index=False)["amount"]
        .sum()
        .sort_values("month")
    )
    fig_stack = px.bar(
        df_grouped,
        x="month",
        y="amount",
        color="category_label",
        barmode="stack",
        color_discrete_map={
            "Rent": config.COLORS["primary"],
            "Wages": config.COLORS["warning"],
            "Other": "#607D8B",
        },
        labels={"month": "Month", "amount": "Amount (₹)", "category_label": "Category"},
    )
    fig_stack.update_layout(height=340, margin=dict(l=10, r=10, t=15, b=10), yaxis_tickprefix="₹")
    st.plotly_chart(fig_stack, use_container_width=True)

    # Expenses as % of revenue by month
    st.subheader("Expenses as % of Monthly Revenue")
    min_month = df_exp["month"].min()
    max_month = df_exp["month"].max()
    date_from = f"{min_month}-01"
    date_to = f"{max_month}-31"
    analytics = api_client.get_sales_analytics(date_from, date_to)

    daily_rev = (analytics or {}).get("daily_revenue", [])
    if daily_rev:
        df_rev = pd.DataFrame(daily_rev)
        df_rev["month"] = df_rev["date"].str.slice(0, 7)
        monthly_rev = df_rev.groupby("month", as_index=False)["revenue"].sum()
        monthly_exp = df_exp.groupby("month", as_index=False)["amount"].sum()

        merged = pd.merge(monthly_exp, monthly_rev, on="month", how="inner").sort_values("month")
        merged["pct_of_revenue"] = merged.apply(
            lambda r: round((r["amount"] / r["revenue"]) * 100, 1) if r["revenue"] > 0 else 0.0,
            axis=1,
        )

        if not merged.empty:
            fig_pct = px.bar(
                merged,
                x="month",
                y="pct_of_revenue",
                text="pct_of_revenue",
                labels={"month": "Month", "pct_of_revenue": "Expenses (% of Revenue)"},
            )
            fig_pct.update_traces(
                marker_color=config.COLORS["warning"],
                texttemplate="%{text:.1f}%",
                textposition="outside",
            )
            fig_pct.update_layout(
                height=320,
                margin=dict(l=10, r=10, t=25, b=10),
                yaxis_ticksuffix="%",
            )
            st.plotly_chart(fig_pct, use_container_width=True)
        else:
            st.info("No overlapping revenue data for the recorded expense months.")
    else:
        st.info("Revenue data unavailable to compute expense-to-revenue percentage.")
