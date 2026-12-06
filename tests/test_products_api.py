from decimal import Decimal

from backend.db.seed_products import SUPPORTED_PRODUCTS, plan_and_seed
from backend.models import Product


def test_products_endpoint_lists_supported_products(api_client, seeded_products):
    products = api_client.get("/api/v1/products").json()
    by_name = {p["name"]: p for p in products}
    for name, category in SUPPORTED_PRODUCTS:
        assert by_name[name]["type"] == "fresh"
        assert by_name[name]["category"] == category
        assert by_name[name]["model_supported"] is True
    assert by_name["Biscuits"]["type"] == "packaged"
    assert by_name["Biscuits"]["model_supported"] is False
    assert [p["name"] for p in products] == sorted(p["name"] for p in products)


def test_model_supported_unknown_without_model(make_api_client, seeded_products):
    def failing():
        raise RuntimeError("no model")

    products = make_api_client(failing).get("/api/v1/products").json()
    assert products and all(p["model_supported"] is None for p in products)


def test_seed_is_idempotent(db_session):
    first = plan_and_seed(db_session, apply=True)
    second = plan_and_seed(db_session, apply=True)
    assert len(first.inserted) == 8 and not first.conflicts
    assert second.inserted == [] and len(second.already_present) == 8
    assert db_session.query(Product).count() == 8


def test_seed_dry_run_writes_nothing(db_session):
    report = plan_and_seed(db_session, apply=False)
    assert len(report.inserted) == 8
    assert db_session.query(Product).count() == 0


def test_seed_reports_conflict_and_does_not_overwrite(db_session):
    db_session.add(Product(name="Tomato", category="fruit", unit="box",
                           purchase_price=Decimal("20.00"), selling_price=Decimal("30.00")))
    db_session.commit()
    report = plan_and_seed(db_session, apply=True)
    assert len(report.conflicts) == 1 and "Tomato" in report.conflicts[0]
    tomato = db_session.query(Product).filter_by(name="Tomato").one()
    assert (tomato.category, tomato.unit, tomato.selling_price) == ("fruit", "box", Decimal("30.00"))
    assert db_session.query(Product).count() == 8  # 7 inserted + the untouched existing row
