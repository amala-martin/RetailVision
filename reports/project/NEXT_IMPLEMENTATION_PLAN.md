# RetailVision — Dashboard-to-Backend Integration Audit and Next Implementation Plan

| | |
|---|---|
| Date | 2026-12-05 |
| Branch / commit | `feature/retailvision-upload` @ `f272dbd` |
| Audit type | Read-only. No application code, dependencies, database records/schemas, models or Git state changed. Only this file was created |
| Evidence tags | **[Run]** = executed during this audit · **[Source]** = read in the code · **[Recorded]** = from committed reports, not re-run |

Status labels used: **IMPLEMENTED AND VERIFIED · IMPLEMENTED BUT NOT VERIFIED · PARTIALLY IMPLEMENTED · MOCK / DEMO ONLY · NOT IMPLEMENTED**.

---

## 1. Current project status (plain language)

RetailVision has three parts that are each partly built but **not yet connected**:

| Part | What it is | Status |
|---|---|---|
| Freshness AI (`freshness/`) | A trained image model (v2) that says Fresh / Semi-Fresh / Rotten and guesses which of 8 products it sees | IMPLEMENTED AND VERIFIED as a prototype. Usable from the command line only |
| Backend (`backend/`, `core/`) | FastAPI server + MySQL database | PARTIALLY IMPLEMENTED: one route (`/api/v1/health`), one empty table (`products`) |
| Dashboard (`dashboard/`) | Streamlit website with 7 pages | MOCK / DEMO ONLY: every number comes from `dashboard/mock_data.py` |

The dashboard was written against an imagined API ("contract"). That API was never built in the backend, and its labels and field names
differ from what the real model returns.

## 2. Actual branch and Git status [Run]

- Branch `feature/retailvision-upload`, up to date with `origin/feature/retailvision-upload`. HEAD `f272dbd` (merge of the dashboard from `origin/main` with the model work).
- Working tree: **no modified tracked files**. Untracked: `reports/project/` (the Phase 0 audit documents and this file). Nothing else was touched.
- `main` (local `202bd93`, remote `51b6b22`) does **not** contain the backend or model work. Nothing has been merged into `main`.

---

## 3. Dashboard-to-backend API comparison

**Facts behind this table:**
- The real FastAPI app exposes exactly one route: **`GET /api/v1/health`**. Its OpenAPI schema list is empty [Run].
- `dashboard/api_client.py` makes **19 calls on 17 distinct paths** [Source]. The Phase 0 audit said "16 endpoints"; this is the corrected count.
- Every dashboard path is written **without** the `/api/v1` prefix the backend uses.
- Expected response fields were captured by running each mock function in memory [Run].
- "Default mode" means `USE_MOCK = True` (the default in `dashboard/config.py`).

| # | api_client function | Method + path (as called) | Request | Response fields the dashboard expects | Called from | Backend route? | Schema match? | DB persistence? | Status |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `predict_freshness` | POST `/freshness/predict` | multipart `image` (always sent as `image/jpeg`), form `product_id` | `product_id, product_name, class, confidence, score, probabilities{fresh, near_expiry, spoiled}` | 1 Freshness Check | **No** | **No** (see §4.4) | No | MOCK / DEMO ONLY |
| 2 | `get_pricing` | GET `/pricing/{product_id}` | path id | `base_price, recommended_price, discount_pct, reason` | 1 Freshness Check | No | n/a | No | MOCK / DEMO ONLY |
| 3 | `get_products` | GET `/products` | — | list of `id, name, type(fresh/packaged), category, unit, cost_price, base_price, lead_time_days, safety_stock, barcode` | 1, 2, 3, 4 | No | Table exists but lacks `type, base_price, cost_price, lead_time_days, safety_stock, barcode` (has `purchase_price, selling_price, is_active`) | Table only, **0 rows** [Run] | MOCK / DEMO ONLY |
| 4 | `scan_expiry` | POST `/expiry/scan` | multipart `image` | `product_id, product_name, barcode, expiry_date, mfg_date, days_left, ocr_text, ocr_confidence, recommended_price, discount_pct, reason` | 2 Packaged Expiry | No | n/a | No | MOCK / DEMO ONLY (no OCR engine exists) |
| 5 | `get_batches` | GET `/batches` | — | list of `id, product_id, product_name, expiry_date, days_left, quantity, entered_by` | Overview, 2 | No | n/a | No | MOCK / DEMO ONLY |
| 6 | `create_batch` | POST `/batches` | JSON `product_id, expiry_date, quantity, entered_by, mfg_date?` | one batch (as above) | 2 | No | n/a | No | MOCK / DEMO ONLY |
| 7 | `get_inventory` | GET `/inventory` | — | list of `product_id, name, type, quantity, reorder_point, last_freshness_score, last_freshness_class, nearest_expiry_days, updated_at, source` | Overview, 3 | No | n/a | No | MOCK / DEMO ONLY |
| 8 | `update_inventory` | PUT `/inventory/{product_id}` | JSON `quantity` | one inventory row | 3 Inventory | No | n/a | No | MOCK / DEMO ONLY |
| 9 | `get_reorder` | GET `/reorder` | — | list of `product_id, name, quantity, reorder_point` | 3 | No | n/a | No | MOCK / DEMO ONLY |
| 10 | `get_unregistered_rfid` | GET `/rfid/unregistered` | — | list of `uid, first_seen` | 3 | No | n/a | No | MOCK / DEMO ONLY |
| 11 | `register_rfid` | POST `/rfid/register` | JSON `uid, product_id` | `uid, product_id, product_name, status` | 3 | No | n/a | No | MOCK / DEMO ONLY |
| 12 | `record_sale` | POST `/sales` | JSON `product_id, qty, unit_price, discount_pct` | `date, product_id, product_name, qty, unit_price, discount_pct, revenue` | 4 Sales | No | n/a | No | MOCK / DEMO ONLY |
| 13 | `upload_sales_csv` | POST `/sales` (once per row) | as above. **In live mode the CSV `date` column is dropped** (only mock mode uses it) | count of rows sent | 4 | No | n/a | No | MOCK / DEMO ONLY |
| 14 | `get_sales_analytics` | GET `/analytics/sales?from=&to=` | query dates | `daily_revenue[{date, revenue}], top_products[{name, revenue, qty}], slow_products[…], wastage_pct` | Overview, 4, 5 | No | n/a | No | MOCK / DEMO ONLY |
| 15 | `get_forecast` | GET `/forecast/{product_id}?days=7` | path id, query days | `history[{date, qty}], forecast[…], baseline[…], mae_xgb, mae_baseline` | 4 | No | n/a | No | MOCK / DEMO ONLY (labelled "XGBoost" but a moving average; MAE values are constants) |
| 16 | `get_expenses` | GET `/expenses` | — | list of `id, month, category, amount` | 5 Expenses | No | n/a | No | MOCK / DEMO ONLY |
| 17 | `add_expense` | POST `/expenses` | JSON `month, category, amount` | one expense | 5 | No | n/a | No | MOCK / DEMO ONLY |
| 18 | `get_business_health` | GET `/business-health` | — | `label, probability, top_factors[{feature, impact}], history[{month, label}]` | Overview, 6 | No | n/a | No | MOCK / DEMO ONLY (probability and factors hard-coded) |
| 19 | `get_alerts` / `resolve_alert` | GET `/alerts`, POST `/alerts/{id}/resolve` | path id | list of `id, type, product_name, message, created_at, resolved` | Overview | No | n/a | No | MOCK / DEMO ONLY |
| — | (none) | GET `/api/v1/health` | — | `status, database` | not called by the dashboard | **Yes** | — | reads DB (`SELECT 1`) | IMPLEMENTED AND VERIFIED (tests + live MySQL check returned `{"status":"ok","database":"ok"}` [Run]) |

**Result: 0 of 19 dashboard calls have a matching backend route.** In live mode (`RETAILVISION_USE_MOCK=false`) each page shows a friendly
"could not connect" error, or would get HTTP 404 if the server were running. Verified with Streamlit `AppTest`: 7/7 pages render with 0 crashes in both modes [Run].

---

## 4. AI model integration status

### 4.1 How an image reaches the model today [Source + Run]
`python -m freshness.inference photo.jpg` → `FreshnessPredictor.predict(bytes|path)` → `preprocessing.load_image` (file exists? JPEG/PNG/WEBP?
≤ 40 MP? side ≥ 64 px?) → `to_model_input` (RGB, white letterbox, 224×224) → Keras model `models/freshness/v2/model.keras` → result object.
`predict()` already accepts **raw bytes**, so a backend route can pass the uploaded file directly.

### 4.2 Can the backend call it?
**Technically yes, but no route does yet.** `freshness.inference.get_predictor()` loads the model once per process (cached). Measured on this laptop [Run]:

| Step | Time |
|---|---|
| Import TensorFlow + load v2 model | **15.5 s** |
| First prediction | **2.6 s** |
| Later predictions | **0.12 s** |

The dashboard's request timeout is **3 seconds** (`API_TIMEOUT_SECONDS = 3`), so the first request would time out unless the backend loads
and warms up the model **at startup**.

### 4.3 What the model returns [Run: real v2 output keys]
`condition, display_condition, confidence, probabilities{Fresh, Mild, Rotten}, freshness_score, score_band, score_method, model_version, suggested_product, product_confidence, limitations`

| Question | Answer |
|---|---|
| Supported products | Product guess: Banana, Bitter melon, Cucumber, Eggplant, Orange, Papaya, Pineapple, Tomato. Freshness head was also trained on FruQ-DB items (avocado, grapefruit, kaki, peach, pepper, strawberry, watermelon…) |
| Freshness classes | `Fresh`, `Mild` (displayed **Semi-Fresh**), `Rotten` |
| Confidence | The highest class probability. **Not** the chance of being correct: held-out calibration error ECE = 0.42, i.e. overconfident [Recorded] |
| 0–100 score | **Heuristic**, not a measurement: `100·P(Fresh) + 50·P(Mild)`. Separates rotten from not-rotten reasonably (AUC 0.90) but fresh from semi-fresh poorly [Recorded] |
| Accuracy | ~49% (AgriFreshNET unseen sessions) / ~51% (FruQ-DB unseen items) for condition; 98.5% product identification [Recorded] |
| Rejects unsupported produce? | **No.** Test today: a plain orange-brown rectangle (not produce) was classified **"Fresh", product "Tomato" (product confidence 0.32)** [Run] |
| Results stored in MySQL? | **No.** There is no table or code for it |
| Available in a fresh clone? | **No.** Model weights (`models/`) and datasets (`data/raw/`) are git-ignored. A teammate must obtain the datasets and run `python -m freshness.train export effb0 --train-on agrifreshnet fruqdb --version v2` (~1.5 h CPU), or receive the model folder separately. Python dependencies (TensorFlow 2.21, python-multipart 0.0.34, etc.) are in `requirements.txt` and installed in `.venv` [Run] |

### 4.4 Model output vs dashboard expectations (mismatch)

| Dashboard expects | Model / backend reality | Problem |
|---|---|---|
| `class` ∈ `Fresh / Near-expiry / Spoiled` | `condition` ∈ `Fresh / Mild / Rotten`, `display_condition` ∈ `Fresh / Semi-Fresh / Rotten` | Different names. "Near-expiry" also implies a time-to-expiry estimate the model **does not** make |
| `score` (int) | `freshness_score` (float, 1 decimal) | Field name differs |
| `probabilities.fresh / near_expiry / spoiled` | `probabilities.Fresh / Mild / Rotten` | Keys differ. The bar chart would show 0% everywhere |
| `product_id`, `product_name` (product chosen by the user) | `suggested_product`, `product_confidence` (model's guess) | Dashboard has no place to show the model's guess or a disagreement |
| (nothing) | `limitations`, `score_method`, `model_version`, `score_band` | Honesty information would be lost |
| `freshness_tone()` treats anything not "fresh"/"near-expiry" as **critical (red)** | "Semi-Fresh" would show red | Wrong colour for Semi-Fresh |
| Path `/freshness/predict` | (no route; prefix `/api/v1`) | Must be created and the prefix aligned |

---

## 5. Database integration status [Source + Run]

| Item | Status | Evidence |
|---|---|---|
| MySQL 8.4 server + `retailvision` DB, connection from `.env` | IMPLEMENTED AND VERIFIED | Live health check `database: ok` [Run] |
| SQLAlchemy base, naming convention, session dependency `get_db` | IMPLEMENTED AND VERIFIED | `tests/test_health.py`, `test_models.py` [Run] |
| Alembic migrations | IMPLEMENTED AND VERIFIED | 1 revision `10b42c7a077e`. MySQL at head [Run]. Up/down tested on SQLite |
| Tables in MySQL | `alembic_version`, `products` only. **No foreign keys, no relationships** | `inspect()` [Run] |
| `products` data | **0 rows** | `SELECT COUNT(*)` [Run] |
| Repository / service functions | NOT IMPLEMENTED: none exist (`backend/` contains only `get_engine`, `get_session_factory`, `get_db`, `health`, `create_app`) | [Source] |
| Persist + retrieve freshness predictions | NOT IMPLEMENTED: no table, model, migration, service or route | [Source] |
| Inventory, batches, sales, expenses, alerts, pricing, RFID tables | NOT IMPLEMENTED | [Source] |

---

## 6. Missing functionality (for the first feature only)
1. A route that accepts an uploaded image (`POST /api/v1/freshness/analyze`), with a byte-size limit (`max_upload_mb` exists in settings but is unused).
2. A `freshness_analyses` table + Alembic migration + SQLAlchemy model.
3. A service function: validate → predict → save → return.
4. Pydantic response schema (the API's documented output format).
5. A history route (`GET /api/v1/freshness/analyses`).
6. A products list route (`GET /api/v1/products`) plus the supported products in the table (currently empty). The freshness page cannot offer a product list without it.
7. Model preloading and warm-up at backend startup, and a clean "model not available" (HTTP 503) response.
8. Dashboard: `/api/v1` prefix, longer timeout for analysis, response mapping, Semi-Fresh/Rotten labels, show the saved record and limitations, hide the (not yet real) pricing call in live mode.

## 7. Technical risks and inconsistencies

| # | Risk / inconsistency | Effect | Mitigation in the plan |
|---|---|---|---|
| T1 | Label mismatch (`Near-expiry/Spoiled` vs `Semi-Fresh/Rotten`) | Wrong or empty display, misleading wording | One mapping in `api_client.py`; update page and mock labels |
| T2 | 15.5 s model load vs 3 s timeout | First analysis fails | Preload at startup; longer timeout (e.g. 30 s) for the analyse call only |
| T3 | No unsupported/non-produce rejection | Confident nonsense for apples, onions, non-produce | Show the model's suggested product + a clear "only these 8 products are supported" note. Real rejection comes in stabilisation work (later) |
| T4 | `products` table empty and shaped differently from the dashboard's product | Freshness page shows "No fresh produce items loaded" | Minimal `/products` route; derive `type="fresh"` for fruit/vegetable; seed the 8 supported products (**requires your approval**, because it writes DB records) |
| T5 | Pricing call after each analysis (`/pricing/{id}`) has no backend | An extra error banner after a successful analysis | Skip pricing in live mode until the pricing phase |
| T6 | Model files absent in a fresh clone | Teammates' backend returns 503 | Document; decide how to share the model folder (Git LFS / release asset / shared drive) |
| T7 | Dashboard sends every upload as `image/jpeg` | Content-type cannot be trusted | Backend validates the actual bytes (already done by `load_image`) |
| T8 | CSV upload drops `date` in live mode | Historical sales imported as "today" | Fix in the Sales phase |
| T9 | Two conflicting requirement pin sets (`dashboard/requirements.txt` vs root) | Different environments per teammate | Align in this feature or soon after |
| T10 | TensorFlow inference is blocking | Long requests block other requests if written as `async def` | Use a normal `def` route (FastAPI runs it in a thread pool) |
| T11 | Dashboard history is session-only ("Last 10 checks") | Lost on refresh | Read history from the new history route |
| T12 | Image privacy/storage | Storing photos increases disk use and privacy risk | Store only a SHA-256 hash + metadata by default, not the image |

---

## 8. The exact first end-to-end feature

**"Real Freshness Check": upload a produce photo in the dashboard → FastAPI validates it → model v2 predicts → the result is saved in
MySQL → the dashboard shows the prediction and the saved record (id + time) and lists recent saved checks.**

Scope boundaries:
- **In scope:** freshness condition, probabilities, heuristic score (labelled experimental), suggested product, limitations, saved history, minimal products list.
- **Out of scope:** pricing, inventory updates, unsupported-produce rejection, calibration, login/auth, image storage.

Proposed API contract (for approval):
```
POST /api/v1/freshness/analyze   multipart: image (required), product_id (optional int)
 201 → { id, created_at, product_id, product_name, condition, display_condition, confidence,
         probabilities: {Fresh, Mild, Rotten}, freshness_score, score_band, score_method,
         model_version, suggested_product, product_confidence, limitations[] }
 404 unknown product_id · 413 too large · 415/422 not a valid image · 503 model not available
GET  /api/v1/freshness/analyses?limit=20   → newest first, same fields
GET  /api/v1/freshness/analyses/{id}       → one record
GET  /api/v1/products                      → id, name, category, unit, type ("fresh" for fruit/vegetable)
```

Proposed table `freshness_analyses`:
- **Columns:** `id`, `product_id` (nullable FK → products.id), `model_version`, `condition`, `confidence`, `prob_fresh`, `prob_mild`, `prob_rotten`,
  `freshness_score`, `score_method`, `suggested_product`, `product_confidence`, `image_sha256`, `image_bytes_size`, `created_at`.
- **Columns, not JSON:** probabilities are stored as separate columns so they work identically on MySQL and SQLite tests.
- **No image stored.**

## 9. Step-by-step implementation sequence

| Step | Work | Done when |
|---|---|---|
| 1 | **Contract:** Pydantic schemas `backend/schemas/freshness.py`, `backend/schemas/product.py` | Schemas match §8 |
| 2 | **Table:** `backend/models/freshness_analysis.py` + Alembic revision; register in `backend/models/__init__.py` | `alembic upgrade head` works on SQLite (tests) and, with your approval, on MySQL |
| 3 | **Service:** `backend/services/freshness_service.py`. Check byte size (`max_upload_mb`), call `predictor.predict(bytes)`, map `ImageValidationError` → 422, save row, return schema | Unit tests pass with a stub model |
| 4 | **Model lifecycle:** in `backend/main.py` a FastAPI *lifespan* that loads + warms the predictor once. If the model is missing, the app still starts and the analyse route returns 503 | Server starts with and without the model folder |
| 5 | **Routes:** `backend/api/freshness.py` (analyze, list, get-one) and `backend/api/products.py` (list); include the routers in `create_app()` | Route tests pass. `/docs` shows the endpoints |
| 6 | **Products data (needs your approval to write records):** seed the 8 supported products via a small idempotent script or data migration | `GET /api/v1/products` returns 8 rows |
| 7 | **Dashboard client:** `config.py` adds API prefix `/api/v1` and an analyse timeout (~30 s). `api_client.py` gets the new paths, a pure `map_freshness_response()` (`Mild`→`Semi-Fresh`, `freshness_score`→`score`, probability keys), the real image MIME type, and `get_freshness_history()` | Mapping unit tests pass |
| 8 | **Dashboard page:** `pages/1_Freshness_Check.py` shows Fresh/Semi-Fresh/Rotten bars, "experimental score" caption, suggested product (with a warning if it differs from the selected product), limitations, saved id/time, history from the backend. Pricing is skipped in live mode. `components.freshness_tone()` maps Semi-Fresh → warning. `mock_data.mock_predict_freshness` returns the same new shape so both modes behave alike | AppTest smoke run passes in mock mode and against a test backend |
| 9 | **Manual end-to-end run (live):** start MySQL + `uvicorn backend.main:app` + `streamlit run dashboard/app.py`, upload a real produce photo, then check the row in MySQL and the history list | Screenshot or log + DB row recorded in PROJECT_STATUS |
| 10 | **Docs:** README run instructions (two terminals), `PROJECT_STATUS.md`, `DECISIONS.md` (contract, no image storage, label mapping) | Docs updated |

## 10. Tests required for each step

| Step | Tests (new unless stated) |
|---|---|
| 1 | `tests/test_freshness_schemas.py`: valid/invalid payloads; probabilities sum ≈ 1; score 0–100 |
| 2 | Extend `tests/test_migrations.py`: `freshness_analyses` created and dropped. `tests/test_models.py`: insert with and without `product_id`; FK rejects unknown product on MySQL (manual) |
| 3 | `tests/test_freshness_service.py` (SQLite + stub model from `test_freshness_inference.py`): saves exactly one row; rejects oversize (413), non-image (422); nothing saved on failure |
| 4 | `tests/test_app_startup.py`: app starts without a model; analyse returns 503 with a clear message |
| 5 | `tests/test_freshness_api.py` (TestClient + stub model): 201 response fields match the schema; list is newest first; get-one 404; unknown product 404; `tests/test_products_api.py` |
| 6 | Seed script test on SQLite: running twice does not duplicate rows |
| 7 | `tests/test_dashboard_api_client.py`: `map_freshness_response()` labels and keys; prefix building (pure functions, no Streamlit server) |
| 8 | `tests/test_dashboard_smoke.py`: Streamlit `AppTest` renders page 1 in mock mode without exceptions (the same method used manually in this audit) |
| 9 | Manual E2E checklist (recorded): real photo → 201 → row in MySQL → visible in history after page refresh |
| All | Full `pytest` suite stays green (currently **68 passed, 0 failed, 0 skipped** [Run]) |

## 11. Files that will probably change

**New:**
- `backend/api/freshness.py`, `backend/api/products.py`
- `backend/schemas/__init__.py`, `backend/schemas/freshness.py`, `backend/schemas/product.py`
- `backend/services/__init__.py`, `backend/services/freshness_service.py`
- `backend/models/freshness_analysis.py`
- `backend/migrations/versions/<rev>_create_freshness_analyses.py`
- `scripts/seed_products.py` (or a data migration), pending your approval
- `tests/test_freshness_schemas.py`, `tests/test_freshness_service.py`, `tests/test_freshness_api.py`, `tests/test_products_api.py`, `tests/test_app_startup.py`, `tests/test_dashboard_api_client.py`, `tests/test_dashboard_smoke.py`

**Modified:**
- `backend/main.py` (routers, lifespan preload, optional `/` → `/docs`)
- `backend/models/__init__.py`
- `dashboard/config.py`, `dashboard/api_client.py`, `dashboard/pages/1_Freshness_Check.py`, `dashboard/components.py` (`freshness_tone`), `dashboard/mock_data.py` (freshness shape and labels only)
- `tests/test_migrations.py`, `tests/test_models.py`
- `README.md`, `PROJECT_STATUS.md`, `DECISIONS.md`

**Not touched:**
- `freshness/*` (model behaviour unchanged)
- every other dashboard page

## 12. Features that must wait for later phases

| Feature | Why it waits |
|---|---|
| Unsupported-produce rejection, probability calibration, EXIF rotation fix | Model-stabilisation work. Changes model behaviour, so it needs separate evaluation |
| Dynamic pricing (`/pricing`) and "Apply price" | Needs cost, margin rules, stock age, approval and audit tables |
| Inventory, batches, FEFO, reorder (`/inventory`, `/batches`, `/reorder`) | Needs the inventory data model first |
| Packaged goods OCR (`/expiry/scan`), barcodes, RFID | Owner scope decision pending. No OCR engine or RFID hardware |
| Sales, analytics, CSV import (`/sales`, `/analytics/sales`) | Needs inventory + sales tables |
| Demand forecasting (`/forecast`) | Needs weeks of real sales history and baseline evaluation |
| Expenses and business health (`/expenses`, `/business-health`) | Needs real records and a documented methodology |
| Alerts (`/alerts`) | Depends on inventory/expiry/sensor rules |
| Shelf-life estimation | Needs your own day-by-day produce photos (no valid labels exist) |
| IoT sensors / MQTT | No hardware |
| Real login / authentication | Planned for the dashboard-completion phase |
