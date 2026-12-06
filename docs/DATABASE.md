# RetailVision database (MySQL 8.4)

Schema source of truth: SQLAlchemy models in `backend/models/`, applied with Alembic (`backend/migrations/versions/`).
Current head: **`a3bc3e472ea6`** (add inventory stock batches). Tests use SQLite with the same models.

```powershell
alembic current          # which migration the database is at
alembic upgrade head     # apply new migrations (back up first, see below)
alembic check            # model and database agree ("No new upgrade operations detected")
```

## Tables

### products
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| name | varchar(100) unique | |
| category | varchar(50) | fruit/vegetable → `type` "fresh"; anything else → "packaged" |
| unit | varchar(20) | kg, pc, pack… |
| purchase_price, selling_price | decimal(10,2) ≥ 0 | 0.00 = not set (seeded products) |
| is_active | bool | deactivate instead of delete |
| sku | varchar(40) unique, null | |
| reorder_point | decimal(10,3) ≥ 0, null | low-stock alert at or below; null = no alert |
| default_shelf_life_days | int > 0, null | retailer assumption used only to estimate batch expiry |
| created_at, updated_at | datetime | MySQL server time |

### stock_batches
| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| batch_code | varchar(40) unique | generated `B<yymmdd>-<id>` or user lot code |
| product_id | FK products.id | |
| quantity_received | decimal(10,3) > 0 | |
| quantity_remaining | decimal(10,3) | 0 ≤ remaining ≤ received (CHECK) |
| unit_cost | decimal(10,2) ≥ 0, null | |
| received_date | date | |
| manufactured_date | date, null | ≤ received_date |
| expiry_date | date, null | ≥ received_date |
| expiry_source | 'label' / 'estimated', null | |
| supplier | varchar(120), null | |
| status | 'active' / 'depleted' / 'discarded' | |
| entered_by | 'manual' / 'ocr' / 'rfid' / 'api' | |
| notes | varchar(255), null | |
| created_at, updated_at | datetime | |

Stock on hand is **derived** (sum of `quantity_remaining` of active batches), never stored twice. Expired / expiring
status is computed from dates when read.

### freshness_analyses
One saved freshness check (the photo itself is never stored). Key columns: `created_at` (UTC), `product_id` (FK, null),
**`batch_id` (FK stock_batches.id, null)**, `model_version`, `predicted_condition` (Fresh/Mild/Rotten), `confidence`,
`prob_fresh/prob_mild/prob_rotten` (decimal 5,4), `freshness_score` (decimal 4,1, experimental), `score_method`,
`suggested_product`, `product_confidence`, `image_sha256`, `image_size_bytes`. Rejected uploads (invalid or
unrecognised product) are not saved.

## Backups
Back up before every migration. The password is read from `.env` by your shell, not typed on the command line:

```powershell
$env:MYSQL_PWD = "<DB_PASSWORD from .env>"
New-Item -ItemType Directory -Force backups | Out-Null
# --result-file (not ">"): PowerShell 5.1 redirection would write UTF-16, which mysql cannot restore
& "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqldump.exe" -h 127.0.0.1 -u retailvision --single-transaction --no-tablespaces --result-file="backups\retailvision_$(Get-Date -Format yyyyMMdd_HHmmss).sql" retailvision
Remove-Item Env:MYSQL_PWD
```
`backups/` is git-ignored. Restore (in `cmd`, or PowerShell via `cmd /c`):
`cmd /c "mysql -h 127.0.0.1 -u retailvision -p retailvision < backups\<file>.sql"`.

## Not modelled yet
Sales transactions and stock movements (a ledger of every quantity change), suppliers as a table, persisted alerts,
expenses, IoT sensor readings, RFID tags.
