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
    assert "type" not in p and p["sku"] == "VEG-TOM-01" and p["reorder_point"] == 5.0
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
    p = make_product(api)
    resp = api.post("/api/v1/batches", json={"product_id": p["id"], "quantity": 48, "expiry_date": d(9),
                                             "mfg_date": d(-1), "entered_by": "api"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["quantity"] == 48 and resp.json()["manufactured_date"] == d(-1)
    assert "product_type" not in resp.json()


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


def test_no_expiry_needed_and_codes_are_unique(api):
    p = make_product(api)
    b = make_batch(api, p["id"])  # no expiry and no shelf life set: accepted, expiry unknown
    assert b["expiry_date"] is None and b["expiry_status"] == "unknown"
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
    pine = make_product(api, name="Pineapple", category="fruit", unit="pc")
    make_batch(api, pine["id"], quantity_received=48, expiry_date=d(20))

    s = api.get("/api/v1/inventory/summary").json()
    assert s["stock_by_unit"] == {"kg": 12.0, "pc": 48.0}               # units never added together
    assert [r["name"] for r in s["low_stock"]] == ["Tomato"]
    assert [a["days_left"] for a in s["expiring_soon"]] == [2]
    assert [a["days_left"] for a in s["expired"]] == [-1]
    assert s["products_tracked"] == 2 and s["products_in_stock"] == 2
    assert any("reorder point" in n for n in s["notes"])
    assert api.get("/api/v1/inventory/summary", params={"expiring_within_days": 1}).json()["expiring_soon"] == []


# ---------------------------------------------------------------- produce only (D-48)

@pytest.mark.parametrize("category", ["snacks", "packaged", "dairy", "Beverages"])
def test_non_produce_categories_rejected(api, category):
    resp = api.post("/api/v1/products", json={"name": "Biscuits", "category": category, "unit": "pc"})
    assert resp.status_code == 422 and "fresh produce" in resp.text


def test_category_cannot_be_changed_to_non_produce(api):
    p = make_product(api)
    assert api.patch(f"/api/v1/products/{p['id']}", json={"category": "snacks"}).status_code == 422
    assert api.patch(f"/api/v1/products/{p['id']}", json={"category": None}).status_code == 422
    assert api.patch(f"/api/v1/products/{p['id']}", json={"category": "fruit"}).json()["category"] == "fruit"


def test_category_is_normalised(api):
    assert make_product(api, name="Apple", category=" FRUIT ")["category"] == "fruit"


def test_batches_have_no_type_filter(api):
    tom = make_product(api)
    make_batch(api, tom["id"])
    # The old product_type parameter is gone; FastAPI ignores unknown query parameters.
    assert len(api.get("/api/v1/batches", params={"product_type": "packaged"}).json()) == 1


@pytest.fixture
def legacy_packaged(db_session):
    """A non-produce product with active batches, as left in a database from before D-48 (inserted directly)."""
    from decimal import Decimal

    from backend.models import Product

    biscuits = Product(name="Biscuits", category="snacks", unit="pc",
                       purchase_price=Decimal("10.00"), selling_price=Decimal("15.00"), reorder_point=Decimal("100"))
    db_session.add(biscuits)
    db_session.flush()
    batches = [StockBatch(batch_code=f"OLD-{i}", product_id=biscuits.id, quantity_received=Decimal("48"),
                          quantity_remaining=Decimal("48"), received_date=TODAY, expiry_date=TODAY + timedelta(days=i),
                          status="active", entered_by="ocr") for i in range(1, 4)]
    db_session.add_all(batches)
    db_session.commit()
    return {"product_id": biscuits.id, "batch_ids": [b.id for b in batches]}


def test_legacy_non_produce_rows_are_hidden(api, legacy_packaged):
    tom = make_product(api, reorder_point=15)
    make_batch(api, tom["id"], quantity_received=5, expiry_date=d(1))
    pid, bid = legacy_packaged["product_id"], legacy_packaged["batch_ids"][0]

    assert [p["name"] for p in api.get("/api/v1/products").json()] == ["Tomato"]
    assert api.get(f"/api/v1/products/{pid}").status_code == 404
    assert [r["name"] for r in api.get("/api/v1/inventory").json()] == ["Tomato"]
    assert {b["product_name"] for b in api.get("/api/v1/batches", params={"status": "all"}).json()} == {"Tomato"}
    assert api.get(f"/api/v1/batches/{bid}").status_code == 404
    assert api.patch(f"/api/v1/batches/{bid}", json={"notes": "x"}).status_code == 404
    s = api.get("/api/v1/inventory/summary").json()
    assert s["products_tracked"] == 1 and s["stock_by_unit"] == {"kg": 5.0}
    assert [a["product_name"] for a in s["expiring_soon"]] == ["Tomato"]   # legacy batches expire in 1-3 days
    assert [r["name"] for r in s["low_stock"]] == ["Tomato"]               # legacy reorder point 100 ignored


def test_legacy_non_produce_product_cannot_receive_stock(api, legacy_packaged):
    resp = api.post("/api/v1/batches", json={"product_id": legacy_packaged["product_id"], "quantity_received": 1})
    assert resp.status_code == 404


def test_legacy_rows_are_kept_in_the_database(api, db_session, legacy_packaged):
    from backend.models import Product

    api.get("/api/v1/inventory/summary")
    assert db_session.get(Product, legacy_packaged["product_id"]) is not None   # hidden, never deleted
    assert db_session.query(StockBatch).count() == 3


# ---------------------------------------------------------------- batch list: limit after all filters

@pytest.fixture
def mixed_batches(api, legacy_packaged):
    """5 produce batches (tomato 3 active, banana 1 active + 1 discarded) plus newer legacy non-produce batches."""
    tom = make_product(api)
    ban = make_product(api, name="Banana", category="fruit")
    old = [make_batch(api, tom["id"], received_date=d(-i)) for i in range(3, 6)]
    b1 = make_batch(api, ban["id"], received_date=d(-2), expiry_date=d(1))
    b2 = make_batch(api, ban["id"], received_date=d(-1), expiry_date=d(2))
    api.patch(f"/api/v1/batches/{b2['id']}", json={"status": "discarded"}).raise_for_status()
    return {"tom": tom, "ban": ban, "old": old, "b1": b1, "b2": b2}


def ids(resp):
    assert resp.status_code == 200, resp.text
    return [b["id"] for b in resp.json()]


def test_limit_applies_after_produce_filter(api, mixed_batches):
    m = mixed_batches
    # The legacy batches are the newest; LIMIT must still be filled with produce batches.
    assert ids(api.get("/api/v1/batches", params={"limit": 2})) == [m["b1"]["id"], m["old"][0]["id"]]
    assert len(ids(api.get("/api/v1/batches"))) == 4  # all active produce batches (discarded excluded)


def test_status_and_product_filters(api, mixed_batches):
    m = mixed_batches
    assert ids(api.get("/api/v1/batches", params={"status": "discarded"})) == [m["b2"]["id"]]
    assert ids(api.get("/api/v1/batches", params={"status": "all", "limit": 2})) == [m["b2"]["id"], m["b1"]["id"]]
    params = {"product_id": m["ban"]["id"], "status": "all", "limit": 1}
    assert ids(api.get("/api/v1/batches", params=params)) == [m["b2"]["id"]]


def test_expiry_window_labels_batches_but_does_not_filter(api, mixed_batches):
    # `expiring_within_days` only sets the expiry_status label (documented behaviour); it never removes batches.
    m = mixed_batches
    rows = api.get("/api/v1/batches", params={"product_id": m["ban"]["id"], "expiring_within_days": 0}).json()
    assert [(r["id"], r["expiry_status"]) for r in rows] == [(m["b1"]["id"], "ok")]
    rows = api.get("/api/v1/batches", params={"product_id": m["ban"]["id"], "expiring_within_days": 1}).json()
    assert [(r["id"], r["expiry_status"]) for r in rows] == [(m["b1"]["id"], "expiring_soon")]


def test_produce_filter_is_case_insensitive_on_category(api, db_session):
    from decimal import Decimal

    from backend.models import Product

    db_session.add(Product(name="Apple", category="FRUIT", unit="kg",  # older row stored in upper case
                           purchase_price=Decimal("0"), selling_price=Decimal("0")))
    db_session.commit()
    assert [p["name"] for p in api.get("/api/v1/products").json()] == ["Apple"]


def test_list_batches_loads_products_in_one_query(db_session, api, mixed_batches):
    from sqlalchemy import event

    from backend.services import inventory_service

    statements = []
    engine = db_session.get_bind()
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        db_session.expire_all()
        batches = inventory_service.list_batches(db_session, status=None, limit=10)
        [b.product.name for b in batches]
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len(batches) == 5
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