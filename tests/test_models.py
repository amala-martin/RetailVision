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
