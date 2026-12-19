# RetailVision AI — Project Status

**Last verified:** 2026-12-13 (Phase 1 stabilisation; see §7 audit log)
**Current phase:** Phase 2 (roadmap in `reports/project/IMPLEMENTATION_ROADMAP.md`) — Real Freshness Check working end to end → next: owner review, then Phase 1 model stabilisation or Phase 3 inventory
**Branches:** `feature/phase1-foundations` (foundations), `feature/freshness-model-v1` (dataset + model v1), `feature/agrifreshnet-model-v2` (AgriFreshNET + model v2), `feature/retailvision-upload` (merge with dashboard + Phase 2, current; Phase 2 changes uncommitted)
**Overall progress:** ~20% (foundations, freshness model, first end-to-end flow: upload → model → MySQL → dashboard)

Status labels: NOT STARTED · IN PROGRESS · IMPLEMENTED · TESTED · VERIFIED · BLOCKED.
A feature is VERIFIED only when it has been run and checked end to end.

---

## 1. Baseline audit (2026-11-20)

### Repository
| Item | Finding |
|---|---|
| Root | `D:\Main Project\RetailVision`, branch `main`, clean, in sync with `origin/main` |
| Remote | `https://github.com/amala-martin/RetailVision.git` |
| History | 4 commits (2026-11-19): README + empty folder scaffold |
| Source code | **None.** All folders contain only `.gitkeep` |
| Folders | `data/raw`, `data/processed`, `notebooks`, `models`, `freshness`, `business`, `pricing`, `dashboard` |
| Dependencies file | **Missing.** README lists `requirements.txt`, which does not exist |
| `.gitignore` | Was missing, added during audit |
| Datasets | None present |
| Trained models | None present |
| API / DB / Dashboard | None present |
| Tests | None present |
| Config / secrets | None present (no `.env`, no credentials found) |

### Documentation inconsistencies
- README §7 lists `requirements.txt`, which does not exist.
- README has no folders for the backend (FastAPI), the database (MySQL) or tests, although both technologies are in the stack.
- The first README commit was UTF-16 encoded, so git shows that change as "Bin". The current README is UTF-8 and fine.
- The README says "MSME health prediction using machine learning". Whether labelled data exists for that is unverified (see DECISIONS.md, open question).

### Development environment
| Item | Finding |
|---|---|
| OS | Windows 11 Home |
| CPU / RAM | Intel i5-13420H (8C/12T), 15.7 GB RAM |
| GPU | Intel UHD integrated only. **No CUDA GPU**, so local training is CPU only |
| Disk | C: 19.6 GB free (tight), D: 245 GB free. Keep datasets and venv on D: |
| Python | 3.11.9 (default), 3.14 also installed |
| Virtual env | None for this project. Packages are installed globally |
| Notable global packages | tensorflow 2.21 + tensorflow_cpu 2.21 (both, redundant), keras 3.13, torch 2.11, numpy 2.4, scikit-learn 1.8, fastapi 0.115, SQLAlchemy 2.1, pydantic 2.10, pytest 8.3 |
| Not installed | opencv, pandas, streamlit, plotly, matplotlib, MySQL client/server |
| MySQL | Not installed (no binary, no Windows service) |

### Security / hygiene
- No secrets in the repo.
- Risk: no `.gitignore` existed, so a dataset download into `data/raw` could have been committed. Fixed.

---

## 2. Module status

| # | Module | Status | Notes |
|---|---|---|---|
| 0 | Repository audit | VERIFIED | This document |
| 1 | Environment, config, logging, deps | VERIFIED | `.venv` (Py 3.11); `requirements.txt` (single source of pins), `requirements-dev.txt`, `dashboard/requirements.txt` (same pins), enforced by `tests/test_requirements.py`; clean installs from PyPI verified 2026-12-13. Model weights: `python -m freshness.model_store fetch/verify` (SHA-256); **hosting BLOCKED** on owner approval |
| 2 | Dataset research and acquisition | IN PROGRESS | FruQ-DB and **AgriFreshNET** ready for training. AgriFreshNET: 5,174 originals + 8,896 augmented copies, 101 capture sessions, 17 label-conflicting duplicates removed (`data/DATASETS.md`). Other candidates not yet researched |
| 3 | Freshness classifier | TESTED (prototype) | **v3 (default, 2026-12-06)** = v2 + calibration + unsupported-product rejection + EXIF orientation. EfficientNet-B0 + LR, trained on both datasets, with a product head. Held-out acc 49.0% / macro-F1 0.498 / rotten→fresh 4.4% (AgriFreshNET sessions); 50.8% / 0.486 / 7.4% (FruQ-DB items). Product identification 98.6%. Unsupported check: catches 55% of unseen unsupported fruit, wrongly rejects 4.5% / 10.5% of supported photos; lookalikes (kaki, grapefruit) usually missed. **Not validated on own shop photos** (`reports/freshness/MODEL_CARD.md`) |
| 4 | Freshness score (0–100) | TESTED (experimental heuristic) | `freshness/scoring.py`, now on calibrated probabilities (v3: ECE 0.42 → 0.05 / 0.13 cross-fitted). Separates rotten well (AUC 0.92 / 0.89), fresh vs rest moderately (0.78 / 0.74). Scores cluster in the middle (fresh mean ~61); bands not re-tuned |
| 5 | Product and inventory | TESTED (foundation) | Product management (`POST/PATCH /products`: SKU, prices, reorder point, default shelf life). Stock batches (`/batches`): receive, stock count, discard, expiry (label or estimated), supplier. `GET /inventory` + `/inventory/summary`: derived stock, low-stock, expiring/expired, freshness attention. Freshness checks can link to a batch. Migration `a3bc3e472ea6` applied to MySQL (2026-12-06). No sales/stock-movement ledger yet; product prices still 0.00 until set |
| 6 | Dynamic pricing engine | TESTED (suggestions only) | `GET /api/v1/pricing/{id}` + `pricing/rules.py` (Mariyam's bands, Decimal, minimum margin, human review below score 20, stale freshness checks rejected; D-48). Dashboard page **Price Suggestions** (read-only; D-49); no approve/apply workflow; stock cover unavailable until sales exist. Real product prices are still 0.00, so live suggestions return `insufficient_data` until prices are set |
| 7 | Sales analytics | NOT STARTED | |
| 8 | Demand forecasting | NOT STARTED | Needs real sales history |
| 9 | Electricity analysis | NOT STARTED | Needs real bill data |
| 10 | MSME business health | NOT STARTED | Label availability unknown |
| 11 | Backend (FastAPI) | IN PROGRESS | v0.3.0. Routes: health (DB + loaded model), products CRUD (no delete), batches, inventory, inventory summary, freshness analyze/history (product/batch filters). Consistent errors (409/422/503, no leaked internals). Verified live with model v3 + MySQL (2026-12-06). No authentication yet. Docs: `docs/API.md` |
| 12 | Database (MySQL) | VERIFIED | MySQL 8.4.9, DB `retailvision`, migration head `a3bc3e472ea6` (tables products, stock_batches, freshness_analyses), `alembic check` clean, CHECK constraints verified on MySQL. Backup taken before migration (`backups/`, git-ignored). Docs: `docs/DATABASE.md` |
| 13 | Dashboard (Streamlit) | IN PROGRESS | **Live:** Freshness Check (+ optional batch link), Inventory (stock from batches, KPIs, expiry/low-stock/freshness alerts, receive stock, stock count/discard, product settings), Packaged Expiry batch list/create. Overview's inventory/batch cards live. **Live mode is the default (2026-12-13, D-47)**; demo data only with `RETAILVISION_USE_MOCK=true`, labelled DEMO DATA on every page. No backend yet (demo only): sales, forecast, expenses, business health, alerts, pricing, RFID, OCR |
| 14 | IoT | NOT STARTED | ESP32, DHT22, RFID, load cell, LCD: **no hardware connected, nothing simulated as real**. Integration points prepared only as data fields (`entered_by` = rfid/api on batches). See §8 |
| 15 | Testing | IN PROGRESS | pytest suite (count in latest audit log entry) incl. inventory API rules, migration up/down, DB-failure rollback, corrupted model file, unsupported-photo UI, live-mode dashboard pages via AppTest. Offline model robustness report `reports/freshness/robustness_v3.json`. Real-world (shop photo) validation: NOT DONE |
| 16 | Deployment | NOT STARTED | |

---

## 3. Prioritised roadmap

**Milestone 1 (first working pipeline):**
Image → freshness prediction → freshness score → stored result → dashboard display → pricing recommendation

1. **Foundations (Phase 1).** Project venv on D:, `requirements.txt`, `.env.example`, config via pydantic-settings, logging, `tests/` with pytest, DB layer (SQLAlchemy and migrations).
2. **Dataset research (Phase 2).** Verify source, license, labels and structure for each candidate. Download the approved set(s). Audit class balance, duplicates and leakage.
3. **Freshness model (Phase 3).** A simple baseline first, then MobileNetV3 transfer learning on CPU. Evaluate with per-class precision/recall/F1 and a confusion matrix, with special attention to rotten→fresh errors.
4. **Freshness score (Phase 4).** A documented, clearly experimental method (see DECISIONS.md D-07).
5. **Pricing engine v1 (Phase 6, minimal).** A pure, unit-tested function using freshness, cost, current price, minimum margin and maximum discount.
6. **Backend and DB.** Endpoints for products, analysis (upload → inference → store) and pricing.
7. **Dashboard.** Freshness analysis page, analysis history, pricing view.
8. Then, one at a time: inventory → sales → analytics → forecasting → electricity → business health → IoT.

---

## 4. Blockers
- BLOCKED (external approval): hosting `models/freshness/v3/model.keras` (GitHub Release asset or shared drive). The checksum-verified install tool is ready; until a location is approved, copy the file from the owner's PC and run `python -m freshness.model_store fetch --file <path>`.

## 5. Bugs
- FIXED 2026-11-20: feature cache saved paths as an object array, so reloading failed (`allow_pickle=False`). Now saved as strings.

## 6. Next milestone
Milestone 1. Done: image → prediction → score. Remaining, in order:
1. DONE 2026-12-05: `freshness_analyses` table + migration; `POST /api/v1/freshness/analyze`; history; Streamlit freshness page calling the API (`reports/project/PHASE_2_IMPLEMENTATION_REPORT.md`).
2. DONE 2026-12-06: model stabilisation → model v3 (calibration, unsupported-produce rejection, EXIF). See model card.
3. DONE 2026-12-06: inventory and batch foundation (products management, stock batches, inventory views, freshness↔batch link).
4. Next: (a) real-world validation photo set (incl. mango and other lookalikes); (b) sales transactions + stock-movement ledger (automatic batch depletion on sale, FIFO by expiry); (c) set real product prices and reorder points.
5. Pricing engine v1 (pure, tested) + endpoint, after prices and sales data exist. Forecasting after real sales history.

## 7. Audit log
**2026-11-20 (session 2):** `AGENTS.md` added by owner (untracked) and read. Baseline re-run: 10/10 tests, migration at head, no drift, `pip check` clean.
Found the real DB password in tracked `.env.example`. Restored the `change-me` placeholder (real value stays only in git-ignored `.env`; the change was never committed).
Nothing else was implemented, partial or broken beyond what is listed in §2.

**2026-12-04:** Team proposal PDF ("AI and IoT Integrated Adaptive Market Intelligence System…") reviewed against the repo.
Conflicts awaiting owner decision: PostgreSQL vs implemented MySQL, React vs planned Streamlit, MQTT/ESP32 sensors (no hardware yet),
fruit scope (proposal: banana/apple/orange; apple is in neither dataset), 4 condition classes vs the datasets' 3.
AgriFreshNET added and model v2 trained/evaluated (see §2 rows 2–4). Full test suite: 68 passed.

**2026-12-05/06 (Phase 2):** Real Freshness Check implemented (owner-approved). MySQL migrated to `9f116c511ac8` (new table
`freshness_analyses`; `alembic check` clean); 8 products seeded (ids 2–9). Four verification checks saved in MySQL (ids 1–4, kept).
Full report: `reports/project/PHASE_2_IMPLEMENTATION_REPORT.md`.

**2026-12-06 (model stabilisation, owner: "do A"):** Model v3 exported to `models/freshness/v3/` (v2 kept). New `freshness/stability.py`, report `reports/freshness/evaluation_stability.json`, decisions D-33–D-36. API rejects unrecognised products with HTTP 422 (nothing saved); dashboard shows it as a warning. No DB schema change.

**2026-12-06 (audit + inventory foundation):** Audit and validation report `reports/project/V3_AUDIT_AND_INVENTORY_REPORT.md`.
Hardening: DB errors → 503/409 with safe messages and rollback, `/health` reports the loaded model, corrupted-model and
DB-failure tests. Offline robustness of v3 (`reports/freshness/robustness_v3.json`). Inventory foundation implemented and
migration `a3bc3e472ea6` applied to MySQL after a backup; existing 8 products and 7 freshness checks preserved.
Full suite: **181 passed, 0 failed, 0 skipped** (pytest, 2026-12-06).

**2026-12-13 (Phase 1 stabilisation, not committed):**
- Batch filtering before pagination verified (31 inventory tests).
- UTC timestamp policy (D-44), with DST tests.
- Dependency files aligned and enforced (D-45).
- Checksum-verified model install tool (D-46). **Model hosting BLOCKED** on owner approval.
- Dashboard live by default with a DEMO DATA banner (D-47); Sales page live-mode crash fixed.

Results:
- Full suite: **301 passed, 0 failed, 0 skipped**.
- Clean `--no-cache-dir` installs of both requirement sets verified.
- Backend (model v3, MySQL ok) and dashboard verified read-only.
- Details: `reports/project/RETAILVISION_IMPLEMENTATION_STATUS.md`.

## 8. Hardware / IoT integration status
| Component | Status |
|---|---|
| ESP32 controller | PENDING: no hardware, firmware or protocol yet |
| DHT22 temperature/humidity | PENDING: no readings stored; no table/endpoint yet (nothing simulated) |
| RFID reader | PENDING: dashboard RFID screens are demo-only; batches accept `entered_by="rfid"` for later use |
| Load cell (weight) | PENDING: batch quantities are decimal kg, ready to receive weights via the batch API |
| LCD display | PENDING |
| Planned interface | Devices post to versioned HTTP endpoints (e.g. `/api/v1/sensor-readings`, `/api/v1/rfid/scans`) with device authentication; designed when hardware and protocol are chosen |
