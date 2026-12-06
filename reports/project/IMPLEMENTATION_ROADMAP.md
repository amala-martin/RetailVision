# RetailVision AI — Implementation Roadmap

Based on the 2026-12-05 audit (`MASTER_AUDIT.md`) of `feature/retailvision-upload` @ `f272dbd`.
Assumes the **implemented stack stays** (FastAPI + SQLAlchemy/Alembic + MySQL 8.4 + Streamlit + TensorFlow/scikit-learn) unless the owner decides otherwise (D1).
Each phase must leave the app runnable, add tests, and update `PROJECT_STATUS.md` / `DECISIONS.md`.

## Decisions needed from the owner (blocking marked ⛔)

| ID | Decision | Options | Recommendation | Blocks |
|---|---|---|---|---|
| D1 ⛔ | Stack: keep MySQL + Streamlit, or follow the proposal's PostgreSQL + React (+ MQTT) | Keep / switch DB / switch UI / both | **Keep.** Both are implemented and working. Switching costs weeks and adds no research value. Record the deviation from the proposal in DECISIONS.md | Phase 2+ |
| D2 ⛔ | Condition classes | 3 (Fresh / Semi-Fresh / Rotten) vs proposal's 4 | **Keep 3.** No dataset has 4-class labels. A 4th class would need your own labelled photos | Phase 1–2 |
| D3 | Produce scope | Supported 8 (+FruQ items) vs proposal's banana/apple/orange | Support the 8 AgriFreshNET products. Show apple as "unsupported" until you collect apple data | Phase 1, 3 |
| D4 | Packaged goods, OCR expiry scanning, barcodes, RFID (added by the dashboard, not in README/AGENTS) | Keep in scope / defer / drop | **Defer** OCR and RFID (no implementation and no hardware). Keep `type=packaged` products with manually entered expiry dates, which costs little and supports FEFO | Phase 3 |
| D5 | Dashboard login | Keep the demo login (labelled) / real auth now / later | Labelled demo login now, real backend auth in Phase 10 | Phase 10 |
| D6 | Git: when and how to merge `feature/retailvision-upload` into `main` | PR now / after Phase 2 | **Open a PR now** (after your review) so `main` stops lagging. Then use one feature branch per phase | Team workflow |
| D7 | Data collection: will the team photograph its own produce daily (for shelf life and validation) and keep real sales/expense records? | Yes / no | **Yes.** It is the only route to validated shelf life, forecasting and business health | Phases 5, 6, 8, 11 |
| D8 | IoT hardware purchase and choice (ESP32-S3 + sensors per the proposal) | Buy / defer / drop | Decide by Phase 8. Without hardware, Phase 8 stays a documented design | Phase 8 |

---

## Phase 0 — Repository and architecture audit ✅ (this document set)
Deliverables: `MASTER_AUDIT.md`, `IMPLEMENTATION_ROADMAP.md`, `REQUIREMENTS_MATRIX.md`. No code changed.

---

## Phase 1 — Freshness AI stabilisation
- **Objective:** make model outputs safe to show and act on: calibrated probabilities, an explicit "uncertain/unsupported" outcome, correct orientation, and one stable output contract.
- **Existing dependencies:** model v2, cached features (`data/processed/features/`), grouped folds (`freshness/dataset.py`).
- **Files likely affected:** `freshness/preprocessing.py` (EXIF transpose), `freshness/train.py` (temperature scaling fitted on grouped out-of-fold logits; open-set thresholds; write to metadata), `freshness/inference.py` (apply temperature; `status: ok | uncertain | unsupported`; label contract), `freshness/scoring.py` (unchanged formula; may add a "score reliability" note), `reports/freshness/MODEL_CARD.md`, tests.
- **Features:**
  1. EXIF orientation fix.
  2. Temperature scaling per head, fitted only on out-of-fold predictions (no leakage). Report ECE before and after.
  3. Unsupported/uncertain rule: product confidence below a threshold, or a condition margin below a threshold → `uncertain`. Thresholds are chosen on grouped folds, and the coverage-vs-accuracy trade-off is reported.
  4. Freeze the public label contract: `condition ∈ {Fresh, Semi-Fresh, Rotten}` plus internal `Mild`. Never "Near-expiry" (that implies a time estimate).
  5. Optional, only if time allows: a small fine-tuning experiment on one grouped fold, compared against the frozen baseline (CPU cost ~hours).
- **Testing:** unit tests for EXIF, temperature application, and status thresholds. Re-run `evaluate` and confirm metrics are reproducible (seed 42).
- **Acceptance criteria:** ECE reduced on both datasets under the grouped protocol. The "uncertain" rate and the accuracy on accepted images are reported. All tests pass. MODEL_CARD updated with before/after numbers.
- **Deliverables:** model `v2.1` (or v3) + metadata, updated evaluation JSONs and MODEL_CARD.
- **Risks:** calibration cannot fix low Fresh/Semi-Fresh separability. It only makes the uncertainty honest.

## Phase 2 — FastAPI image upload and inference integration (recommended next)
- **Objective:** first real vertical slice: *upload → validate → infer → store → dashboard displays the stored result.*
- **Dependencies:** Phase 1 contract (it can start with v2 and the current contract if Phase 1 is deferred), `products` table, `core.config.max_upload_mb`.
- **Files likely affected:**
  - new `backend/api/freshness.py`, `backend/schemas/freshness.py` (Pydantic), `backend/models/freshness_analysis.py`, `backend/services/freshness_service.py`
  - `backend/models/__init__.py`, `backend/main.py` (router + model preload in lifespan + `/` → `/docs` redirect)
  - new Alembic revision `backend/migrations/versions/<rev>_create_freshness_analyses.py`
  - `dashboard/api_client.py` (`/api/v1` prefix, map the response, longer timeout for predict), `dashboard/pages/1_Freshness_Check.py` (show Semi-Fresh/uncertain, suggested product, limitations), `dashboard/config.py`
  - tests: `tests/test_freshness_api.py`, `tests/test_migrations.py`
- **Features:** `POST /api/v1/freshness/analyze` (multipart; byte-size limit; type check; optional `product_id`) → stored `freshness_analyses` row (product_id nullable, model_version, condition, probabilities JSON, score, score_method, suggested product, status, image SHA-256, created_at; **image bytes not stored by default**). `GET /api/v1/freshness/analyses` (paginated history). Minimal `GET /api/v1/products`. Structured error responses (413, 415, 422, 503 if the model is missing).
- **Testing:** API tests with the stub model (as in `test_freshness_inference.py`), DB persistence, size/format rejection, migration upgrade/downgrade, a manual live run against MySQL, and an AppTest smoke run of the freshness page in live mode.
- **Acceptance:** an uploaded photo in the dashboard shows the real v2 result, the row exists in MySQL, history lists it, invalid uploads get clear 4xx errors, and all tests pass.
- **Deliverables:** working endpoint + migration + live freshness page. README run instructions updated.
- **Risks:** TF load time (preload at startup), the 3 s dashboard timeout, Windows path/encoding of uploads.

## Phase 3 — Product, batch and inventory management
- **Objective:** real stock data with batch-level quantities and FEFO.
- **Dependencies:** Phase 2 product API, D3/D4.
- **Files:** `backend/models/{product,batch,stock_movement}.py`, migrations, `backend/api/{products,inventory,batches}.py`, `business/inventory.py` (pure logic), schemas, `dashboard/pages/3_Inventory.py`, `dashboard/pages/2_Packaged_Expiry.py` (manual-entry path only), `api_client.py`, tests.
- **Features:** extend `products` (type fresh/packaged, unit, cost, reorder point, min margin). `stock_batches` (received_at, expiry_date nullable, qty, cost). `stock_movements` (receive/sell/waste/adjust, append-only). FEFO allocation. Reorder alerts (`qty ≤ reorder_point`). Expiry alerts. Link `freshness_analyses` to a batch.
- **Testing:** unit tests for FEFO allocation, negative-stock prevention and alert rules; API tests; migration tests.
- **Acceptance:** stock is derived from movements, FEFO is verified by tests, the dashboard inventory page runs on live data.
- **Risks:** the dashboard expects `PUT /inventory/{id}` to overwrite quantity. Replace it with adjustment movements (audit trail).

## Phase 4 — Sales management
- **Objective:** record real sales and compute analytics.
- **Dependencies:** Phase 3 (a sale creates FEFO stock movements).
- **Files:** `backend/models/sale.py`, migration, `backend/api/sales.py`, `business/sales_analytics.py`, `dashboard/pages/4_Sales_and_Forecast.py` (analytics part), CSV import with validation, tests.
- **Features:** `POST /sales` (single + CSV batch with row-level validation report), `GET /analytics/sales` (revenue, units, top/slow products, daily series, gross margin from batch cost).
- **Testing:** analytics on fixed fixtures with hand-computed expected values; CSV rejection cases.
- **Acceptance:** dashboard KPIs computed from DB data and matching the fixture calculations.
- **Risks:** real sales history may be short. Label any synthetic data as synthetic.

## Phase 5 — Demand forecasting
- **Objective:** a per-product daily demand forecast, evaluated against baselines.
- **Dependencies:** Phase 4 data (**≥ ~8–12 weeks of real daily sales** to evaluate honestly), D7.
- **Files:** `business/forecasting.py`, `backend/models/forecast.py` (optional storage), `backend/api/forecast.py`, the forecast part of page 4, `reports/forecasting/` evaluation, tests.
- **Features:** baselines (naive last-value, seasonal-naive weekday, 7-day moving average) → a candidate ML model (e.g. gradient boosting with calendar and price features; XGBoost only if it beats the baselines). Rolling-origin backtest. Prediction intervals.
- **Testing:** backtest reproducibility, no future leakage (feature-time test), API contract.
- **Acceptance:** MAE/MAPE vs baselines reported per product. The UI shows the actual model name and the measured error, never constants.
- **Risks:** too little data. Then ship baselines only and say so.

## Phase 6 — Shelf-life prediction (research, data-gated)
- **Objective:** estimate remaining sellable days with uncertainty, where evidence allows.
- **Dependencies:** **new longitudinal data** (the same items photographed daily until unsellable, with storage conditions), D7. AgriFreshNET day ranges are **not** valid targets (D-25).
- **Files:** `data/DATASETS.md` (own-collection protocol), `freshness/shelf_life.py`, `reports/shelf_life/`, tests.
- **Features:** a data-collection protocol and labelling tool first. Then a survival or regression model on (image score trajectory, product, storage temperature/humidity if available). Grouped-by-item validation. Prediction intervals.
- **Acceptance:** error in days on held-out items is reported with intervals and compared against a product-average baseline.
- **Risks:** if no data is collected, this phase stays **BLOCKED BY DATA**. Do not fabricate.

## Phase 7 — Dynamic pricing
- **Objective:** explainable, constraint-safe price recommendations that require retailer approval.
- **Dependencies:** Phase 2 (freshness), Phase 3 (cost, stock age, batch), Phase 4–5 (demand, optional), Phase 6 (optional).
- **Files:** `pricing/engine.py` (pure), `pricing/config.py` (rules), `backend/models/price_recommendation.py` + migration (recommendation, approval, audit), `backend/api/pricing.py`, the price card on page 1, tests.
- **Features:** start rule-based. Inputs: freshness status and score, days in stock, expiry, stock qty, sales velocity, cost, min margin, min/max price. Output: price, discount, factor-by-factor explanation, "observed vs assumed" flags. **Never below cost + minimum margin.** Uncertain freshness → no automatic discount. Approve/reject endpoint and audit history. Optionally an expected-profit optimiser later (per the proposal), compared against the rules.
- **Testing:** property tests (price ≥ floor always; monotonic in freshness), golden cases, approval workflow tests.
- **Acceptance:** no recommendation violates constraints on randomized inputs. Every applied price has an approval record.
- **Risks:** a low-accuracy Semi-Fresh class means freshness-driven discounts must be conservative.

## Phase 8 — IoT integration
- **Objective:** ingest real environmental and weight readings, if hardware is approved (D8).
- **Dependencies:** D8 hardware, D1 (MQTT broker choice).
- **Files:** new `iot/firmware/` (ESP32 sketch), `backend/api/sensors.py` or an MQTT consumer `backend/services/mqtt_ingest.py`, `backend/models/sensor_reading.py` + migration, a dashboard monitoring page, tests.
- **Features:** device registration, authenticated readings (temp, humidity, VOC, weight), storage-condition alerts with thresholds, staleness detection.
- **Testing:** ingestion API tests with recorded real payloads, threshold logic tests, a bench test with the physical device.
- **Acceptance:** readings from a real device appear in the dashboard, and alerts fire on threshold breach in a bench test.
- **Risks:** no hardware → deliver only the ingestion API and document "hardware not connected". Never simulate readings as real.

## Phase 9 — Multimodal AI integration (research)
- **Objective:** test whether sensor data + image improve freshness/shelf-life prediction over image only.
- **Dependencies:** Phases 6 and 8 data collected on the same items.
- **Files:** `freshness/multimodal.py`, `reports/multimodal/`.
- **Acceptance:** an ablation (image vs sensor vs both) with grouped validation, with the result reported honestly even if there is no gain.
- **Risks:** this is the highest-risk phase and depends entirely on data collection.

## Phase 10 — Retailer dashboard (completion)
- **Objective:** every page backed by real services, with mock mode kept only for demos and clearly labelled.
- **Files:** all `dashboard/pages/*`, `api_client.py`, `components.py`, `config.py`, `dashboard/requirements.txt` (remove or align with root pins), new `tests/test_dashboard_smoke.py` (AppTest), backend auth module.
- **Features:** "DEMO DATA" banner in mock mode. Remove constant MAE and health probabilities. Show model names, versions and limitations. Replace `use_container_width`. Backend authentication (hashed passwords, roles owner/staff), removing displayed credentials. Expenses and business health from real data (business health as a **documented rule-based index** unless labelled outcome data exists).
- **Acceptance:** AppTest smoke run of all pages against a test backend. No hard-coded metrics remain.

## Phase 11 — Full system integration and research evaluation
- **Objective:** an end-to-end, reproducible system and a final-year evaluation.
- **Deliverables:** an end-to-end test (upload → stock → sale → price approval), a deployment guide (local/LAN), a security review, a reproducibility script, and a final report covering experiments (model comparison, calibration, pricing simulation, forecast backtests, own-photo validation), limitations and future work.
- **Acceptance:** a clean-clone setup works from the README, all tests pass, and every claimed metric traces to a committed report file.

---

## Dependency order (summary)
`D1–D3` → **P1** → **P2** → **P3** → **P4** → (**P5**, **P7** rule-based) → P10 → P11.
Run in parallel when data or hardware arrive: **P6** (needs own longitudinal photos) and **P8 → P9** (needs hardware).
Quick wins that can go with P2: "DEMO DATA" labels, removing the "XGBoost" mock label, unified requirement pins, updated `PROJECT_STATUS.md`.
