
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
| Programming Language | Python |
| Deep Learning | TensorFlow / Keras |
| Machine Learning | Scikit-learn |
| Computer Vision | OpenCV |
| Deep Learning Architecture | MobileNetV3 |
| Data Processing | Pandas, NumPy |
| Data Visualisation | Matplotlib, Plotly |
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
├── requirements.txt      # runtime dependencies
├── requirements-dev.txt  # + test tools
├── .env.example          # copy to .env
├── PROJECT_STATUS.md     # live progress tracker
├── DECISIONS.md          # architecture decision log
└── README.md
```

### Setup (Windows, Python 3.11)

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env        # then set DB_PASSWORD etc.
```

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
pytest                                            # run tests (uses SQLite, no MySQL needed)
```

**Run the Real Freshness Check** (two PowerShell windows, both in the project folder):

```powershell
# Window 1 — backend (loads and warms up the freshness model once, ~15-20 s before "Application startup complete")
.venv\Scripts\Activate.ps1
uvicorn backend.main:app --host 127.0.0.1 --port 8000          # API docs: http://127.0.0.1:8000/docs

# Window 2 — dashboard in live mode (talks to the backend; without the variable it runs in demo/mock mode)
.venv\Scripts\Activate.ps1
$env:RETAILVISION_USE_MOCK = "false"
cd dashboard                                                    # so dashboard/.streamlit/config.toml (theme) is used
streamlit run app.py --server.address localhost                 # http://localhost:8501, only reachable from this PC
```

In live mode **Freshness Check**, **Inventory** (stock batches, expiry and low-stock alerts, receive stock, stock count,
product settings) and the **Packaged Expiry** batch list use real data. Sales, forecast, expenses, business health,
alerts, pricing, RFID and OCR still show "Not connected yet" notes (no backend routes yet, so the API log shows
`404 Not Found` for them; this is expected). Check the backend with `http://127.0.0.1:8000/api/v1/health`
(shows the database status and the loaded model, e.g. `v3`). API reference: `docs/API.md`; database: `docs/DATABASE.md`.

The uploaded photo is analysed by model v3 and the result (not the photo; only its SHA-256 fingerprint and size)
is saved in MySQL table `freshness_analyses`. Photos that do not look clearly like one of the 8 supported products are rejected (HTTP 422, nothing saved).
Without model files in `models/freshness/v3/` the API still starts,
but analysis returns HTTP 503. Other dashboard pages are still demo-only (no backend routes yet).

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

**Phase 1: Software Development**

Currently focusing on dataset collection, exploration, preprocessing and the development of the AI-based freshness detection component.

Subsequent phases will involve business analytics, dynamic pricing, dashboard integration and IoT implementation.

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
