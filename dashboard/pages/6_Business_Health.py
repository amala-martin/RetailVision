"""Business Health page — Overall risk assessment, drivers, history, and action tips."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

import api_client
import components
import config

st.set_page_config(
    page_title="Business Health — RetailVision",
    page_icon="🩺",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()

st.title("Business Health")

health = api_client.get_business_health()
if not health:
    st.info("Business health summary is currently unavailable.")
    st.stop()

label = health.get("label", "Unknown")
prob = float(health.get("probability", 0.0))
prob_pct = int(round(prob * 100))

norm = label.strip().lower()
if norm == "healthy":
    tone = "good"
    fg, bg = config.COLORS["good"], config.COLORS["good_bg"]
elif norm == "at risk":
    tone = "warning"
    fg, bg = config.COLORS["warning"], config.COLORS["warning_bg"]
else:
    tone = "critical"
    fg, bg = config.COLORS["critical"], config.COLORS["critical_bg"]

# Big status card
st.markdown(
    f"""
    <div style="background:{bg}; border:2px solid {fg}; border-radius:12px; padding:22px 24px; margin-bottom:16px;">
        <div style="font-size:0.95rem; color:{fg}; font-weight:600; text-transform:uppercase;">
            Predicted Business Status
        </div>
        <div style="font-size:2.2rem; font-weight:800; color:{fg}; margin:4px 0;">
            {label}
        </div>
        <div style="font-size:1rem; color:#1B2A1E;">
            Model confidence: <strong>{prob_pct}%</strong>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Top contributing factors horizontal bar chart
st.subheader("Top Contributing Factors")
factors = health.get("top_factors", [])
if factors:
    df_fac = pd.DataFrame(factors).sort_values("impact", ascending=True)
    df_fac["Direction"] = df_fac["impact"].apply(lambda v: "Positive" if v >= 0 else "Negative")
    fig = px.bar(
        df_fac,
        x="impact",
        y="feature",
        orientation="h",
        color="Direction",
        color_discrete_map={
            "Positive": config.COLORS["good"],
            "Negative": config.COLORS["critical"],
        },
        labels={"impact": "Impact on Health Score", "feature": "Factor"},
    )
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=15, b=10))
    st.plotly_chart(fig, use_container_width=True)
else:
    st.caption("No factor breakdown available.")

# Month-by-month history strip
st.subheader("Month-by-Month Health History")
history = health.get("history", [])
if history:
    cols = st.columns(len(history))
    for col, entry in zip(cols, history):
        m_label = entry.get("label", "Unknown")
        m_norm = m_label.strip().lower()
        m_tone = "good" if m_norm == "healthy" else ("warning" if m_norm == "at risk" else "critical")
        with col:
            with st.container(border=True):
                st.caption(entry.get("month", "—"))
                components.render_status_badge(m_label, tone=m_tone)
else:
    st.caption("No monthly history available.")

# Rule-based plain-language tips from top factors (no LLM)
st.divider()
st.subheader("Recommended Actions")


def _generate_tips(top_factors: list[dict]) -> list[str]:
    tips: list[str] = []
    # Prioritize negative-impact factors first
    sorted_factors = sorted(top_factors, key=lambda f: float(f.get("impact", 0.0)))
    for item in sorted_factors:
        feat = str(item.get("feature", "")).lower()
        impact = float(item.get("impact", 0.0))
        if impact >= 0:
            continue
        if "wastage" in feat or "spoilage" in feat:
            tips.append(
                "Cut produce wastage by checking Freshness Check each morning and applying early 25% markdowns on Near-expiry items."
            )
        elif "expiry" in feat:
            tips.append(
                "Move packaged batches expiring within 7 days to the front shelf and apply clearance discounts before they expire."
            )
        elif "expense" in feat or "rent" in feat or "wage" in feat:
            tips.append(
                "Review monthly overheads in the Expenses tab and trim non-essential 'other' costs to protect net margin."
            )
        elif "stock" in feat or "turnover" in feat:
            tips.append(
                "Reorder fast-moving items early using the 7-day demand forecast to avoid stockouts on weekends."
            )
        if len(tips) >= 3:
            break

    if not tips:
        tips = [
            "Keep logging daily sales and freshness checks so demand forecasts stay accurate.",
            "Continue clearing near-expiry produce early to preserve gross margin.",
        ]
    return tips[:3]


for tip in _generate_tips(factors):
    st.info(tip)
