from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from core.config import PROJECT_ROOT, get_settings


def test_migrations_upgrade_and_downgrade(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'migrate.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    try:
        config = Config(str(PROJECT_ROOT / "alembic.ini"))
        command.upgrade(config, "head")
        insp = inspect(create_engine(db_url))
        assert {"products", "freshness_analyses", "stock_batches"} <= set(insp.get_table_names())
        assert {"sku", "reorder_point", "default_shelf_life_days"} <= {c["name"] for c in insp.get_columns("products")}
        assert "batch_id" in {c["name"] for c in insp.get_columns("freshness_analyses")}

        command.downgrade(config, "9f116c511ac8")  # inventory step removed; earlier tables and columns intact
        insp = inspect(create_engine(db_url))
        assert "stock_batches" not in insp.get_table_names()
        assert "sku" not in {c["name"] for c in insp.get_columns("products")}
        assert "batch_id" not in {c["name"] for c in insp.get_columns("freshness_analyses")}

        command.downgrade(config, "10b42c7a077e")  # one step back removes only the new table
        tables = inspect(create_engine(db_url)).get_table_names()
        assert "freshness_analyses" not in tables and "products" in tables

        command.downgrade(config, "base")
        assert "products" not in inspect(create_engine(db_url)).get_table_names()
    finally:
        get_settings.cache_clear()
