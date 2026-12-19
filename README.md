
# RetailVision
### AI-Powered Smart Retail Analytics, MSME Health Prediction and Freshness-Based Dynamic Pricing System

## 1. Project Overview

RetailVision is an AI-powered smart retail management and analytics system designed to help small and medium-sized retail businesses (MSMEs) improve operational efficiency, reduce financial losses, minimise food wastage and make data-driven business decisions.

The system integrates Artificial Intelligence (AI), Machine Learning (ML), Computer Vision and Internet of Things (IoT) technologies to monitor inventory, analyse business performance, predict business health and estimate the freshness of perishable products.

Based on the estimated freshness of fruits and vegetables, RetailVision aims to recommend dynamic selling prices to reduce wastage and maximise revenue.

## 2. Problem Statement

Small and medium-sized retail businesses often face challenges such as:

- Inefficient inventory management.
- Difficulty in monitoring product freshness.
- Financial losses due to perishable product wastage.
- Lack of insights into sales and operational expenses.
- Limited access to predictive business analytics.
- Difficulty in determining appropriate prices for perishable goods.

RetailVision aims to address these challenges through an integrated AI-based retail management and decision-support system.

## 3. Project Objectives

- Develop an intelligent inventory and sales monitoring system.
- Implement computer vision-based fruit and vegetable freshness detection.
- Estimate product freshness using a numerical freshness score.
- Develop a freshness-based dynamic pricing recommendation system.
- Analyse electricity consumption and operational expenses.
- Predict MSME business health using machine learning.
- Provide actionable insights through an interactive dashboard.
- Explore IoT integration for automated data collection.

## 4. Key Modules

### 4.1 Freshness Detection
Uses computer vision and deep learning techniques to classify fruits and vegetables based on their freshness.

### 4.2 Freshness Score Estimation
Aims to estimate freshness on a scale of 0–100% to provide a more detailed assessment of product condition.

### 4.3 Dynamic Pricing
Recommends appropriate selling prices based on freshness, estimated remaining shelf life, original price and other relevant factors.

### 4.4 Inventory Management
Maintains product information, stock quantities and inventory status.

### 4.5 Sales Analytics
Analyses sales transactions, revenue patterns and product performance.

### 4.6 Electricity Expense Analysis
Monitors electricity-related operational expenses and provides insights into energy costs.

### 4.7 MSME Health Prediction
Uses machine learning to analyse business and financial indicators and estimate potential business risks.

### 4.8 Interactive Dashboard
Provides a unified interface to visualise inventory information, freshness predictions, sales performance and business insights.

## 5. Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python 3.11 (only supported version) |
| Deep Learning | TensorFlow / Keras |
| Machine Learning | Scikit-learn |
| Computer Vision | OpenCV |
| Deep Learning Architecture | EfficientNet-B0 (frozen, ImageNet weights) + logistic-regression heads (model v3); MobileNetV3 was model v1 |
| Data Processing | Pandas, NumPy |
| Data Visualisation | Plotly |
| Backend | FastAPI |
| Database | MySQL |
| Dashboard | Streamlit |
| Development Environment | VS Code / Jupyter Notebook |

## 6. System Architecture

RetailVision follows a modular architecture consisting of:

1. Data Collection Layer
2. Data Preprocessing Layer
3. AI and Machine Learning Layer
4. Business Analytics Layer
5. Dynamic Pricing Engine
6. Backend and Database Layer
7. Dashboard and Presentation Layer

IoT-based data collection and camera integration are planned as subsequent development stages.

## 7. Project Structure

```text
RetailVision/
│
├── data/
│   ├── raw/              # downloaded datasets (git-ignored)
│   ├── processed/        # prepared datasets (git-ignored)
│   └── DATASETS.md       # dataset sources, licenses and status
│
├── notebooks/            # exploration and experiments
├── models/               # trained model files (git-ignored)
│
├── freshness/            # image preprocessing, freshness model, inference
├── pricing/              # dynamic pricing engine
├── business/             # inventory, sales, electricity, MSME health, forecasting
├── dashboard/            # Streamlit app
│
├── backend/              # FastAPI app
│   ├── api/              # routes
│   ├── db/               # SQLAlchemy base and sessions
│   ├── models/           # database tables
│   └── migrations/       # Alembic schema migrations
├── core/                 # shared config (.env) and logging
├── tests/                # pytest suite
│
├── requirements.txt      # full environment, single source of pinned versions
├── requirements-dev.txt  # requirements.txt + test tools (use this for development)
├── dashboard/requirements.txt  # dashboard-only subset, same pins
├── .env.example          # copy to .env
├── PROJECT_STATUS.md     # live progress tracker
├── DECISIONS.md          # architecture decision log
└── README.md
```

### Setup (Windows, Python 3.11)

**Python 3.11 is required** (`pyproject.toml`: `>=3.11,<3.12`); the pinned TensorFlow/NumPy/pandas set is verified only on 3.11.

**Dependencies.** All versions are pinned (`==`) and were verified together. They pass `pip check` and the full test suite, and were also installed into clean virtual environments.
- `requirements.txt` is the full environment and the **single source of versions**: API, ML and dashboard.
- `requirements-dev.txt` = `requirements.txt` + pytest/httpx. Install this one for development and for running everything on one PC.
- `dashboard/requirements.txt` is a dashboard-only subset (Streamlit, Plotly, pandas, requests, tzdata) with the **same pins**. Use it only for a PC that runs just the dashboard, against an API elsewhere or in demo mode.
- `tests/test_requirements.py` fails if:
  - the two files disagree;
  - a module imports an undeclared package;
  - a declared package is unused and unexplained;
  - the installed versions differ from the pins.

  To change a version, edit it in both files and re-run `pytest`.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pip check                 # should print "No broken requirements found."
copy .env.example .env        # then set DB_PASSWORD etc.
```

Dashboard-only PC (optional):

```powershell
py -3.11 -m venv .venv-dashboard
.venv-dashboard\Scripts\Activate.ps1
python -m pip install -r dashboard\requirements.txt
$env:RETAILVISION_API_URL = "http://<api-pc>:8000"   # live mode (default); or $env:RETAILVISION_USE_MOCK = "true" for demo data
cd dashboard; streamlit run app.py
```

#### Model files (not in Git, not installed by pip)

The API needs `models/freshness/v3/model.keras` next to the tracked `models/freshness/v3/metadata.json`.

| File | Size | SHA-256 |
|---|---|---|
| `models/freshness/v3/model.keras` | 17,103,563 bytes | `b5a7c245426f4330bf13f40f2c0ecf904441a5f186fc5b3271d5df48aeedea41` |
| `models/freshness/v3/metadata.json` | tracked in Git | compared by its `version` field (Git may change its line endings) |

Install a verified copy with `freshness.model_store`. The file is written to a temporary name and moved into place only
after its size and SHA-256 match, so a wrong, damaged or interrupted copy never replaces a good one.

```powershell
python -m freshness.model_store fetch --file E:\model.keras        # from a USB drive / shared folder
python -m freshness.model_store fetch --url https://<approved-location>/model.keras
$env:RETAILVISION_MODEL_URL = "https://..."; python -m freshness.model_store fetch   # same, URL from the variable
python -m freshness.model_store verify                             # OK / FAILED; exit code 0 / 1
python -m freshness.model_store info                               # expected size and SHA-256
```

- **No download location is set up yet.** Hosting the weights (for example as a GitHub Release asset or on a shared
  drive) needs the project owner's approval; until then, get `model.keras` from the owner's PC and use `--file`.
  For a private GitHub release, download it with `gh release download` first, then use `--file`.
- The API never downloads anything at startup. If the file is missing or fails the checksum, the API still starts,
  `/api/v1/health` shows `freshness_model: "unavailable"` and analysis returns HTTP 503 (the log says why).
- Or rebuild the model from the datasets ("Freshness model" below). A rebuilt file will not have the same hash;
  the API will refuse it as v3 until you export it under a new version.

**MySQL 8.4** (one-time, as administrator): `winget install Oracle.MySQL`, then create the database and user:

```sql
CREATE DATABASE retailvision CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'retailvision'@'127.0.0.1' IDENTIFIED BY '<your password>';
GRANT ALL PRIVILEGES ON retailvision.* TO 'retailvision'@'127.0.0.1';
```

Then:

```powershell
alembic upgrade head                              # create/upgrade tables (products, stock_batches, freshness_analyses); back up first, see docs/DATABASE.md
python -m backend.db.seed_products                # dry run: shows target DB and what would be added
python -m backend.db.seed_products --apply        # add the 8 model-supported products (idempotent)
pytest                                            # run tests (SQLite, no MySQL needed; real-model tests skip if weights are absent)
```

**Run the Real Freshness Check** (two PowerShell windows, both in the project folder):

```powershell
# Window 1 — backend (loads and warms up the freshness model once, ~15-20 s before "Application startup complete")
.venv\Scripts\Activate.ps1
uvicorn backend.main:app --host 127.0.0.1 --port 8000          # API docs: http://127.0.0.1:8000/docs

# Window 2 — dashboard (live mode is the default: it reads the backend at http://127.0.0.1:8000)
.venv\Scripts\Activate.ps1
cd dashboard                                                    # so dashboard/.streamlit/config.toml (theme) is used
streamlit run app.py --server.address localhost                 # http://localhost:8501, only reachable from this PC
```

In live mode **Freshness Check**, **Inventory** (stock batches, expiry and low-stock alerts, receive stock, stock count,
product settings), the **Packaged Expiry** batch list and **Price Suggestions** (read-only, from
`GET /api/v1/pricing/{product_id}`, see below) use real data. Sales, forecast, expenses, business health,
alerts, RFID and OCR still show "Not connected yet" notes (no backend routes yet, so the API log shows
`404 Not Found` for them; this is expected). Check the backend with `http://127.0.0.1:8000/api/v1/health`
(shows the database status and the loaded model, e.g. `v3`). API reference: `docs/API.md`; database: `docs/DATABASE.md`.

**Live vs demo mode.**
- *Live* (default): every figure comes from the API. The sidebar shows "Backend connected", "Backend running with
  problems" (database or model unavailable) or "Backend not reachable". If the API is down, pages show errors and
  no data; they never fall back to sample data.
- *Demo*: `$env:RETAILVISION_USE_MOCK = "true"` before `streamlit run`. Every page shows a **DEMO DATA** warning
  and the sidebar says "DEMO MODE". The figures are built-in samples and nothing is saved. Use it only for demonstrations.

**Environment variables**

| Variable | Used by | Default | Meaning |
|---|---|---|---|
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` / `DATABASE_URL` | API (`.env`) | see `.env.example` | MySQL connection |
| `MAX_UPLOAD_MB` | API (`.env`) | 10 | image upload limit |
| `PRICING_MIN_MARGIN_PCT` | API (`.env`) | 10 (placeholder; set your own) | price suggestions never go below cost × (1 + this %) |
| `PRICING_MAX_FRESHNESS_AGE_HOURS` | API (`.env`) | 48 | older freshness checks are not used for price suggestions (check again) |
| `RETAILVISION_API_URL` | dashboard | `http://127.0.0.1:8000` | where the API runs |
| `RETAILVISION_USE_MOCK` | dashboard | unset = live | `true` = demo data |
| `RETAILVISION_DISPLAY_TZ` | dashboard | this PC's zone | IANA zone for showing times, e.g. `Asia/Kolkata` |
| `RETAILVISION_ANALYSE_TIMEOUT` | dashboard | 60 | seconds to wait for a freshness analysis |
| `RETAILVISION_MODEL_URL` | `freshness.model_store fetch` | none | download URL for the model file |

**Price suggestions** (`GET /api/v1/pricing/{product_id}`, `pricing/rules.py`; dashboard page **Price Suggestions**).
The page lists every product with its current price, cost, stock, freshness, the suggested price and whether a person
must approve it. It is read-only: it has no apply/approve button (change prices yourself in Inventory → Product
settings), shows "—" for anything missing, and shows no sample suggestions in demo mode. The discount bands come from Mariyam Varghese's pricing module:
- freshness score ≥ 80: keep the price;
- 60–79: 10% off;
- 40–59: 25% off;
- 20–39: 40% off;
- below 20: no price; a person must inspect the stock (nothing is removed automatically).

Safeguards:
- The price never goes below cost × (1 + minimum margin).
- Money is calculated with `Decimal`.
- Every proposed change (discount, raise to the minimum price, stock review) needs a person's approval; "keep the
  price" and "not enough data" results propose nothing, so they need none. The endpoint never changes a stored price.
- If the current price is below the minimum, a higher price is proposed (`raise_to_minimum`). This is RetailVision's
  own protection, not one of Mariyam's bands.
- A freshness check older than `PRICING_MAX_FRESHNESS_AGE_HOURS` is not used: the result is "not enough data" until
  the produce is checked again.
- The +10% "overstock" rule is not used yet, because there is no sales history to measure days of stock.
- Products whose selling price or purchase cost is still 0.00 (not set) get no price suggestion; set real prices first.
  A recent freshness score below 20 is still flagged for human review (`review_stock`) even then.
- The score comes from an experimental model (about 50% accurate), so treat suggestions as advice.

Details: `docs/API.md`. Tests: `pytest tests/test_pricing.py tests/test_pricing_api.py tests/test_dashboard_pricing.py`.

Timestamps are stored and sent by the API in UTC (`...Z`); the dashboard shows them in `RETAILVISION_DISPLAY_TZ`.
Calendar dates (expiry, received) are never converted.

**Troubleshooting**

| Symptom | Cause and fix |
|---|---|
| Health shows `freshness_model: "unavailable"`; analysis gives 503 | `model.keras` missing or failed its checksum. Run `python -m freshness.model_store verify`, then `fetch --force --file ...` |
| Health shows `database: "unavailable"` | MySQL not running, or wrong `.env` values. Start the MySQL84 service; check `DB_*` |
| Dashboard sidebar: "Backend not reachable" | Start `uvicorn` (Window 1) and check `RETAILVISION_API_URL` |
| Sidebar says "DEMO MODE" when you expected real data | `RETAILVISION_USE_MOCK` is set to true in that window: `Remove-Item Env:RETAILVISION_USE_MOCK` |
| `pip install` fails on TensorFlow | Wrong Python. Only 3.11 is supported: `py -3.11 -m venv .venv` |
| `test_installed_versions_match_pins` fails | The venv differs from the pins: `python -m pip install -r requirements-dev.txt` |

The uploaded photo is analysed by model v3 and the result (not the photo; only its SHA-256 fingerprint and size)
is saved in MySQL table `freshness_analyses`. Photos that do not look clearly like one of the 8 supported products are rejected (HTTP 422, nothing saved).
Without a verified model file in `models/freshness/v3/` the API still starts,
but analysis returns HTTP 503. Sales, forecast, expenses, business-health, alerts, pricing and RFID have no backend
routes yet, so in live mode those sections stay empty (sample data only in demo mode).

**Freshness model** (dataset and weights are not in git; see `data/DATASETS.md`):

```powershell
# 1. FruQ-DB.zip -> data/raw/FruQ-DB/{Fresh,Mild,Rotten}
#    AgriFreshNET Processed_Data.zip -> data/raw/AgriFreshNET/Processed Data/<24 class folders>
python -m freshness.train evaluate --dataset agrifreshnet   # session-grouped CV -> reports/freshness/evaluation_agrifreshnet.json
python -m freshness.train evaluate --dataset fruqdb         # leave-one-item-out -> reports/freshness/evaluation_fruqdb.json
python -m freshness.train export effb0 --train-on agrifreshnet fruqdb --version v2   # -> models/freshness/v2/
python -m freshness.stability evaluate                    # calibration + unsupported-product check -> reports/freshness/evaluation_stability.json
python -m freshness.stability export --version v3         # -> models/freshness/v3/ (default: calibrated, rejects unrecognised products)
python -m freshness.inference photo.jpg   # condition, confidence, experimental score, suggested product
python -m freshness.robustness --non-produce-dir C:\Windows\Web   # stability under blur/compression/rotation -> reports/freshness/robustness_v3.json
```

Current results and limitations: `reports/freshness/MODEL_CARD.md`. Model weights are git-ignored; each model's
`metadata.json` (training data, settings, metrics) is tracked in git.

## 8. Development Methodology

The project will be developed incrementally through the following stages:

1. Dataset collection and exploration.
2. Data cleaning and preprocessing.
3. Exploratory Data Analysis (EDA).
4. Freshness classification model development.
5. Freshness score estimation.
6. Business analytics and MSME health prediction.
7. Dynamic pricing implementation.
8. Backend and database integration.
9. Dashboard development.
10. Testing and IoT integration.

## 9. Expected Outcomes

- Automated freshness assessment of perishable products.
- Numerical freshness score estimation.
- Intelligent pricing recommendations.
- Improved inventory and sales monitoring.
- Better understanding of operational expenses.
- Early identification of potential business risks.
- Reduced food wastage and improved retail efficiency.

## 10. Current Development Status

Status on 2026-12-13 (details and evidence: `reports/project/RETAILVISION_IMPLEMENTATION_STATUS.md`).

| Area | Status |
|---|---|
| Freshness model v3 (EfficientNet-B0 features + calibrated heads; Fresh / Semi-Fresh / Rotten; 8 products) | Implemented and evaluated (`reports/freshness/MODEL_CARD.md`). The 0-100 score is an experimental heuristic |
| Freshness API + MySQL storage + dashboard page | Implemented and tested |
| Products, stock batches, inventory, expiry/low-stock alerts (API + dashboard) | Implemented and tested |
| Phase 1 stabilisation: batch filtering, UTC timestamps, dependency files, model checksum/install tool, live-by-default dashboard | Implemented and tested. Hosting the model file is **blocked** until the owner approves a storage location |
| Freshness-based price suggestions (`GET /api/v1/pricing/{id}`, dashboard page **Price Suggestions**) | Implemented and tested (read-only suggestions; no approval/apply workflow) |
| Sales analytics, forecasting, expenses, MSME health, alerts, RFID, expiry OCR | Not implemented in the backend; dashboard pages exist with demo data only |
| Shelf-life estimation, damage area measurement | Not implemented (needs data and validation) |
| IoT hardware (ESP32-S3, sensors, RFID) | Bought, not wired; no firmware or integration yet |

## 11. Future Enhancements

- Real-time camera-based freshness monitoring.
- IoT sensor integration for temperature and humidity monitoring.
- Automated inventory updates.
- Advanced demand forecasting.
- Improved shelf-life estimation.
- Cloud-based deployment and multi-store support.

## 12. Project Information

**Project Name:** RetailVision

**Domain:** Artificial Intelligence, Machine Learning, Computer Vision and IoT

**Project Type:** B.Tech Final Year Project


---

*RetailVision – Transforming Retail Operations Through Intelligent Analytics.*
