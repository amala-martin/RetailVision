# RetailVision Implementation Status

**Last updated:** 2026-12-13. **Branch / HEAD:** `feature/retailvision-upload` @ `fc54e6a` = `origin/feature/retailvision-upload` (+ uncommitted Phase 1 tasks 2–6). **DB migration head:** `a3bc3e472ea6`.
**Full detail:** [RETAILVISION_COMPLETE_PROJECT_DOCUMENTATION.md](RETAILVISION_COMPLETE_PROJECT_DOCUMENTATION.md).

> How to update this file: change the date and HEAD, re-run `pytest`, and edit only the rows that changed.
> Give each change an evidence entry: a file, a test or a command.
> Allowed statuses: Fully implemented and verified · Implemented but partially tested · Partially implemented ·
> Demo/mock only · Planned · Not implemented · Unconfirmed.

## Verification snapshot
| Check | Result | Date |
|---|---|---|
| `pytest` (full suite, SQLite) | **301 passed, 0 failed, 0 skipped (245.9 s)**, after Phase 1.4–1.6 | 2026-12-13 |
| Clean install (`--no-cache-dir`) | `requirements-dev.txt`: exit 0, 87 packages, `pip check` clean, pins exact, 301 tests collected, pytest exit 0. `dashboard/requirements.txt`: exit 0, 35 packages, `pip check` clean, no backend/ML/test packages, modules import, live default | 2026-12-13 |
| Model v3 file | `model.keras` 17,103,563 bytes, SHA-256 `b5a7c245…aeedea41` = recorded value (`python -m freshness.model_store verify` → OK); real inference smoke test: Fresh / Banana | 2026-12-13 |
| Model install tool | Fresh-clone simulation: corrupted copy rejected (exit 1, folder unchanged); `file://` install OK; forced bad copy did not replace the valid file | 2026-12-13 |
| Backend on real MySQL (GET only) | uvicorn: model v3 ready; `/health` = ok / database ok / v3; 8 products; 8 inventory rows; 0 active batches | 2026-12-13 |
| Dashboard | Streamlit `/_stcore/health` = ok with `RETAILVISION_USE_MOCK` unset; all 7 pages rendered against the real API with writes blocked: live, "Backend connected", no demo banner. Demo mode: banner on all 7. API down: errors, no sample data | 2026-12-13 |
| Model hosting | **Blocked**: no approved storage location; nothing uploaded | 2026-12-13 |
| UTC timestamps on MySQL | App session `time_zone=+00:00`, `NOW()=UTC_TIMESTAMP()`; live API timestamps end in `Z`; no rows changed | 2026-12-13 |
| API endpoints (OpenAPI) | 14 operations under `/api/v1` | 2026-12-12 |
| MySQL `retailvision` | 8 products (prices not set), 0 batches, 7 freshness checks | 2026-12-12 |
| Model v3 held-out accuracy | 49.1% (AgriFreshNET sessions) / 50.8% (FruQ-DB items) | 2026-12-06 |
| Real-shop validation | **Not done** | none |
| Hardware | Bought, not wired, not tested | 2026-12-12 (owner) |
| Unpushed commits | 0 (HEAD `fc54e6a` = origin; pushed 2026-12-12). Uncommitted: Phase 1 tasks 2–6 | 2026-12-13 |

## Feature status
| Feature | Status | Evidence | Next step |
|---|---|---|---|
| Freshness detection | Implemented but partially tested | `freshness/`, `POST /freshness/analyze`, `models/freshness/v3/metadata.json`, tests | Real-shop test set |
| Product management | Implemented but partially tested | `backend/api/products.py`, `test_products_api.py` | Enter real prices/SKUs; add-product UI |
| Inventory management | Implemented but partially tested | `/inventory`, `/inventory/summary`, `test_inventory_api.py` | Stock movement ledger |
| Stock batches | Implemented but partially tested | `stock_batches`, `/batches` (type/status/product filters now applied in SQL before the limit; 7 regression tests), Inventory page forms | Concurrency control; real usage |
| Expiry tracking | Implemented but partially tested | `expiry_date` + `expiry_source`, derived alerts | Validated shelf-life values |
| OCR | Demo/mock only | `mock_scan_expiry`; no `/expiry/scan` | Phase 5 |
| RFID | Demo/mock only | mock tags; RC522 bought, not wired | Phase 6 |
| IoT sensors | Planned | hardware list only; no code | Bench-test each part (Phase 6) |
| Sales tracking | Demo/mock only | no `/sales` | Phase 4 (sales + FEFO) |
| Forecasting | Demo/mock only | `mock_get_forecast` | Needs real sales (Phase 7) |
| Price optimization | Implemented and tested (suggestions only, read-only) | `GET /pricing/{id}`, `pricing/rules.py`, page `7_Price_Suggestions.py`, `pricing_view.py`; `test_pricing.py`, `test_pricing_api.py`, `test_dashboard_pricing.py` (D-48, D-49) | Set real prices; approval/apply workflow; stock cover after sales |
| Business analytics | Demo/mock only | pages 4–6 on mock data | Phases 4 and 8 |
| Authentication | Not implemented | open API; hard-coded demo dashboard login | Phase 9 (device keys earlier) |
| Dashboard integration | Partially implemented | **Live mode default** (D-47); Freshness, Inventory, Packaged list live; 12 client calls without a backend (empty in live mode, sample data only in labelled demo mode); `test_dashboard_modes.py` | Backends per phase |
| Model distribution | Implemented and tested; hosting blocked | `freshness/model_store.py` (size + SHA-256, atomic install), loader refuses a bad v3 file; `test_model_store.py` (23) | Owner approves a storage location |

## Hardware status (owner-confirmed list)
| Component | Status |
|---|---|
| ESP32-S3 WROOM N16R8 + OV3660 camera | Bought, not wired, not tested |
| BME688 (ES-12123 breakout) | Bought, not wired, not tested |
| DHT22 | Bought, not wired, not tested (overlaps BME688) |
| HX711 + load cell | Bought, not wired, not tested |
| RC522 RFID + tags | Bought, not wired, not tested |
| 16×2 LCD (backpack unconfirmed) | Bought, not wired, not tested |
| Firmware / sensor API / sensor tables | Not implemented |

## Open issues (top priority first)
1. No authentication anywhere; keep the API on `127.0.0.1`.
2. Freshness ~50% accurate, never tested on shop photos; mango and lookalikes are often accepted.
3. No sales, stock ledger or FEFO; stock changes only through manual counts.
4. **Model weights not hosted (blocked on owner approval).** The checksum-verified install tool is ready (D-46). Until then, copy `model.keras` from this PC and run `fetch --file`.
5. Phase 1 tasks 2–6 are uncommitted; local `main` is behind `origin/main`.
6. `inventory_summary` loads up to 10,000 batches into memory.
   *(Fixed 2026-12-13, not committed yet: timestamps are UTC everywhere the app writes them (D-44). The 8 legacy `products` rows keep their original IST times on purpose.)*
   *(Fixed 2026-12-12, not committed yet: `list_batches` applied the limit before the product-type filter.)*
7. Transitive dependencies are not pinned (e.g. clean installs get Keras 3.16.0, this `.venv` has 3.15.1; all tests pass with both).
   *(Fixed 2026-12-13, not committed: dashboard now defaults to live mode with a DEMO DATA banner for demo mode; README §10 updated; requirements files aligned and tested; Sales page live-mode crash fixed.)*
8. In live mode with the API down, the Inventory page shows 7 separate connection errors (honest but noisy).

## Change log
| Date | Change |
|---|---|
| 2026-12-12 | First version, written from a full read-only audit |
| 2026-12-12 | Phase 1 task 1: `list_batches` filters by product type in SQL before `LIMIT` (`backend/services/inventory_service.py`); +7 tests in `tests/test_inventory_api.py`; suite 188 passed; not committed |
| 2026-12-13 | Phase 1 task 2: UTC timestamp policy (D-44): `utc_now` defaults for product/batch timestamps, UTC MySQL sessions, `UTCDateTime` in API schemas, dashboard display zone (`RETAILVISION_DISPLAY_TZ`); no migration, no data changed; +16 tests (`tests/test_timestamps.py`); suite 204 passed; not committed |
| 2026-12-13 | Phase 1 task 3: dependency standardisation: dashboard pins aligned to `requirements.txt`; + scipy, tzdata; - matplotlib (unused); `tests/test_requirements.py` (+28); README setup and model-file section; clean-venv install verified; suite 232 passed; not committed |
| 2026-12-13 | Phase 1.4–1.6: `freshness/model_store.py` (verify/fetch/info, SHA-256 + atomic install; loader refuses a bad v3 file; D-46); dashboard live by default with DEMO DATA banner, API health in sidebar, no sample-data fallback, Overview/Inventory no false "all clear" (D-47); Sales page live crash fixed; +23 model-store, +40 dashboard-mode, +6 DST tests; README (setup, model files, modes, env vars, troubleshooting, §10); suite 301 passed; clean `--no-cache-dir` installs; backend + dashboard verified on real MySQL (read-only); not committed |
| 2026-12-19 | Pricing integration (branch `feature/pricing-integration`, not committed): Mariyam's rule bands adapted to RetailVision's models; read-only `GET /api/v1/pricing/{product_id}`; Decimal money, minimum-margin floor, human review below score 20, no stock-cover discount without sales data; +61 tests (`test_pricing.py` 43, `test_pricing_api.py` 18); full suite 364 passed |
| 2026-12-19 | Pricing review corrections (not committed): approval policy documented (changes need approval; keep_price/insufficient_data do not); freshness checks older than `PRICING_MAX_FRESHNESS_AGE_HOURS` give `insufficient_data` (`freshness_analysis_stale`); checks linked to another product's batch ignored; `raise_to_minimum` documented as RetailVision's own protection; dashboard price card handles null/missing prices; +20 tests (`test_pricing.py` 47, `test_pricing_api.py` 27, 7 price-card tests); full suite 384 passed |
| 2026-12-19 | Pricing dashboard (not committed): read-only page `7_Price_Suggestions.py` + `pricing_view.py` (D-49); all states (discount, keep, raise to minimum, review, not enough data, stale, errors, empty catalogue); no apply/approve action; demo mode shows no suggestions; +18 tests in `test_dashboard_pricing.py` and 5 existing page-wide tests now cover the page; full suite 407 passed |
| 2026-12-19 | Pricing pre-merge hardening (not committed; D-50): table fits a 1,500 px window (decision-first, fixed widths, ID/Product pinned, Type column removed); rules: oversized values -> input error, review precedence explained; API: id range 422, future-dated check warning; documented undefined business rules and a bulk-endpoint design (not built). Tests: `test_pricing.py` 774 (incl. a 720-case invariant grid), `test_pricing_api.py` 45, `test_dashboard_pricing.py` 29; full suite 1163 passed |
| 2026-12-20 | Pricing pre-merge fixes (not committed; D-51): a recent score below 20 now gives `review_stock` even when price/cost are missing (was hidden as `insufficient_data`); new `price_change` field, discount badge/percent never shows 0% or "Regular Price" for a real discount; README/API/config docs corrected; open retailer decisions OPEN-P1..P6 recorded. Tests: `test_pricing.py` 902 (840-case invariant grid), `test_pricing_api.py` 54, `test_dashboard_pricing.py` 32, +5 price-card tests; full suite 1308 passed |
