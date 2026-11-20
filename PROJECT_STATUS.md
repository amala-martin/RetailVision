# RetailVision AI — Project Status

**Last verified:** 2026-11-20
**Current phase:** Phase 1 — Foundations (code done, waiting on MySQL install) · Phase 2 dataset research started
**Branch:** `feature/phase1-foundations`
**Overall progress:** ~5% (foundations only; no product features yet)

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
| 1 | Environment, config, logging, deps | TESTED | `.venv` (Py 3.11), pinned `requirements*.txt`, `core/config.py`, `core/logging_config.py`, `.env.example` |
| 2 | Dataset research and acquisition | IN PROGRESS | FruQ-DB source verified, not downloaded (`data/DATASETS.md`) |
| 3 | Freshness classifier | NOT STARTED | MobileNetV3 is the planned candidate, not yet evaluated |
| 4 | Freshness score (0–100) | NOT STARTED | Methodology undecided |
| 5 | Product and inventory | NOT STARTED | |
| 6 | Dynamic pricing engine | NOT STARTED | |
| 7 | Sales analytics | NOT STARTED | |
| 8 | Demand forecasting | NOT STARTED | Needs real sales history |
| 9 | Electricity analysis | NOT STARTED | Needs real bill data |
| 10 | MSME business health | NOT STARTED | Label availability unknown |
| 11 | Backend (FastAPI) | IN PROGRESS | App factory + `/api/v1/health` tested. Server started and `/docs` checked manually |
| 12 | Database (MySQL) | IN PROGRESS | SQLAlchemy layer, `products` model, Alembic migration tested on SQLite. **Blocked on owner installing MySQL 8.4** before it can be verified on MySQL |
| 13 | Dashboard (Streamlit) | NOT STARTED | |
| 14 | IoT | NOT STARTED | No hardware selected |
| 15 | Testing | IN PROGRESS | pytest: 10 tests passing (config, models, health, migrations) |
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
- **MySQL 8.4 not installed.** Needs admin rights and an owner-chosen password (see README → Setup). Until then, `/health` reports `database: unavailable`.

## 5. Bugs
None (no code yet).

## 6. Next milestone
Milestone 1, starting with Phase 1 foundations once the open questions are answered.
