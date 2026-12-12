"""Products management, stock batches, inventory views and the freshness->batch link (stub model, SQLite)."""

import io
from datetime import date, timedelta

import pytest
from PIL import Image

from backend.models import FreshnessAnalysis, StockBatch

TODAY = date.today()


def d(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 90), (200, 120, 30)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def api(api_client):
    return api_client


def make_product(api, **overrides):
    body = {"name": "Tomato", "category": "vegetable", "unit": "kg", **overrides}
    resp = api.post("/api/v1/products", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def make_batch(api, product_id, **overrides):
    body = {"product_id": product_id, "quantity_received": 10, **overrides}
    resp = api.post("/api/v1/batches", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------- products

def test_create_and_update_product(api):
    p = make_product(api, sku="VEG-TOM-01", reorder_point=5, default_shelf_life_days=6)
    assert p["type"] == "fresh" and p["sku"] == "VEG-TOM-01" and p["reorder_point"] == 5.0
    assert p["purchase_price"] == 0.0  # not set yet

    resp = api.patch(f"/api/v1/products/{p['id']}", json={"purchase_price": 22.5, "selling_price": 30})
    assert resp.status_code == 200
    assert resp.json()["selling_price"] == 30.0 and resp.json()["sku"] == "VEG-TOM-01"  # untouched fields kept
    assert api.get(f"/api/v1/products/{p['id']}").json()["purchase_price"] == 22.5


@pytest.mark.parametrize("body, status", [
    ({"name": "tomato", "category": "vegetable"}, 409),               # case-insensitive duplicate name
    ({"name": "Okra", "category": "vegetable", "sku": "VEG-TOM-01"}, 409),
    ({"name": "Okra", "category": "vegetable", "selling_price": -1}, 422),
    ({"name": "Okra", "category": "vegetable", "colour": "green"}, 422),  # unknown field rejected
    ({"name": "  ", "category": "vegetable"}, 422),
])
def test_product_validation(api, body, status):
    make_product(api, sku="VEG-TOM-01")
    assert api.post("/api/v1/products", json=body).status_code == status


def test_product_update_rules(api):
    p = make_product(api)
    assert api.patch(f"/api/v1/products/{p['id']}", json={"name": None}).status_code == 422
    assert api.patch("/api/v1/products/9999", json={"unit": "pc"}).status_code == 404
    assert api.patch(f"/api/v1/products/{p['id']}", json={"is_active": False}).status_code == 200
    assert api.get("/api/v1/products").json() == []
    assert len(api.get("/api/v1/products", params={"include_inactive": True}).json()) == 1


# ---------------------------------------------------------------- batches

def test_batch_created_with_code_and_full_remaining(api, db_session):
    p = make_product(api)
    b = make_batch(api, p["id"], quantity_received=12.5, supplier="  Local   Farm ", unit_cost=18)
    assert b["batch_code"] == f"B{TODAY:%y%m%d}-{b['id']:05d}"
    assert b["quantity_received"] == b["quantity_remaining"] == b["quantity"] == 12.5
    assert b["supplier"] == "Local Farm" and b["status"] == "active" and b["received_date"] == TODAY.isoformat()
    assert b["expiry_status"] == "unknown" and b["days_left"] is None and b["latest_freshness"] is None
    assert db_session.query(StockBatch).count() == 1


def test_expiry_estimated_from_shelf_life_and_labelled(api):
    p = make_product(api, default_shelf_life_days=5)
    b = make_batch(api, p["id"], received_date=d(-1))
    assert b["expiry_date"] == d(4) and b["expiry_source"] == "estimated" and b["days_left"] == 4
    b2 = make_batch(api, p["id"], expiry_date=d(2))
    assert b2["expiry_source"] == "label" and b2["expiry_status"] == "expiring_soon"


def test_dashboard_field_aliases_accepted(api):
    p = make_product(api, name="Biscuits", category="snacks", unit="pc")
    resp = api.post("/api/v1/batches", json={"product_id": p["id"], "quantity": 48, "expiry_date": d(90),
                                             "mfg_date": d(-10), "entered_by": "ocr"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["quantity"] == 48 and resp.json()["manufactured_date"] == d(-10)
    assert resp.json()["product_type"] == "packaged"


@pytest.mark.parametrize("extra, status", [
    ({"received_date": d(1)}, 422),                                   # future delivery
    ({"received_date": d(-2), "expiry_date": d(-3)}, 422),            # expires before received
    ({"quantity_received": 0}, 422),
    ({"quantity_received": -5}, 422),
    ({"product_id": 9999}, 404),
    ({"batch_code": "bad code!"}, 422),
])
def test_batch_validation(api, extra, status):
    p = make_product(api)
    assert api.post("/api/v1/batches", json={"product_id": p["id"], "quantity_received": 3, **extra}).status_code == status


def test_packaged_needs_expiry_and_codes_are_unique(api):
    snacks = make_product(api, name="Biscuits", category="snacks", unit="pc")
    resp = api.post("/api/v1/batches", json={"product_id": snacks["id"], "quantity_received": 5})
    assert resp.status_code == 422 and "expiry date" in resp.json()["detail"]
    p = make_product(api)
    make_batch(api, p["id"], batch_code="LOT-7")
    assert api.post("/api/v1/batches", json={"product_id": p["id"], "quantity_received": 1,
                                             "batch_code": "LOT-7"}).status_code == 409


def test_inactive_product_cannot_receive_stock(api):
    p = make_product(api)
    api.patch(f"/api/v1/products/{p['id']}", json={"is_active": False})
    assert api.post("/api/v1/batches", json={"product_id": p["id"], "quantity_received": 1}).status_code == 422


def test_batch_adjustments(api):
    p = make_product(api)
    b = make_batch(api, p["id"], quantity_received=10)
    url = f"/api/v1/batches/{b['id']}"
    assert api.patch(url, json={"quantity_remaining": 11}).status_code == 422       # more than received
    assert api.patch(url, json={"quantity_remaining": 4.25}).json()["quantity_remaining"] == 4.25
    assert api.patch(url, json={"quantity_remaining": 0}).json()["status"] == "depleted"   # sold out
    assert api.patch(url, json={"status": "active"}).status_code == 422             # nothing left
    assert api.get("/api/v1/batches").json() == []                                  # default: active only
    assert len(api.get("/api/v1/batches", params={"status": "all"}).json()) == 1

    b2 = make_batch(api, p["id"])
    discarded = api.patch(f"/api/v1/batches/{b2['id']}", json={"status": "discarded", "notes": "mould"}).json()
    assert discarded["status"] == "discarded" and discarded["quantity_remaining"] == 10  # loss stays on record
    assert api.patch("/api/v1/batches/9999", json={"notes": "x"}).status_code == 404


# ---------------------------------------------------------------- inventory views

def test_inventory_is_derived_from_active_batches(api):
    tom = make_product(api, reorder_point=15)
    ban = make_product(api, name="Banana", category="fruit")
    make_batch(api, tom["id"], quantity_received=8, expiry_date=d(1))
    make_batch(api, tom["id"], quantity_received=4, received_date=d(-5), expiry_date=d(-1))
    gone = make_batch(api, tom["id"], quantity_received=50)
    api.patch(f"/api/v1/batches/{gone['id']}", json={"status": "discarded"})

    rows = {r["name"]: r for r in api.get("/api/v1/inventory").json()}
    t = rows["Tomato"]
    assert t["quantity"] == 12 and t["active_batches"] == 2          # discarded batch not counted
    assert t["low_stock"] is True and t["reorder_point_set"] is True
    assert t["nearest_expiry_days"] == -1
    assert t["expired_quantity"] == 4 and t["expiring_soon_quantity"] == 8
    b = rows["Banana"]
    assert b["quantity"] == 0 and b["reorder_point"] == 0 and b["reorder_point_set"] is False and not b["low_stock"]


def test_inventory_summary_alerts(api):
    tom = make_product(api, reorder_point=15)
    make_batch(api, tom["id"], quantity_received=8, expiry_date=d(2))
    make_batch(api, tom["id"], quantity_received=4, received_date=d(-5), expiry_date=d(-1))
    snacks = make_product(api, name="Biscuits", category="snacks", unit="pc")
    make_batch(api, snacks["id"], quantity_received=48, expiry_date=d(200))

    s = api.get("/api/v1/inventory/summary").json()
    assert s["stock_by_unit"] == {"kg": 12.0, "pc": 48.0}               # units never added together
    assert [r["name"] for r in s["low_stock"]] == ["Tomato"]
    assert [a["days_left"] for a in s["expiring_soon"]] == [2]
    assert [a["days_left"] for a in s["expired"]] == [-1]
    assert s["products_tracked"] == 2 and s["products_in_stock"] == 2
    assert any("reorder point" in n for n in s["notes"])
    assert api.get("/api/v1/inventory/summary", params={"expiring_within_days": 1}).json()["expiring_soon"] == []


def test_product_type_filter(api):
    tom = make_product(api)
    snacks = make_product(api, name="Biscuits", category="snacks", unit="pc")
    make_batch(api, tom["id"])
    make_batch(api, snacks["id"], expiry_date=d(30))
    packaged = api.get("/api/v1/batches", params={"product_type": "packaged"}).json()
    assert [b["product_name"] for b in packaged] == ["Biscuits"]


# ---------------------------------------------------------------- batch list: limit after all filters

@pytest.fixture
def mixed_batches(api):
    """3 old packaged batches (biscuits active, juice active, juice discarded) buried under 5 newer fresh ones."""
    tom = make_product(api)
    biscuits = make_product(api, name="Biscuits", category="snacks", unit="pc")
    juice = make_product(api, name="Juice", category="Beverages", unit="pc")
    b1 = make_batch(api, biscuits["id"], received_date=d(-10), expiry_date=d(2))
    j1 = make_batch(api, juice["id"], received_date=d(-9), expiry_date=d(20))
    j2 = make_batch(api, juice["id"], received_date=d(-8), expiry_date=d(1))
    api.patch(f"/api/v1/batches/{j2['id']}", json={"status": "discarded"}).raise_for_status()
    fresh = [make_batch(api, tom["id"], received_date=d(-i)) for i in range(5)]
    return {"tom": tom, "biscuits": biscuits, "juice": juice, "b1": b1, "j1": j1, "j2": j2, "fresh": fresh}


def ids(resp):
    assert resp.status_code == 200, resp.text
    return [b["id"] for b in resp.json()]


def test_limit_applies_after_product_type_filter(api, mixed_batches):
    m = mixed_batches
    # Regression: the limit used to be applied before the type filter, so the 2 newest (fresh) batches
    # filled the page and no packaged batch came back.
    assert ids(api.get("/api/v1/batches", params={"product_type": "packaged", "limit": 2})) == \
        [m["j1"]["id"], m["b1"]["id"]]
    assert ids(api.get("/api/v1/batches", params={"product_type": "packaged", "limit": 1})) == [m["j1"]["id"]]
    assert ids(api.get("/api/v1/batches", params={"product_type": "fresh", "limit": 3})) == \
        [b["id"] for b in m["fresh"][:3]]


def test_limit_without_type_filter_is_unchanged(api, mixed_batches):
    m = mixed_batches
    assert ids(api.get("/api/v1/batches", params={"limit": 3})) == [b["id"] for b in m["fresh"][:3]]
    assert len(ids(api.get("/api/v1/batches"))) == 7  # all active batches (discarded excluded by default)


def test_type_filter_combined_with_status(api, mixed_batches):
    m = mixed_batches
    assert ids(api.get("/api/v1/batches", params={"product_type": "packaged", "status": "discarded"})) == \
        [m["j2"]["id"]]
    assert ids(api.get("/api/v1/batches", params={"product_type": "packaged", "status": "all", "limit": 2})) == \
        [m["j2"]["id"], m["j1"]["id"]]
    assert ids(api.get("/api/v1/batches", params={"product_type": "fresh", "status": "discarded"})) == []


def test_type_filter_combined_with_product_id(api, mixed_batches):
    m = mixed_batches
    params = {"product_id": m["juice"]["id"], "product_type": "packaged", "status": "all", "limit": 1}
    assert ids(api.get("/api/v1/batches", params=params)) == [m["j2"]["id"]]
    # A product that is not of the requested type yields nothing.
    assert ids(api.get("/api/v1/batches", params={"product_id": m["tom"]["id"], "product_type": "packaged"})) == []


def test_expiry_window_labels_batches_but_does_not_filter(api, mixed_batches):
    # `expiring_within_days` only sets the expiry_status label (documented behaviour); it never removes batches.
    m = mixed_batches
    rows = api.get("/api/v1/batches", params={"product_type": "packaged", "expiring_within_days": 1, "limit": 2}).json()
    assert [(r["id"], r["expiry_status"]) for r in rows] == [(m["j1"]["id"], "ok"), (m["b1"]["id"], "ok")]
    rows = api.get("/api/v1/batches", params={"product_type": "packaged", "expiring_within_days": 5, "limit": 2}).json()
    assert [(r["id"], r["expiry_status"]) for r in rows] == [(m["j1"]["id"], "ok"), (m["b1"]["id"], "expiring_soon")]


def test_type_filter_is_case_insensitive_on_category(api):
    upper = make_product(api, name="Apple", category="FRUIT")
    make_batch(api, upper["id"])
    assert [b["product_type"] for b in api.get("/api/v1/batches", params={"product_type": "fresh"}).json()] == ["fresh"]
    assert api.get("/api/v1/batches", params={"product_type": "packaged"}).json() == []


def test_list_batches_loads_products_in_one_query(db_session, api, mixed_batches):
    from sqlalchemy import event

    from backend.services import inventory_service

    statements = []
    engine = db_session.get_bind()
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        db_session.expire_all()
        batches = inventory_service.list_batches(db_session, status=None, product_kind="packaged", limit=10)
        [b.product.name for b in batches]
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len(batches) == 3
    assert len(statements) == 1, statements


# ---------------------------------------------------------------- freshness link

def analyse(api, **form):
    return api.post("/api/v1/freshness/analyze", files={"image": ("a.png", png_bytes(), "image/png")},
                    data={k: str(v) for k, v in form.items()})


def test_freshness_check_linked_to_batch(api, db_session):
    tom = make_product(api)
    b = make_batch(api, tom["id"])
    resp = analyse(api, batch_id=b["id"])                  # product comes from the batch
    assert resp.status_code == 201, resp.text
    assert resp.json()["batch_id"] == b["id"] and resp.json()["product_name"] == "Tomato"

    batch = api.get(f"/api/v1/batches/{b['id']}").json()
    assert batch["freshness_checks"] == 1
    assert batch["latest_freshness"]["display_condition"] == "Semi-Fresh"   # stub model predicts Mild
    history = api.get("/api/v1/freshness/analyses", params={"batch_id": b["id"]}).json()
    assert [h["id"] for h in history] == [resp.json()["id"]]

    row = {r["name"]: r for r in api.get("/api/v1/inventory").json()}["Tomato"]
    assert row["last_freshness_class"] == "Semi-Fresh" and row["last_freshness_score"] == 50.0
    attention = api.get("/api/v1/inventory/summary").json()["freshness_attention"]
    assert [a["batch_id"] for a in attention] == [b["id"]]


def test_freshness_batch_errors_save_nothing(api, db_session):
    tom = make_product(api)
    ban = make_product(api, name="Banana", category="fruit")
    b = make_batch(api, tom["id"])
    assert analyse(api, batch_id=9999).status_code == 404
    resp = analyse(api, batch_id=b["id"], product_id=ban["id"])
    assert resp.status_code == 422 and "not Banana" in resp.json()["detail"]
    assert db_session.query(FreshnessAnalysis).count() == 0
