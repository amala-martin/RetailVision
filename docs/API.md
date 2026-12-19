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

## Pricing (suggestions only, read-only; D-48)
Shown on the dashboard page **Price Suggestions** (`dashboard/pages/7_Price_Suggestions.py`, D-49), one GET per product.

| Method | Path | Notes |
|---|---|---|
| GET | `/pricing/{product_id}` | Suggested price for fresh produce from its latest freshness check. **Never changes a price**: `applied` is always `false` |

**Inputs:**
- `products.selling_price` and `products.purchase_price` (0.00 means not set);
- active stock batches: stock = sum of `quantity_remaining`; `unit_cost` of in-stock batches;
- the newest freshness check for the product that is unlinked, or linked to an active batch **of the same product**
  (a check linked to another product's batch is never used).

**Rules** (`pricing/rules.py`, Decimal arithmetic; bands from Mariyam Varghese's module):

| Freshness score | Suggestion |
|---|---|
| ≥ 80 | keep price (0%) |
| 60–79 | 10% off |
| 40–59 | 25% off |
| 20–39 | 40% off |
| < 20 | `review_stock`: no price; a person inspects the stock. Nothing is removed automatically |

- **Minimum price** = cost × (1 + `PRICING_MIN_MARGIN_PCT`/100), rounded up to the cent.
  - Cost is the highest of the product purchase price and the in-stock batch unit costs.
  - A suggestion never goes below the minimum; `limited_by_minimum_margin` shows when that happened.
  - If the current price is already below it, the action is `raise_to_minimum`: a **higher** price (the minimum)
    is proposed. This is RetailVision's own minimum-price protection, not one of Mariyam's discount bands.
    It needs a person's approval and never changes the stored product price.
- **Stock cover** (+10% when more than 3 days of stock) exists in the rules, but the API always passes "unknown":
  there is no sales history. So `stock_cover_days` is `null` and `stock_cover_applied` is `false`.
- `action` is one of `keep_price`, `discount`, `review_stock`, `raise_to_minimum`, `insufficient_data`.
  - `insufficient_data` is returned when the selling price, the cost or a usable freshness check is missing, or for
    packaged goods. `missing` lists what was missing. Exception: a usable score below 20 gives `review_stock`
    even when the price or cost is missing (see rule precedence).
- **Approval:** `requires_approval` is `true` for every proposed change (`discount`, `raise_to_minimum`,
  `review_stock`). It is `false` for `keep_price` (no change is proposed) and `insufficient_data` (nothing
  actionable). So not every response asks for approval, but every proposed change does.
- **Stale freshness checks are not used.** If the newest relevant check is older than
  `PRICING_MAX_FRESHNESS_AGE_HOURS` (default 48; a check exactly at the limit is still accepted):
  - `action` is `insufficient_data`; no discount or price is suggested;
  - `missing` contains `freshness_analysis_stale`, and a warning says a new freshness check is required;
  - `freshness_score` and `freshness_condition` are `null` (the old score is not treated as current);
  - `freshness_analysis_id`, `freshness_checked_at` and `model_version` still identify the old check, for diagnosis.
- `warnings` explain missing or old data.

**Other response fields:**
- prices: `current_selling_price` (also `base_price`, for the dashboard card), `purchase_cost`, `cost_source`, `minimum_price`, `min_margin_pct`;
- stock: `stock_quantity`, `active_batches`;
- freshness: `freshness_score`, `freshness_condition`, `freshness_checked_at` (UTC, `Z`), `freshness_analysis_id`, `model_version`;
- suggestion: `band_discount_pct`, `discount_pct` (rounded to 0.1), `recommended_price`, `price_change`, `reasons` / `reason`.
  - `price_change` = `recommended_price` − `current_selling_price` in rupees: negative for `discount`, 0 for
    `keep_price`, positive for `raise_to_minimum`, `null` when no price is suggested. The action always
    follows its sign. A real reduction under 0.05% (e.g. 24.21 → 24.20) has `discount_pct` 0.0, so use
    `price_change` to tell whether the price goes down; the dashboard shows it as "<0.1%" and "₹0.01 lower".

**Errors:**
- 404 for an unknown product;
- 422 for a non-numeric id or an id outside 1–2,147,483,647 (the `products.id` INT range);
- 422 "Cannot suggest a price: …" if a stored value cannot be used by the rules;
- 405 for any method other than GET (the route is read-only);
- 503 if the database is unavailable (no host or credentials in the message).

**Rule precedence and edge cases:**
- A usable (not stale) score below 20 (`review_stock`, approval required, no price) wins over every price rule
  and over missing prices: if the selling price or cost is not set, the reason says so and `missing` still
  lists it. If the price is below the minimum, a reason says so. A stale check never triggers review; it
  gives `insufficient_data`.
- Inactive products are still priced, with the warning "This product is inactive."
- A freshness check dated in the future (clock problem) is used as if just taken, with a warning.
  No cut-off is defined for this.
- A check is used only if its `product_id` is the product. Checks with no product, or linked to another
  product's batch, are ignored.
- The same data always gives the same answer.

**Cost and access:**
- 3 SELECT statements per request for fresh produce (product, active batches, latest check) and 2 for
  packaged goods (no freshness query), whatever the number of batches or checks (both tested).
- No authentication, like the rest of the API (see the top of this file).

**Bulk pricing (recommended, not built):** the dashboard makes one GET per product. That is fine for
a small catalogue (the live database had 8 products on 2026-12-19) but not for hundreds. Suggested design: `GET /pricing?product_type=&limit=&offset=`
returning `list[PricingRecommendationOut]`. It would read products, active batches and the latest relevant check
per product in 3 set-based queries (a window function or a grouped max on `created_at`, with the same
batch/product/stale rules) and reuse `pricing.rules.recommend_price` per row. Tests: same output as the
single-product route for every action; a constant query count for 1 and 50 products; pagination limits;
read-only (405 on writes). A composite index `freshness_analyses(product_id, created_at)` would help at scale
(needs a migration).

## Not built yet (dashboard shows "Not connected yet")
Sales, reorder suggestions beyond low stock, persisted alerts (`/alerts`), approving/applying prices, forecasting, expenses, business health,
RFID (`/rfid/*`), OCR expiry scanning, IoT sensor ingestion.
