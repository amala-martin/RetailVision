# RetailVision AI — Decision Log

Each entry records what was decided, why, and its status
(Proposed · Selected · Installed · Configured · Implemented · Tested).

## Established (from README, 2026-11-19)

| ID | Area | Decision | Status | Reason / source |
|---|---|---|---|---|
| D-01 | Language | Python | Selected | README §5 |
| D-02 | Deep learning | TensorFlow / Keras | Selected, installed globally (TF 2.21, not in a venv) | README §5 |
| D-03 | Image model | MobileNetV3 as the starting candidate, compared against a simple baseline | Proposed | README §5. Efficient on CPU, which suits this machine (no CUDA GPU) |
| D-04 | Backend | FastAPI | Selected | README §5 |
| D-05 | Database | MySQL | Selected, **not installed** | README §5. See Q1 |
| D-06 | Dashboard | Streamlit | Selected | README §5. No React plans found in the repo |

## Proposed during audit (2026-11-20)

| ID | Area | Proposal | Reason |
|---|---|---|---|
| D-07 | Freshness score | Do not use classifier confidence as freshness. v1: score = expected value over class probabilities with documented anchor values (e.g. Fresh=100, Semi/Mild=50, Rotten=0), labelled **experimental**. Replace with a regression/calibrated model if graded data is found | No validated freshness-score dataset is known yet. The probability-weighted mapping is transparent and easy to defend |
| D-08 | Project layout | Keep the existing top-level folders. Add `backend/` (FastAPI app, DB models, migrations), `core/` (config, logging) and `tests/`. Inventory, sales, electricity, health and forecasting live under `business/` | Preserves the team's agreed layout instead of restructuring |
| D-09 | DB access | SQLAlchemy 2 ORM + Alembic migrations, connection URL from `.env` | Keeps SQL out of routes, prevents SQL injection, makes the backend portable |
| D-10 | Large files | `data/raw`, `data/processed` contents and model weights are git-ignored. Provenance goes in `data/DATASETS.md` | Repo hygiene |

## Decided with owner (2026-11-20)

| ID | Area | Decision | Reason |
|---|---|---|---|
| D-11 | Database | Install MySQL 8.4 LTS locally now and use it as the development DB. Automated unit tests run on SQLite through the same SQLAlchemy models so they need no server | Matches README from day one. SQLite keeps tests fast and self-contained |
| D-12 | Product scope | Chosen from dataset research: whatever products have verified, licensed freshness labels (fresh / semi-fresh / rotten preferred) | Avoid committing to products with no usable data |
| D-13 | Training compute | Local CPU (i5-13420H, 16 GB). MobileNetV3 transfer learning | Reproducible on the owner's machine. Revisit if training time becomes impractical |
| D-14 | Git workflow | One feature branch per phase, merged via PR after review. No pushes without explicit permission | Shared repo owned by `amala-martin` |
| D-15 | Python env | Project venv `.venv/` (Python 3.11) on D:, dependencies in `requirements.txt` | The global site-packages had conflicting/redundant packages (tensorflow + tensorflow_cpu), and C: has little free space |

## Decided during dataset and model work (2026-11-20)

| ID | Area | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D-16 | Initial dataset | **FruQ-DB** (CC BY 4.0) for freshness model v1 | FruitNet, VegNet and others (not yet researched) | Only verified candidate with a 3-level grade. Downloaded and inspected (`data/DATASETS.md`) |
| D-17 | Evaluation split | **Leave-one-item-out** over the 13 physical items recovered by clustering (`freshness/build_manifest.py`) | Random per-image split; temporal split within each item | FruQ-DB is time-lapse frames of 13 items, so a random split leaks near-duplicates. Holding out whole items measures generalisation to new produce |
| D-18 | Freshness model v1 | Frozen ImageNet **MobileNetV3Small** + standardised logistic regression, folded into one `.keras` file | Colour histogram + LR (baseline); MobileNetV3Large + LR; full fine-tuning | Best held-out macro-F1 (0.627 vs 0.432 baseline, 0.510 Large) and fewest rotten→fresh errors (1.5%). Fine-tuning deferred: with 13 items it risks overfitting to item identity. See `reports/freshness/MODEL_CARD.md` |
| D-19 | Class naming | Keep the dataset label `Mild` internally; display it as **Semi-Fresh** | Renaming files/labels | Keeps traceability to the source data. The mapping lives in model metadata |
| D-20 | Product identification | Not in model v1. The user selects the product. Product names from item clustering are kept in the manifest for future work | Joint product + condition classifier | Only 13 items (11 products) with one physical example each, which is too few to train or validate product recognition credibly |
| D-07 (update) | Freshness score | Implemented as `freshness/scoring.py` (`heuristic_expected_class_anchor_v1`). Held-out check: mean score Fresh 76.4 > Mild 55.0 > Rotten 8.3 | — | Status: Implemented, tested. Still experimental, not calibrated |

## Decided during AgriFreshNET work (2026-12-04)

| ID | Area | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D-21 | Second dataset | Adopt **AgriFreshNET** (CC BY 4.0, Mendeley 10.17632/42m5tb7yv9.1), supplied by the team as `Processed Data` | Raw Data.zip (not downloaded) | Market/smartphone photos of 8 products with Fresh/Semi-Fresh/Rotten labels, closer to the target use than FruQ-DB's lab images |
| D-22 | AgriFreshNET split | 5-fold StratifiedGroupKFold by **capture session** (product + class + dates ≤2 days apart). `aug_` copies are training-only. Label-conflicting duplicates are removed | Random image split | Measured: a random split gives 91.9% accuracy against 48.2% session-held-out, so a random split mostly measures session recognition |
| D-23 | Freshness model v2 | **EfficientNet-B0** + LR trained on AgriFreshNET + FruQ-DB. Default model | MobileNetV3Small/Large, AFN-only, FruQ-only (v1) | Best macro-F1 on AgriFreshNET and lowest rotten→fresh on both datasets (4.4% / 7.4%). MobileNetV3Small (both) is better on FruQ-DB but calls 10–18% of rotten produce fresh |
| D-24 | Product identification | Add a product head (AgriFreshNET's 8 products). The result is a **suggestion** the user confirms | User always selects product (D-20) | 98.5% session-held-out accuracy. Supersedes D-20 for those 8 products. It cannot reject unsupported produce |
| D-25 | Shelf life | Do **not** train shelf-life regression from AgriFreshNET folder day ranges | Use the range midpoint as the target | The ranges are class-level annotations, not per-photo ages. Shelf life needs time-series data from the project's own stock |
| D-26 | Stack conflicts with team proposal PDF | **Open, awaiting owner.** Keep MySQL + FastAPI + (planned) Streamlit until decided | PostgreSQL, React, MQTT per proposal | AGENTS.md: no silent architecture switch |

## Phase 2 — Real Freshness Check (approved by owner 2026-12-05)

| ID | Area | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D-27 | Freshness API contract | `POST /api/v1/freshness/analyze` (multipart image + optional product_id) → 201 with model classes Fresh/Mild/Rotten, `display_condition`, probabilities, `freshness_score` (experimental), suggested product, limitations; `GET /api/v1/freshness/analyses[/{id}]`; `GET /api/v1/products` | Dashboard's original `/freshness/predict` contract (Near-expiry/Spoiled) | Owner-approved plan §8. "Near-expiry" implied a time estimate the model does not make |
| D-28 | Image privacy | Uploaded photos are **not stored**; only SHA-256, byte size and prediction metadata | Store images on disk | Owner decision; less privacy risk and disk use |
| D-29 | Table design | `freshness_analyses` with probabilities as DECIMAL columns, column `predicted_condition` (`condition` is reserved in MySQL), naive-UTC `created_at` set by the app, nullable FK to products | JSON column; server-side `now()` | Same behaviour on MySQL and SQLite tests; MySQL `now()` is local time while SQLite's is UTC |
| D-30 | Model lifecycle | Load + warm the predictor once in the FastAPI lifespan; API starts without a model and returns 503 | Lazy load on first request | First request would take ~18 s and exceed client timeouts |
| D-31 | Product seed | 8 model-v2 products, idempotent, dry-run by default, never updates/deletes, reports conflicts; prices 0.00 = "not set" because the schema requires prices | Nullable prices (schema change) | Owner approved adding the 8 products only; real prices must be set before pricing uses them |
| D-32 | Dashboard mapping | One pure module `dashboard/freshness_view.py` maps live and mock responses to the page; mock results are labelled DEMO and not saved; API prefix `/api/v1` for all dashboard calls; 60 s analysis timeout | Mapping inside each page | Single tested place for label/field rules |

## Model stabilisation — v3 (approved by owner 2026-12-06: "do A")

| ID | Area | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D-33 | Calibration | Temperature scaling of the freshness head (T = 9.49, fitted on out-of-fold logits from grouped splits), folded into the exported Dense layer | Isotonic/vector scaling; leave raw | One parameter, cannot change the predicted class, cross-fitted ECE 0.42 → 0.05/0.13 |
| D-34 | Unsupported produce | Reject (HTTP 422, nothing saved) when the product head's top probability < 0.90; product head trained on AgriFreshNET + same-product FruQ-DB images. Threshold from a pre-declared rule (≤ 11% wrongful rejection in both supported sets) | Mahalanobis; kNN embedding distance; explicit "Other" class; soft warning with a saved result | Best trade-off measured on held-out fruit types (`evaluation_stability.json`). A saved freshness result for unknown produce would be meaningless; a rejection needs no schema change |
| D-35 | Photo orientation | Apply EXIF orientation in `load_image` | Ignore | Phone photos are often stored sideways; training images have no orientation tag, so cached features stay valid |
| D-36 | Versioning | Export as new version `v3` and make it the default; keep `v2` files and code path working | Overwrite v2 | Rows saved by v2 keep a meaningful `model_version`; easy rollback via `DEFAULT_MODEL_VERSION` |

## Inventory foundation and hardening (2026-12-06, owner prompt "Continue Development After v3")

| ID | Area | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D-37 | Stock model | Stock lives in `stock_batches`; product stock = sum of remaining in active batches (derived, never stored) | `inventory` table with one quantity per product (dashboard's original PUT /inventory/{id}) | One source of truth; per-batch expiry and freshness are impossible with one number per product |
| D-38 | Expiry | Computed at read time from `expiry_date`; missing dates estimated only from a retailer-set `default_shelf_life_days` (flagged `estimated`); packaged goods need the printed date | Model-predicted shelf life; stored status flags | No validated shelf-life model exists (AGENTS.md §5); stored flags go stale |
| D-39 | Stock changes | Only explicit API calls (receive, PATCH count/discard). No automatic depletion/discard. Discarded batches keep remaining qty as a loss record. No movement ledger yet | Auto-discard expired stock; immediate ledger table | AGENTS.md §6 (no automatic stock changes). Ledger belongs with sales (next phase) |
| D-40 | Freshness ↔ inventory | Optional `batch_id` on freshness checks (the batch sets the product); inventory shows latest check per product/batch, labelled as model output | Separate link table | Simple nullable FK; history per batch via `GET /freshness/analyses?batch_id=` |
| D-41 | Error handling | App-level handlers: ServiceError → its status; IntegrityError and MySQL CHECK (3819) → 409; other DB errors → 503 with a safe message; failed saves roll back | Per-route try/except | Consistent, no leaked SQL/hosts; tested |
| D-42 | Dashboard integration | Backend returns the field names the team dashboard already uses (`quantity`, `days_left`, `nearest_expiry_days`, …); live batch management in `dashboard/inventory_batches.py`; per-product inline edit stays demo-only; packaged page lists packaged batches only | Rewrite the Inventory page | Minimal change to teammate pages; avoids None `days_left` crashes |
| D-43 | Reproducibility | Track `models/freshness/*/metadata.json` in git (weights stay ignored); `freshness.robustness` stability report | Track weights (Git LFS) | Metadata is small and records data, config and metrics; weights are 17 MB per version |
| D-44 | Timestamps (UTC) | All timestamp columns hold naive UTC (`backend.db.base.utc_now`, set by Python on insert/update); MySQL sessions opened by the app use `time_zone='+00:00'` so `now()` server defaults are UTC too; API timestamps are aware UTC (`UTCDateTime`, serialised with `Z`); the dashboard converts to `RETAILVISION_DISPLAY_TZ` (default: local); DATE columns (received/expiry/manufactured) are calendar dates in the shop's local day and are never converted. No migration and no data rewrite: the 8 pre-existing `products` rows keep their original server-local (IST) times | `TIMESTAMP` columns; tz-aware TypeDecorator; migrating existing rows by +05:30 | DATETIME + explicit UTC needs no schema change; existing freshness rows were already UTC; shifting legacy rows would be a guess |

## Phase 1 stabilisation (2026-12-13)

| ID | Area | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D-45 | Dependencies | `requirements.txt` is the single source of pinned direct dependencies (full environment); `requirements-dev.txt` adds pytest/httpx via `-r`; `dashboard/requirements.txt` is a dashboard-only subset with identical pins; `tests/test_requirements.py` enforces agreement, declared imports and installed versions. Transitive packages are not pinned | Full lock file (pip-tools/`pip freeze`), Poetry/uv | No new tool; clean installs from PyPI verified twice. Observed transitive drift (e.g. Keras 3.15.1 → 3.16.0) passed every test; a lock file can be added if drift ever breaks a build |
| D-46 | Model distribution | Weights stay out of Git. `freshness/model_store.py` records each distributed file's size and SHA-256 (v3: `model.keras`) and installs a copy from `--file` or `--url`/`RETAILVISION_MODEL_URL` (https/http/file): stream to a temp file in the target folder, verify size + SHA-256, then `os.replace`; a failed, truncated, oversized or interrupted transfer never replaces the existing file. `FreshnessPredictor` refuses a registered version whose file fails the check. Nothing is downloaded at API startup. Hosting is **not set up** (needs owner approval) | Git LFS; commit the weights; download automatically at startup; private-repo token in the tool | Keeps the repo small and avoids handling credentials; works with a future GitHub Release asset, a shared drive or a USB copy; integrity comes from the recorded hash, not from where the file was stored |
| D-47 | Dashboard data mode | Live API mode is the default. Demo data needs `RETAILVISION_USE_MOCK=true` and shows a "DEMO DATA" warning at the top of every page and in the sidebar. Live mode shows the backend health (connected / degraded / not reachable) in the sidebar. A failed call shows an error and never falls back to sample data; unrecognised values of the variable fall back to live mode with a warning | Keep demo default; silent fallback to demo when the API is down | Sample sales, forecasts or RFID tags could otherwise be mistaken for the shop's real records |

## Pricing integration (2026-12-19)

| ID | Area | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D-48 | Dynamic pricing | Adopt Mariyam Varghese's rule bands (origin/main `81d2142`): score ≥80 → 0%, 60–79 → 10%, 40–59 → 25%, 20–39 → 40%, <20 → review, +10% for >3 days of stock. Adapted in `pricing/rules.py` (pure, Decimal) with a minimum price of cost × (1 + `PRICING_MIN_MARGIN_PCT`, default 10% placeholder); cost = highest of product purchase price and in-stock batch unit costs. `GET /pricing/{id}` is read-only: suggestions only, never auto-applied; below 20 means human review, not removal. **Approval:** every proposed change (`discount`, `raise_to_minimum`, `review_stock`) has `requires_approval=true`; `keep_price` (no change proposed) and `insufficient_data` (nothing actionable) have `requires_approval=false`, so not every response asks for approval. **Minimum-price protection:** if the current price is already below cost × (1 + margin), the action is `raise_to_minimum` (a higher price is proposed). This is RetailVision's own safeguard, not one of Mariyam's bands; it needs approval and never changes the stored price. **Stale freshness:** a check older than `PRICING_MAX_FRESHNESS_AGE_HOURS` (default 48; exactly at the limit is accepted) is not used: `insufficient_data`, `missing` gets `freshness_analysis_stale`, the score is null, and its id/time are kept for diagnosis. A check linked to another product's batch is never used. Stock cover is always unknown (no sales history), so the overstock rule is not applied by the API. No new tables | Merge her module as is (needs `inventory`, `sales`, `price_recommendations` tables and `base_price`/`cost_price` columns that do not exist; its test connected to MySQL at import); persist recommendations now | Keeps one schema; the experimental freshness score (~50% held-out accuracy) must not change prices or remove stock without a person; storing/approving suggestions comes with the sales phase |
| D-49 | Pricing dashboard | New read-only page `pages/7_Price_Suggestions.py`: one `GET /pricing/{id}` per product via `api_client.get_pricing`; display logic in `dashboard/pricing_view.py` (no pricing maths in the dashboard). Shows counts by suggestion only (no price totals/averages), "—" for missing values, an approval indicator but no approve/apply button. Demo mode shows no suggestions | Add a pricing tab to Inventory; show mock suggestions in demo mode; add approve/apply buttons now | Inventory page is already long; the demo mock has no `action`/`missing`/approval fields, so it would look like real advice; applying prices needs a backend approval workflow that does not exist yet |
| D-50 | Pricing pre-merge hardening | **Rules:** values too large for Decimal arithmetic become `PricingInputError` (API 422), not a crash; `-0` becomes 0. Review below score 20 takes precedence over the minimum-price rule, and its reasons mention a price below the minimum. **API:** product id limited to the INT range (422). A future-dated freshness check is used but flagged; no cut-off is invented. **Table:** decision-first columns with fixed widths that fit a 1,500 px window; ID and Product pinned; the Type column was dropped (redundant with the Freshness text, the type filter and the details). **Not decided (left as is, documented):** (1) minimum margin: 10% is a placeholder (PRICING_MIN_MARGIN_PCT); (2) no maximum-discount setting beyond the bands (max 40%, or 50% with overstock, which the API never applies) and the minimum price; (3) whether inactive products should be priced (currently yes, with a warning); (4) a cut-off for future-dated checks; (5) expiry/shelf-life pricing for packaged goods (not built; `insufficient_data`); (6) whether money with more than 2 decimals should be rejected by the rules (the database stores 2 decimals, so the API never sends more); (7) stock cover needs sales data. **Bulk endpoint:** recommended in docs/API.md, not built | Add auth to the pricing route alone; add a bulk endpoint or composite index now; reject sub-cent money | The whole API has no auth yet (documented), so adding it to one route would be inconsistent. 9 products need no bulk route; an index needs a migration. Business thresholds are the retailer's decision (AGENTS.md §6) |
| D-51 | Pricing pre-merge fixes (2026-12-20) | **Review precedence (M1):** a usable (not stale) freshness score below 20 returns `review_stock` (approval required, no price) even when the selling price or cost is missing; the missing items are still listed and named in the reason. The threshold is read from `pricing.rules.freshness_discount`, not copied. A stale check never triggers review. **Discount display (L1):** responses add `price_change` (suggested − current, rupees); the action follows its sign, `discount_pct` is the rounded actual change, and the dashboard shows a sub-0.1% discount as "<0.1%" / "₹0.01 OFF", never "0%" or "Regular Price" | Keep `insufficient_data` until prices are set; raise `discount_pct` precision to 2 decimals | Missing prices must not hide possibly unfit stock; 2 decimals still show 0.00% for 999.99 vs 1000.00, while the rupee change is exact |

### Open pricing decisions (retailer input needed; nothing chosen)

| ID | Question | Current behaviour (not a decision) | Options |
|---|---|---|---|
| OPEN-P1 | **Freshness selection: product level or batch level?** | One product-level suggestion from the newest relevant check (unlinked, or linked to an active batch of the same product). An older check of another active batch is ignored, so a rotten batch checked before a fresh one is not flagged | Keep product level; use the worst valid score across active batches for human review; price each batch separately later |
| OPEN-P2 | **Should the worst valid score across active batches decide human review?** | No: only the newest check counts | Yes (safer for possibly unfit stock) / No (simpler) |
| OPEN-P3 | **Independent recommendation per batch?** | Not built; one recommendation per product | Per-batch suggestions once batches can be priced separately on the shelf |
| OPEN-P4 | **How should conflicting checks be shown?** | Not shown; only the newest is used | Warn when active batches have checks in different bands; list each batch's latest check in the details |
| OPEN-P5 | **Are purchase cost and selling price in the same unit?** | Assumed yes: `products.purchase_price`, `stock_batches.unit_cost` and `products.selling_price` are compared directly per `products.unit` (e.g. kg); no conversion | Confirm one unit per product; or record the unit/pack size per batch |
| OPEN-P6 | **Is unit conversion needed for different pack sizes?** | No conversion exists; a batch bought in another pack size would give a wrong cost and minimum price | Not needed (one unit per product) / add pack size and conversion to batches |

Also still undecided (see D-50): minimum margin (10% placeholder), maximum discount, pricing of inactive products, future-dated checks, expiry-based pricing for packaged goods, stock cover.
