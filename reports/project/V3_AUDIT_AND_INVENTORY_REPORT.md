# RetailVision — v3 Audit, Validation and Inventory Foundation (2026-12-06)

Branch `feature/retailvision-upload`. Scope: audit the uncommitted v3 stabilisation, validate the model further,
harden the backend, then build the inventory and batch foundation.

## 1. Audit findings

**Confirmed working**
- Backend loads model **v3** at startup. `/api/v1/health` now reports it: `{"status":"ok","database":"ok","freshness_model":"v3"}`.
- Unrecognised photos get HTTP 422 with nothing saved. The dashboard shows a yellow warning, not a red error (automated test, plus a live check against MySQL).
- MySQL persistence: saved checks unchanged (7 rows). The live API verifications wrote no new rows.
- v2 is still loadable (rollback = change `DEFAULT_MODEL_VERSION`).

**Issues found and fixed**
| # | Issue | Fix |
|---|---|---|
| 1 | All `models/*` git-ignored, including the small `metadata.json` that records training data, settings and metrics, so models were not reproducible from git | Track `models/freshness/*/metadata.json`; weights (`*.keras`) stay ignored |
| 2 | Database failure while saving gave an unhandled 500 with no rollback | Rollback + app-level handler: 503 with a safe message (no SQL/hosts) |
| 3 | Duplicate/constraint errors would also have surfaced as 500/503 | `IntegrityError` and MySQL CHECK violation (3819) → 409 |
| 4 | No test for a **corrupted** model file (only missing), decompression-bomb guard, DB failure, or the unsupported-photo warning on the actual page | Tests added |
| 5 | `/health` did not show whether a model was loaded | Added `freshness_model` |
| 6 | Dashboard `get_batches` sort and Packaged page would crash on batches without an expiry (`None` vs int) | None-safe sort; Packaged page lists packaged batches only; packaged batches require an expiry |
| 7 | Inventory page truncated decimal quantities (`int(12.5)`) and did not know the v2/v3 labels (Rotten/Semi-Fresh) | Decimal display, label mapping ("Check quality" for Rotten, model output) |

**Risks still open**: no API authentication (run on 127.0.0.1 only); product prices 0.00 until set; `use_container_width`
deprecation warnings across dashboard pages (cosmetic); MySQL `created_at` on products/batches uses server local time
(freshness checks use UTC).

## 2. Model validation: three kinds of evidence, kept separate

**Automated tests** (stub model, no real accuracy claims): input validation (format, empty, too large in bytes, too many
pixels, too small, corrupt), EXIF rotation, missing and corrupted model files → API starts and returns 503, DB failure →
rollback/503, unrecognised product → 422 and nothing saved, calibration maths.

**Offline evaluation (real model v3, dataset images)**
- Calibration and unsupported check (held-out, grouped splits): see `reports/freshness/MODEL_CARD.md`.
  - Expected calibration error (ECE) 0.42 → 0.05 / 0.13; accuracy unchanged (~49–51%).
  - Unseen unsupported fruit caught: 55%. Supported produce wrongly rejected: 4.5% / 10.5%.
- Robustness (`reports/freshness/robustness_v3.json`): 300 supported images that v3 was **trained on**, so this
  measures stability, not accuracy.
  - EXIF-rotated photos: same result 100% of the time.
  - Condition label changes for 13–25% of photos under darkness, JPEG compression, low resolution or moderate blur.
  - Heavy blur: 44% rejected, 49% changed.
- Non-produce: 62 of 68 local real photos (Windows wallpapers: landscapes, abstract art), 91%, were rejected.

**Real-world validation: NOT DONE.**
- No shop photos are available locally.
- **Mango and other orange/tomato-like fruit were not tested.** There are no such images on disk, and none were downloaded or invented.
- In held-out testing, the two closest lookalikes (kaki, grapefruit) were almost never caught (3% / 0%), so mango is likely to slip through too.

## 3. Inventory and batch foundation (implemented)

**Database:** migration `a3bc3e472ea6`. Applied to MySQL after a backup with `mysqldump`; existing data preserved.
- New table `stock_batches`.
- Products gain three optional settings: `sku`, `reorder_point`, `default_shelf_life_days`.
- `freshness_analyses` gains an optional `batch_id`.
- All new columns are nullable; nothing was dropped or rewritten.

**API (v0.3.0, `docs/API.md`)**

| Area | Endpoints / behaviour |
|---|---|
| Products | `POST/PATCH /products`, `GET /products/{id}`; deactivate instead of delete |
| Batches | `GET/POST /batches`, `GET/PATCH /batches/{id}`: receive stock, stock count, discard, expiry correction |
| Inventory | `GET /inventory` (dashboard-compatible fields); `GET /inventory/summary` (alerts) |
| Freshness | `POST /freshness/analyze` accepts `batch_id`; history filters by `product_id`/`batch_id` |

**Rules** (DECISIONS.md D-37…D-42):
- Stock is derived from active batches and never stored twice.
- Expiry status is computed when read. A missing expiry is estimated only from a shelf life the retailer has set, and is labelled "estimated".
- Packaged goods need the printed expiry date.
- Stock changes only through explicit user actions. Discarded batches keep their quantity as a loss record.
- Kilograms and pieces are never added together.

**Dashboard (live mode)**
- Inventory page: KPIs; expired, expiring-soon, low-stock and freshness-attention alerts; batch table; receive-stock form; stock count/discard form; product settings (prices, SKU, reorder point, shelf life).
- Freshness Check can link a check to a batch.
- Packaged Expiry lists packaged batches.
- Demo mode keeps the team's mock behaviour and says that batch management needs live mode.

**Verification**
- Automated: 24 API tests for inventory rules, migration upgrade/downgrade on SQLite, and 4 live-mode dashboard tests (Streamlit AppTest) that create batches, link a check and show alerts.
- Real MySQL, service layer inside a rolled-back transaction, so no test data was left:
  - batch creation with an estimated expiry, decimal quantities, stock count;
  - low-stock and expiring-soon alerts;
  - MySQL CHECK constraints enforced.
  - After the run: 0 batches.
- Live HTTP against MySQL + v3, read-only: health, products, inventory, summary and batches respond; invalid input returns 404/422.

## 4. Integration status

| Component | Status |
|---|---|
| AI freshness detection | Implemented (v3), offline-validated, not real-world validated |
| MySQL + API | Implemented, verified |
| Dashboard | Live: freshness, inventory, batches. Demo only: sales, forecast, expenses, business health, alerts, pricing, RFID, OCR |
| Inventory and batches | Implemented (foundation), verified |
| Sales / stock-movement ledger | Not started |
| Dynamic pricing / forecasting | Not started (deliberately; needs prices and sales history) |
| ESP32, DHT22, RFID, load cell, LCD | **Pending: no hardware connected, nothing simulated as real** |

## 5. Remaining tasks (priority order)
1. **Real-world photo set:** 50–100 labelled photos from the shop, including mango, kaki, grapefruit and non-produce. Measure false accept/reject and accuracy.
2. Set real product prices, reorder points and shelf lives (Inventory → Product settings).
3. Sales transactions plus a stock-movement ledger: depletion first-expiry-first-out (FIFO), with an audit trail of every quantity change.
4. Persisted alerts (`/alerts`) if acknowledging/resolving is needed.
5. API authentication before any network exposure.
6. Pricing engine v1, then forecasting once sales history exists.
7. IoT, after hardware and protocol are chosen: sensor-reading and RFID-scan endpoints with device authentication.
