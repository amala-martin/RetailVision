# RetailVision: Complete Project Documentation

**Audit date:** 2026-12-12 · **Branch:** `feature/retailvision-upload` · **HEAD:** `1631ab0` · **Database migration head:** `a3bc3e472ea6`

How this document was produced:
- Everything here was checked against the source code, configuration, database, tests and Git history on the audit date.
- Hardware facts come from the project documents in `D:\Main Project` and from the owner's confirmation on 2026-12-12.
- **Verified** means it was run or inspected. **Planned** means it exists only in documents. Anything else is labelled.
- No application code, database data or Git history was changed during this audit.

---

## Table of contents
1. [Executive summary](#1-executive-summary)
2. [Problem statement and objectives](#2-problem-statement-and-objectives)
3. [Complete system architecture](#3-complete-system-architecture)
4. [Repository structure](#4-repository-structure)
5. [Backend](#5-backend)
6. [Frontend (dashboard)](#6-frontend-dashboard)
7. [Database schema and ER diagram](#7-database-schema-and-er-diagram)
8. [AI / machine learning](#8-ai--machine-learning)
9. [Inventory workflow](#9-inventory-workflow)
10. [Hardware and IoT architecture](#10-hardware-and-iot-architecture)
11. [API documentation](#11-api-documentation)
12. [Testing report](#12-testing-report)
13. [Implementation matrix](#13-implementation-matrix)
14. [Known issues and technical debt](#14-known-issues-and-technical-debt)
15. [Future development roadmap](#15-future-development-roadmap)
16. [Setup and execution on Windows](#16-setup-and-execution-on-windows)
17. [Git and development status](#17-git-and-development-status)
18. [Glossary](#18-glossary)

---

## 1. Executive summary

RetailVision is a B.Tech final-year project. The goal is an affordable "smart assistant" for small fruit, vegetable and
grocery shops (MSMEs: micro, small and medium enterprises). It is meant to:
- look at produce and judge its visible freshness;
- keep track of stock by delivery batch, with expiry dates;
- eventually combine sensors (temperature, humidity, gas, weight, RFID) with sales history;
- suggest reorders and discounts that reduce waste.

**What genuinely works today, against the real local MySQL database:**
- **Freshness check.** Upload a photo in the dashboard. The FastAPI backend runs the freshness model (v3) and returns:
  - a condition: Fresh, Semi-Fresh or Rotten;
  - calibrated probabilities;
  - an *experimental* 0–100 score;
  - a guess of which of 8 supported products it is.

  The result is saved in MySQL; the photo itself is never stored. Photos that don't look like a supported product are rejected.
- **Product and inventory foundation:**
  - products with SKU, prices, reorder point and default shelf life;
  - stock batches: receive, stock count, discard;
  - expiry dates, either printed or estimated;
  - derived stock levels and alerts: low stock, expiring soon, expired, poor latest freshness check;
  - freshness checks linked to batches.
- **Dashboard pages using real data:** Freshness Check, Inventory (live mode), the Packaged Expiry batch list and the Overview's inventory figures.

**What does not exist yet:**
- sales recording, automatic stock deduction and FEFO (first expiry, first out);
- demand forecasting, dynamic pricing, expense analytics, business-health scoring;
- OCR expiry reading, RFID, all IoT/sensor integration, user authentication, deployment.

The dashboard pages for these show **demo (mock) data** or "Not connected yet".

**Hardware:**
- The selected components have been **bought but not wired or tested**: ESP32-S3 WROOM N16R8 board with OV3660 camera, BME688, DHT22, HX711 + load cell, RC522 RFID, 16×2 LCD.
- There is no firmware and no sensor API in the repository.

**Honest AI status:**
- The freshness model's accuracy on held-out data is about **49–51%** for three classes. Random guessing would give ~33%.
- It detects **rotten** produce reasonably well and **Semi-Fresh** produce poorly (F1 ≈ 0.26).
- Calibration made its confidence honest; it did not make it more accurate.
- It has **never been validated on photos from a real shop**.

---

## 2. Problem statement and objectives

### The problem (from README.md and the team proposal)
Small grocery shops lose money in four ways:
- Produce spoils before it is sold.
- Stock is tracked on paper or from memory.
- Prices are not adjusted as items age.
- Owners have little insight into sales, expenses (for example electricity) or overall business health.

Checking freshness by eye is inconsistent and time-consuming.

*Example:* a shop receives 30 kg of tomatoes on Monday. By Thursday some are soft. Nobody notices until Saturday, when 6 kg have to be thrown away. If the shop had seen on Wednesday that this batch was ageing, it could have discounted those tomatoes and sold them.

### Intended users
| User | What they need |
|---|---|
| Shop owner / manager | Stock levels, expiry warnings, freshness of each delivery, reorder and discount suggestions, sales and expense overview |
| Staff | Quick freshness check with a phone camera, recording deliveries and stock counts |
| (Future) store hardware | Smart tray/shelf sensors sending readings automatically |

### Objectives (README §3, checked against code)
| Objective | State on 2026-12-12 |
|---|---|
| Computer-vision freshness detection | Working prototype (v3), ~50% held-out accuracy |
| Numerical freshness score | Working, **experimental heuristic** |
| Inventory and sales monitoring | Inventory foundation working; sales not started |
| Freshness-based dynamic pricing | Not started (demo screen only) |
| Electricity/expense analysis | Not started (demo screen only) |
| MSME business-health prediction | Not started (demo screen only) |
| Interactive dashboard | Partially live |
| IoT data collection | Hardware bought, not integrated |

### How it differs from an ordinary inventory system
An ordinary system knows "we have 35 kg of tomatoes". RetailVision is designed to know:
- *which deliveries* (batches) those 35 kg came from;
- when each delivery expires;
- what each batch *looks like*, from freshness checks over time.

In future it should also know:
- the storage conditions, from sensors;
- what weight has gone, from the load cell.

So decisions can be made per batch, for example "discount the Monday tomatoes, keep the Wednesday ones at full price".
The batch and freshness parts exist; the sensors, sales and pricing do not yet.

### The complete intended workflow
```mermaid
flowchart LR
    A[Delivery arrives] --> B[Record batch: product, qty, date, supplier, expiry]
    B --> C[Freshness check photo<br/>phone now / ESP32 camera later]
    C --> D[Model v3: condition + score]
    D --> E[(MySQL)]
    B --> E
    F[Sales at counter<br/>NOT BUILT] -.-> G[Deduct stock FEFO<br/>NOT BUILT]
    G -.-> E
    H[Sensors: BME688, DHT22, load cell, RFID<br/>NOT BUILT] -.-> E
    E --> I[Dashboard: stock, expiry, freshness alerts]
    E -.-> J[Forecast, pricing, business health<br/>NOT BUILT]
```
Solid lines exist and are verified. Dotted lines are planned.

### The 14 questions in short
| Question | Answer as of today |
|---|---|
| What happens when products arrive? | Staff record a **stock batch** (Inventory page → "Receive stock", or `POST /api/v1/batches`). Expiry is the printed date, otherwise *estimated* from the product's default shelf life |
| How are products identified? | (a) The user picks the product in the UI, or (b) the model's product head suggests one of 8 trained products. RFID and barcode identification are not built |
| How is freshness monitored? | Manual photo checks with model v3, optionally linked to a batch; batch history is kept. No automatic camera monitoring yet |
| How are expiry dates tracked? | `stock_batches.expiry_date` + `expiry_source` ("label" or "estimated"); status (expired / expiring soon / ok / unknown) computed when read. OCR reading of printed dates is not built |
| How is inventory managed? | Stock = sum of remaining quantity in active batches; manual stock counts and discards; low-stock alerts against a reorder point |
| How will demand be predicted? | Not built. Needs recorded sales first; plan: simple baselines (moving average, seasonal naive) before any ML (see §15) |
| How will it help decisions? | Today: expiry, low-stock and "check this batch" alerts. Planned: reorder quantities, discount suggestions, business-health report |

---

## 3. Complete system architecture

```mermaid
flowchart TB
    subgraph Client["Browser (shop PC / phone on same PC)"]
        UI[Streamlit dashboard<br/>dashboard/app.py + pages/]
    end
    subgraph Dash["Streamlit server process (Python)"]
        AC[dashboard/api_client.py<br/>HTTP client + mock switch]
        MD[dashboard/mock_data.py<br/>in-memory demo data]
        FV[dashboard/freshness_view.py]
        IB[dashboard/inventory_batches.py]
    end
    subgraph API["FastAPI process (uvicorn, port 8000)"]
        R[backend/api/*: routers]
        S[backend/services/*: business rules]
        M[freshness/inference.py<br/>FreshnessPredictor, model v3]
        O[backend/models/*: SQLAlchemy ORM]
    end
    DB[(MySQL 8.4<br/>retailvision)]
    W[models/freshness/v3/model.keras<br/>git-ignored weights]
    HW[ESP32-S3 + sensors<br/>PLANNED, not connected]

    UI <--> Dash
    AC -- "USE_MOCK=true" --> MD
    AC -- "HTTP JSON / multipart<br/>/api/v1/*" --> R
    R --> S --> O --> DB
    S --> M --> W
    HW -. "planned HTTP or MQTT" .-> R
```

**Layers and their responsibilities:**
| Layer | Location | Responsibility |
|---|---|---|
| Presentation | `dashboard/` | Pages, forms, charts. Talks only to the API (or to mock data in demo mode) |
| API | `backend/api/` | HTTP routes, request validation (Pydantic), status codes |
| Business logic | `backend/services/` | Freshness workflow, inventory rules, derived views |
| Persistence | `backend/models/`, `backend/db/`, `backend/migrations/` | Tables, sessions, schema migrations |
| ML | `freshness/` | Preprocessing, training, evaluation, calibration, inference |
| Shared config | `core/` | `.env` settings (pydantic-settings), logging |

The Streamlit server is a Python process that calls the API from the server side. The browser never talks to the API
directly, so CORS is not needed.

---

## 4. Repository structure

117 tracked files (`git ls-files`). Datasets, weights, `.env` and backups are git-ignored.

```text
RetailVision/
├── AGENTS.md                 # rules for AI coding agents working on the repo
├── README.md                 # project overview + setup (partly outdated, see §14)
├── PROJECT_STATUS.md         # module status tracker
├── DECISIONS.md              # architecture decision log D-01…D-43
├── alembic.ini, pyproject.toml, requirements.txt, requirements-dev.txt, .env.example
├── core/
│   ├── config.py             # Settings (DB, paths, MAX_UPLOAD_MB), get_settings()
│   └── logging_config.py     # setup_logging() → stdout
├── backend/
│   ├── main.py               # create_app(): lifespan model loading, routers, error handlers
│   ├── api/                  # deps.py, health.py, products.py, freshness.py, inventory.py
│   ├── services/             # errors.py, freshness_service.py, inventory_service.py
│   ├── schemas/              # freshness.py, inventory.py, product.py (Pydantic)
│   ├── models/               # product.py, stock_batch.py, freshness_analysis.py (SQLAlchemy)
│   ├── db/                   # base.py, session.py, seed_products.py
│   └── migrations/versions/  # 10b42c7a077e, 9f116c511ac8, a3bc3e472ea6
├── freshness/                # ML package
│   ├── preprocessing.py      # load_image (validation, EXIF), to_model_input (letterbox 224×224)
│   ├── dataset.py            # manifests, leakage-safe grouped folds
│   ├── build_manifest.py, build_agrifreshnet_manifest.py
│   ├── train.py              # feature extraction, LR heads, evaluate, export
│   ├── stability.py          # temperature calibration + unsupported-product check (v3)
│   ├── robustness.py         # offline stability report
│   ├── scoring.py            # experimental 0–100 score
│   └── inference.py          # FreshnessPredictor, FreshnessResult, CLI
├── dashboard/                # Streamlit app (team-built UI + live integration)
│   ├── app.py                # login gate + Store Overview
│   ├── pages/1_…6_*.py       # six pages (see §6)
│   ├── api_client.py         # all backend calls; mock/live switch
│   ├── mock_data.py          # in-memory demo data for every page
│   ├── freshness_view.py     # maps API freshness responses for the page
│   ├── inventory_batches.py  # live batch management UI
│   ├── components.py, config.py, requirements.txt, .streamlit/config.toml
├── models/freshness/v1|v2|v3/metadata.json   # tracked; model.keras weights git-ignored
├── data/DATASETS.md, data/annotations/*.csv  # provenance + manifests (images git-ignored)
├── reports/freshness/        # MODEL_CARD.md, evaluation_*.json, robustness_v3.json
├── reports/project/          # audits, plans, phase reports, this document
├── docs/API.md, docs/DATABASE.md
├── tests/                    # 22 pytest files, 301 tests (see §12)
├── business/, pricing/, notebooks/   # EMPTY placeholders (.gitkeep only)
```

**Not present:**
- deployment files (Docker, CI/CD, reverse proxy);
- firmware, or any `iot/` or `hardware/` folder;
- notebooks.

---

## 5. Backend

**Language and framework:**
- Python 3.11 (`.venv`), FastAPI 0.165, uvicorn;
- SQLAlchemy 2.1 + PyMySQL, Alembic 1.20;
- Pydantic 2 / pydantic-settings;
- TensorFlow 2.21 (CPU) for the model.

App version string: `0.3.0` (`backend/main.py`).

### Startup (`backend/main.py`)
1. `create_app()` reads settings and configures logging.
2. The **lifespan** handler calls `load_model_state(load_default_predictor)`. This loads `models/freshness/v3` (about 15 s on CPU) and runs one warm-up prediction.
   - If loading fails (missing or corrupt files, TensorFlow error), the API **still starts**.
   - The error is logged, and `app.state.freshness_model` holds `load_error`. Analysis requests then return **503**.
3. Routers are mounted under `/api/v1`: `health`, `products`, `freshness`, `inventory`. `GET /` redirects to `/docs`.
4. App-wide exception handlers:
   | Exception | Response |
   |---|---|
   | `ServiceError` | its own status + safe `detail` |
   | `IntegrityError`, or MySQL error 3819 (CHECK violation) | **409** "conflicts with existing data" |
   | any other `SQLAlchemyError` | **503** "database is unavailable"; details are logged, never returned |

### Modules
| File | Key contents | Responsibility |
|---|---|---|
| `backend/api/deps.py` | `get_model_state(request)` | Gives routes the loaded model (or "not loaded") |
| `backend/api/health.py` | `GET /health` | `SELECT 1` on the DB + reports `freshness_model` version |
| `backend/api/products.py` | list/get/create/patch | Product catalogue management (no delete) |
| `backend/api/freshness.py` | `analyze`, `list_analyses`, `get_analysis` | Upload → check → save; history |
| `backend/api/inventory.py` | `/batches`, `/inventory`, `/inventory/summary` | Batches and derived inventory views |
| `backend/services/errors.py` | `ServiceError(status_code, detail)` | Safe, user-facing errors |
| `backend/services/freshness_service.py` | `ModelState`, `load_default_predictor`, `load_model_state`, `analyze_image`, `list_analyses`, `get_analysis`, `to_schema`, `UNSUPPORTED_DETAIL` | Freshness workflow; one inference at a time (`threading.Lock`) |
| `backend/services/inventory_service.py` | `create_product`, `update_product`, `create_batch`, `update_batch`, `batches_to_dicts`, `inventory_rows`, `inventory_summary`, `expiry_info` | All inventory rules (§9) |
| `backend/schemas/*.py` | `FreshnessAnalysisOut`, `ProductCreate/Update/Out`, `BatchCreate/Update/Out`, `InventoryRow`, `InventorySummary` | Request/response contracts; unknown fields are rejected (`extra="forbid"`) |
| `backend/db/seed_products.py` | `python -m backend.db.seed_products [--apply]` | Idempotent seed of the 8 supported products (dry run by default) |

### Freshness request: what actually happens (`analyze_image`)
The checks run in this order:
1. Size > `MAX_UPLOAD_MB` (10 MB) → 413. Empty file → 422.
2. `product_id` unknown → 404. `batch_id` unknown → 404. Batch belongs to a different product → 422. If a batch is given, the batch decides the product.
3. Model not loaded → 503.
4. `predictor.predict(bytes)` runs under a lock. An invalid image gives 422 (`ImageValidationError`); any other failure gives 500 with a generic message.
5. `result.product_recognised is False` → **422 "Unsupported or unrecognised product…"**, and nothing is saved.
6. A `FreshnessAnalysis` row is inserted: probabilities, score, model version, SHA-256 of the image, byte size, optional product and batch. If the commit fails, it is rolled back and returns 503.

### Authentication and background processing
- **The API has no authentication.** Anyone who can reach the port can read and change data. Keep it bound to `127.0.0.1`.
- The dashboard has a login screen, but its usernames and passwords are hard-coded demo values in `dashboard/config.py`. That is not real security.
- No background workers, schedulers or queues. Everything happens within the request. Alerts are computed when read.

---

## 6. Frontend (dashboard)

**Libraries:**
- Streamlit 1.67 (multipage app), Plotly, pandas, requests;
- custom CSS in `dashboard/components.py`.

**Two modes:**
| Mode | Default? | How set | Data source |
|---|---|---|---|
| Live | **yes** (since 2026-12-13, D-47) | `RETAILVISION_USE_MOCK` unset, `false`, or any unrecognised value (then a sidebar warning) | the API at `RETAILVISION_API_URL` (default `http://127.0.0.1:8000`) |
| Demo (mock) | no; must be requested | `$env:RETAILVISION_USE_MOCK="true"` (also `1`, `yes`, `on`) | `dashboard/mock_data.py` (in-memory, resets on restart) |

- **Demo mode:** every page shows a "**DEMO DATA** — not your shop's records" warning at the top (also on the login
  screen), and the sidebar says "DEMO MODE — sample data only".
- **Live mode:** the sidebar shows the API health (`GET /api/v1/health`, cached 10 s):
  - "Backend connected · database ok · freshness model v3";
  - "running with problems" (database or model unavailable);
  - "not reachable" / HTTP error.
- **A failed live call never falls back to sample data.** It shows an error and returns no data.
  - The Overview shows one error instead of KPI cards when the API is unreachable.
  - Revenue/alerts show "Not available" when their routes are missing.
  - "All caught up" / "All items are above their reorder points" are not shown after a failed call.
- Tests: `tests/test_dashboard_modes.py`. They cover:
  - every page in demo, live, unreachable and HTTP-500 cases;
  - sample-data functions are patched to fail in live tests;
  - the default comes from a fresh interpreter.

How it talks to the backend:
- Every call goes through `dashboard/api_client.py`, which adds the `/api/v1` prefix.
- GET results are cached for 30 s; the cache is cleared after writes. Freshness analysis has a 60 s timeout.
- When a backend route doesn't exist (HTTP 404 "Not Found"), the page shows a quiet "Not connected yet" caption instead of a red error.

### Pages
| Page | File | Purpose | Live (real MySQL data) | Still demo / missing |
|---|---|---|---|---|
| Login + Store Overview | `app.py` | KPI cards, revenue chart, open alerts | Inventory counts, expiring batches | Revenue (`/analytics/sales`), alerts (`/alerts`), business health: **no backend** |
| Freshness Check | `pages/1_Freshness_Check.py` | Upload/camera photo → result; saved history | **Fully live**: product list, optional batch link, result, saved history | Nothing missing for its scope |
| Packaged Expiry | `pages/2_Packaged_Expiry.py` | Scan packet expiry, add packaged batch, list batches | Batch list (packaged only), manual batch entry | **OCR scan (`/expiry/scan`) not built**; demo mode returns random fake scans |
| Inventory | `pages/3_Inventory.py` + `inventory_batches.py` | Stock table, restock list, batch management | **Live**: stock from batches, KPIs, expiry/low-stock/freshness alerts, receive stock, stock count/discard, product settings | Per-product inline quantity edit is demo-only (by design); **RFID pairing not built** |
| Sales & Forecast | `pages/4_Sales_and_Forecast.py` | Revenue trend, top/slow products, 7-day forecast, record sale/CSV upload | none | **All demo**: `/sales`, `/analytics/sales`, `/forecast` don't exist |
| Expenses | `pages/5_Expenses.py` | Add expenses, category breakdown, % of revenue | none | **All demo** |
| Business Health | `pages/6_Business_Health.py` | Risk label, drivers, history, tips | none | **All demo**: the demo "health" is a rule over demo alerts/low stock, not a model |

**Mock-data dependencies:** 12 client functions call backend paths that don't exist:
`/alerts`, `/alerts/{id}/resolve`, `/analytics/sales`, `/business-health`, `/expenses` (GET/POST), `/forecast/{id}`,
`/pricing/{id}`, `/rfid/unregistered`, `/rfid/register`, `/sales`, `/expiry/scan`, `PUT /inventory/{id}`.
"Needs Restock" in live mode is computed from `GET /inventory` (`low_stock`), not from a backend `/reorder` route.

---

## 7. Database schema and ER diagram

**Technology:**
- MySQL 8.4.9, Windows service `MySQL84`, database `retailvision` (utf8mb4).
- The app user is limited to this database.
- Migrations: Alembic, chain `10b42c7a077e → 9f116c511ac8 → a3bc3e472ea6 (head)`.
- Tests use SQLite with the same models.

```mermaid
erDiagram
    products ||--o{ stock_batches : "has batches"
    products ||--o{ freshness_analyses : "checked as (optional)"
    stock_batches ||--o{ freshness_analyses : "photographed in (optional)"

    products {
        int id PK
        varchar name UK "max 100"
        varchar category "fruit/vegetable = fresh, else packaged"
        varchar unit "kg, pc, pack"
        decimal purchase_price ">= 0 (0 = not set)"
        decimal selling_price ">= 0"
        bool is_active "deactivate, never delete"
        varchar sku UK "nullable"
        decimal reorder_point "nullable, >= 0"
        int default_shelf_life_days "nullable, > 0"
        datetime created_at "UTC (see 7.1)"
        datetime updated_at "UTC (see 7.1)"
    }
    stock_batches {
        int id PK
        varchar batch_code UK "B<yymmdd>-<id> or own lot code"
        int product_id FK
        decimal quantity_received "> 0"
        decimal quantity_remaining "0..received"
        decimal unit_cost "nullable"
        date received_date
        date manufactured_date "nullable, <= received"
        date expiry_date "nullable, >= received"
        varchar expiry_source "label | estimated"
        varchar supplier "nullable"
        varchar status "active | depleted | discarded"
        varchar entered_by "manual | ocr | rfid | api"
        varchar notes
        datetime created_at "UTC (see 7.1)"
        datetime updated_at "UTC (see 7.1)"
    }
    freshness_analyses {
        int id PK
        datetime created_at "UTC"
        int product_id FK "nullable"
        int batch_id FK "nullable"
        varchar model_version "v2, v3"
        varchar predicted_condition "Fresh | Mild | Rotten"
        decimal confidence
        decimal prob_fresh
        decimal prob_mild
        decimal prob_rotten
        decimal freshness_score "0-100, experimental"
        varchar score_method
        varchar suggested_product "nullable"
        decimal product_confidence "nullable"
        char image_sha256 "photo itself not stored"
        int image_size_bytes "> 0"
    }
```

**Important constraints.** All are enforced by MySQL CHECK constraints and verified on MySQL on 2026-12-06:
- non-negative prices;
- 0 ≤ remaining ≤ received;
- expiry not before receipt;
- valid status, entry-source and condition values;
- probabilities between 0 and 1;
- score between 0 and 100.

**Existing data (read-only query, 2026-12-12):**
| Table | Rows | Notes |
|---|---|---|
| products | 8 | Banana, Bitter melon, Cucumber, Eggplant, Orange, Papaya, Pineapple, Tomato. **All prices 0.00; no SKU, reorder point or shelf life set** |
| stock_batches | 0 | Inventory has never been used with real data |
| freshness_analyses | 7 | 5 by model v2, 2 by v3; 3 linked to a product, 0 to a batch; 2026-12-05 to 2026-12-06 (development verification + owner tests) |

**Logic summary:**
- *Stock* is never stored separately: it is the sum of `quantity_remaining` over `status='active'` batches.
- *Expiry status* is computed when read, so it can't go stale.
- *Freshness history* per batch: `GET /freshness/analyses?batch_id=…`.

### 7.1 Timestamp policy: UTC (D-44, Phase 1 task 2, 2026-12-13, not yet committed)
| Rule | How it is enforced |
|---|---|
| All timestamp columns (`products.created_at/updated_at`, `stock_batches.created_at/updated_at`, `freshness_analyses.created_at`) hold **naive UTC** in MySQL `DATETIME` (DATETIME has no time zone of its own) | `backend.db.base.utc_now()` is the Python default on insert and the `onupdate` value. It no longer depends on the server's time zone |
| Server defaults (`now()`) are UTC for the app | App MySQL sessions run `SET time_zone = '+00:00'` (`backend/db/session.py`). SQLite's `CURRENT_TIMESTAMP` is always UTC. **Other clients (Workbench, mysql CLI) still use the server zone (IST)** |
| API timestamps are unambiguous UTC | `backend.schemas.common.UTCDateTime`: naive → UTC, aware → converted. Serialised as `2026-12-13T04:30:27Z` (freshness, batch, latest-check and inventory-row fields) |
| Dashboard shows the shop's time | `dashboard/time_display.py`; zone from `RETAILVISION_DISPLAY_TZ` (IANA name, e.g. `Asia/Kolkata`), default: the PC's local zone. `components.format_date` converts UTC timestamps before taking the day |
| Calendar dates are not timestamps | `received_date`, `expiry_date`, `manufactured_date` are `DATE` values, never converted; "today" for expiry is the API host's local calendar date (`date.today()`) |

**Why there is no migration:**
- The column types and server defaults are unchanged.
- Only the values the app writes, and the session time zone, changed.
- `alembic` migrations are untouched.

**Historical data (not modified):**
| Rows | Stored times | Treatment |
|---|---|---|
| 7 `freshness_analyses` rows | UTC, because Python `utc_now` was already used | Correct as they are |
| 0 `stock_batches` rows | none | Nothing to fix |
| 8 `products` rows | `created_at`/`updated_at` = 2026-12-05 23:01:37, written by the old server default in MySQL's zone (`SYSTEM` = India Standard Time) | **Left unchanged.** They are very probably IST, which is 17:31:37 UTC, just before the first freshness check at 17:32:23 UTC. But they were not shifted, because the offset is inferred, not recorded |

The product timestamps are not returned by any API endpoint, so no response mixes the two meanings. They change to UTC on the next edit of each product.

**Verified on the local MySQL 2026-12-13 (read-only, plus a TEMPORARY table that is dropped):**
- An app session reports `time_zone = +00:00` and `NOW() = UTC_TIMESTAMP()`. A plain session reports `SYSTEM`, with NOW() 5 h 30 min ahead.
- A `DEFAULT (now())` column in the temporary table received UTC.
- Real rows are unchanged.
- The live API (real MySQL) returned `created_at` values ending in `Z`, and `/health` reported database ok.

---

## 8. AI / machine learning

### 8.1 Inventory of models and AI features
| Feature | Status | Evidence |
|---|---|---|
| Freshness classification (v3) | **Working prototype**, evaluated offline | `freshness/`, `models/freshness/v3/metadata.json`, `reports/freshness/MODEL_CARD.md` |
| Product identification (8 products) | **Working within the 8 products** (98.6% held-out); rejects 55% of unseen fruit types | product head in the same model |
| Unsupported-image rejection | Working, imperfect | `min_product_probability = 0.90` |
| Sales forecasting / demand prediction | **Not implemented**. Demo page uses arithmetic over fake data | `mock_get_forecast` in `dashboard/mock_data.py` |
| Expiry-date OCR | **Not implemented**. Demo returns random dates | `mock_scan_expiry` |
| Price optimisation | **Not implemented**. Demo applies fixed discounts by label | `mock_get_pricing` |
| Business analytics / health | **Not implemented**. Demo rule over demo data | `mock_get_business_health` |
| Anomaly detection (sensors) | **Not implemented**, only in the proposal | none |
| Shelf-life prediction | **Not implemented**. Only retailer-entered shelf life used to *estimate* expiry | `default_shelf_life_days` |
| Damage-area measurement | **Not implemented** | none |

### 8.2 Model history
| Version | Date | Backbone | Trained on | Status |
|---|---|---|---|---|
| v1 | 2026-11-20 | MobileNetV3Small + logistic regression | FruQ-DB | Superseded |
| v2 | 2026-12-04 | EfficientNet-B0 + logistic-regression heads (freshness + product) | AgriFreshNET + FruQ-DB | Kept for rollback |
| **v3** | 2026-12-06 | Same as v2 + temperature calibration + product head also trained on FruQ-DB images of the 8 products + unsupported check | AgriFreshNET + FruQ-DB | **Default** |

Weight files are git-ignored: 17.1 MB `model.keras` each for v2/v3 and 4.3 MB for v1. Each `metadata.json` is tracked and records data, settings, seed (42) and metrics.

### 8.3 Datasets
| Dataset | Source / licence | Content | Key limitation |
|---|---|---|---|
| **AgriFreshNET** | Mendeley Data, DOI 10.17632/42m5tb7yv9.1, CC BY 4.0 | 8 products × Fresh / Semi-Fresh / Rotten. After cleaning: **5,174 original photos + 8,896 pre-augmented copies = 14,070 rows**, **101 capture sessions**, 17 label-conflicting duplicates removed | Photos from one source; effective sample size ≈ 101 sessions; Semi-Fresh is a per-batch human label |
| **FruQ-DB** | Zenodo, DOI 10.5281/zenodo.7224690, CC BY 4.0 | 5,647 images (Fresh 2,182 · Mild 1,364 · Rotten 2,101), 11 products, **time-lapse of only 13 physical items** | Lab backgrounds; effective sample size ≈ 13 items |

Labels: AgriFreshNET "Semi-Fresh" and FruQ-DB "Mild" are the same class, stored as **`Mild`** and shown as **Semi-Fresh**.
The 8 products supported for identification: **Banana, Bitter melon, Cucumber, Eggplant, Orange, Papaya, Pineapple, Tomato.**
Mango, apple and others are *not* supported.

### 8.4 Architecture and training (`freshness/train.py`, `freshness/stability.py`)
```mermaid
flowchart LR
    I[Photo bytes] --> P["load_image: validate format/size,<br/>apply EXIF rotation, RGB"]
    P --> L["to_model_input: letterbox on white<br/>to square, resize 224x224"]
    L --> B["EfficientNet-B0 (ImageNet weights, frozen)<br/>-> 1280-number embedding"]
    B --> F["Freshness head: Dense softmax(logits / T), T = 9.49<br/>-> P(Fresh), P(Mild), P(Rotten)"]
    B --> Q["Product head: Dense softmax<br/>-> P(8 products)"]
    F --> S["score = 100*P(Fresh) + 50*P(Mild)"]
    Q --> U{"max product P >= 0.90?"}
    U -- no --> R[Reject: 422 Unsupported]
    U -- yes --> OK[Result saved]
```
- **Transfer learning without fine-tuning.** The pretrained network turns each image into an "embedding". Two balanced, standardised logistic-regression classifiers (scikit-learn) learn on those embeddings. They are then folded into Keras Dense layers, so one `model.keras` file does everything. The export checks that the folded layers match scikit-learn (max difference 3.6e-7).
- **Leakage-safe evaluation:**
  - AgriFreshNET is split 5-fold by **capture session** (`StratifiedGroupKFold`); augmented copies are only used for training.
  - FruQ-DB uses **leave-one-item-out** (13 folds).
  - A random split would have reported 91.9% accuracy, because near-identical photos from one session would land in both training and test data. That number is meaningless and is not used.
- **Calibration (v3):**
  - One "temperature" T is fitted on out-of-fold predictions; the logits are divided by T before softmax.
  - This keeps the same winning class (accuracy unchanged) but makes probabilities less extreme.
  - Expected calibration error (ECE) 0.42 → **0.05** (AgriFreshNET) / **0.13** (FruQ-DB), each measured with T fitted on the other dataset.

### 8.5 Measured results (held-out, model v2/v3 freshness head; source: `models/freshness/v3/metadata.json`)
| Metric | AgriFreshNET (held-out sessions) | FruQ-DB (held-out items) |
|---|---|---|
| Accuracy (3 classes) | **49.1%** | **50.8%** |
| Macro F1 | 0.498 | 0.487 |
| F1 Fresh / Semi-Fresh / Rotten | 0.53 / **0.27** / 0.69 | 0.54 / **0.25** / 0.67 |
| Rotten predicted as Fresh (the dangerous error) | 4.4% | 7.4% |
| Product identification (8 products) | 98.6% | n/a |

Confusion matrix, AgriFreshNET (rows = true Fresh/Mild/Rotten, columns = predicted):
`[[1039, 822, 50], [900, 470, 270], [71, 523, 1029]]`. Reading it:
- Fresh and Semi-Fresh are constantly confused with each other.
- Rotten is usually caught, and is rarely called Fresh.

**What ~50% means in practice.** For any single photo the label is close to a coin flip between Fresh and Semi-Fresh.
- It is useful for flagging *possibly rotten* produce.
- It is not reliable for pricing decisions on its own.
- Every number above comes from the two public datasets. **Performance on photos from your shop is unknown.**

### 8.6 The 0–100 freshness score (`freshness/scoring.py`)
`score = 100 × P(Fresh) + 50 × P(Semi-Fresh) + 0 × P(Rotten)`, method `heuristic_expected_class_anchor_v1`.
Bands: ≥ 90 Very high, ≥ 75 High, ≥ 50 Moderate, ≥ 25 Low, else Very poor.
- It is a **ranking aid** derived from the model's probabilities. It is *not* a measurement of firmness, ripeness, shelf life or safety.
- After calibration, scores cluster in the middle: truly fresh produce averages about 61, so "High" is now rare.
- The score separates rotten from the rest reasonably (AUC 0.92 / 0.89) and fresh from the rest moderately (0.78 / 0.74).

*Example:* probabilities Fresh 0.40 / Semi-Fresh 0.35 / Rotten 0.25 → score 40 + 17.5 = **57.5 ("Moderate")**.
The label is "Fresh", because 0.40 is the highest, with confidence 0.40. Confidence is **not** the chance of being right.

### 8.7 Unsupported images, robustness and failures
- **Unsupported produce.** If the product head's top probability is below 0.90, the API returns 422 and saves nothing. In held-out testing, with each unseen fruit type held out entirely:
  - It caught **55%** of unseen unsupported fruit: strawberry, watermelon and pepper 100%, avocado 87%, peach 81%.
  - It almost never caught lookalikes: **kaki 3%, grapefruit 0%**.
  - It wrongly rejected 4.5% / 10.5% of supported photos.
  - **Mango was never tested.** No mango images are available. Because it is orange/round like the lookalikes, it will often be accepted and misnamed (an owner test on 2026-12-05 with model v2 returned "Tomato, 97%").
- **Non-produce photos.** 62 of 68 local real photos (Windows wallpapers), 91%, were rejected.
- **Robustness** (`reports/freshness/robustness_v3.json`). This measures stability, not accuracy, on 300 images the model had seen:
  - A rotated photo with an EXIF tag gives the same result 100% of the time.
  - The label changes for 13–25% of photos under darkness, JPEG compression, low resolution or moderate blur.
  - Heavy blur: 44% rejected.
- **Invalid input.**
  - Rejected with 422: a file that isn't JPEG/PNG/WEBP, a corrupt or truncated image, or one under 64 px.
  - More than 40 megapixels is also rejected with 422, before decoding.
  - An empty upload gives 422; more than 10 MB gives 413.
- **Missing or corrupted model files.** The API starts anyway, `/health` shows `freshness_model: "unavailable"`, and analysis returns 503. Tested automatically.

### 8.8 How a prediction reaches the dashboard
1. The page posts multipart `image` (+ optional `product_id`, `batch_id`) to `POST /api/v1/freshness/analyze`.
2. The backend runs `FreshnessPredictor.predict` and saves the row.
3. It returns JSON: `display_condition`, `probabilities`, `freshness_score`, `suggested_product`, `limitations`…
4. `dashboard/freshness_view.map_freshness_response` converts it for display.
5. The page shows a badge, the score gauge with an "experimental" note, probability bars, the product guess (with a warning if it disagrees with the selected product), the limitations, and "Saved as check #N".

### 8.9 Validation still required
- **Real-world test set:** 100–300 photos taken in the shop, each with a known condition, including:
  - every supported product in all three conditions;
  - mango, apple, kaki-like and other unsupported produce;
  - non-produce photos;
  - normal shop lighting.

  Measure accuracy, how often unsupported produce is wrongly accepted, and how often supported produce is wrongly rejected.
- Label agreement: two people labelling the same photos, to see how consistently humans themselves separate Fresh from Semi-Fresh.
- Then retrain on shop photos (grouped by delivery/batch, so no leakage).

---

## 9. Inventory workflow

All rules are in `backend/services/inventory_service.py` and are covered by `tests/test_inventory_api.py`.

| Concept | How it works now |
|---|---|
| Product creation | `POST /products` (name unique case-insensitively, category, unit, optional prices, SKU, reorder point, shelf life). Category fruit/vegetable → type **fresh**, otherwise **packaged** |
| SKU | Optional, unique |
| Pricing | `purchase_price`, `selling_price` stored; **not used by any logic yet**. The seeded 8 products are 0.00 = "not set" |
| Reorder point | Optional. `low_stock` = stock ≤ reorder point. No reorder point → no alert (the summary says so) |
| Default shelf life | Optional, days after receipt, entered by the retailer. Used **only** to estimate expiry when none is known |
| Receiving stock | `POST /batches` → a new batch, `quantity_remaining = quantity_received`, code `B<yymmdd>-<5-digit id>` unless you give your own |
| Expiry | Printed date → `expiry_source="label"`; otherwise received date + shelf life → `"estimated"`; otherwise none ("unknown"). Packaged goods **must** have a printed date |
| Stock count | `PATCH /batches/{id}` `{"quantity_remaining": x}` (cannot exceed received). 0 → status `depleted` automatically |
| Disposal | `PATCH … {"status": "discarded", "notes": "mould"}`. The remaining quantity is kept as a record of the loss; it no longer counts as stock |
| Batch list filters | `GET /batches`: `status` (default active), `product_id`, `product_type` (fresh/packaged), `limit`, all applied in SQL **before** the limit; newest received first. `expiring_within_days` only sets each batch's `expiry_status` label; it does **not** remove batches |
| Alerts | Computed on each request: **expired** (days_left < 0), **expiring soon** (0…N days, default 3), **low stock**, **freshness attention** (latest check of an active batch = Rotten or Semi-Fresh) |
| Freshness ↔ batch | Choose the batch on the Freshness Check page, or send `batch_id`. The batch's latest check and number of checks appear in the batch list |

### Worked example: mangoes on 12 and 14 December
**Setup (once).** Mango is not in the catalogue, so create it:
```http
POST /api/v1/products
{"name": "Mango", "category": "fruit", "unit": "kg", "purchase_price": 80, "selling_price": 120,
 "reorder_point": 10, "default_shelf_life_days": 6}
```
The 6-day shelf life is an example. It is *your* storage assumption; nothing in the system measures it.

**12 Dec: first delivery.** Inventory page → *Receive stock* (or the API):
```http
POST /api/v1/batches  {"product_id": <mango id>, "quantity_received": 20, "received_date": "2026-12-12", "supplier": "Farm A"}
```
→ Batch **A** `B261212-000NN`: 20 kg remaining, expiry **2026-12-18 (estimated)**.

**14 Dec: second delivery.**
```http
POST /api/v1/batches  {"product_id": <mango id>, "quantity_received": 15, "received_date": "2026-12-14", "supplier": "Farm B"}
```
→ Batch **B**: 15 kg, expiry **2026-12-20 (estimated)**. The two batches are separate rows. They are never merged.

**What the system shows** (`GET /inventory`, `/inventory/summary`, Inventory page):
| Date | Mango stock | Alerts |
|---|---|---|
| 14 Dec | 35 kg (2 active batches), nearest expiry 4 days (batch A) | none (35 > reorder point 10) |
| 15 Dec | 35 kg; batch A 3 days left | **Expiring soon: batch A** (3-day window) |
| 19 Dec | batch A shows **expired** (−1 day) as long as it is active with stock left | **Expired: batch A** |

**Sales: the important gap.** Suppose 12 kg are sold on 15 Dec:
- **Today:** nothing deducts it automatically. There is no sales module. Staff count the tray and enter the result: *Stock count* → batch A remaining = 8. The system does not know *why* stock went down (sale, waste, theft), and keeps no history of the change.
- **Planned (Phase 4):** a sale of 12 kg would automatically draw from the batch expiring first (**FEFO**), so batch A → 8 kg and batch B untouched, and record a movement row.

**Freshness checks on mangoes.** Model v3 was **not trained on mango**. A mango photo will be either:
- rejected ("Unsupported or unrecognised product"), or
- accepted with a wrong product guess (orange, papaya or tomato) and an unreliable freshness label.

So for mango, rely on expiry dates and visual inspection until the model is retrained with mango photos.

### Not yet implemented in inventory
- Automatic stock deduction from sales, and FEFO.
- A stock movement ledger (history of every quantity change, with reason and user).
- Persisted alerts that can be acknowledged.
- Suppliers as their own table.
- Units conversion (kg ↔ pieces).
- Protection against two people editing the same batch at once (the last write wins).
- Barcode/RFID lookup.
- Sensor-driven stock updates.
- A per-product total edit in live mode (deliberately replaced by per-batch counts).

---

## 10. Hardware and IoT architecture

**Status of all hardware: bought, not wired, not tested (owner, 2026-12-12).**
- The repository contains **no firmware, no device code, no sensor tables and no sensor endpoints**. Nothing is simulated as if it were real.
- The only software hooks: batches accept `entered_by = "rfid"` or `"api"`, and quantities are decimal kg (load-cell friendly).

### 10.1 Selected components (owner-confirmed list)
**GPIO numbers and wiring are deliberately not given.** They must be assigned from the exact board's pinout and schematic. On this board the camera and the octal PSRAM already occupy several pins.

| Component | Purpose in RetailVision | Data collected | Interface to ESP32 (verify on datasheet) | Data to send to backend (proposed) | Software use (planned) | Status |
|---|---|---|---|---|---|---|
| **ESP32-S3 WROOM N16R8 dev board** (dual USB-C, OTG + USB-serial, 16 MB flash, 8 MB PSRAM, Wi-Fi + Bluetooth) | Edge controller: reads sensors, captures images, sends data, drives the LCD | none itself | n/a. 3.3 V logic | Device ID, timestamp, firmware version, Wi-Fi signal | Device registry, health monitoring | Bought, untested |
| **OV3660 camera module** (3 MP, on the board's camera connector) | Periodic or on-demand photos of a tray/batch | JPEG images | Board camera connector (parallel camera bus, the board's dedicated pins) | JPEG + device ID + tray/batch ID | Existing `POST /freshness/analyze` (with `batch_id`) once device auth exists | Bought, untested. **Model never tested on OV3660 images**; fixed lighting and background needed |
| **BME688** (Bosch; breakout ES-12123) | Storage-air conditions + gas/VOC trend near produce | Temperature, humidity, pressure, **gas resistance** (raw); an air-quality/VOC index only with Bosch's BSEC library | I²C or SPI (breakout default to be checked) | Readings with units + timestamp | Context features for freshness/shelf life; alerts on unusual trends | Bought, untested. Detects general VOC change, **not** a specific spoilage gas; needs baseline/calibration and a controlled air space |
| **DHT22** | Second temperature/humidity point (e.g. room vs. tray) | Temperature, humidity | Single-wire digital protocol (one data pin + pull-up); ≥ 2 s between reads | Readings + timestamp | Storage condition monitoring | Bought, untested. **Overlaps with BME688.** Decide whether it measures a different location or is dropped |
| **Load cell + HX711** | Weight of a tray/bin | Weight (after tare and calibration) | HX711 two-wire serial (clock + data, two GPIOs); not I²C | Weight in kg + tray ID + timestamp | Suggest stock counts / detect removal; **not** an automatic overwrite of batch quantity | Bought, untested. Load-cell capacity, mounting and calibration weights **unconfirmed** |
| **RC522 RFID reader + tags** | Identify trays, crates or batches by tag | Tag UID | SPI; **3.3 V supply only** | Tag UID + reader/device ID + timestamp | Map tag → product/batch; scan events; `entered_by="rfid"` | Bought, untested. Tag type (e.g. MIFARE Classic 1K) and read range (a few cm) **unconfirmed** |
| **16×2 character LCD** | Local status: e.g. "Tray 2: Tomato B-0012 exp 2d" | none | Parallel (many GPIOs) or I²C backpack. **Whether a backpack is fitted is unconfirmed.** Typical modules run at 5 V: check logic levels against the 3.3 V ESP32 | Displays backend/edge status | Local alerts when no dashboard is open | Bought, untested |
| **Power supply / supporting parts** | Stable 5 V supply, wiring, enclosure | none | n/a | n/a | n/a | **Unconfirmed**: current budget (camera, Wi-Fi bursts, BME688 heater, LCD backlight) not yet measured |

**Earlier design documents, for history only:**
- The team proposal (`D:\Main Project\AI_IoT_Adaptive_Market_Intelligence_Project_Proposal.docx`) suggested ESP32-S3-EYE, BME280, SGP40, optional AS7341, OLED, DS3231 real-time clock and MicroSD buffering, MQTT and PostgreSQL.
- The review slides (`Ppt/AAMSI_Project_Review.pptx`) suggested a Raspberry Pi, Arduino, Pi Camera V2 and DHT11/22.
- The **owner-confirmed list above replaces both.** MQTT vs HTTP, and PostgreSQL vs the implemented MySQL, are still open decisions (DECISIONS.md D-26).

### 10.2 Intended data flow (planned, nothing built)
```mermaid
flowchart LR
    subgraph Tray["Smart tray node (planned)"]
        CAM[OV3660] --> ESP[ESP32-S3 N16R8]
        BME[BME688] --> ESP
        DHT[DHT22] --> ESP
        HX[Load cell + HX711] --> ESP
        RFID[RC522 + tags] --> ESP
        ESP --> LCD[16x2 LCD]
        ESP --> BUF[(Local buffer:<br/>flash/PSRAM)]
    end
    ESP -- "Wi-Fi: HTTPS JSON (or MQTT, undecided)<br/>device API key" --> API["FastAPI /api/v1<br/>(sensor endpoints NOT BUILT)"]
    API --> DB[(MySQL: sensor_readings,<br/>rfid_scans, devices: NOT BUILT)]
    DB --> DASH[Dashboard]
```
**Proposed payload** (illustration only; not an existing API):
```json
{"device_id": "tray-01", "sent_at": "2026-12-12T09:30:00Z",
 "readings": [{"sensor": "bme688", "temperature_c": 24.1, "humidity_pct": 63.0, "pressure_hpa": 1008.2, "gas_resistance_ohm": 81500},
              {"sensor": "dht22", "temperature_c": 24.6, "humidity_pct": 61.0},
              {"sensor": "hx711", "weight_kg": 7.42}],
 "rfid_uid": "04A1B2C3"}
```

**When Wi-Fi is unavailable (design requirement, not built):**
- The ESP32 keeps reading and buffers readings in flash/PSRAM with timestamps. Without a real-time clock, the time comes from NTP after reconnecting, so readings taken before the first sync need a monotonic counter plus correction.
- It shows local warnings on the LCD.
- It resends the buffer when Wi-Fi returns. The backend must accept late, out-of-order and duplicate readings, so each reading needs a unique ID.
- Photos are too large to buffer for long, so the device should drop or sample them.
- Freshness analysis needs the backend, so it doesn't happen offline.

**Requires physical verification before any software is written:**
- board pinout and free GPIOs after camera and PSRAM;
- power budget;
- LCD interface and voltage;
- BME688 breakout interface and address;
- RC522 3.3 V supply;
- load-cell capacity and calibration;
- camera image quality under shop lighting;
- Wi-Fi coverage at the shelf.

---

## 11. API documentation

Base `http://127.0.0.1:8000/api/v1`. Interactive docs, generated from code: `/docs`. Full reference: `docs/API.md`.
All 14 operations below were listed from the app's OpenAPI spec on 2026-12-12. **No authentication on any of them.**

| Method | URL | Purpose | Request | Response | DB | Status |
|---|---|---|---|---|---|---|
| GET | `/health` | Liveness, DB check, loaded model | none | `{status, database, freshness_model}` | `SELECT 1` | Verified live |
| GET | `/products` | List products | `include_inactive` | `ProductOut[]` | read products | Verified |
| GET | `/products/{product_id}` | One product | path id | `ProductOut` | read | Tested |
| POST | `/products` | Create product | `ProductCreate` JSON | 201 `ProductOut`; 409 duplicate | insert | Tested |
| PATCH | `/products/{product_id}` | Change settings/prices | `ProductUpdate` (only sent fields) | `ProductOut` | update | Tested |
| POST | `/freshness/analyze` | Run and save a check | multipart `image`, opt. `product_id`, `batch_id` | 201 `FreshnessAnalysisOut`; 404/413/422/503 | insert freshness_analyses | Verified live |
| GET | `/freshness/analyses` | History | `limit` 1–100, `product_id`, `batch_id` | `FreshnessAnalysisOut[]` | read | Verified |
| GET | `/freshness/analyses/{analysis_id}` | One check | path id | `FreshnessAnalysisOut` | read | Tested |
| GET | `/batches` | List batches | `status` (active/depleted/discarded/all), `product_id`, `product_type`, `expiring_within_days`, `limit` | `BatchOut[]` | read batches + latest checks | Tested + live read |
| POST | `/batches` | Receive stock | `BatchCreate` JSON | 201 `BatchOut` | insert | Tested (+ MySQL rollback test) |
| GET | `/batches/{batch_id}` | One batch | path id | `BatchOut` | read | Tested |
| PATCH | `/batches/{batch_id}` | Stock count/discard/expiry/notes | `BatchUpdate` | `BatchOut` | update | Tested |
| GET | `/inventory` | Stock per product (derived) | `expiring_within_days` | `InventoryRow[]` | read | Tested + live read |
| GET | `/inventory/summary` | Totals and alerts | `expiring_within_days` | `InventorySummary` | read | Tested + live read |

**Example: a freshness response (abridged):**
```json
{"id": 8, "created_at": "2026-12-12T08:15:02Z", "product_id": 9, "product_name": "Tomato", "batch_id": 3,
 "condition": "Mild", "display_condition": "Semi-Fresh", "confidence": 0.47,
 "probabilities": {"Fresh": 0.33, "Mild": 0.47, "Rotten": 0.20}, "freshness_score": 56.5, "score_band": "Moderate",
 "score_method": "heuristic_expected_class_anchor_v1", "model_version": "v3",
 "suggested_product": "Tomato", "product_confidence": 0.99, "image_sha256": "…64 hex…", "image_size_bytes": 284113,
 "limitations": ["Trained on agrifreshnet, fruqdb images of: …", "Photos the model does not confidently recognise …", "…"]}
```
**Error format:** `{"detail": "<safe message>"}`. Codes are listed in `docs/API.md`.

**Endpoints the dashboard expects but that don't exist** (cause "Not connected yet"): see the list in §6.

---

## 12. Testing report

Run on 2026-12-12 (`pytest`, SQLite test databases, stub model plus the real model files that are present):

**Result: 181 passed, 0 failed, 0 errors, 0 skipped. Exit code 0, 147.7 s.**

**Re-run after the Phase 1 batch-filter fix (2026-12-12): 188 passed, 0 failed, 0 errors, 0 skipped, 89.6 s.** inventory_api now has 31 tests.

**Re-run after the UTC timestamp change (2026-12-13): 204 passed, 0 failed, 0 skipped, 142.0 s.** It adds `tests/test_timestamps.py` (16 tests): utc_now, conversion of naive and aware values, MySQL session option (string and URL object), product/batch/freshness timestamps, the SQLite server-default fallback, `Z` serialisation, UTC ordering and comparisons, calendar-date expiry across midnight, and dashboard display-zone conversion.

**Re-run after dependency standardisation (2026-12-13): 232 passed, 0 failed, 0 skipped.**
- It adds `tests/test_requirements.py` (28 tests): pins agree, every import is declared, every declared package is used or explained, installed versions equal the pins, Python 3.11, and the time-zone database is present.
- The same 232 passed in the project `.venv` (141.8 s) **and** in a clean virtual environment freshly installed from `requirements-dev.txt` (168.6 s, real v3 model loaded).

**Re-run after Phase 1.4–1.6 (2026-12-13): 301 passed, 0 failed, 0 skipped, 245.9 s** (project `.venv`).
- New: `tests/test_model_store.py` (23: checksum, install, corrupted/truncated/oversized/interrupted/HTTP 404/unreachable, CLI exit codes, loader refusal).
- New: `tests/test_dashboard_modes.py` (40: default mode in a fresh interpreter, demo banner on every page, live pages with sample-data functions forbidden, backend unreachable, HTTP 500).
- `tests/test_timestamps.py` +6: daylight-saving transitions and the local date near midnight.
- The new live-mode page test found and fixed a Sales-page crash in live mode.
- In a fresh venv installed with `--no-cache-dir` from `requirements-dev.txt`: 301 collected, pytest exit code 0. The model/inference/requirements files reported 0 skipped.

Tests per file (as of 2026-12-12; later additions listed above): inventory_api 24 · freshness_scoring 21 · dashboard_smoke 18 · dashboard_api_client 16 ·
freshness_preprocessing 14 · agrifreshnet 12 · freshness_api 11 · freshness_schemas 10 · freshness_service 10 ·
models 10 · freshness_inference 9 · freshness_dataset 5 · freshness_stability 5 · products_api 5 · app_startup 4 ·
config 3 · health 3 · migrations 1.

| Area | Files | What is covered |
|---|---|---|
| ML preprocessing / inference / scoring / calibration | `test_freshness_preprocessing.py`, `test_freshness_inference.py`, `test_freshness_scoring.py`, `test_freshness_stability.py` | Image validation (formats, corrupt, tiny, oversized pixels, EXIF), inference output structure with stub models, score formula, temperature fitting, unsupported flag; optional tests that load real v1/v2/v3 and reject random noise |
| Datasets | `test_freshness_dataset.py`, `test_agrifreshnet.py` | Manifest parsing, label checks, grouped folds keep groups apart |
| Schemas | `test_freshness_schemas.py` | Response model fields and display names |
| API | `test_freshness_api.py`, `test_products_api.py`, `test_inventory_api.py`, `test_health.py` | Contracts, status codes, validation, inventory rules, batch link, DB-failure → 503, CHECK violation → 409 |
| Services | `test_freshness_service.py` | Save/rollback, nothing saved on rejection, unsupported product |
| Database | `test_models.py`, `test_migrations.py` | Constraints, persistence, full migration upgrade/downgrade (SQLite) |
| Startup / reliability | `test_app_startup.py` | API starts without a model or with a corrupt one; model loaded once |
| Dashboard | `test_dashboard_api_client.py`, `test_dashboard_smoke.py` | Response mapping, mock vs live, every page renders (Streamlit AppTest), live upload saves, unsupported warning, inventory forms create batches |
| Config | `test_config.py` | Settings and URL building |

**What the tests prove:**
- The code behaves as designed: rules, error handling, contracts, migrations.
- Pages render and talk to a real FastAPI app.
- The real model files load and reject noise.

**What they do not prove:**
- That predictions are correct on real produce. That is offline evaluation, ~50%.
- That anything works in a real shop. No real-world validation has been done.
- Behaviour on MySQL under every path. Tests use SQLite; MySQL was checked separately on 2026-12-06.
- Concurrency, performance and load.
- Browser rendering (AppTest is headless).
- Security.
- Hardware (none exists in code).

**Missing coverage:**
- load/concurrency tests;
- MySQL-specific integration tests in CI (there is no CI at all);
- end-to-end browser tests;
- the mock-only pages beyond "they render".

---

## 13. Implementation matrix

| Feature | Status | Evidence | Remaining work |
|---|---|---|---|
| Freshness detection | Implemented but partially tested | v3 model, API, tests, live MySQL checks; held-out acc ~50% | Real-shop validation, more classes/products, retraining on shop data |
| Product management | Implemented but partially tested | `POST/PATCH /products`, Inventory → Product settings, tests | Real prices entered; UI to add new products (API only today) |
| Inventory management | Implemented but partially tested | `/inventory`, `/inventory/summary`, live Inventory page, tests | Movement ledger, sales-driven deduction, real usage |
| Stock batches | Implemented but partially tested | `stock_batches` table, `/batches`, receive/count/discard forms, MySQL check | Concurrency control, supplier table, ledger |
| Expiry tracking | Implemented but partially tested | `expiry_date` + `expiry_source`, derived alerts | Validated shelf-life data; OCR for packaged goods |
| OCR | Demo/mock only | `mock_scan_expiry`; `/expiry/scan` absent | OCR pipeline, evaluation on real packets |
| RFID | Demo/mock only | mock tag list; RC522 bought, not wired | Firmware, tag table, scan endpoint, device auth |
| IoT sensors | Planned | Owner-confirmed hardware list; no code | Wiring, firmware, endpoints, storage, dashboard |
| Sales tracking | Demo/mock only | `/sales` absent; mock sales | Sales table, API, POS/CSV import, FEFO deduction |
| Forecasting | Demo/mock only | `mock_get_forecast` arithmetic over fake data | Real sales history, baselines, evaluation |
| Price optimization | Demo/mock only | `mock_get_pricing` fixed discounts | Pricing rules with cost/margin limits, approval flow |
| Business analytics | Demo/mock only | Overview/Sales/Expenses/Health pages on mock data | Real sales and expense data, defined KPIs |
| Authentication | Not implemented | API open; dashboard demo login with hard-coded credentials | Users, password hashing, tokens, roles |
| Dashboard integration | Partially implemented | Freshness Check, Inventory, Packaged list live; 12 client calls without backend | Backends for sales, alerts, pricing, expenses, health, RFID, OCR |

---

## 14. Known issues and technical debt

### High
1. **No authentication or authorisation** on the API. The dashboard login uses hard-coded demo credentials in source code. Never expose either beyond the local PC.
2. **Freshness accuracy ~50%, never validated in a shop.** The Semi-Fresh class is barely better than chance. It must not drive automatic pricing.
3. **Unsupported produce often accepted.** Lookalikes like mango, kaki or grapefruit can get a confident, wrong result. The 0.90 threshold was tuned on the same held-out data it was reported on, so the reported rates are optimistic.
4. **No sales or stock-movement ledger.** Stock goes down only through manual counts, with no history of why. Not suitable for financial records.
5. **Model weights are not hosted anywhere yet** (partly fixed 2026-12-13, Phase 1.4; not committed).
   - `freshness/model_store.py` records v3's size and SHA-256 and installs a verified copy from a file or URL (§16.2).
   - The API refuses a v3 file that fails the check.
   - **Still open, blocked on owner approval:** there is no approved download location (GitHub Release asset or shared drive). Until then, a fresh clone needs a copy of `model.keras` from the owner's PC (USB/shared folder) and `fetch --file`.

### Medium
6. ~~Demo mode is the default~~ **Fixed 2026-12-13 (Phase 1.5; not committed).** Live mode is the default; demo mode needs `RETAILVISION_USE_MOCK=true` and is labelled on every page (§6, D-47).
   - **Still open:** pages 4–6 have no backend, so in live mode they show only "Not connected yet"/"not available" messages.
   - When the API is down, the Inventory page lists one connection error per section (7), which is honest but noisy.
   - Also fixed: the Sales page crashed in live mode (`KeyError: 'base_price'`; live products have `selling_price`).
7. ~~Inconsistent timestamps~~ **Fixed 2026-12-13 (Phase 1, task 2; not yet committed).** All app-written timestamps are now UTC, and the API marks them with `Z` (§7.1).
   - **Still open:** the 8 legacy `products` rows keep their original IST times (not shifted; not exposed by the API), and non-app MySQL clients still see `NOW()` in IST.
8. **Lost updates:** two users editing the same batch overwrite each other (no version column).
9. ~~`list_batches` applied `limit` before the product-type filter~~ **Fixed 2026-12-12 (Phase 1, task 1; not yet committed).**
   - The fresh/packaged filter now runs in SQL (`lower(products.category) [NOT] IN ('fruit','vegetable')`), so `LIMIT` comes after every filter.
   - Covered by 7 regression tests in `tests/test_inventory_api.py`: limit vs type, status, product ID, the expiry-window label, category case, and a single query.
   - The statement also ran as a read-only query on the local MySQL.
   - **Still open:** `inventory_summary` loads up to 10,000 active batches into memory.
10. **Single-process inference behind a lock.** One analysis at a time, and TensorFlow memory lives inside the API process (not measured). Fine for one shop PC, not for many users.
11. ~~Dependency drift~~ **Fixed 2026-12-13 (Phase 1, task 3; not yet committed).**
    - `dashboard/requirements.txt` used to pin Streamlit 1.44.1, Plotly 6.0.1, pandas 2.2.3, requests 2.32.3 and Pillow 11.1.0. It is now a dashboard-only subset with the same pins as `requirements.txt`.
    - `scipy` was imported but not declared; it is now declared. `tzdata` was undeclared and is needed by `zoneinfo` on Windows; it is now declared. `matplotlib` was never imported and is removed.
    - `tests/test_requirements.py` keeps the files consistent (§16.1).
    - **Still open:** only direct dependencies are pinned. A clean install on 2026-12-13 received newer transitive versions than the owner's `.venv`, e.g. Keras 3.16.0 vs 3.15.1 and protobuf 7.37.0 vs 7.36.2. All tests, including the real-model load, passed with both.
12. **Hardware risks:**
    - The camera and octal PSRAM use many ESP32 pins.
    - The 5 V LCD and the 3.3 V-only RC522 need care with voltages.
    - BME688 gas readings are non-specific and drift.
    - DHT22 duplicates the BME688.
    - The load cell needs calibration.
    - The model has never seen OV3660 images.

### Low
13. ~~Outdated `README.md`~~ **Fixed 2026-12-13:** tech table (EfficientNet-B0), §10 status, setup, modes, environment variables and troubleshooting are current. **Still open:** the project tree lists `business/` and `pricing/`, which are empty.
14. **Duplicate logic:**
    - Display names (Mild → Semi-Fresh) are defined in `backend/services/freshness_service.py`, `dashboard/freshness_view.py` and `dashboard/mock_data.py`.
    - "fresh vs packaged" is derived from category in several places.
    - `mock_data.py` re-implements inventory rules that can drift from the real backend.
15. Unused setting `upload_dir` (`core/config.py`), since photos are never stored.
16. `use_container_width` deprecation warnings on every dashboard page.
17. No CI, no Docker, no deployment scripts. Logs go to the console only.
18. No rate limiting on `/freshness/analyze` (each call uses roughly 0.1–3 s of CPU).
19. `business/`, `pricing/`, `notebooks/` are empty placeholders.

---

## 15. Future development roadmap

The order follows the requested phases, with two adjustments the code suggests:
- Phase 4 (sales + FEFO) should come **before** further dashboard analytics, because forecasting, pricing and business health all need sales data.
- Phase 9 security items (at least API keys) must be pulled forward **before** Phase 6, because devices cannot post data to an open API safely.

| Phase | Objectives | Files / modules | Depends on | Steps | Tests | Done when |
|---|---|---|---|---|---|---|
| **1. Stabilise** | Fix known debt; make the repo reproducible | `README.md`, `inventory_service.py` (limit bug), timestamps, `dashboard/requirements.txt`, model-weights distribution | none | ~~Fix list_batches filter order~~ (done 2026-12-12); ~~standardise UTC~~ (done 2026-12-13); ~~unify requirements~~ (done 2026-12-13); ~~checksum-verified model install tool~~ (done 2026-12-13); **host the weights: blocked on owner approval**; ~~default dashboard to live, with a clear demo banner~~ (done 2026-12-13); commit + push the branch / open a PR | Regression tests for each fix | Fresh clone + documented steps reproduce a working app; README accurate |
| **2. Real-world AI validation** | Know true shop accuracy; improve the model | `freshness/` (new eval script for a labelled folder), new `data/annotations/shop_*.csv` | Shop photos | Collect 100–300 labelled photos (incl. mango, lookalikes, non-produce); measure accuracy, false accepts and false rejects; then add shop photos to training, grouped by delivery; add mango if it is sold | Held-out shop test set; no leakage between photo sessions | Report with real numbers; decision whether accuracy is good enough to show the label |
| **3. Complete inventory** | Make the batch model production-safe | `backend/models/` (stock_movements, suppliers), `inventory_service.py`, Inventory page | Phase 1 | Movement ledger for every quantity change (reason, user, time); optimistic locking; supplier table; add-product UI; persisted alerts with acknowledge | Ledger always sums to batch quantities; concurrency test | Every stock change is traceable |
| **4. Sales + FEFO** | Record sales; deduct stock automatically | `backend/models/sale.py`, `services/sales_service.py`, `api/sales.py`, Sales page live | Phase 3 | Sales table (line items, price, time); FEFO allocation across batches; returns/voids; CSV import; `/analytics/sales` | FEFO unit tests (multi-batch, partial, insufficient stock), totals reconcile | Selling 12 kg of mango draws from the earliest-expiring batch and the history shows it |
| **5. Packaged OCR** | Read printed expiry dates | `ocr/` module, `POST /expiry/scan`, Packaged page | Phase 3 | Choose an OCR engine (e.g. Tesseract/PaddleOCR, local); date parsing for common formats; confidence plus human confirmation; evaluate on real packets | Labelled packet-photo set; date-extraction accuracy | Scan suggests a date that the user confirms before it is saved |
| **6. RFID + IoT** | Connect the bought hardware | `firmware/` (ESP-IDF or Arduino), `backend/api/devices.py`, `sensors.py`, `rfid.py`, tables devices/sensor_readings/rfid_tags/rfid_scans | Phase 1, device API keys (from Phase 9) | Wire each part and test it alone (§10 checklist); firmware per sensor; HTTP ingestion (decide MQTT); offline buffer; dashboard panels; RFID tag → batch | Bench tests per sensor; ingestion API tests (late/duplicate readings); 24 h soak test | One tray node reports reliably for a week; nothing simulated |
| **7. Forecasting** | Predict demand per product | `forecasting/`, `api/forecast.py`, Sales page | ≥ 8–12 weeks of real sales (Phase 4) | Baselines first (naive, moving average, seasonal naive); then e.g. gradient boosting or ETS; prediction intervals | Rolling-origin backtest vs baselines (MAE/MAPE) | Beats baselines on backtest; uncertainty shown |
| **8. Pricing + BI** | Explainable discount suggestions; KPIs; expenses; business health | `pricing/`, `business/`, matching APIs and pages | Phases 3–4 (+7 for demand); real prices and costs | Rule-based pricing respecting cost and minimum margin, always suggested and never auto-applied; expense tracking; business-health score with defined inputs and limits | Unit tests on every rule and constraint | Every suggestion shows its reasons and needs approval |
| **9. Security + deployment** | Safe multi-user operation | `backend/auth/`, users table, Docker/compose, CI | All | Users and roles, password hashing, JWT/session; device API keys; HTTPS; backups schedule; CI running tests; Docker images | Auth tests, security review, restore-from-backup drill | Deployed on a shop PC/server with login, backups and CI |

---

## 16. Setup and execution on Windows

Prerequisites: Python 3.11, MySQL 8.4 (service `MySQL84`), Git. Commands are for Windows PowerShell.

```powershell
# One-time setup
cd "D:\Main Project\RetailVision"
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pip check              # "No broken requirements found."
copy .env.example .env            # then edit .env: DB_PASSWORD etc. (never commit .env)

# Database (back up before migrating; see docs/DATABASE.md)
alembic upgrade head              # products, stock_batches, freshness_analyses
python -m backend.db.seed_products          # dry run
python -m backend.db.seed_products --apply  # add the 8 supported products (idempotent)

# Model files: models\freshness\v3\model.keras (git-ignored, 17,103,563 bytes). Install a verified copy (§16.2):
python -m freshness.model_store fetch --file E:\model.keras   # or --url <approved location>; refuses a wrong file
python -m freshness.model_store verify                        # OK = SHA-256 b5a7c245...aeedea41

# Window 1: backend
.venv\Scripts\Activate.ps1
uvicorn backend.main:app --host 127.0.0.1 --port 8000
# wait for "Freshness model v3 ready"; check http://127.0.0.1:8000/api/v1/health ; docs at /docs

# Window 2: dashboard (live mode is the default; $env:RETAILVISION_USE_MOCK = "true" only for demo data)
.venv\Scripts\Activate.ps1
$env:RETAILVISION_DISPLAY_TZ = "Asia/Kolkata"   # optional; default = this PC's time zone
cd dashboard
streamlit run app.py --server.address localhost    # http://localhost:8501

# Tests
cd "D:\Main Project\RetailVision"
pytest
```

---

### 16.1 Dependency management (Phase 1 task 3, 2026-12-13)
| File | Purpose | Install when |
|---|---|---|
| `requirements.txt` | Full environment (API, ML, dashboard). **Single source of versions**, all `==` | Always (through the dev file) |
| `requirements-dev.txt` | `-r requirements.txt` + pytest, httpx | Development and single-PC use |
| `dashboard/requirements.txt` | Dashboard-only subset: streamlit, plotly, pandas, requests, tzdata, **same pins** | A PC that runs only the dashboard (demo mode or remote API) |

- **Python 3.11 only.** `pyproject.toml` says `>=3.11,<3.12`. The set was verified on 3.11.9.
- **Versions verified together:** TensorFlow 2.21.0, NumPy 2.4.6, SciPy 1.17.1, scikit-learn 1.9.1, pandas 3.1.1, Streamlit 1.67.0, Plotly 7.1.0, FastAPI 0.165.0, SQLAlchemy 2.1.9, PyMySQL 1.2.4.
- **Packages needed but never imported**, each explained in `tests/test_requirements.py`: uvicorn (server), python-multipart (upload form parsing), PyMySQL (named in the DB URL), cryptography (MySQL 8 authentication), tzdata (time zones on Windows), httpx (test client).
- **No lock file or dependency manager.** Transitive packages are not pinned (see §14 item 11).

**Second clean install (2026-12-13, after Phase 1.4–1.5, `pip install --no-cache-dir`, so every package was downloaded from PyPI):**
- Full env: exit 0, 87 packages, `pip check` clean. Installed exactly: tensorflow 2.21.0, numpy 2.4.6, pandas 3.1.1, scipy 1.17.1, streamlit 1.67.0, tzdata 2026.6, fastapi 0.165.0, SQLAlchemy 2.1.9, PyMySQL 1.2.4, plotly 7.1.0, pytest 9.2.0, httpx 0.28.1. Transitive: keras 3.16.0, protobuf 7.37.0. Tests: 301 collected, exit 0.
- Dashboard-only env: exit 0, 35 packages, `pip check` clean. It contains no TensorFlow, FastAPI, SQLAlchemy, PyMySQL, SciPy, scikit-learn, OpenCV, pytest or httpx. `uvicorn` 0.56.0 is present, pulled in by Streamlit 1.67 itself. All dashboard modules import; `USE_MOCK` defaults to False.

**First clean-environment verification (2026-12-13, Windows 11, Python 3.11.9, packages from PyPI or the pip cache):**
| Check | Full env (`requirements-dev.txt`) | Dashboard-only env (`dashboard/requirements.txt`) |
|---|---|---|
| Install | exit 0, 90 packages | exit 0, 37 packages |
| `pip check` | No broken requirements | No broken requirements |
| Tests | 232 passed, 0 skipped | n/a (no pytest installed) |
| Startup | `uvicorn` on port 8011: model v3 ready; `/health` = ok, database ok (real MySQL, GET requests only) | `streamlit run app.py` live mode: `/_stcore/health` = ok; all dashboard modules imported; live calls returned 8 products / 0 batches from that API |

### 16.2 Model file distribution (Phase 1.4, 2026-12-13; D-46)

**What inference needs** (from `freshness/inference.py`): `models/freshness/v3/model.keras` and `models/freshness/v3/metadata.json`. Nothing else is loaded from disk; EfficientNet-B0 is inside `model.keras`.

| File | In Git? | Size | SHA-256 | Check |
|---|---|---|---|---|
| `model.keras` | no (git-ignored) | 17,103,563 bytes | `b5a7c245426f4330bf13f40f2c0ecf904441a5f186fc5b3271d5df48aeedea41` | size + SHA-256, recorded in `freshness/model_store.py` |
| `metadata.json` | yes | 24,026 bytes on this PC | `82e0a0e5…e13531` on this PC (Git may change line endings on other PCs) | its `version` field must be `v3` |

`metadata.json` says `version: v3`, backbone EfficientNetB0, created 2026-12-06T10:46:52Z, seed 42, freshness temperature 9.4868.
The v2 file happens to have the same byte size (same architecture), so size alone is not enough. That is why the SHA-256 is checked.

**How `python -m freshness.model_store fetch` works:**
1. If the current file already verifies, nothing is done (`--force` re-installs).
2. Source: `--file PATH`, `--url URL`, or `RETAILVISION_MODEL_URL`. The URL can be `https://`, `http://` or `file://`.
3. The file is streamed into `models/freshness/v3/.model.keras.<random>.part`. The transfer stops early if:
   - the announced length is wrong;
   - more bytes arrive than expected.
4. Size and SHA-256 are compared with the recorded values. If they match, `os.replace` moves the file into place in one atomic step (same folder).
5. On any failure, the temporary file is deleted and the existing file is left untouched. Failures covered: wrong hash, truncated, oversized, HTTP error, unreachable host, connection reset, Ctrl+C.
6. Exit codes:
   - 0: verified;
   - 1: rejected or missing;
   - 2: could not obtain (no source, network error, bad URL).

**At API startup**, `FreshnessPredictor` re-checks the size and SHA-256 of any version listed in `KNOWN_ARTIFACTS`:
- On a mismatch, it raises `ModelNotAvailableError`. The API still starts: health shows `freshness_model: unavailable`, and analysis returns 503.
- Unlisted versions (newly trained ones) load with a logged "unverified" warning.
- The API never downloads anything.

**Verified on 2026-12-13:**
- `tests/test_model_store.py` (23 tests, including a real local HTTP server).
- CLI run on a copy of the real 17 MB file in a scratch folder:
  - `verify` on an empty folder gave exit 1;
  - a one-byte-corrupted copy was rejected (exit 1, folder unchanged);
  - a `file://` install gave exit 0;
  - a forced corrupted copy over the valid file was rejected, and the valid file was kept (SHA-256 unchanged, no `.part` left).
- The real v3 model then loaded through the checked path and predicted one AgriFreshNET banana image: Fresh, product Banana.
  - This is a smoke test only. That image may be in the training data.

**Hosting: blocked on owner approval.** No file was uploaded anywhere. The owner must choose one of these:
- (a) a GitHub Release asset on `amala-martin/RetailVision`.
  - A release on a private repo needs `gh release download` with the user's own login, then `fetch --file`.
  - For a public repo, the asset URL works directly with `--url`.
- (b) a shared drive/folder: download the file, then `fetch --file`.
- (c) a USB copy.

After uploading, publish the URL in the README. The SHA-256 above stays the trust anchor.

## 17. Git and development status

**Update 2026-12-13:** HEAD `fc54e6a` (fix: apply batch type filtering before pagination), equal to `origin/feature/retailvision-upload` (pushed and verified 2026-12-12). All Phase 1 work after that (tasks 2–6) is **uncommitted** in the working tree. Local `main` is 3 commits behind `origin/main` (not fetched since). The table below is the original 2026-12-12 audit snapshot.

As of 2026-12-12, from local Git. **Not fetched:** remote information is as of the last fetch.

| Item | Value |
|---|---|
| Current branch | `feature/retailvision-upload` |
| HEAD | `1631ab0` Add inventory and stock batch foundation |
| Uncommitted changes | none before this audit (this audit adds two untracked report files) |
| Remote | `origin` → GitHub repository `RetailVision` |
| Local vs `origin/feature/retailvision-upload` | **ahead by 3, behind 0**: `9182e74`, `df6adc9`, `1631ab0` are **not pushed** |
| `origin/feature/retailvision-upload` | `f272dbd` RetailVision features |
| `main` (local) | `202bd93`, behind `origin/main` (`51b6b22`) by 3 |
| Other local branches | `feature/phase1-foundations`, `feature/freshness-model-v1`, `feature/agrifreshnet-model-v2`, `backup/agrifreshnet-model-v2` (all merged into the current branch's history) |

Recent history (newest first):
- `1631ab0` inventory foundation
- `df6adc9` v3 stabilisation and hardening
- `9182e74` freshness analysis + dashboard integration
- `f272dbd` merge of the team dashboard with the ML/backend work
- `442be6f` AGENTS.md
- `1627b19` AgriFreshNET + model v2
- …

---

## 18. Glossary

| Term | Meaning |
|---|---|
| **API** | A set of web addresses (endpoints) programs use to talk to the backend, e.g. `POST /api/v1/batches` |
| **Augmentation** | Artificially altered copies of photos (rotated, brightened) used to enlarge training data |
| **Batch (stock batch)** | One delivery of one product, e.g. "20 kg mangoes from Farm A on 12 Dec" |
| **Calibration** | Adjusting a model's probabilities so that "70% sure" is right about 70% of the time |
| **Confusion matrix** | Table of true classes vs predicted classes, showing which classes get mixed up |
| **ECE** | Expected calibration error: the average gap between stated confidence and actual accuracy (0 = perfect) |
| **Embedding** | A list of numbers (1,280 here) that a pretrained network produces to describe an image |
| **FEFO** | First Expiry, First Out: sell or use the batch that expires first |
| **F1 score** | A 0–1 measure combining precision and recall for one class |
| **Held-out / leakage** | Evaluating only on data the model never trained on; leakage = near-duplicates of training data in the test set, which inflates results |
| **Logit / softmax / temperature** | Raw model outputs; softmax turns them into probabilities; dividing by a temperature > 1 makes them less extreme |
| **Migration (Alembic)** | A versioned script that changes the database structure safely |
| **Mock / demo mode** | The dashboard showing built-in fake data instead of real backend data |
| **MSME** | Micro, small and medium enterprises |
| **ORM** | Object-relational mapping: Python classes that represent database tables (SQLAlchemy) |
| **Reorder point** | The stock level at which you should reorder |
| **SKU** | Stock-keeping unit: your own product code |
| **Transfer learning** | Reusing a network trained on millions of general images as a feature extractor for a new task |
| **I²C / SPI / GPIO** | Ways electronic parts talk to a microcontroller: I²C and SPI are shared buses; GPIO pins are general on/off or signal lines |
| **VOC** | Volatile organic compounds, gases released e.g. as fruit ripens or decays; the BME688 senses their overall level, not specific gases |
