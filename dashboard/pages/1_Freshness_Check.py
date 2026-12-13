"""Freshness Check page: upload a produce photo, get the model's result, see saved checks.

Live mode: the photo goes to POST /api/v1/freshness/analyze; the backend runs freshness model v2
and saves the result (not the photo) in MySQL. History is read back from the backend.
Mock mode: a random DEMO result with the same structure; nothing is saved.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

import api_client
import components
import config
import freshness_view as fv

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
st.write("Upload or capture a photo of fresh produce to see its visible condition as judged by the freshness model.")

if config.USE_MOCK:
    st.warning(
        "**Demo mode:** results on this page are randomly generated and are not saved. "
        "Restart the dashboard without `RETAILVISION_USE_MOCK=true` (and with the backend running) to use the real model."
    )

products = api_client.get_products()
fresh_products = [p for p in products if p.get("type") == "fresh"]
supported_names = fv.supported_product_names(fresh_products)

st.info(
    f"**Product identification supports only:** {', '.join(supported_names)}. {fv.UNSUPPORTED_NOTE}"
)

NOT_SPECIFIED = "Not specified (let the model suggest)"
options = {NOT_SPECIFIED: None}
for p in fresh_products:
    note = "" if fv.is_model_supported(p) else " — not supported by the model"
    options[f"{p['name']} ({p['unit']}){note}"] = p
if not fresh_products:
    st.caption("No fresh products found in the catalogue; you can still analyse a photo without selecting one.")
selected_label = st.selectbox("Which product is in the photo?", list(options.keys()))
selected_product = options[selected_label]
if selected_product is not None and not fv.is_model_supported(selected_product):
    st.warning(f"{selected_product['name']} is not a product the model was trained on. Its result will be unreliable.")

# Optional: link the check to the stock batch being photographed (live mode), to track quality per batch.
selected_batch_id = None
if selected_product is not None and not config.USE_MOCK:
    product_batches = [b for b in api_client.get_batches(product_type="fresh")
                       if b.get("product_id") == selected_product["id"]]
    if product_batches:
        NO_BATCH = "No batch (not linked)"
        batch_options = {NO_BATCH: None}
        for b in product_batches:
            expiry = f", expires {b['expiry_date']}" if b.get("expiry_date") else ""
            batch_options[f"{b['batch_code']} — {b['quantity_remaining']:g} {b['unit']} left, received "
                          f"{b['received_date']}{expiry}"] = b["id"]
        selected_batch_id = batch_options[st.selectbox("Which stock batch is this? (optional)", list(batch_options))]

tab_upload, tab_camera = st.tabs(["Upload Image", "Use Camera"])
with tab_upload:
    uploaded_file = st.file_uploader(
        "Choose a produce image (JPEG, PNG or WEBP)", type=["jpg", "jpeg", "png", "webp"], key="fresh_upload"
    )
with tab_camera:
    camera_file = st.camera_input("Take a photo of produce", key="fresh_camera")

active_file = camera_file if camera_file is not None else uploaded_file

if st.button("Analyse", type="primary", disabled=(active_file is None)):
    if active_file is not None:
        img_bytes = active_file.getvalue()
        filename = getattr(active_file, "name", "produce.jpg") or "produce.jpg"
        with st.spinner("Analysing produce freshness..."):
            result = api_client.predict_freshness(
                img_bytes,
                filename,
                selected_product["id"] if selected_product else None,
                mime=getattr(active_file, "type", None),
                batch_id=selected_batch_id,
            )
        if result:
            st.session_state["last_freshness_result"] = {"view": result, "image_bytes": img_bytes}

latest = st.session_state.get("last_freshness_result")
if latest:
    view = latest["view"]
    st.divider()
    col_img, col_res = st.columns([1, 2])

    with col_img:
        st.image(latest["image_bytes"], caption="Uploaded photo (not stored)", use_container_width=True)

    with col_res:
        title = view["product_name"] or "Unspecified product"
        st.subheader(f"{title} — Result")
        components.render_status_badge(view["display_condition"], tone=components.freshness_tone(view["display_condition"]))
        st.caption(f"Top-class probability: {view['confidence'] * 100:.0f}%. {fv.CONFIDENCE_NOTE}")

        if view["is_demo"]:
            st.caption("Demo result — not saved.")
        else:
            st.success(f"Saved as check #{view['id']} at {view['created_at_local']} (model {view['model_version']})."
                       + (f" Linked to batch #{view['batch_id']}." if view.get("batch_id") else ""))

        gauge_col, prob_col = st.columns(2)
        with gauge_col:
            st.markdown("**Experimental freshness score**")
            components.render_freshness_gauge(view["score"])
            st.caption(f"Band: {view['score_band']}. {fv.SCORE_NOTE}")
        with prob_col:
            df_prob = pd.DataFrame(
                [{"Class": c, "Probability": view["probabilities"][c] * 100} for c in fv.DISPLAY_ORDER]
            )
            fig = px.bar(
                df_prob,
                x="Class",
                y="Probability",
                color="Class",
                color_discrete_map={
                    "Fresh": config.COLORS["good"],
                    "Semi-Fresh": config.COLORS["warning"],
                    "Rotten": config.COLORS["critical"],
                },
                title="Model class probabilities (%)",
                range_y=[0, 100],
            )
            fig.update_layout(showlegend=False, height=250, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, use_container_width=True)

        if view["suggested_product"]:
            conf = view["product_confidence"]
            conf_txt = f" (product probability {conf * 100:.0f}%)" if conf is not None else ""
            st.write(f"**Model's product guess:** {view['suggested_product']}{conf_txt}")
            if fv.product_disagrees(view):
                st.warning(
                    f"The model's guess ({view['suggested_product']}) differs from the selected product "
                    f"({view['product_name']}). Check the photo; if the product is unsupported, the result is unreliable."
                )

        with st.expander("Model limitations", expanded=True):
            for item in view["limitations"]:
                st.write(f"- {item}")

        st.caption("Price recommendations are not available yet; they will be added in the pricing phase.")

st.divider()
st.subheader("Saved Freshness Checks")
history = api_client.get_freshness_history(limit=20)
if history:
    if not config.USE_MOCK:
        st.caption("Read from the backend database; refresh the page to reload.")
    st.dataframe(pd.DataFrame(fv.history_rows(history)), use_container_width=True, hide_index=True)
elif history is not None:
    st.caption("No saved checks yet. Upload or capture an image above to begin.")
