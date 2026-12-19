"""Reusable UI components, formatting helpers, and auth gate for RetailVision."""

from __future__ import annotations

import math
from datetime import date, datetime
from html import escape
from typing import Any

import plotly.graph_objects as go
import streamlit as st

import config
import time_display


def format_inr(amount: float | int | None, decimals: int = 0) -> str:
    """Format a number in Indian numbering style with Rupee symbol (e.g. ₹1,24,500)."""
    if amount is None:
        return "—"
    neg = amount < 0
    val = abs(float(amount))
    formatted = f"{val:.{decimals}f}"
    if "." in formatted:
        whole, frac = formatted.split(".", 1)
        frac_part = f".{frac}"
    else:
        whole, frac_part = formatted, ""

    # Indian grouping: last 3 digits, then groups of 2
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        whole_grouped = ",".join(groups) + "," + last3
    else:
        whole_grouped = whole

    sign = "-" if neg else ""
    return f"{sign}₹{whole_grouped}{frac_part}"


def format_date(value: str | date | datetime | None) -> str:
    """Format an ISO date/datetime string as DD MMM YYYY (e.g. 30 Nov 2026).

    Timestamps with a time-zone marker (the API sends UTC, e.g. "2026-12-12T20:00:00Z") are first
    converted to the display time zone, so the shown day is the shop's day. Plain dates (expiry,
    received) and naive local values (demo data) are shown as they are.
    """
    if not value:
        return "—"
    if isinstance(value, datetime):
        return (time_display.to_display(value) if value.tzinfo else value).strftime("%d %b %Y")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    raw = str(value).strip()
    if len(raw) > 10:
        parsed = None
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            pass
        if parsed is not None and parsed.tzinfo is not None:
            return time_display.to_display(parsed).strftime("%d %b %Y")
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw[:19], fmt).strftime("%d %b %Y")
        except ValueError:
            continue
    return raw


def inject_mobile_css() -> None:
    """Apply clean light card styling and phone-friendly single-column stacking."""
    st.markdown(
        f"""
        <style>
        .rv-kpi-card {{
            background: {config.COLORS['card_bg']};
            border: 1px solid {config.COLORS['border']};
            border-radius: 10px;
            padding: 14px 16px;
            margin-bottom: 10px;
        }}
        .rv-kpi-label {{
            font-size: 0.84rem;
            color: {config.COLORS['muted']};
            margin-bottom: 4px;
            font-weight: 500;
        }}
        .rv-kpi-value {{
            font-size: 1.55rem;
            font-weight: 700;
            line-height: 1.2;
        }}
        .rv-badge {{
            display: inline-block;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 0.85rem;
            font-weight: 600;
        }}
        .rv-price-card {{
            background: {config.COLORS['card_bg']};
            border: 1px solid {config.COLORS['border']};
            border-left: 5px solid {config.COLORS['primary']};
            border-radius: 10px;
            padding: 14px 18px;
            margin: 10px 0;
        }}
        .rv-old-price {{
            text-decoration: line-through;
            color: {config.COLORS['muted']};
            font-size: 1.05rem;
            margin-right: 10px;
        }}
        .rv-new-price {{
            color: {config.COLORS['primary']};
            font-size: 1.6rem;
            font-weight: 700;
            margin-right: 10px;
        }}
        @media (max-width: 768px) {{
            [data-testid="stHorizontalBlock"] {{
                flex-direction: column !important;
            }}
            [data-testid="column"] {{
                width: 100% !important;
                flex: 1 1 100% !important;
            }}
            .rv-kpi-value {{
                font-size: 1.35rem;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _tone_colors(tone: str) -> tuple[str, str]:
    mapping = {
        "good": (config.COLORS["good"], config.COLORS["good_bg"]),
        "warning": (config.COLORS["warning"], config.COLORS["warning_bg"]),
        "critical": (config.COLORS["critical"], config.COLORS["critical_bg"]),
        "expired": (config.COLORS["expired"], config.COLORS["expired_bg"]),
    }
    return mapping.get(tone, (config.COLORS["muted"], "#F1F3F2"))


def render_kpi_card(label: str, value: str, tone: str | None = None) -> None:
    """Render a reusable KPI metric card."""
    text_color = _tone_colors(tone)[0] if tone else "#1B2A1E"
    st.markdown(
        f"""
        <div class="rv-kpi-card">
            <div class="rv-kpi-label">{escape(label)}</div>
            <div class="rv-kpi-value" style="color: {text_color};">{escape(value)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_badge(label: str, tone: str = "good") -> None:
    """Render a colored status badge pill."""
    fg, bg = _tone_colors(tone)
    st.markdown(
        f'<span class="rv-badge" style="color:{fg}; background:{bg};">{escape(label)}</span>',
        unsafe_allow_html=True,
    )


def freshness_tone(freshness_class: str) -> str:
    """Map freshness class name to standard status tone."""
    normalized = (freshness_class or "").strip().lower()
    if normalized == "fresh":
        return "good"
    if normalized in ("near-expiry", "near_expiry", "semi-fresh", "mild"):
        return "warning"
    return "critical"


def render_freshness_gauge(score: int | float) -> None:
    """Render a 0-100 Plotly gauge chart for produce freshness."""
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=float(score),
            number={"suffix": " / 100"},
            title={"text": "Freshness Score"},
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": "#1B2A1E"},
                "steps": [
                    {"range": [0, 40], "color": "#FFCDD2"},
                    {"range": [40, 75], "color": "#FDE68A"},
                    {"range": [75, 100], "color": "#C8E6C9"},
                ],
                "threshold": {
                    "line": {"color": config.COLORS["primary"], "width": 3},
                    "thickness": 0.75,
                    "value": float(score),
                },
            },
        )
    )
    fig.update_layout(height=250, margin=dict(l=20, r=20, t=45, b=10))
    st.plotly_chart(fig, use_container_width=True)


def _card_number(value: Any) -> float | None:
    """A finite number from an API/mock value, or None (null, missing, bool or non-numeric)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


NO_SUGGESTION_TITLES = {
    "review_stock": "Needs human review",
    "insufficient_data": "Not enough data",
}


def render_price_card(pricing: dict[str, Any], unit: str = "") -> None:
    """Render the reusable price recommendation card.

    Accepts the mock card fields and the live `/pricing/{id}` response. When there is no recommended price
    (`insufficient_data`, `review_stock`, or a null/missing value) it says so instead of showing a price or
    discount; nothing is invented.
    """
    base_price = _card_number(pricing.get("base_price"))
    rec_price = _card_number(pricing.get("recommended_price"))
    disc_pct = _card_number(pricing.get("discount_pct"))
    action = pricing.get("action")
    reason = str(pricing.get("reason") or "")
    unit_suffix = f" / {escape(unit)}" if unit else ""
    muted = config.COLORS["muted"]

    if rec_price is None or action in NO_SUGGESTION_TITLES:
        title = NO_SUGGESTION_TITLES.get(action, "No price suggestion")
        fg, bg = _tone_colors("critical" if action == "review_stock" else "")
        current = (f'<div style="font-size:0.9rem; color:{muted};">Current price: '
                   f'{format_inr(base_price, 2)}{unit_suffix}</div>' if base_price is not None else "")
        st.markdown(
            f"""
            <div class="rv-price-card">
                <div style="font-size:0.85rem; color:{muted}; font-weight:600;">Recommended Selling Price</div>
                <div style="margin: 6px 0;">
                    <span class="rv-badge" style="color:{fg}; background:{bg};">{escape(title)}</span>
                </div>
                <div style="font-size:0.92rem; color:#1B2A1E;">No price suggestion is available.
                    {escape(reason)}</div>
                {current}
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    # Live results carry `action` and `price_change` (rupees); demo/mock results only `discount_pct`.
    change = _card_number(pricing.get("price_change"))
    if action is None:
        discounted = disc_pct is not None and disc_pct > 0
    else:
        discounted = action == "discount"
    old_html = (
        f'<span class="rv-old-price">{format_inr(base_price, 2)}{unit_suffix}</span>'
        if discounted and base_price is not None
        else ""
    )
    if discounted:
        fg, bg = _tone_colors("warning")
        if disc_pct is not None and disc_pct >= 0.1:
            badge = f"{disc_pct:g}% OFF"
        elif change is not None and change < 0:  # a real reduction too small for 0.1% (e.g. ₹0.01)
            badge = f"{format_inr(abs(change), 2)} OFF (<0.1%)"
        else:
            badge = "Discount"
    elif action == "raise_to_minimum":
        fg, bg = _tone_colors("warning")
        badge = "Below minimum price"
    elif action == "keep_price" or (action is None and disc_pct == 0):
        fg, bg = _tone_colors("good")
        badge = "Regular Price"
    else:  # discount unknown: show no badge rather than guess one
        fg, bg, badge = "", "", ""
    disc_badge = f'<span class="rv-badge" style="color:{fg}; background:{bg};">{badge}</span>' if badge else ""
    approval = (f'<div style="font-size:0.85rem; color:{muted};">Suggestion only: a person must approve '
                f'this change; no price has been changed.</div>' if pricing.get("requires_approval") else "")

    st.markdown(
        f"""
        <div class="rv-price-card">
            <div style="font-size:0.85rem; color:{muted}; font-weight:600;">
                Recommended Selling Price
            </div>
            <div style="margin: 6px 0;">
                {old_html}
                <span class="rv-new-price">{format_inr(rec_price, 2)}{unit_suffix}</span>
                {disc_badge}
            </div>
            <div style="font-size:0.92rem; color:#1B2A1E;">{escape(reason)}</div>
            {approval}
        </div>
        """,
        unsafe_allow_html=True,
    )


DEMO_BANNER_TEXT = (
    "**DEMO DATA — not your shop's records.** Every figure on this page (sales, forecasts, stock, "
    "expenses, business health, RFID tags, freshness results) is built-in sample data, and nothing you "
    "enter is saved. To see real data, restart the dashboard without `RETAILVISION_USE_MOCK=true`."
)
DEMO_SIDEBAR_TEXT = "DEMO MODE — sample data only"
LIVE_SCOPE_NOTE = (
    "Connected to the backend: **Freshness Check**, **Inventory** (products, stock batches), "
    "the packaged batch list, and **Price Suggestions** (read-only). "
    "Sales, forecasts, expenses, business health, alerts, expiry scanning and RFID have no "
    "backend yet, so those sections stay empty here; sample figures are never shown in live mode."
)


def render_connection_status() -> None:
    """Live mode: show whether the backend answers its health check (sidebar)."""
    import api_client  # local import: api_client is not needed by the other helpers here

    status = api_client.get_backend_status()
    st.markdown(f"**Live data** · `{config.API_BASE_URL}`")
    if status["state"] == "connected":
        st.success(status["message"])
    elif status["state"] == "degraded":
        st.warning(status["message"])
    else:
        st.error(f"{status['message']} Pages will show errors and no data until it is running.")


def render_mode_banner() -> None:
    """Demo mode: an unmissable warning at the top of every page (shown before and after login)."""
    if config.USE_MOCK:
        st.warning(DEMO_BANNER_TEXT, icon="⚠️")


def render_sidebar() -> None:
    """Render branding, data-mode status and session controls; in demo mode also the page banner."""
    render_mode_banner()
    with st.sidebar:
        st.markdown(
            f"<h2 style='color:{config.COLORS['primary']}; margin-bottom:2px;'>RetailVision</h2>",
            unsafe_allow_html=True,
        )
        st.caption("AI Store Assistant for Grocery MSMEs")
        if config.USE_MOCK:
            st.warning(DEMO_SIDEBAR_TEXT)
        else:
            render_connection_status()
            st.caption(LIVE_SCOPE_NOTE)
        if not config.MOCK_SETTING_RECOGNISED:
            st.warning(
                f"`{config.MOCK_ENV_VAR}` has an unrecognised value, so live mode is used. "
                "Use `true` for demo data or leave it unset."
            )

        if st.session_state.get("logged_in"):
            user = st.session_state.get("username", "staff")
            st.write(f"Signed in as **{user}**")
            if st.button("Log out", use_container_width=True):
                st.session_state["logged_in"] = False
                st.session_state.pop("username", None)
                st.rerun()


def render_login_gate() -> bool:
    """Show login form if user is not signed in. Returns True when authenticated."""
    if st.session_state.get("logged_in"):
        return True

    st.title("RetailVision — Shop Login")
    st.write("Sign in to manage produce freshness, inventory, and sales.")

    with st.form("login_form"):
        username = st.text_input("Username", placeholder="owner or staff")
        password = st.text_input("Password", type="password", placeholder="Enter password")
        submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)

    if submitted:
        expected = config.LOGIN_CREDENTIALS.get(username.strip())
        if expected and password == expected:
            st.session_state["logged_in"] = True
            st.session_state["username"] = username.strip()
            st.rerun()
        else:
            st.error("Invalid username or password.")

    with st.expander("Demo credentials"):
        st.write("`owner` / `retail123` or `staff` / `shop123`")

    return False