# RetailVision AI — Master Engineering Audit (Phase 0)

| | |
|---|---|
| Audit date | 2026-12-05 |
| Branch / commit audited | `feature/retailvision-upload` @ `f272dbd` ("RetailVision features", merge commit) |
| Audit type | Read-only. No application code, dependencies, schemas, models, data or Git state were changed. Only this file, `IMPLEMENTATION_ROADMAP.md` and `REQUIREMENTS_MATRIX.md` were created |
| Evidence convention | **[Run 2026-12-05]** = executed during this audit. **[Recorded]** = taken from committed reports or earlier sessions, not re-run today |

---

## 1. Executive summary

RetailVision currently consists of **three loosely connected pieces**:

1. **Freshness AI (`freshness/`). Real, evaluated, prototype quality.** A frozen EfficientNet-B0 with logistic-regression heads (model v2)
   classifies visible condition (Fresh / Semi-Fresh / Rotten) and suggests one of 8 products. It is trained on AgriFreshNET + FruQ-DB with
   leakage-safe, session/item-grouped evaluation. Held-out accuracy is **~49–51%** for condition and **98.5%** for product identification.
   The 0–100 freshness score is an **uncalibrated heuristic** computed from class probabilities.
2. **Backend foundation (`backend/`, `core/`). Real but minimal.** FastAPI app factory, settings, SQLAlchemy + Alembic, MySQL 8.4 running
   at migration head. Only **one endpoint** (`GET /api/v1/health`) and **one table** (`products`) exist.
3. **Streamlit dashboard (`dashboard/`). Complete UI, but entirely mock-driven.** It has 7 pages (overview, freshness, packaged expiry/OCR,
   inventory/RFID, sales/forecast, expenses, business health). It calls **16 backend endpoints that do not exist**, and in its default mock mode
   it displays **fabricated model outputs** (random freshness grades, a forecast labelled "XGBoost" with hard-coded MAE values,
   hard-coded health probabilities and factor impacts).

**These pieces are not integrated.** The dashboard never calls the trained model, the backend serves no business data, and the database
stores nothing that the dashboard uses. Inventory, sales, pricing, forecasting, shelf life, expenses, business health and IoT are
**not implemented** anywhere except as dashboard mock data.

The most valuable next step is **Phase 2: image upload → real model inference → stored result → dashboard shows the real result**.
It uses the parts that already work and replaces the most visible mock.

---

## 2. Current Git state [Run 2026-12-05]

| Item | Finding |
|---|---|
| Current branch | `feature/retailvision-upload`, tracking `origin/feature/retailvision-upload`, **in sync, working tree clean** |
| HEAD | `f272dbd` merge commit. Parents: `51b6b22` (origin/main: "Add complete RetailVision dashboard") and `442be6f` ("Add AGENTS.md project instructions", tip of `feature/agrifreshnet-model-v2`) |
| Merge content | Compared with parent `442be6f`, the merge adds only `dashboard/**` (15 files, +2,861 lines) and 2 `.gitignore` lines. README, backend and freshness code come unchanged from the model branch. No conflict residue found |
| `origin/main` | `51b6b22`. Contains the README scaffold + dashboard **only**. It does **not** contain backend, freshness, tests or docs |
| Local `main` | `202bd93`, **behind `origin/main` by 3 commits** |
| Merged into main? | **No.** The integrated work exists only on `feature/retailvision-upload`. No PR merge was found |
| Other local branches | `feature/phase1-foundations` (b93aa14), `feature/freshness-model-v1` (63285aa), `feature/agrifreshnet-model-v2` and `backup/agrifreshnet-model-v2` (both 442be6f, identical) |
| Tracked files | 74 |
| Large/secret files tracked? | **None.** No `.keras/.h5/.npz/.zip/.jpg/.png/.env` is tracked. `git check-ignore` confirms `.env`, `models/*`, `data/raw/*` and `data/processed/*` are ignored |
| Intentionally tracked data | `data/annotations/agrifreshnet_manifest.csv` (14,070 rows), `data/annotations/fruqdb_manifest.csv` (5,647 rows): small metadata, no images |
| Present locally but ignored | `.env`, `.venv/`, `data/raw/AgriFreshNET/`, `data/raw/FruQ-DB(.zip)`, `data/processed/features/`, `models/freshness/{v1,v2}/` |
| Missing from Git (by design) | Model weights and datasets. A fresh clone **cannot run inference** until datasets are obtained and `freshness.train export` is run (documented in README and MODEL_CARD) |

---

## 3. Architecture (as actually implemented)

```
                    ┌───────────────────────────── NOT CONNECTED ─────────────────────────────┐
                    │                                                                          ▼
 dashboard/ (Streamlit)                       backend/ (FastAPI)                     freshness/ (TF/Keras + sklearn)
 ├─ app.py + 6 pages                          ├─ main.py  create_app(), prefix /api/v1   ├─ preprocessing.py  validate + letterbox 224
 ├─ api_client.py ──HTTP──► /products, …      ├─ api/health.py  GET /health (SELECT 1)   ├─ inference.py  FreshnessPredictor (CLI)
 │   (16 root-level paths, none exist) ✗      ├─ db/session.py  lazy engine, get_db      ├─ scoring.py  heuristic score + bands
 ├─ mock_data.py  ◄── default (USE_MOCK=True) ├─ db/base.py  naming convention, mixin    ├─ dataset.py  manifests + grouped folds
 └─ config.py  hard-coded demo logins         ├─ models/product.py  products table       ├─ train.py  features, evaluation, export
                                              └─ migrations/ (Alembic, 1 revision)        └─ build_*manifest.py
                                                        │
 core/config.py (pydantic-settings, .env) ─────────────►├──► MySQL 8.4 `retailvision` (service MySQL84, running)
 core/logging_config.py                                 │      tables: products, alembic_version
                                                        └──► SQLite (tests only)
```

**How the components communicate today:**
- `backend` → `core.config` → MySQL via SQLAlchemy/PyMySQL. **Working.**
- `freshness` → `core.config` (model directory) → `models/freshness/v2`. Used through the **CLI only**. No backend route imports `freshness`.
- `dashboard` → HTTP `requests` to `RETAILVISION_API_URL` (default `http://127.0.0.1:8000`) **without** the `/api/v1` prefix. In live mode every call fails:
  connection refused if no server is running, or 404 because the routes don't exist. In mock mode it never touches the network.
- `dashboard` does not import any project package. It runs as a standalone app from inside `dashboard/` with its own `requirements.txt`.

---

## 4. Directory structure analysis

| Path | Contents | Assessment |
|---|---|---|
| `backend/` | app factory, health route, DB base/session, `Product` model, Alembic env + 1 migration | Clean foundation. Functionally minimal |
| `core/` | `config.py` (Settings, `SecretStr` password, `URL.create`), `logging_config.py` | Good. `max_upload_mb` and `upload_dir` are defined but **unused** |
| `freshness/` | 7 modules (§6) | Most mature part of the project |
| `dashboard/` | Streamlit app, 6 pages, components, api_client, mock_data (815 lines), config | Polished UI, mock-only, no tests |
| `data/` | `DATASETS.md`, `annotations/` manifests, git-ignored `raw/` + `processed/` | Provenance well documented |
| `reports/freshness/` | `MODEL_CARD.md` (v2 + superseded v1), `evaluation_agrifreshnet.json`, `evaluation_fruqdb.json`, legacy `evaluation.json` (v1) | Complete. Legacy file name kept for v1 traceability |
| `tests/` | 9 files, 68 tests | Covers backend + freshness. **Nothing for the dashboard** |
| `business/`, `pricing/`, `notebooks/` | `.gitkeep` only | **Empty** |
| Root docs | `README.md`, `AGENTS.md`, `PROJECT_STATUS.md`, `DECISIONS.md`, `.env.example`, `alembic.ini`, `pyproject.toml`, `requirements*.txt` | `PROJECT_STATUS.md` is **stale** (says dashboard NOT STARTED; branch list outdated) |

---

## 5. Existing implementation (verified against source)

| Capability | Where | Verified how |
|---|---|---|
| Settings from `.env`, secret-safe DB URL | `core/config.py` | tests (`test_config.py`) |
| FastAPI app + `GET /api/v1/health` with DB check | `backend/main.py`, `backend/api/health.py` | tests (`test_health.py`, SQLite) |
| `products` table with non-negative price CHECKs, DECIMAL money | `backend/models/product.py`, migration `10b42c7a077e` | tests (`test_models.py`, `test_migrations.py`). `alembic current` on MySQL = `10b42c7a077e (head)` [Run] |
| Image validation + preprocessing | `freshness/preprocessing.py` | 12 tests |
| Heuristic score + bands | `freshness/scoring.py` | 21 tests |
| Dataset manifests, leakage-safe folds | `freshness/dataset.py`, `build_*manifest.py` | 17 tests incl. "no session straddles train/test" |
| Feature extraction, evaluation, export | `freshness/train.py` | outputs in `reports/freshness/*.json` [Recorded, not re-run: training prohibited in this audit] |
| Inference (v1 single-head, v2 two-head) | `freshness/inference.py` | 8 tests incl. real v1 and v2 models (both ran, not skipped) [Run] |
| Dashboard UI (7 pages) | `dashboard/` | Streamlit `AppTest` smoke run, mock mode: **7/7 pages render, 0 exceptions**. Live mode without backend: 0 exceptions, friendly connection errors [Run] |

---

## 6. Freshness AI audit

### 6.1 Pipeline
`load_image` (exists? → JPEG/PNG/WEBP → ≤40 MP → min side 64 px) → RGB conversion → `to_model_input` (letterbox on white, 224×224, 0–255). **EXIF orientation is not applied** (no `exif_transpose`),
so phone photos stored with a rotation tag reach the model sideways. Minor, easy fix in Phase 1
→ EfficientNet-B0 (frozen, ImageNet) → two Dense softmax heads folded from StandardScaler + LogisticRegression(C=0.1, balanced, seed 42).
The freshness head is trained on AgriFreshNET + FruQ-DB. The product head is trained on AgriFreshNET only (8 products).
`FreshnessPredictor.predict` returns condition, display name, confidence, probabilities, heuristic score, band, method id, model version,
suggested product + confidence, and limitations built from the model's own metadata.

### 6.2 Five tasks that must not be confused

| Task | Status | Evidence |
|---|---|---|
| 1. Freshness classification (visible condition, 3 classes) | **Implemented, evaluated, prototype accuracy** | MODEL_CARD v2, evaluation JSONs |
| 2. Product identification | **Implemented for 8 AgriFreshNET products only.** Always outputs one of the 8, with no "unknown" option | `export()` product head; 98.5% held-out |
| 3. Freshness score 0–100 | **Experimental heuristic** `100·P(Fresh)+50·P(Mild)`. Not calibrated, not validated against any measured freshness quantity | `freshness/scoring.py` docstring, MODEL_CARD |
| 4. Remaining shelf-life prediction | **Not implemented.** Deliberately rejected (D-25): AgriFreshNET day ranges are class-level, not per-photo ages | `DECISIONS.md` D-25 |
| 5. Food-safety assessment | **Not implemented and not possible from RGB images.** The limitations text states it | `GENERAL_LIMITATIONS` in `inference.py` |

### 6.3 Unsupported input handling

| Case | Behaviour | Assessment |
|---|---|---|
| Missing file | `ImageValidationError("File not found…")` | OK (tested) |
| Non-image / wrong format / tiny / huge | Rejected before inference | OK (tested) |
| **Unsupported produce (e.g. apple, onion)** | **Accepted.** Gets a condition and a confident-looking product from the 8 known | **Gap.** No open-set or out-of-distribution rejection |
| Non-produce image | Accepted and classified | **Gap** |
| Byte-size upload limit | `max_upload_mb=10` setting exists but nothing enforces it (no upload route yet) | Gap for Phase 2 |
| Output consistency | Probabilities renormalised and rounded. Score clipped 0–100. Band raises if out of range | OK (tested) |

---

## 7. Dataset audit [Recorded in `data/DATASETS.md`; manifests re-checked by tests today]

| | FruQ-DB | AgriFreshNET |
|---|---|---|
| Source / license | Zenodo 10.5281/zenodo.7224690, CC BY 4.0 | Mendeley 10.17632/42m5tb7yv9.1, CC BY 4.0 |
| Images | 5,647 PNG 224×224 | 14,160 JPEG 512×512 (Processed Data). Raw Data **not obtained** |
| Effective sample | **13 physical items** (time-lapse) | **5,174 originals in 101 capture sessions** (63% of files are pre-augmented copies) |
| Products | 11 (visually identified, not dataset labels) | 8 (folder labels): banana, bitter melon, cucumber, eggplant, orange, papaya, pineapple, tomato |
| Classes (orig.) | Fresh 2,182 · Mild 1,364 · Rotten 2,101 | Fresh 1,911 · Mild 1,640 · Rotten 1,623 (originals after cleaning) |
| Cleaning | Stray `.lnk` skipped | 17 cross-label duplicate originals removed (+ their augmentations); 9 within-class duplicates reduced to one |
| Split | Leave-one-item-out (13 folds) | 5-fold StratifiedGroupKFold by session. Augmented copies train-only. Each original tested once |
| Leakage controls tested | yes (`test_freshness_dataset.py`) | yes (`test_agrifreshnet.py`: sessions pure, no straddling, every original tested once) |
| Known bias | Lab backgrounds, 1 item per product, strawberry has no Fresh | Severe class imbalance per product (e.g. Rotten cucumber 47, Semi-Fresh papaya 49) |

**Not in either dataset:** apple (in the dashboard catalogue and, per the earlier review, in the proposal's initial scope), onion, and any packaged goods.

---

## 8. Model performance and limitations [Recorded: `reports/freshness/evaluation_*.json`, committed 1627b19]

Selected v2 (EfficientNet-B0, trained on both datasets), held-out:

| Metric | AgriFreshNET (unseen sessions) | FruQ-DB (unseen items) |
|---|---|---|
| Accuracy / macro-F1 | 49.0% / 0.498 | 50.8% / 0.486 |
| F1 Fresh / Semi-Fresh / Rotten | 0.530 / 0.272 / 0.693 | 0.535 / 0.253 / 0.671 |
| Rotten predicted Fresh | 4.4% | 7.4% |
| Probability ECE (calibration error) | 0.42 | 0.42 |
| Score mean Fresh / Semi / Rotten | 75.1 / 68.4 / 20.8 | 68.1 / **70.2** / 22.1 |
| Score AUC rotten-vs-rest / fresh-vs-rest | 0.903 / 0.745 | 0.866 / 0.710 |
| Product identification | 98.5% acc, macro-F1 0.983 | n/a |

Confusion matrices (rows true, cols predicted; Fresh, Mild, Rotten): AFN `[[1039,822,50],[900,470,270],[71,523,1029]]`;
FruQ `[[1132,689,361],[761,383,220],[155,591,1355]]`.

**Interpretation:**
- On the same features, a random image split scored **91.9%**. The ~49% grouped result is the honest estimate, because session identity leaks under random splits.
- The model is useful for **"rotten vs not rotten"**. It is **close to chance for Fresh vs Semi-Fresh**.
- **Confidence is not a probability of correctness** (ECE 0.42: badly overconfident).
- Per-product accuracy ranges from 72% (bitter melon) to **19% (eggplant, below chance)**, and down to 0% for strawberry on FruQ-DB.
- **Not production-ready.** Not tested on the project's own shop photos.

---

## 9. Backend audit [Source review + tests run 2026-12-05]

| Area | Finding |
|---|---|
| Startup | `create_app()` sets up logging and mounts the health router under `/api/v1`. A module-level `app` exists for uvicorn. (Live uvicorn run not repeated today; recorded working 2026-11-20) |
| Routing | **Only `GET /api/v1/health`.** No product, freshness, inventory, sales, pricing, forecast, expense, alert, health-score or RFID routes |
| Config / env | pydantic-settings reads `.env`. `DB_PASSWORD` is a `SecretStr`. `DATABASE_URL` overrides. `.env.example` contains placeholders only (`change-me`) |
| DB session | Lazy cached engine with `pool_pre_ping`. `get_db` always closes |
| Error handling | Health catches `SQLAlchemyError`, logs server-side and returns `degraded` without leaking details. No global exception handlers yet |
| Validation | No request bodies exist yet, so no Pydantic request/response schemas |
| Logging | Basic `logging` config, level from settings |
| Security | No authentication or authorisation. No CORS config (not needed for server-side Streamlit calls). No upload endpoint yet, so no upload limits are enforced |
| `/` route | Returns 404 (only `/docs` and `/api/v1/health`) |
| Tests | 2 health tests, 3 config tests (SQLite) |

## 10. Database audit

| Item | Finding |
|---|---|
| Technology | **MySQL 8.4** (service `MySQL84`, **Running**, Automatic) [Run]. DB `retailvision`, utf8mb4 [Recorded] |
| Driver | PyMySQL + cryptography (MySQL 8 auth) |
| Schema | `products` only (id, name unique, category, unit, purchase_price DECIMAL(10,2), selling_price DECIMAL(10,2), is_active, timestamps, 2 CHECKs) |
| Migrations | Alembic, 1 revision `10b42c7a077e`. MySQL is at head [Run: `alembic current`]. Upgrade/downgrade tested on SQLite |
| Gap against dashboard contract | The dashboard's product model has `type` (fresh/packaged), `base_price`, `cost_price`, `barcode`, `reorder_point`. Batches, inventory, sales, expenses, alerts and RFID tables **do not exist** |
| Proposal conflict | The proposal (earlier review) specified PostgreSQL. **MySQL is implemented and must not be switched without owner approval** |

---

## 11. IoT / hardware audit [Source search 2026-12-05: no matches for esp32/mqtt/sensor in project code]

| Component | Status |
|---|---|
| ESP32 / ESP32-S3 firmware | Not implemented (no firmware, no hardware folder) |
| Camera module | Not implemented (the dashboard has a browser `st.camera_input` tab, which is not an IoT camera) |
| Temperature / humidity (BME280) | Not implemented |
| Gas / air quality (SGP40) | Not implemented |
| Load cell + HX711 | Not implemented |
| MQTT | Not implemented (`paho-mqtt` not installed, no broker config) |
| Sensor ingestion API / storage | Not implemented |
| Real-time monitoring / alerts | **Mock only.** The dashboard shows seeded "storage" alerts and a 30-second auto-refresh of mock data |
| RFID | **Mock only** (`/rfid/unregistered`, `/rfid/register` in mock_data). Not in README or AGENTS scope |

No sensor data exists, and none should be fabricated (AGENTS.md §3.16).

---

## 12. Inventory and business-logic audit

All of the following exist **only as dashboard mock data** (`dashboard/mock_data.py`). There is no backend or database implementation.

| Function | Mock behaviour | Real implementation |
|---|---|---|
| Products | 6 seeded (Tomato, Banana, Apple, Biscuits, Chips, Noodles) | `products` table only, no API |
| Stock batches / FEFO / expiry | Seeded batches with `days_left`; OCR expiry scan simulated with random confidence | None |
| Stock movements | None (quantity overwritten via `PUT /inventory/{id}`) | None |
| Reorder alerts | `quantity <= reorder_point` | None |
| Sales | Seeded random history, manual entry, CSV upload | None |
| Revenue analytics | Computed from mock sales | None |
| Demand forecast | **7-day mean × hard-coded weekday factors, labelled "XGBoost Forecast"; `mae_xgb: 2.4`, `mae_baseline: 4.1` are constants** | None |
| Shelf-life prediction | None | None. Blocked by data (no per-item longitudinal labels) |
| Dynamic pricing | Fixed discount tiers by mock freshness class / days to expiry. **No cost or minimum-margin floor** (e.g. Tomato cost ₹28, base ₹40, 60% "Spoiled" discount → ₹16). "Apply price" only sets session state | None |
| Expenses | Seeded monthly categories, add form | None |
| Business health | **Rule on open-alert/low-stock counts, then hard-coded "probability" 0.65/0.72/0.86 and fixed factor impacts** presented like model explanations | None |

---

## 13. Security audit

| # | Finding | Severity |
|---|---|---|
| S1 | `dashboard/config.py` hard-codes plaintext logins (`owner`/`retail123`, `staff`/`shop123`), and the login page **displays them** in a "Demo credentials" expander. Auth is client-side session state only, and the backend has no auth | High once the app holds real data. Acceptable only as a labelled demo |
| S2 | `.env` is git-ignored. `.env.example` has placeholders only. No secrets found in tracked files | OK |
| S3 | DB password handled as `SecretStr`. URL built with `URL.create` (escaping). ORM use means no raw SQL string building | OK |
| S4 | Image validation (format, pixel bomb, min size) exists, but the **byte-size limit is not enforced** anywhere yet | Medium (Phase 2) |
| S5 | Health endpoint hides DB error details from clients | OK |
| S6 | Dashboard renders OCR text as HTML, but `_highlight_ocr_dates` calls `html.escape` before inserting highlight spans | OK (verified in source) |
| S7 | No rate limiting, no CORS policy, no HTTPS. Local development only | Note for deployment |

---

## 14. Testing results

**Executed during this audit [Run 2026-12-05]:**

| Suite | Discovered | Passed | Failed | Skipped |
|---|---|---|---|---|
| `pytest tests` (SQLite; real v1/v2 models present) | 68 | **68** | 0 | 0 |

Per file: agrifreshnet 12 · config 3 · freshness_dataset 5 · freshness_inference 8 · preprocessing 12 · scoring 21 · health 2 · migrations 1 · models 4.
Runtime 32 s. One third-party warning (Starlette `httpx` deprecation).

**Other checks run today:** `alembic current` on MySQL → `10b42c7a077e (head)`. MySQL84 service Running. Dashboard `AppTest` smoke run: 7/7 pages render with 0 exceptions
in mock mode, and with graceful errors in live mode with no backend. Streamlit emits `use_container_width` deprecation warnings throughout the dashboard.

**Not executed today:** training/evaluation (prohibited; results recorded in the JSON reports), a live uvicorn server, `/health` against MySQL
(recorded OK 2026-11-20), a dashboard browser session.

**Untested functionality:** the whole dashboard (no automated tests), the dashboard↔backend contract, and end-to-end flows.

**Dependency conflict (found by inspection):** `dashboard/requirements.txt` pins streamlit 1.44.1, plotly 6.0.1, pandas 2.2.3, pillow 11.1.0,
requests 2.32.3. Root `requirements.txt` pins streamlit 1.67.0, plotly 7.1.0, pandas 3.1.1, pillow 13.0.0, requests 2.34.2. The `.venv` has the root versions,
and the dashboard runs under them with deprecation warnings.

---

## 15. Project proposal alignment

**The proposal/abstract PDF is not in the repository**, and no requirements document is tracked. It was **not re-inspected in this audit**.
The points below come from my review of the PDF the owner supplied in an earlier session ("AI and IoT Integrated Adaptive Market
Intelligence System for Freshness-Aware Dynamic Pricing and Inventory Management in MSMEs"). Treat them as **recorded, needing owner confirmation**.

| Proposal element (earlier review) | Repository reality |
|---|---|
| FastAPI backend | Matches (minimal) |
| PostgreSQL | **Conflict:** MySQL implemented and running |
| React dashboard | **Conflict:** Streamlit dashboard implemented (mock) |
| MQTT + ESP32-S3 + TinyML + SGP40/BME280/HX711/(AS7341) | Not implemented, no hardware |
| Initial produce: banana, apple, orange | Banana and orange supported. **Apple is in no dataset**. 6 further products supported |
| Classes: Fresh / Ripening / Overripe / Spoilage Suspected | **Conflict:** datasets and model have 3 classes (Fresh / Semi-Fresh / Rotten) |
| EfficientNet-B0 vs MobileNetV3 comparison | Done (MODEL_CARD v2) |
| Leakage-aware batch splits | Done (session/item grouping) |
| XGBoost shelf-life, demand and sensor models | Not implemented. Shelf life is blocked by data. The dashboard falsely labels a moving average as "XGBoost" |
| Constrained expected-profit pricing with retailer approval + audit log | Not implemented (mock tiers without margin floor) |
| FEFO, reorder point, safety stock | Not implemented (mock reorder flag only) |

Elements in the repository but **not in README/AGENTS scope** (added by the dashboard): packaged goods, OCR expiry scanning, barcodes, RFID.
These need an owner scope decision.

README alignment: §4.6 electricity and §4.7 "MSME health prediction using ML" are listed as modules but are only mocked. README §10
("currently focusing on dataset collection…") is accurate. The README does not mention the dashboard's mock mode.

---

## 16. Technical risks

| # | Risk | Impact |
|---|---|---|
| R1 | Mock outputs look like real ML (XGBoost MAE, health probability, factor impacts, random freshness grades) | Examiners or users may take them as results. Violates AGENTS.md honesty rules if presented unlabelled |
| R2 | Freshness model accuracy ~50% and Semi-Fresh near chance | Pricing decisions driven by Semi-Fresh calls are unreliable |
| R3 | No unsupported-product rejection | Apple/onion photos get confident wrong product and condition |
| R4 | Dashboard↔model contract mismatch (labels `Near-expiry/Spoiled` vs `Mild/Rotten`; `score` vs `freshness_score`; probability keys; root paths vs `/api/v1`) | Integration breaks or mislabels results ("Near-expiry" implies a time estimate the model does not make) |
| R5 | Dashboard `API_TIMEOUT_SECONDS = 3`, but loading the TF model takes several seconds | First freshness request would time out unless the model is preloaded at API startup |
| R6 | Shelf-life and demand models need data that does not exist (longitudinal item observations; real sales history) | Phases 5–6 cannot be validated until data is collected |
| R7 | Integrated work exists only on a feature branch. `main` lacks backend/ML. Local `main` is stale | Team members working from `main` miss most of the project |
| R8 | Two conflicting dependency pin sets | Non-reproducible environment for teammates |
| R9 | Stack/scope conflicts with the proposal are unresolved | Rework risk if decided late |

## 17. Critical issues (ranked)

1. **No integration:** the dashboard is 100% mock. The trained model and DB are unreachable from the UI (§3, §12).
2. **Fabricated-looking metrics in the mock UI** ("XGBoost" forecast with constant MAE, health probability and factors) (§12, R1).
3. **Freshness reliability:** Fresh vs Semi-Fresh near chance, overconfident probabilities, no unsupported-product rejection (§6.3, §8).
4. **Contract and label mismatch** between the dashboard and the model/backend, including the "Near-expiry" semantics (R4, R5).
5. **Unresolved owner decisions:** stack (MySQL/Streamlit vs PostgreSQL/React), produce and class scope, packaged/OCR/RFID scope, merge strategy into `main` (§15).

Also: hard-coded displayed credentials (S1), stale `PROJECT_STATUS.md`, conflicting requirement pins.

## 18. Recommended immediate next steps

1. **Owner decisions** (see `IMPLEMENTATION_ROADMAP.md` §Decisions): confirm MySQL + FastAPI + Streamlit; 3-class labels; produce scope; packaged/OCR/RFID scope; when and how to PR into `main`.
2. **Phase 1 (short): freshness stabilisation.** Temperature-scale the probabilities on grouped folds. Add an "unsupported/uncertain" outcome from product confidence and the class margin. Fix the label mapping used by the UI.
3. **Phase 2: upload → inference → DB → dashboard.** Add `POST /api/v1/freshness/analyze` with a size limit, a `freshness_analyses` table + migration, preloading of the model at startup, and the dashboard's freshness page switched to the real endpoint with honest labels.
4. In parallel, small and safe: label every mock page as **"DEMO DATA"**, rename the "XGBoost" forecast as a mock, unify the requirement pins, and update `PROJECT_STATUS.md`.
