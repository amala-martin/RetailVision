# RetailVision AI — Project Status

**Last verified:** 2026-12-04
**Current phase:** Phase 3/4 — Freshness model v2 (AgriFreshNET + FruQ-DB, tested) → next: analysis API + storage
**Branches:** `feature/phase1-foundations` (foundations), `feature/freshness-model-v1` (dataset + model v1), `feature/agrifreshnet-model-v2` (AgriFreshNET + model v2)
**Overall progress:** ~15% (foundations + first ML component; no end-to-end flow yet)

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
| 2 | Dataset research and acquisition | IN PROGRESS | FruQ-DB and **AgriFreshNET** ready for training. AgriFreshNET: 5,174 originals + 8,896 augmented copies, 101 capture sessions, 17 label-conflicting duplicates removed (`data/DATASETS.md`). Other candidates not yet researched |
| 3 | Freshness classifier | TESTED (prototype) | **v2 (default)** = EfficientNet-B0 + LR, trained on both datasets, with a product head. Held-out acc 49.0% / macro-F1 0.498 / rotten→fresh 4.4% (AgriFreshNET sessions); 50.8% / 0.486 / 7.4% (FruQ-DB items). Product identification 98.5%. Semi-Fresh F1 ≈ 0.26. A random split would show 91.9% (session leakage). **Not validated on own shop photos** (`reports/freshness/MODEL_CARD.md`) |
| 4 | Freshness score (0–100) | TESTED (experimental heuristic) | `freshness/scoring.py`. v2: separates rotten from the rest well (AUC 0.90 / 0.87), fresh vs semi-fresh poorly (AUC 0.75 / 0.71). Probabilities overconfident (ECE 0.42). Not calibrated |
| 5 | Product and inventory | NOT STARTED | |
| 6 | Dynamic pricing engine | NOT STARTED | |
| 7 | Sales analytics | NOT STARTED | |
| 8 | Demand forecasting | NOT STARTED | Needs real sales history |
| 9 | Electricity analysis | NOT STARTED | Needs real bill data |
| 10 | MSME business health | NOT STARTED | Label availability unknown |
| 11 | Backend (FastAPI) | IN PROGRESS | App factory + `/api/v1/health` tested. Server started and `/docs` checked manually |
| 12 | Database (MySQL) | VERIFIED (foundation) | MySQL 8.4.9 running as service `MySQL84`. DB `retailvision` (utf8mb4_unicode_ci), user `retailvision@127.0.0.1` limited to that DB. Migration at head, schema matches models (`alembic check`), CHECK constraints enforced, `/health` returns ok (2026-11-20) |
| 13 | Dashboard (Streamlit) | NOT STARTED | |
| 14 | IoT | NOT STARTED | No hardware selected |
| 15 | Testing | IN PROGRESS | pytest: 68 passing (config, models, health, migrations, preprocessing, scoring, dataset/splits incl. AgriFreshNET leakage checks, inference incl. real v1/v2 models) |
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
None.

## 5. Bugs
- FIXED 2026-11-20: feature cache saved paths as an object array, so reloading failed (`allow_pickle=False`). Now saved as strings.

## 6. Next milestone
Milestone 1. Done: image → prediction → score. Remaining, in order:
1. `freshness_analyses` table + migration; `POST /api/v1/freshness/analyze` (upload limits, product selection, stores result); `GET` history.
2. Pricing engine v1 (pure, tested) + endpoint.
3. Streamlit freshness page calling the API.

## 7. Audit log
**2026-11-20 (session 2):** `AGENTS.md` added by owner (untracked) and read. Baseline re-run: 10/10 tests, migration at head, no drift, `pip check` clean.
Found the real DB password in tracked `.env.example`. Restored the `change-me` placeholder (real value stays only in git-ignored `.env`; the change was never committed).
Nothing else was implemented, partial or broken beyond what is listed in §2.

**2026-12-04:** Team proposal PDF ("AI and IoT Integrated Adaptive Market Intelligence System…") reviewed against the repo.
Conflicts awaiting owner decision: PostgreSQL vs implemented MySQL, React vs planned Streamlit, MQTT/ESP32 sensors (no hardware yet),
fruit scope (proposal: banana/apple/orange; apple is in neither dataset), 4 condition classes vs the datasets' 3.
AgriFreshNET added and model v2 trained/evaluated (see §2 rows 2–4). Full test suite: 68 passed.
