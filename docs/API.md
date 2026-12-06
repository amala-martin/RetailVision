# RetailVision API (v0.3.0)

Base URL: `http://127.0.0.1:8000/api/v1`. Interactive docs (generated from the code, always current):
`http://127.0.0.1:8000/docs`. There is **no authentication yet**; run the API only on `127.0.0.1`.

Errors are JSON `{"detail": "<safe message>"}`. Internal details (paths, SQL, hosts) are logged, never returned.

| Status | Meaning |
|---|---|
| 404 | Unknown product, batch or freshness check |
| 409 | Conflicts with existing data (duplicate name/SKU/batch code, database rule) |
| 413 | Image larger than `MAX_UPLOAD_MB` (default 10) |
| 422 | Invalid fields, dates or quantities; invalid image; or **photo not recognised as a supported product** (detail starts with `Unsupported or unrecognised product.`) |
| 503 | Freshness model not loaded, or database unavailable |

## Health
`GET /health` → `{"status": "ok"|"degraded", "database": "ok"|"unavailable", "freshness_model": "v3"|"unavailable"}`

## Products
| Method | Path | Notes |
|---|---|---|
| GET | `/products?include_inactive=false` | `type` is `fresh` for fruit/vegetable categories; `model_supported` = the loaded model can identify it |
| GET | `/products/{id}` | |
| POST | `/products` | `name`, `category`, `unit` (default kg), optional `purchase_price`, `selling_price`, `sku`, `reorder_point`, `default_shelf_life_days`. Unknown fields → 422 |
| PATCH | `/products/{id}` | Only fields sent change; `null` clears an optional setting. Deactivate with `is_active=false` (products are never deleted) |

Prices `0.00` mean "not set yet" for the 8 seeded products.

## Stock batches
| Method | Path | Notes |
|---|---|---|
| GET | `/batches?status=active&product_id=&product_type=fresh|packaged&expiring_within_days=3` | `status=all` for every batch |
| GET | `/batches/{id}` | |
| POST | `/batches` | `product_id`, `quantity_received` (alias `quantity`), optional `received_date` (default today, not future), `expiry_date`, `manufactured_date` (alias `mfg_date`), `unit_cost`, `supplier`, `batch_code`, `entered_by` (manual/ocr/rfid/api), `notes` |
| PATCH | `/batches/{id}` | Explicit corrections: `quantity_remaining` (stock count), `status` (`discarded`), `expiry_date`, `unit_cost`, `supplier`, `notes` |

Batch rules: remaining ≤ received; remaining 0 → `depleted`; a discarded batch keeps its remaining quantity as a record of the
loss. Expiry: the printed/known date (`expiry_source="label"`), else received date + product `default_shelf_life_days`
(`"estimated"`, an assumption), else unknown. Packaged products require an expiry date.
`days_left` < 0 = expired; `expiry_status` is `expired`, `expiring_soon`, `ok` or `unknown`, computed when read.

## Inventory views (derived, read-only)
- `GET /inventory`: one row per active product. `quantity` = remaining in active batches; `low_stock` only when a reorder
  point is set; nearest expiry; expired / expiring-soon quantity; latest freshness check of the product.
- `GET /inventory/summary?expiring_within_days=3`: stock per unit (kg and pieces are never added), low-stock products,
  expiring-soon and expired batches, batches whose latest freshness check was Rotten or Semi-Fresh, and data-gap notes.

## Freshness
| Method | Path | Notes |
|---|---|---|
| POST | `/freshness/analyze` | multipart: `image` (JPEG/PNG/WEBP), optional `product_id`, optional `batch_id` (sets the product; must match `product_id` if both). Photo is not stored. 201 = saved |
| GET | `/freshness/analyses?limit=20&product_id=&batch_id=` | Newest first |
| GET | `/freshness/analyses/{id}` | |

Response fields: `condition` (Fresh/Mild/Rotten) and `display_condition` (Mild shown as Semi-Fresh), calibrated
`probabilities`, `confidence`, experimental `freshness_score` (0–100 heuristic) with `score_band`/`score_method`,
`suggested_product` + `product_confidence`, `batch_id`, `image_sha256`, `image_size_bytes`, `limitations`.

## Not built yet (dashboard shows "Not connected yet")
Sales, reorder suggestions beyond low stock, persisted alerts (`/alerts`), pricing, forecasting, expenses, business health,
RFID (`/rfid/*`), OCR expiry scanning, IoT sensor ingestion.
