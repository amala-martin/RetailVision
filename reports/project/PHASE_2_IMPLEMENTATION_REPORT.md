# Phase 2 Implementation Report — Real Freshness Check

| | |
|---|---|
| Dates | 2026-12-05 to 2026-12-06 |
| Branch | `feature/retailvision-upload` (base commit `f272dbd`). **No commits or pushes made**; all changes are uncommitted in the working tree |
| Plan followed | `reports/project/NEXT_IMPLEMENTATION_PLAN.md` §8–11 (contract and DB design approved by the owner) |
| Evidence tags | **[Run]** = executed during this phase · **[Source]** = in the code |

## 1. Result

The workflow **dashboard upload → FastAPI → freshness model v2 → MySQL → dashboard result + saved history** works end to end
with the real model and the local MySQL database [Run, §5].

| Step of the approved flow | Status |
|---|---|
| 1–2 User opens Freshness Check and uploads a photo | IMPLEMENTED AND VERIFIED (Streamlit AppTest drove the real page: select product, upload, click Analyse) |
| 3 Dashboard sends the image to FastAPI | IMPLEMENTED AND VERIFIED (`POST /api/v1/freshness/analyze`, real HTTP) |
| 4 Backend validates the image | IMPLEMENTED AND VERIFIED (size limit 413, invalid image 422, unknown product 404) |
| 5–6 Backend calls model v2 and gets the prediction | IMPLEMENTED AND VERIFIED (model loaded and warmed once at startup) |
| 7 Backend saves the result in MySQL | IMPLEMENTED AND VERIFIED (rows read back directly from MySQL) |
| 8–9 Backend returns it; dashboard displays prediction and saved record | IMPLEMENTED AND VERIFIED |
| Saved history displayed after a refresh | IMPLEMENTED AND VERIFIED (new AppTest session = fresh page load) |
| Clicking through the UI in a real web browser | IMPLEMENTED BUT NOT VERIFIED (no browser automation available. The Streamlit server was started and served the page with HTTP 200, and the page script was driven with AppTest) |

## 2. What was implemented

### Backend
- **`POST /api/v1/freshness/analyze`** (multipart `image`, optional `product_id`): reads at most the upload limit + 1 byte, then:
  1. checks the size (413) and the product (404), and that the model is available (503);
  2. validates the image and runs inference (422 for an invalid image; a generic 500 for an unexpected inference error);
  3. saves the metadata and returns the approved contract (§8 of the plan).

  It is a plain `def` route, so FastAPI runs inference in a worker thread. A lock serialises calls into the shared Keras model.
- **`GET /api/v1/freshness/analyses?limit=1..100`** (newest first) and **`GET /api/v1/freshness/analyses/{id}`** (404 if unknown).
- **`GET /api/v1/products`**: active products. `type` is "fresh" for fruit/vegetable categories. `model_supported` is true or false when the model is loaded, and null when it isn't.
- **Startup (lifespan):** loads model v2 and runs one warm-up prediction **once**. If loading fails, the API still starts, `/health` works, and
  analysis returns **HTTP 503** with a clear message. File paths are logged, never returned to the client.
- **`GET /`** redirects to `/docs`.
- **Images are never stored.** Only the SHA-256 fingerprint, byte size and prediction metadata are saved.

### Database
- New SQLAlchemy model `FreshnessAnalysis` (table `freshness_analyses`):
  - **Columns:** `id`, `created_at` (UTC), `product_id` (nullable FK → products), `model_version`, `predicted_condition`, `confidence`,
    `prob_fresh`, `prob_mild`, `prob_rotten`, `freshness_score`, `score_method`, `suggested_product`, `product_confidence`, `image_sha256`, `image_size_bytes`.
  - **CHECK constraints:** condition ∈ {Fresh, Mild, Rotten}; probabilities between 0 and 1; score between 0 and 100; size > 0.
  - **Indexes:** `created_at`, `product_id`, `image_sha256`.
  - **Naming deviation from the plan:** the plan's column `condition` is a reserved word in MySQL, so the column is `predicted_condition`. The API field is still `condition`.
- Alembic migration `9f116c511ac8` (down-revision `10b42c7a077e`). Its downgrade drops only the new table.
- Idempotent seeder `python -m backend.db.seed_products [--apply]`:
  - dry run by default, and it prints the target database without credentials;
  - it never updates or deletes rows, and it reports conflicts.

### Dashboard (Freshness Check only, plus the shared client)
- New pure module `dashboard/freshness_view.py`. It maps live **and** mock responses to one view model:
  - `Mild` → **Semi-Fresh** (never "Near-expiry");
  - `freshness_score` → `score`;
  - probability keys Fresh / Semi-Fresh / Rotten;
  - it rejects responses that break the contract.
- `api_client.py`:
  - all backend URLs now use the `/api/v1` prefix;
  - the real image MIME type is sent;
  - image analysis has a 60 s timeout (`RETAILVISION_ANALYSE_TIMEOUT`); other calls keep 3 s;
  - new `get_freshness_history()` (not cached, so a refresh shows the stored data);
  - HTTP errors now show the backend's message (e.g. "HTTP 404 … Product 999 does not exist.").
- `pages/1_Freshness_Check.py` shows:
  - the condition badge (Semi-Fresh in amber);
  - "Top-class probability … not the chance that the prediction is correct";
  - the **experimental** score gauge with its formula;
  - the probability chart;
  - the model's product guess, with a warning if it differs from the selected product;
  - the model's limitations;
  - the saved check number and time;
  - a "Saved Freshness Checks" table read from the backend;
  - a fixed notice listing the 8 supported products, saying the model **cannot reject unsupported produce**.

  "Not specified" is allowed as the product. Unsupported catalogue products (e.g. mock "Apple") are flagged. The price card was removed (pricing is a later phase).
- Mock mode:
  - `mock_predict_freshness` returns the **same JSON shape** as the API, with `model_version="demo-mock"`, a "DEMO MODE … not saved" limitation, and a page banner;
  - it no longer changes mock inventory or pricing.
- `components.freshness_tone`: Semi-Fresh/Mild → warning colour.

## 3. Files

**Created:**
- `backend/api/deps.py`, `backend/api/freshness.py`, `backend/api/products.py`
- `backend/schemas/__init__.py`, `backend/schemas/freshness.py`, `backend/schemas/product.py`
- `backend/services/__init__.py`, `backend/services/freshness_service.py`
- `backend/models/freshness_analysis.py`
- `backend/migrations/versions/9f116c511ac8_create_freshness_analyses_table.py`
- `backend/db/seed_products.py`
- `dashboard/freshness_view.py`
- `tests/test_freshness_schemas.py`, `tests/test_freshness_service.py`, `tests/test_freshness_api.py`, `tests/test_app_startup.py`, `tests/test_products_api.py`, `tests/test_dashboard_api_client.py`, `tests/test_dashboard_smoke.py`
- this report

**Modified:**
- `backend/main.py`, `backend/models/__init__.py`
- `dashboard/api_client.py`, `dashboard/config.py`, `dashboard/components.py`, `dashboard/mock_data.py` (freshness part only), `dashboard/pages/1_Freshness_Check.py`
- `tests/conftest.py`, `tests/test_migrations.py`, `tests/test_models.py`
- `README.md`, `PROJECT_STATUS.md`, `DECISIONS.md` (D-27 to D-32 appended)

**Unchanged (verified with `git status`):**
- `freshness/` and `models/`
- dashboard `app.py` and pages 2–6
- the earlier reports (`reports/freshness/*`, the four Phase 0/1 `reports/project/*` documents)

## 4. Database changes made (local MySQL `retailvision` @ 127.0.0.1:3306)

Before any change, the target was checked: `mysql+pymysql`, host 127.0.0.1, port 3306, database `retailvision`, no `DATABASE_URL` override.
At that point it had tables `alembic_version` and `products` (0 rows), at revision `10b42c7a077e`.

| Change | Evidence [Run] |
|---|---|
| `alembic upgrade head` → `9f116c511ac8`; table `freshness_analyses` created with its FK and 3 indexes | `alembic current` = `9f116c511ac8 (head)`. `alembic check` = "No new upgrade operations detected" |
| 8 products inserted: Banana, Orange, Papaya, Pineapple (fruit); Bitter melon, Cucumber, Eggplant, Tomato (vegetable); unit kg | Dry run, then `--apply`, then a second `--apply` reported "Inserted: none / Already present: 8" |
| 4 freshness checks saved during verification (ids 1–4) | Read back from MySQL. They are **kept** (no records deleted) |
| Nothing dropped, deleted or overwritten | — |

**Notes:**
- **Product ids are 2–9.** MySQL's auto-increment had already used id 1, probably during the constraint checks on 2026-11-20. No row was lost; the table was empty.
- **Prices are 0.00 = "price not set".** The existing `products` table requires prices and no real prices are known.
  Set real prices before any pricing feature uses them.

## 5. Live end-to-end verification [Run, 2026-12-05/06]

| Check | Result |
|---|---|
| Backend start with real model v2 + MySQL | Log: "Freshness model v2 ready", "Application startup complete". `/api/v1/health` → `{"status":"ok","database":"ok"}` |
| `/docs` | HTTP 200. OpenAPI lists `/api/v1/health`, `/api/v1/products`, `POST /api/v1/freshness/analyze`, `GET /api/v1/freshness/analyses`, `GET /api/v1/freshness/analyses/{analysis_id}`. `/` → 307 to `/docs` |
| `GET /api/v1/products` | 8 products, all `type=fresh`, `model_supported=true` |
| Real uploads (curl, multipart) | AgriFreshNET Rotten-banana photo → Rotten, score 0.0, guess Banana. Fresh-tomato photo → Fresh 0.65, score 82.6, guess Tomato. Owner's `image1.WEBP` → Rotten, score 0.1, guess Tomato (0.58). Same values as the earlier CLI runs. **The dataset photos were part of model training, so these confirm the pipeline, not accuracy** |
| Invalid uploads | Text file named .jpg → 422 "File is not a readable image." Unknown product 999 → 404. 11 MB file → 413 "larger than the 10 MB upload limit". **None of these saved a row** |
| Rows in MySQL | 3 rows after the curl uploads, then 4 after the dashboard upload. The stored SHA-256 equals the file's own SHA-256. There is no image column |
| Dashboard page (AppTest, real HTTP to the running backend, no patching) | Selected "Orange (kg)", uploaded a Semi-fresh-orange photo, clicked Analyse → "Saved as check #4 … (model v2)", Semi-Fresh badge, experimental-score caption, confidence disclaimer, model's guess "Orange", 3 limitations listed, history 3 → 4 rows |
| Refresh | A new AppTest session (fresh page load) showed the 4 saved checks from MySQL, newest first |
| Real Streamlit server in live mode | `streamlit run dashboard/app.py` started; `/_stcore/health` = ok; `/Freshness_Check` = HTTP 200 |
| Mock mode | All 7 pages render without exceptions. A mock upload shows "Demo result — not saved" and writes nothing to the DB (automated tests) |

Both servers were stopped afterwards. Ports 8000 and 8501 were confirmed free.

## 6. Tests [Run]

**Full suite: 136 passed, 0 failed, 0 skipped**, run twice (41.9 s and 39.6 s). Before Phase 2: 68 passed (all still pass).

| New/extended test file | What it checks |
|---|---|
| `test_freshness_schemas.py` (10) | Contract fields; "Near-expiry" rejected; ranges; probabilities sum; UTC marker |
| `test_freshness_service.py` (8) | One row saved with the correct metadata and hash; no image column; 413/422/404/503 save nothing; history order and limit |
| `test_freshness_api.py` (9) | 201 response fields; no-product case; history and get-one; invalid image 422; oversize 413; unknown product 404; missing field 422; OpenAPI paths; `/` redirect |
| `test_app_startup.py` (3) | App starts without a model and returns 503 (no path leak); history readable without a model; model loaded exactly once |
| `test_products_api.py` (5) | Products endpoint and `model_supported`; unknown without a model; seed idempotent, dry run writes nothing, conflict reported and not overwritten |
| `test_models.py` (+6), `test_migrations.py` (extended) | FK with/without product; CHECK constraints; upgrade creates and one-step downgrade removes only the new table |
| `test_dashboard_api_client.py` (15) | Mapping rules (Semi-Fresh, score, probability keys, contract violations); product disagreement; supported list; `/api/v1` prefix; mock mode (demo, same shape, inventory untouched); live mode through the real FastAPI app (saved, 60 s timeout, backend error messages, products) |
| `test_dashboard_smoke.py` (12) | All 7 pages render in mock mode; freshness page demo labelling; live page shows saved history; live upload → saved and displayed with the honesty notes; mock upload not saved; backend-down error |

**Test models:** the automated tests use a tiny stand-in Keras model and temporary SQLite databases, so they don't need the 17 MB model or MySQL.
The real model and MySQL were exercised in the live verification (§5).

**Unexplained slow run:** one full-suite run that included the two newly added upload tests did not finish within 10 minutes and was stopped.
The cause was not identified. The two tests then passed on their own (34 s), and the full suite then passed twice in about 40 s.
If it happens again, run with `-v` to see which test stalls.

## 7. Remaining limitations

- **Model quality is unchanged:**
  - accuracy is about 49–51% on unseen batches;
  - Semi-Fresh is weakly separated;
  - probabilities are overconfident;
  - the score is an **experimental heuristic**;
  - no shelf-life or food-safety assessment.
- **Unsupported produce is not rejected:** any photo gets a result, and the product guess is always one of the 8. This is displayed honestly, not solved.
- **Upright orientation:** phone photos with an EXIF rotation tag are not turned upright (model-stabilisation phase).
- **Model files are not in Git.** A fresh clone's backend starts but returns 503 until `models/freshness/v2/` is provided.
- **No authentication** on the API. The dashboard login remains a client-side demo.
- **Other dashboard pages are still MOCK / DEMO ONLY:**
  - they now call `/api/v1/...` in live mode, but those routes don't exist yet (404);
  - mock inventory still uses its own seeded "Near-expiry" labels.
- **Products need real values:** prices are 0.00 placeholders. Every product has unit "kg" (e.g. pineapple might be sold per piece); adjust if needed.
- **Package versions:** `dashboard/requirements.txt` still pins older versions than the root `requirements.txt`. The code was tested with the root versions (Streamlit 1.67). Streamlit prints `use_container_width` deprecation warnings.
- **Time format:** history times are shown in the computer's local time; they are stored in UTC.

## 8. How to run (Windows PowerShell)

```powershell
cd "D:\Main Project\RetailVision"
.venv\Scripts\Activate.ps1
alembic upgrade head                           # already done on this machine
python -m backend.db.seed_products --apply     # already done; safe to re-run
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second window:

```powershell
cd "D:\Main Project\RetailVision"
.venv\Scripts\Activate.ps1
$env:RETAILVISION_USE_MOCK = "false"
cd dashboard
streamlit run app.py --server.address localhost
```

### Follow-up fix (2026-12-06, after the owner's first live run)
- **What the owner saw:** opening the dashboard in live mode made the Store Overview page request `/api/v1/analytics/sales`, `/inventory`,
  `/batches`, `/alerts` and `/business-health`. These routes are not built yet, so the API returned 404 and the page showed red "HTTP 404" errors.
- **Fix:**
  - A generic FastAPI "Not Found" (route does not exist) is now shown as a quiet "Not connected yet: …" note.
  - The live-mode sidebar explains that only Freshness Check is connected.
  - Real 404s with a specific message (e.g. unknown product) are still shown as errors.
  - Test added: `test_overview_live_shows_not_connected_notes_not_errors`.
- **Start folder:** when Streamlit is started from the project root, `dashboard/.streamlit/config.toml` (theme) is **not** loaded (verified with
  `streamlit config show`). Start it from `dashboard/`.
- **Network access:** the default server address listens on all network interfaces (the log showed Network/External URLs). Combined with the demo
  login whose passwords are in the code, that exposes the dashboard to the local network. `--server.address localhost` restricts it to this PC.
- **Full suite after the fix:** 137 passed.

Log in (demo login), open **Freshness Check**, choose a product, upload a JPEG/PNG/WEBP photo, and click **Analyse**.
