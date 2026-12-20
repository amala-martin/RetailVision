"""UTC timestamp policy (DECISIONS.md D-44): storage, API serialisation, comparisons, dashboard display.

Timestamps are stored as naive UTC, sent by the API with a "Z" marker, and converted to the display
time zone only in the dashboard. Calendar dates (received / expiry) are never converted.
"""

import io
from datetime import date, datetime, timedelta, timezone

import pytest
from PIL import Image
from sqlalchemy import text

from backend.db.base import utc_now
from backend.db.session import MYSQL_UTC_INIT, engine_options
from backend.models import FreshnessAnalysis, Product, StockBatch
from backend.schemas.common import as_utc
from backend.services.inventory_service import expiry_info

IST = timezone(timedelta(hours=5, minutes=30))


def parse_z(value: str) -> datetime:
    assert value.endswith("Z"), f"timestamp is not marked as UTC: {value!r}"
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def assert_recent_utc(value: datetime, window_s: float = 120) -> None:
    """Close to *UTC* now; a local-time value on a non-UTC machine would be hours off."""
    aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    assert abs((datetime.now(timezone.utc) - aware).total_seconds()) < window_s, value


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 90), (200, 120, 30)).save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- generation and normalisation

def test_utc_now_is_naive_utc():
    now = utc_now()
    assert now.tzinfo is None
    assert_recent_utc(now, window_s=5)


def test_as_utc_marks_naive_and_converts_aware():
    assert as_utc(datetime(2026, 12, 13, 4, 30)) == datetime(2026, 12, 13, 4, 30, tzinfo=timezone.utc)
    converted = as_utc(datetime(2026, 12, 13, 10, 0, tzinfo=IST))
    assert converted == datetime(2026, 12, 13, 4, 30, tzinfo=timezone.utc)
    assert converted.utcoffset() == timedelta(0)


def test_mysql_sessions_use_utc_and_sqlite_is_untouched():
    assert engine_options("mysql+pymysql://u:p@127.0.0.1:3306/db")["connect_args"] == {"init_command": MYSQL_UTC_INIT}
    assert MYSQL_UTC_INIT == "SET time_zone = '+00:00'"
    assert "connect_args" not in engine_options("sqlite:///x.db")


def test_engine_options_accept_the_configured_url_object():
    # Settings.sqlalchemy_url is a SQLAlchemy URL object, not a string.
    from sqlalchemy import make_url

    from core.config import get_settings

    url = get_settings().sqlalchemy_url
    expected_mysql = make_url(url).get_backend_name() == "mysql"
    assert ("connect_args" in engine_options(url)) == expected_mysql
    assert engine_options(make_url("mysql+pymysql://u:p@h/db"))["connect_args"]["init_command"] == MYSQL_UTC_INIT


# ---------------------------------------------------------------- database values

def test_product_and_batch_timestamps_are_utc(db_session):
    product = Product(name="Tomato", category="vegetable", unit="kg", purchase_price=0, selling_price=0)
    db_session.add(product)
    db_session.commit()
    batch = StockBatch(batch_code="T-1", product_id=product.id, quantity_received=5, quantity_remaining=5,
                       received_date=date.today())
    db_session.add(batch)
    db_session.commit()
    for row in (product, batch):
        db_session.refresh(row)
        assert row.created_at.tzinfo is None and row.updated_at.tzinfo is None
        assert_recent_utc(row.created_at)
        assert_recent_utc(row.updated_at)


def test_update_sets_utc_updated_at(db_session):
    product = Product(name="Tomato", category="vegetable", unit="kg", purchase_price=0, selling_price=0, created_at=datetime(2026, 1, 1),
                      updated_at=datetime(2026, 1, 1))
    db_session.add(product)
    db_session.commit()
    product.selling_price = 30
    db_session.commit()
    db_session.refresh(product)
    assert product.created_at == datetime(2026, 1, 1)  # unchanged by updates
    assert_recent_utc(product.updated_at)


def test_server_default_fallback_is_utc_on_sqlite(db_session):
    """Rows inserted outside the ORM get the server default; SQLite's CURRENT_TIMESTAMP is UTC."""
    db_session.execute(text("INSERT INTO products (name, category, unit, purchase_price, selling_price, is_active) "
                            "VALUES ('Raw', 'vegetable', 'kg', 0, 0, 1)"))
    db_session.commit()
    row = db_session.execute(text("SELECT created_at, updated_at FROM products WHERE name = 'Raw'")).one()
    for value in row:
        assert_recent_utc(value if isinstance(value, datetime) else datetime.fromisoformat(value))


def test_freshness_analysis_created_at_is_utc(db_session):
    row = FreshnessAnalysis(model_version="v3", predicted_condition="Fresh", confidence=0.5, prob_fresh=0.5,
                            prob_mild=0.3, prob_rotten=0.2, freshness_score=65, score_method="m",
                            image_sha256="a" * 64, image_size_bytes=10)
    db_session.add(row)
    db_session.commit()
    assert row.created_at.tzinfo is None
    assert_recent_utc(row.created_at)


# ---------------------------------------------------------------- API serialisation

def test_api_batch_and_inventory_timestamps_marked_utc(api_client):
    product = api_client.post("/api/v1/products", json={"name": "Tomato", "category": "vegetable", "unit": "kg"}).json()
    batch = api_client.post("/api/v1/batches", json={"product_id": product["id"], "quantity_received": 10}).json()
    created, updated = parse_z(batch["created_at"]), parse_z(batch["updated_at"])
    assert_recent_utc(created)
    assert created <= updated

    changed = api_client.patch(f"/api/v1/batches/{batch['id']}", json={"notes": "count"}).json()
    assert parse_z(changed["created_at"]) == created
    assert parse_z(changed["updated_at"]) >= updated  # aware vs aware: safe to compare

    row = api_client.get("/api/v1/inventory").json()[0]
    assert parse_z(row["updated_at"]) == parse_z(changed["updated_at"])  # latest batch update


def test_api_freshness_timestamps_marked_utc(api_client):
    product = api_client.post("/api/v1/products", json={"name": "Tomato", "category": "vegetable", "unit": "kg"}).json()
    batch = api_client.post("/api/v1/batches", json={"product_id": product["id"], "quantity_received": 10}).json()
    first = api_client.post("/api/v1/freshness/analyze", files={"image": ("a.png", png_bytes(), "image/png")},
                            data={"batch_id": str(batch["id"])}).json()
    second = api_client.post("/api/v1/freshness/analyze", files={"image": ("b.png", png_bytes(), "image/png")},
                             data={"batch_id": str(batch["id"])}).json()
    t1, t2 = parse_z(first["created_at"]), parse_z(second["created_at"])
    assert_recent_utc(t1)
    assert t1 <= t2

    listed = api_client.get("/api/v1/batches").json()[0]
    assert parse_z(listed["latest_freshness"]["created_at"]) == t2
    row = api_client.get("/api/v1/inventory").json()[0]
    assert parse_z(row["last_freshness_at"]) == t2
    history = api_client.get("/api/v1/freshness/analyses").json()
    assert [h["id"] for h in history] == [second["id"], first["id"]]  # newest first, by UTC time


# ---------------------------------------------------------------- calendar dates are not timestamps

def test_expiry_days_use_calendar_dates_only():
    # 23:30 IST on 12 Dec is already 18:00 UTC on 12 Dec, and 01:00 IST on 13 Dec is 19:30 UTC on 12 Dec:
    # neither affects expiry, which compares DATE values only.
    assert expiry_info(date(2026, 12, 13), date(2026, 12, 12), 3) == (1, "expiring_soon")
    assert expiry_info(date(2026, 12, 12), date(2026, 12, 12), 3) == (0, "expiring_soon")
    assert expiry_info(date(2026, 12, 11), date(2026, 12, 12), 3) == (-1, "expired")


def test_api_dates_have_no_time_or_zone(api_client):
    product = api_client.post("/api/v1/products", json={"name": "Okra", "category": "vegetable", "unit": "kg"}).json()
    expiry = (date.today() + timedelta(days=1)).isoformat()
    batch = api_client.post("/api/v1/batches", json={"product_id": product["id"], "quantity_received": 4,
                                                     "expiry_date": expiry}).json()
    assert batch["expiry_date"] == expiry and batch["received_date"] == date.today().isoformat()
    assert batch["days_left"] == 1  # the server's local calendar day, not the UTC day


# ---------------------------------------------------------------- dashboard presentation

@pytest.fixture
def display(dashboard, monkeypatch):
    import components
    import time_display

    def use(tz_name: str):
        monkeypatch.setattr(dashboard.config, "DISPLAY_TIMEZONE", tz_name)
        return components, time_display
    return use


def test_dashboard_converts_utc_to_display_zone(display):
    components, time_display = display("Asia/Kolkata")
    late_utc = "2026-12-12T20:00:00Z"  # 01:30 on 13 Dec in India
    assert components.format_date(late_utc) == "13 Dec 2026"
    assert components.format_date("2026-12-12T20:00:00+00:00") == "13 Dec 2026"
    parsed = time_display.parse_api_datetime(late_utc)
    assert time_display.format_local_time(parsed) == "13 Dec 2026, 01:30:00"
    assert time_display.parse_api_datetime("2026-12-12T20:00:00") == parsed  # naive API value = UTC

    components, _ = display("UTC")
    assert components.format_date(late_utc) == "12 Dec 2026"


@pytest.mark.parametrize("utc_value, expected", [
    ("2026-03-08T06:30:00Z", "08 Mar 2026, 01:30:00"),  # before the spring-forward jump: EST (UTC-5)
    ("2026-03-08T07:30:00Z", "08 Mar 2026, 03:30:00"),  # after it: EDT (UTC-4); 02:30 never exists locally
    ("2026-11-01T05:30:00Z", "01 Nov 2026, 01:30:00"),  # first 01:30 (EDT) on the fall-back day
    ("2026-11-01T06:30:00Z", "01 Nov 2026, 01:30:00"),  # second 01:30 (EST), one real hour later
    ("2026-07-01T03:59:00Z", "30 Jun 2026, 23:59:00"),  # summer: date still the previous local day
    ("2026-07-01T04:00:00Z", "01 Jul 2026, 00:00:00"),
])
def test_dashboard_daylight_saving_and_midnight(display, utc_value, expected):
    _, time_display = display("America/New_York")
    assert time_display.format_local_time(time_display.parse_api_datetime(utc_value)) == expected


def test_dashboard_leaves_calendar_dates_and_naive_demo_times(display):
    components, _ = display("Pacific/Kiritimati")  # UTC+14: would shift any converted value a day
    assert components.format_date("2026-12-12") == "12 Dec 2026"
    assert components.format_date(date(2026, 12, 12)) == "12 Dec 2026"
    assert components.format_date("2026-12-12 23:30") == "12 Dec 2026"  # demo data: naive local time


def test_dashboard_unknown_zone_falls_back_to_local(display):
    _, time_display = display("Not/AZone")
    assert time_display.display_tz() is None
    value = datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc)
    assert time_display.format_local_time(value) == value.astimezone().strftime("%d %b %Y, %H:%M:%S")


def test_freshness_view_uses_display_zone(display, dashboard):
    display("Asia/Kolkata")
    assert dashboard.view.format_local_time(datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)) == "05 Dec 2026, 15:30:00"