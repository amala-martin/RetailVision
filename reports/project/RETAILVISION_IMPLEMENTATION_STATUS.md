# RetailVision Implementation Status

**Last updated:** 2026-12-12. **Branch / HEAD:** `feature/retailvision-upload` @ `1631ab0`. **DB migration head:** `a3bc3e472ea6`.
**Full detail:** [RETAILVISION_COMPLETE_PROJECT_DOCUMENTATION.md](RETAILVISION_COMPLETE_PROJECT_DOCUMENTATION.md).

> How to update this file: change the date and HEAD, re-run `pytest`, and edit only the rows that changed.
> Give each change an evidence entry: a file, a test or a command.
> Allowed statuses: Fully implemented and verified · Implemented but partially tested · Partially implemented ·
> Demo/mock only · Planned · Not implemented · Unconfirmed.

## Verification snapshot
| Check | Result | Date |
|---|---|---|
| `pytest` (full suite, SQLite) | 188 passed, 0 failed, 0 skipped (89.6 s), after the batch-filter fix | 2026-12-12 |
| API endpoints (OpenAPI) | 14 operations under `/api/v1` | 2026-12-12 |
| MySQL `retailvision` | 8 products (prices not set), 0 batches, 7 freshness checks | 2026-12-12 |
| Model v3 held-out accuracy | 49.1% (AgriFreshNET sessions) / 50.8% (FruQ-DB items) | 2026-12-06 |
| Real-shop validation | **Not done** | none |
| Hardware | Bought, not wired, not tested | 2026-12-12 (owner) |
| Unpushed commits | 3 (`9182e74`, `df6adc9`, `1631ab0`) | 2026-12-12 |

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
| Price optimization | Demo/mock only | `mock_get_pricing` | Phase 8 |
| Business analytics | Demo/mock only | pages 4–6 on mock data | Phases 4 and 8 |
| Authentication | Not implemented | open API; hard-coded demo dashboard login | Phase 9 (device keys earlier) |
| Dashboard integration | Partially implemented | Freshness, Inventory, Packaged list live; 12 client calls without a backend | Backends per phase |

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
4. Model weights exist only on this PC (git-ignored); a fresh clone can't run freshness checks.
5. 3 commits not pushed; local `main` is behind `origin/main`.
6. Mixed UTC/local timestamps; `inventory_summary` loads up to 10,000 batches into memory.
   *(Fixed 2026-12-12, not committed yet: `list_batches` applied the limit before the product-type filter.)*
7. Dashboard defaults to demo mode; README partly outdated; the two requirements files disagree.

## Change log
| Date | Change |
|---|---|
| 2026-12-12 | First version, written from a full read-only audit |
| 2026-12-12 | Phase 1 task 1: `list_batches` filters by product type in SQL before `LIMIT` (`backend/services/inventory_service.py`); +7 tests in `tests/test_inventory_api.py`; suite 188 passed; not committed |
