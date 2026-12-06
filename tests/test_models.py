from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from backend.models import Product


def make_product(**overrides) -> Product:
    fields = dict(name="Banana", category="fruit", purchase_price=Decimal("30.00"), selling_price=Decimal("45.50"))
    fields.update(overrides)
    return Product(**fields)


def test_product_persists_with_defaults_and_timestamps(db_session):
    db_session.add(make_product())
    db_session.commit()

    product = db_session.query(Product).one()
    assert product.unit == "kg"
    assert product.is_active is True
    assert product.selling_price == Decimal("45.50")
    assert product.created_at is not None


def test_product_name_is_unique(db_session):
    db_session.add(make_product())
    db_session.commit()
    db_session.add(make_product())
    with pytest.raises(IntegrityError):
        db_session.commit()


@pytest.mark.parametrize("field", ["purchase_price", "selling_price"])
def test_negative_prices_rejected(db_session, field):
    db_session.add(make_product(**{field: Decimal("-1.00")}))
    with pytest.raises(IntegrityError):
        db_session.commit()


# ---------------------------------------------------------------- freshness analyses

from backend.models import FreshnessAnalysis  # noqa: E402


def make_analysis(**overrides) -> FreshnessAnalysis:
    fields = dict(model_version="v2", predicted_condition="Fresh", confidence=Decimal("0.9000"),
                  prob_fresh=Decimal("0.9000"), prob_mild=Decimal("0.0800"), prob_rotten=Decimal("0.0200"),
                  freshness_score=Decimal("94.0"), score_method="heuristic_expected_class_anchor_v1",
                  suggested_product="Banana", product_confidence=Decimal("0.9500"),
                  image_sha256="0" * 64, image_size_bytes=1000)
    fields.update(overrides)
    return FreshnessAnalysis(**fields)


def test_analysis_persists_with_and_without_product(db_session):
    product = make_product()
    db_session.add(product)
    db_session.commit()
    db_session.add_all([make_analysis(product_id=product.id), make_analysis()])
    db_session.commit()

    linked, unlinked = db_session.query(FreshnessAnalysis).order_by(FreshnessAnalysis.id).all()
    assert linked.product.name == "Banana" and unlinked.product is None
    assert linked.created_at is not None


@pytest.mark.parametrize("overrides", [
    {"predicted_condition": "Near-expiry"},
    {"confidence": Decimal("1.5000")},
    {"freshness_score": Decimal("100.5")},
    {"prob_rotten": Decimal("-0.1000")},
    {"image_size_bytes": 0},
])
def test_analysis_check_constraints(db_session, overrides):
    db_session.add(make_analysis(**overrides))
    with pytest.raises(IntegrityError):
        db_session.commit()
