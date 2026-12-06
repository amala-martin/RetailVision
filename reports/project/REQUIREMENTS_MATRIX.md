# RetailVision AI — Requirements Matrix

Audit of `feature/retailvision-upload` @ `f272dbd`, 2026-12-05. Requirements come from README §4–6, AGENTS.md §3 and the owner's intended system
description (the proposal PDF is **not in the repository**; see MASTER_AUDIT §15).
"Run" = executed in this audit. "Recorded" = committed report, not re-run.

Allowed statuses: IMPLEMENTED AND VERIFIED · IMPLEMENTED BUT NOT VERIFIED · PARTIALLY IMPLEMENTED · NOT IMPLEMENTED · BLOCKED BY DATA · REQUIRES OWNER DECISION.

## Foundations

| Requirement | Existing implementation | Evidence | Status | Remaining work |
|---|---|---|---|---|
| Config via env, secrets out of Git | `core/config.py`, `.env.example` placeholders, `.gitignore` | `test_config.py` 3/3 (Run); `git check-ignore` (Run); no secrets in tracked files | IMPLEMENTED AND VERIFIED | — |
| Logging | `core/logging_config.py` | Used by app and CLI; no dedicated test | IMPLEMENTED BUT NOT VERIFIED | Structured request logging in Phase 2 |
| Dependency management | `requirements.txt`, `requirements-dev.txt`, `pyproject.toml`; separate `dashboard/requirements.txt` | Pins conflict (streamlit 1.44.1 vs 1.67.0, pandas 2.2.3 vs 3.1.1, …) | PARTIALLY IMPLEMENTED | Single pin set |
| Datasets/weights kept out of Git | `.gitignore` rules | `git ls-files` shows no weights/images (Run) | IMPLEMENTED AND VERIFIED | — |

## Freshness AI

| Requirement | Existing implementation | Evidence | Status | Remaining work |
|---|---|---|---|---|
| Dataset provenance and licensing | `data/DATASETS.md` (FruQ-DB, AgriFreshNET, CC BY 4.0) | Document + manifests | IMPLEMENTED AND VERIFIED | — |
| Dataset cleaning (duplicates, augmentation) | `build_agrifreshnet_manifest.py` | `test_agrifreshnet.py` manifest integrity (Run) | IMPLEMENTED AND VERIFIED | — |
| Leakage-safe splits | `dataset.py` leave-one-item-out / session StratifiedGroupKFold | `test_folds_are_leakage_safe`, `test_freshness_dataset.py` (Run) | IMPLEMENTED AND VERIFIED | — |
| Image validation (type, size, missing file) | `preprocessing.load_image` | 12 tests (Run) | IMPLEMENTED AND VERIFIED | EXIF orientation not applied |
| Upload byte-size limit | `max_upload_mb` setting only | No code reads it (source search) | NOT IMPLEMENTED | Enforce in upload endpoint (Phase 2) |
| Freshness classification (Fresh/Semi-Fresh/Rotten) | Model v2 EfficientNet-B0 + LR | MODEL_CARD v2; held-out acc 49.0% (AFN) / 50.8% (FruQ) (Recorded); real-model inference test passes (Run) | IMPLEMENTED AND VERIFIED | Prototype accuracy only. Calibration, own-photo validation; Semi-Fresh F1 ≈ 0.26 |
| Model comparison and baseline | hist, MNv3S, MNv3L, EffB0 × within/cross/combined | `evaluation_*.json` (Recorded) | IMPLEMENTED AND VERIFIED | — |
| Per-class metrics, confusion matrix | In evaluation JSONs and MODEL_CARD | Recorded | IMPLEMENTED AND VERIFIED | — |
| Probability calibration | ECE measured (0.42), not corrected | evaluation JSONs (Recorded) | PARTIALLY IMPLEMENTED | Temperature scaling (Phase 1) |
| 0–100 freshness score | Heuristic `100·P(Fresh)+50·P(Mild)` | `scoring.py`, 21 tests (Run); AUC rotten-vs-rest 0.90/0.87 (Recorded) | IMPLEMENTED BUT NOT VERIFIED | Experimental heuristic, not validated against measured freshness. Validation needs graded ground truth |
| Product identification | v2 product head, 8 products | 98.5% held-out (Recorded); test with real v2 (Run) | IMPLEMENTED AND VERIFIED | Covers 8 products only. Unknown-product rejection |
| Unsupported product / non-produce rejection | None | Source review | NOT IMPLEMENTED | Phase 1 open-set thresholds |
| Produce scope incl. apple (proposal/dashboard) | Apple in no dataset | DATASETS.md | BLOCKED BY DATA | Collect apple data or drop (D3) |
| 4-class scheme (proposal) | 3 classes implemented | Model metadata | REQUIRES OWNER DECISION | D2 |
| Shelf-life estimation | None (D-25 rejects folder day ranges) | DECISIONS.md | BLOCKED BY DATA | Longitudinal own-photo collection (Phase 6) |
| Visible damage area % | None | Source review | NOT IMPLEMENTED | Needs segmentation labels (blocked by data) |
| Food-safety assessment | Explicitly out of scope (limitations text) | `inference.py` | NOT IMPLEMENTED | Not achievable from RGB images; keep the disclaimer |
| Inference CLI | `python -m freshness.inference` | Run in an earlier session; tests (Run) | IMPLEMENTED AND VERIFIED | — |

## Backend and database

| Requirement | Existing implementation | Evidence | Status | Remaining work |
|---|---|---|---|---|
| FastAPI app + health endpoint | `backend/main.py`, `api/health.py` | `test_health.py` 2/2 (Run) | IMPLEMENTED AND VERIFIED | `/` redirect |
| MySQL database | MySQL 8.4 service, DB `retailvision` | Service Running; `alembic current` = head (Run) | IMPLEMENTED AND VERIFIED | — |
| Migrations | Alembic, 1 revision | `test_migrations.py` (Run) | IMPLEMENTED AND VERIFIED | New revisions per phase |
| Product model | `products` table | `test_models.py` 4/4 (Run) | PARTIALLY IMPLEMENTED | No API; lacks type/reorder/min-margin fields the dashboard needs |
| Freshness upload API + stored results | None | No route (source) | NOT IMPLEMENTED | Phase 2 |
| API validation / error schema | None beyond health | Source | NOT IMPLEMENTED | Phase 2 |
| Authentication/authorisation | None in backend; client-side demo login in dashboard | `dashboard/config.py` | NOT IMPLEMENTED | Phase 10 (D5) |
| Database technology vs proposal (PostgreSQL) | MySQL | — | REQUIRES OWNER DECISION | D1 (recommend keep MySQL) |

## Business functionality

| Requirement | Existing implementation | Evidence | Status | Remaining work |
|---|---|---|---|---|
| Inventory: stock quantities | Dashboard mock only | `mock_data.py`; no backend route/table | NOT IMPLEMENTED | Phase 3 |
| Stock batches, expiry tracking | Dashboard mock only | same | NOT IMPLEMENTED | Phase 3 |
| Stock movements / audit trail | None | Source | NOT IMPLEMENTED | Phase 3 |
| FEFO | None (mock sorts batches by days_left for display) | Source | NOT IMPLEMENTED | Phase 3 |
| Reorder alerts | Mock rule `qty ≤ reorder_point` | `mock_get_reorder` | NOT IMPLEMENTED | Phase 3 (+ safety stock) |
| Packaged goods, OCR expiry scan, barcode | Mock only (simulated OCR) | `mock_scan_expiry` | REQUIRES OWNER DECISION | D4 |
| RFID tag registration | Mock only | `mock_register_rfid` | REQUIRES OWNER DECISION | D4 |
| Sales transactions / history | Mock only | `mock_record_sale` | NOT IMPLEMENTED | Phase 4 |
| Revenue / product performance analytics | Mock only | `mock_get_sales_analytics` | NOT IMPLEMENTED | Phase 4 |
| Demand forecasting with baselines | Mock: 7-day mean × fixed weekday factors, labelled "XGBoost", constant MAE 2.4/4.1 | `mock_get_forecast` | NOT IMPLEMENTED | Phase 5; needs real sales history (BLOCKED BY DATA until collected) |
| Dynamic pricing (explainable, constraint-safe) | Mock discount tiers; no cost/margin floor | `mock_get_pricing`, `mock_predict_freshness` | NOT IMPLEMENTED | Phase 7 |
| Retailer approval + pricing history | "Apply price" stores to session state only | `1_Freshness_Check.py` | NOT IMPLEMENTED | Phase 7 |
| Electricity / operating expense analysis | Mock monthly categories + add form | `mock_get_expenses` | NOT IMPLEMENTED | Real bills needed; Phase 10 |
| MSME business health | Mock rule + hard-coded probability/factors | `mock_get_business_health` | NOT IMPLEMENTED | Documented rule-based index; ML only with labelled outcomes |

## IoT

| Requirement | Existing implementation | Evidence | Status | Remaining work |
|---|---|---|---|---|
| ESP32/ESP32-S3 firmware | None | No files (search) | REQUIRES OWNER DECISION | D8 hardware |
| Camera module (IoT) | None (browser camera input only) | `1_Freshness_Check.py` | NOT IMPLEMENTED | Phase 8 |
| Temperature/humidity, gas, load cell (HX711) | None | Search: no matches | NOT IMPLEMENTED | Phase 8 (needs hardware) |
| MQTT communication | None; `paho-mqtt` not installed | Run: import check | NOT IMPLEMENTED | Phase 8 (D1) |
| Sensor ingestion / real-time monitoring / sensor alerts | Mock "storage" alerts only | `mock_data.py` | NOT IMPLEMENTED | Phase 8 |
| Multimodal (image + sensor) model | None | — | BLOCKED BY DATA | Phase 9 |

## Dashboard and integration

| Requirement | Existing implementation | Evidence | Status | Remaining work |
|---|---|---|---|---|
| Retailer dashboard UI (7 pages) | `dashboard/` Streamlit | AppTest: 7/7 pages render, 0 exceptions in mock and live-no-backend modes (Run) | PARTIALLY IMPLEMENTED | UI complete, all data mock. Connect to real APIs; label demo data |
| Dashboard ↔ backend contract | `api_client.py` calls 16 root-level paths | Backend exposes only `/api/v1/health` (source) | NOT IMPLEMENTED | Align paths, labels, fields (Phases 2–4) |
| Dashboard uses real freshness model | Mock random grades (`Near-expiry`/`Spoiled`) | `mock_predict_freshness` | NOT IMPLEMENTED | Phase 2 |
| Honest labelling of mock/experimental output | Sidebar says "Mock Data Mode"; pages show "XGBoost" and probabilities as if real | `components.py:278`, page 4 and page 6 | PARTIALLY IMPLEMENTED | "DEMO DATA" banners; remove constants |
| Dashboard automated tests | None | `tests/` has none | NOT IMPLEMENTED | AppTest smoke tests |
| End-to-end vertical slice (image → score → stored → dashboard → price) | Image → score works via CLI only | — | PARTIALLY IMPLEMENTED | Phases 2 + 7 |
| Deployment documentation | Local setup in README | README §7 | PARTIALLY IMPLEMENTED | Phase 11 |
| Dashboard technology vs proposal (React) | Streamlit | — | REQUIRES OWNER DECISION | D1 (recommend keep Streamlit) |
| Project tracking docs current | `PROJECT_STATUS.md`, `DECISIONS.md` | PROJECT_STATUS says dashboard NOT STARTED (stale) | PARTIALLY IMPLEMENTED | Update after approval |
