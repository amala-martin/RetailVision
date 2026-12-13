"""RetailVision Dashboard — Entry point, Login, and Store Overview."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

import api_client
import components
import config

st.set_page_config(
    page_title="RetailVision — Overview",
    page_icon="🛒",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()


def _health_tone(label: str) -> str:
    norm = (label or "").strip().lower()
    if norm == "healthy":
        return "good"
    if norm == "at risk":
        return "warning"
    return "critical"


@st.fragment(run_every=config.AUTO_REFRESH_SECONDS)
def render_overview() -> None:
    """Render live overview KPIs, 30-day revenue trend, and open alerts."""
    st.title("Store Overview")
    st.caption(
        f"Today: {components.format_date(date.today())} · Auto-refreshes every {config.AUTO_REFRESH_SECONDS}s"
    )

    if not config.USE_MOCK:
        status = api_client.get_backend_status()
        if status["state"] in ("unreachable", "error"):
            # Show one clear message instead of a page of zeros that would look like real figures.
            st.error(
                f"{status['message']} The overview needs the RetailVision API: start it with "
                "`uvicorn backend.main:app` and this page will refresh automatically."
            )
            return

    today = date.today()
    thirty_days_ago = today - timedelta(days=29)

    analytics = api_client.get_sales_analytics(thirty_days_ago.isoformat(), today.isoformat())
    inventory = api_client.get_inventory()
    batches = api_client.get_batches()
    alerts = api_client.get_alerts()
    health = api_client.get_business_health()

    # Compute KPI metrics safely even if an API call returned empty/None
    today_iso = today.isoformat()
    today_revenue = 0.0
    daily_rows = (analytics or {}).get("daily_revenue", [])
    for row in daily_rows:
        if row.get("date") == today_iso:
            today_revenue = float(row.get("revenue", 0.0))
            break
    revenue_text = components.format_inr(today_revenue) if analytics else "Not available"

    in_stock_count = sum(1 for item in inventory if int(item.get("quantity", 0)) > 0)
    fresh_near_expiry = sum(
        1
        for item in inventory
        if item.get("type") == "fresh"
        and item.get("last_freshness_class") in ("Near-expiry", "Spoiled")
    )
    packaged_expiring_week = sum(
        1
        for b in batches
        if b.get("days_left") is not None and 0 <= int(b["days_left"]) <= 7
    )
    open_alerts = [a for a in alerts or [] if not a.get("resolved")]

    health_label = (health or {}).get("label", "Unavailable")
    health_tone = _health_tone(health_label) if health else None

    # KPI grid (2 rows of 3 cards for clean desktop & mobile reading)
    col1, col2, col3 = st.columns(3)
    with col1:
        components.render_kpi_card("Today's Revenue", revenue_text)
    with col2:
        components.render_kpi_card("Products in Stock", str(in_stock_count))
    with col3:
        components.render_kpi_card(
            "Fresh Items Near Expiry",
            str(fresh_near_expiry),
            tone="warning" if fresh_near_expiry > 0 else "good",
        )

    col4, col5, col6 = st.columns(3)
    with col4:
        components.render_kpi_card(
            "Packaged Expiring This Week",
            str(packaged_expiring_week),
            tone="warning" if packaged_expiring_week > 0 else "good",
        )
    with col5:
        components.render_kpi_card(
            "Open Alerts",
            str(len(open_alerts)) if alerts is not None else "Not available",
            tone=None if alerts is None else ("critical" if open_alerts else "good"),
        )
    with col6:
        components.render_kpi_card("Business Health", health_label, tone=health_tone)

    st.divider()

    # Revenue last 30 days + Open alerts
    left, right = st.columns([3, 2])

    with left:
        st.subheader("Revenue — Last 30 Days")
        if analytics is None:
            st.info("Sales data is not available yet.")
        elif daily_rows:
            df_rev = pd.DataFrame(daily_rows)
            df_rev["date_label"] = df_rev["date"].apply(components.format_date)
            fig = px.line(
                df_rev,
                x="date",
                y="revenue",
                markers=True,
                labels={"date": "Date", "revenue": "Revenue (₹)"},
            )
            fig.update_traces(line_color=config.COLORS["primary"], line_width=2.5)
            fig.update_layout(
                height=340,
                margin=dict(l=10, r=10, t=15, b=10),
                yaxis_tickprefix="₹",
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No sales data available for the last 30 days.")

    with right:
        st.subheader("Open Alerts")
        if alerts is None:
            st.info("Alerts are not available yet.")
        elif not open_alerts:
            st.success("All caught up! No open alerts.")
        else:
            for alert in open_alerts:
                alert_type = str(alert.get("type", "alert")).upper()
                tone = "critical" if alert_type in ("EXPIRY", "SPOILAGE", "HEALTH") else "warning"
                with st.container(border=True):
                    top_a, top_b = st.columns([3, 1])
                    with top_a:
                        components.render_status_badge(
                            f"{alert_type} · {alert.get('product_name', '')}", tone=tone
                        )
                    with top_b:
                        st.caption(components.format_date(alert.get("created_at")))
                    st.write(alert.get("message", ""))
                    if st.button(
                        "Mark resolved",
                        key=f"resolve_alert_{alert['id']}",
                        use_container_width=True,
                    ):
                        if api_client.resolve_alert(alert["id"]) is not None:
                            st.rerun()


render_overview()
