"""Freshness Check page — Grade fruit/vegetable freshness and apply markdowns."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

import api_client
import components
import config

st.set_page_config(
    page_title="Freshness Check — RetailVision",
    page_icon="🥬",
    layout="wide",
)

components.inject_mobile_css()
components.render_sidebar()

if not components.render_login_gate():
    st.stop()

st.title("Freshness Check")
st.write("Upload or capture a photo of fresh produce to grade quality and get a smart price.")

products = api_client.get_products()
fresh_products = [p for p in products if p.get("type") == "fresh"]

if not fresh_products:
    st.info("No fresh produce items loaded. Check backend connection or product catalogue.")
    st.stop()

prod_by_label = {f"{p['name']} ({p['unit']})": p for p in fresh_products}
selected_label = st.selectbox("Select fresh produce item", list(prod_by_label.keys()))
selected_product = prod_by_label[selected_label]

tab_upload, tab_camera = st.tabs(["Upload Image", "Use Camera"])
with tab_upload:
    uploaded_file = st.file_uploader(
        "Choose a produce image", type=["jpg", "jpeg", "png", "webp"], key="fresh_upload"
    )
with tab_camera:
    camera_file = st.camera_input("Take a photo of produce", key="fresh_camera")

active_file = camera_file if camera_file is not None else uploaded_file

if st.button("Analyse", type="primary", disabled=(active_file is None)):
    if active_file is not None:
        img_bytes = active_file.getvalue()
        filename = getattr(active_file, "name", "produce.jpg") or "produce.jpg"
        with st.spinner("Analysing produce freshness..."):
            prediction = api_client.predict_freshness(img_bytes, filename, selected_product["id"])
            pricing = api_client.get_pricing(selected_product["id"]) if prediction else None

        if prediction:
            st.session_state["last_freshness_result"] = {
                "prediction": prediction,
                "pricing": pricing,
                "unit": selected_product.get("unit", "kg"),
                "image_bytes": img_bytes,
            }
            history = st.session_state.setdefault("freshness_history", [])
            history.insert(
                0,
                {
                    "Checked At": components.format_date(datetime.now()),
                    "Product": prediction.get("product_name", selected_product["name"]),
                    "Class": prediction.get("class", "—"),
                    "Score": prediction.get("score", 0),
                    "Confidence": f"{int(round(float(prediction.get('confidence', 0)) * 100))}%",
                    "Recommended Price": components.format_inr(
                        (pricing or {}).get("recommended_price"), 2
                    ),
                },
            )
            st.session_state["freshness_history"] = history[:10]

latest = st.session_state.get("last_freshness_result")
if latest:
    pred = latest["prediction"]
    pricing = latest.get("pricing")
    unit = latest.get("unit", "kg")

    st.divider()
    col_img, col_res = st.columns([1, 2])

    with col_img:
        st.image(latest["image_bytes"], caption=pred.get("product_name", "Produce"), use_container_width=True)

    with col_res:
        f_class = pred.get("class", "Unknown")
        conf_pct = int(round(float(pred.get("confidence", 0)) * 100))
        st.subheader(f"{pred.get('product_name', '')} — Result")
        components.render_status_badge(f"{f_class} ({conf_pct}% confidence)", tone=components.freshness_tone(f_class))

        gauge_col, prob_col = st.columns(2)
        with gauge_col:
            components.render_freshness_gauge(pred.get("score", 0))
        with prob_col:
            probs = pred.get("probabilities", {})
            df_prob = pd.DataFrame(
                [
                    {"Class": "Fresh", "Probability": float(probs.get("fresh", 0)) * 100},
                    {"Class": "Near-expiry", "Probability": float(probs.get("near_expiry", 0)) * 100},
                    {"Class": "Spoiled", "Probability": float(probs.get("spoiled", 0)) * 100},
                ]
            )
            fig = px.bar(
                df_prob,
                x="Class",
                y="Probability",
                color="Class",
                color_discrete_map={
                    "Fresh": config.COLORS["good"],
                    "Near-expiry": config.COLORS["warning"],
                    "Spoiled": config.COLORS["critical"],
                },
                title="Class Probabilities (%)",
                range_y=[0, 100],
            )
            fig.update_layout(showlegend=False, height=250, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, use_container_width=True)

        if pricing:
            components.render_price_card(pricing, unit=unit)
            if st.button("Apply price", type="primary", key="apply_fresh_price"):
                applied = st.session_state.setdefault("applied_prices", {})
                applied[pred["product_id"]] = pricing["recommended_price"]
                st.success(
                    f"Applied {components.format_inr(pricing['recommended_price'], 2)}/{unit} "
                    f"for {pred.get('product_name', 'product')}."
                )

st.divider()
st.subheader("Last 10 Freshness Checks")
history_rows = st.session_state.get("freshness_history", [])
if history_rows:
    st.dataframe(pd.DataFrame(history_rows), use_container_width=True, hide_index=True)
else:
    st.caption("No checks run in this session yet. Upload or capture an image above to begin.")
