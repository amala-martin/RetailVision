"""Add the 8 products the freshness model v2 can identify. Idempotent and non-destructive.

    python -m backend.db.seed_products            # dry run: shows the target DB and planned changes
    python -m backend.db.seed_products --apply    # insert missing products

Rules: existing rows are never updated or deleted. If a product with the same name exists with a
different category or unit, it is reported as a conflict and left unchanged.

Prices: the `products` table requires purchase/selling prices, but no real prices are known yet.
New rows get 0.00 as an explicit "price not set" placeholder; set real prices before any pricing feature uses them.
"""

import argparse
import sys
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from backend.models import Product

PRICE_NOT_SET = Decimal("0.00")

# Names match model v2's product head (models/freshness/v2/metadata.json -> product_names).
SUPPORTED_PRODUCTS = (
    ("Banana", "fruit"),
    ("Bitter melon", "vegetable"),
    ("Cucumber", "vegetable"),
    ("Eggplant", "vegetable"),
    ("Orange", "fruit"),
    ("Papaya", "fruit"),
    ("Pineapple", "fruit"),
    ("Tomato", "vegetable"),
)
UNIT = "kg"


@dataclass
class SeedReport:
    inserted: list[str]
    already_present: list[str]
    conflicts: list[str]


def plan_and_seed(session: Session, apply: bool) -> SeedReport:
    existing = {p.name.lower(): p for p in session.scalars(select(Product))}
    report = SeedReport([], [], [])
    for name, category in SUPPORTED_PRODUCTS:
        current = existing.get(name.lower())
        if current is None:
            report.inserted.append(name)
            if apply:
                session.add(Product(name=name, category=category, unit=UNIT,
                                    purchase_price=PRICE_NOT_SET, selling_price=PRICE_NOT_SET))
        elif (current.name, current.category, current.unit) == (name, category, UNIT):
            report.already_present.append(name)
        else:
            report.conflicts.append(
                f"{name}: existing row id={current.id} has name='{current.name}', category='{current.category}', "
                f"unit='{current.unit}' (expected '{name}', '{category}', '{UNIT}'); left unchanged"
            )
    if apply:
        session.commit()
    return report


def describe_target(engine: Engine) -> str:
    """Database target without credentials."""
    url = engine.url
    return f"{url.get_backend_name()} {url.host or ''}{':' + str(url.port) if url.port else ''} database={url.database}"


def main(argv: list[str] | None = None) -> int:
    from backend.db.session import get_engine

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write the missing products (default: dry run)")
    args = parser.parse_args(argv)

    engine = get_engine()
    print(f"Target: {describe_target(engine)}")
    with Session(engine) as session:
        report = plan_and_seed(session, apply=args.apply)
    verb = "Inserted" if args.apply else "Would insert"
    print(f"{verb}: {report.inserted or 'none'}")
    print(f"Already present: {report.already_present or 'none'}")
    for conflict in report.conflicts:
        print(f"CONFLICT: {conflict}")
    if not args.apply:
        print("Dry run only. Re-run with --apply to write.")
    return 1 if report.conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
