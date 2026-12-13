"""Packaged Expiry page — OCR expiry scanning, manual fallback, and batch tracking."""

from __future__ import annotations

import re
from datetime import date, timedelta
from html import escape

import pandas as pd
import streamlit as st

import api_client
import components

st.set_page_config(
    page_title="Packaged Expiry — RetailVision",
    page_icon="📦",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()

st.title("Packaged Expiry Scanner")
st.write("Scan packaged items to extract expiry dates, verify low-confidence scans, and track batches.")

products = api_client.get_products()
packaged_products = [p for p in products if p.get("type") == "packaged"]
prod_by_id = {p["id"]: p for p in packaged_products}


def _highlight_ocr_dates(text: str) -> str:
    """Highlight date-like substrings inside OCR text using safe HTML."""
    safe = escape(text or "")
    pattern = r"(\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4}\b)"
    return re.sub(pattern, r'<span class="rv-highlight-date">\1</span>', safe)


def _compute_price_from_days(base_price: float, days_left: int | None) -> dict:
    """Derive recommended price card fields when date is manually entered/corrected."""
    if days_left is None:
        return {
            "base_price": base_price,
            "recommended_price": base_price,
            "discount_pct": 0,
            "reason": "Enter expiry date to calculate discount.",
        }
    if days_left < 0:
        disc = 50
        reason = "Packet is past expiry date — remove from active shelf immediately."
    elif days_left < 3:
        disc = 35
        reason = f"Expires in {days_left} day(s); 35% clearance discount recommended."
    elif days_left <= 14:
        disc = 15
        reason = f"Expires in {days_left} days; 15% markdown helps clear stock on time."
    else:
        disc = 0
        reason = f"{days_left} days remaining; sell at full MRP."
    return {
        "base_price": base_price,
        "recommended_price": round(base_price * (1 - disc / 100.0), 2),
        "discount_pct": disc,
        "reason": reason,
    }


tab_upload, tab_camera = st.tabs(["Upload Image", "Use Camera"])
with tab_upload:
    uploaded_file = st.file_uploader(
        "Choose a packet photo", type=["jpg", "jpeg", "png", "webp"], key="expiry_upload"
    )
with tab_camera:
    camera_file = st.camera_input("Take a photo of the expiry label", key="expiry_camera")

active_file = camera_file if camera_file is not None else uploaded_file

if st.button("Scan", type="primary", disabled=(active_file is None)):
    if active_file is not None:
        img_bytes = active_file.getvalue()
        filename = getattr(active_file, "name", "packet.jpg") or "packet.jpg"
        with st.spinner("Reading barcode and expiry date..."):
            scan_res = api_client.scan_expiry(img_bytes, filename)
        if scan_res:
            st.session_state["last_scan_result"] = scan_res
            st.session_state["last_scan_image"] = img_bytes

scan = st.session_state.get("last_scan_result")
if scan:
    st.divider()
    col_photo, col_details = st.columns([1, 2])

    with col_photo:
        if st.session_state.get("last_scan_image"):
            st.image(st.session_state["last_scan_image"], caption="Scanned Packet", use_container_width=True)

    with col_details:
        det_pid = scan.get("product_id")
        det_name = scan.get("product_name", "Unknown")
        barcode = scan.get("barcode") or "—"
        ocr_conf = float(scan.get("ocr_confidence", 0.0))
        raw_expiry = scan.get("expiry_date")

        st.subheader(f"{det_name}")
        st.caption(f"Barcode: `{barcode}` · OCR Confidence: **{int(round(ocr_conf * 100))}%**")

        st.markdown("**Extracted OCR Text**")
        st.markdown(
            f'<div class="rv-ocr-box">{_highlight_ocr_dates(scan.get("ocr_text", ""))}</div>',
            unsafe_allow_html=True,
        )

        needs_manual = (raw_expiry is None) or (ocr_conf < 0.6)
        if needs_manual:
            st.warning(
                "Low OCR confidence or missing expiry date detected. "
                "Please verify or enter the expiry date below before saving."
            )
            default_dt = (
                date.fromisoformat(raw_expiry)
                if raw_expiry
                else date.today() + timedelta(days=7)
            )
            chosen_date = st.date_input(
                "Verify / Enter Expiry Date",
                value=default_dt,
                key=f"manual_exp_{det_pid}_{ocr_conf}",
            )
            final_expiry_iso = chosen_date.isoformat()
            final_days_left = (chosen_date - date.today()).days
            entered_by = "manual"
        else:
            final_expiry_iso = raw_expiry
            final_days_left = int(scan.get("days_left", (date.fromisoformat(raw_expiry) - date.today()).days))
            entered_by = "ocr"

        badge_text, badge_tone = components.expiry_badge_info(final_days_left)
        info_col1, info_col2 = st.columns(2)
        with info_col1:
            st.write(f"**Expiry Date:** {components.format_date(final_expiry_iso)}")
        with info_col2:
            components.render_status_badge(badge_text, tone=badge_tone)

        prod_obj = prod_by_id.get(det_pid, {})
        base_price = float(prod_obj.get("selling_price") or prod_obj.get("base_price", scan.get("recommended_price", 20.0)))
        if needs_manual:
            pricing = _compute_price_from_days(base_price, final_days_left)
        else:
            pricing = {
                "base_price": base_price,
                "recommended_price": scan.get("recommended_price", base_price),
                "discount_pct": scan.get("discount_pct", 0),
                "reason": scan.get("reason", ""),
            }
        components.render_price_card(pricing, unit=prod_obj.get("unit", "pack"))

        save_c1, save_c2 = st.columns([1, 2])
        with save_c1:
            batch_qty = st.number_input("Batch quantity", min_value=1, value=12, step=1)
        with save_c2:
            st.write("")
            st.write("")
            if st.button("Save batch", type="primary", use_container_width=True):
                created = api_client.create_batch(
                    product_id=int(det_pid),
                    expiry_date=final_expiry_iso,
                    quantity=int(batch_qty),
                    entered_by=entered_by,
                    mfg_date=scan.get("mfg_date"),
                )
                if created:
                    st.success(
                        f"Saved batch of {batch_qty} {det_name} expiring {components.format_date(final_expiry_iso)}."
                    )
                    st.rerun()

st.divider()
st.subheader("Packaged Batches")

batch_filter = st.radio(
    "Filter batches",
    ["All", "Expiring in 7 days", "Expired"],
    horizontal=True,
)

batches = api_client.get_batches(product_type="packaged")
if not batches:
    st.info("No packaged batches found.")
else:
    if batch_filter == "Expiring in 7 days":
        batches = [b for b in batches if 0 <= int(b.get("days_left", 999)) <= 7]
    elif batch_filter == "Expired":
        batches = [b for b in batches if int(b.get("days_left", 999)) < 0]

    if not batches:
        st.info("No batches match the selected filter.")
    else:
        df_batches = pd.DataFrame(batches)
        df_display = pd.DataFrame(
            {
                "Batch ID": df_batches["id"],
                "Product": df_batches["product_name"],
                "Expiry Date": df_batches["expiry_date"].apply(components.format_date),
                "Days Left": df_batches["days_left"].astype(int),
                "Quantity": df_batches["quantity"].astype(int),
                "Entered By": df_batches["entered_by"].str.upper(),
            }
        )

        def _style_expired_row(row: pd.Series) -> list[str]:
            if int(row["Days Left"]) < 0:
                return ["background-color: #FFEBEE; color: #C62828; font-weight: 600;"] * len(row)
            if int(row["Days Left"]) <= 7:
                return ["background-color: #FEF3C7; color: #92400E;"] * len(row)
            return [""] * len(row)

        styled = df_display.style.apply(_style_expired_row, axis=1)
        st.dataframe(styled, use_container_width=True, hide_index=True)
