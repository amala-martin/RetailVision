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
        tables = inspect(create_engine(db_url)).get_table_names()
        assert {"products", "freshness_analyses"} <= set(tables)

        command.downgrade(config, "10b42c7a077e")  # one step back removes only the new table
        tables = inspect(create_engine(db_url)).get_table_names()
        assert "freshness_analyses" not in tables and "products" in tables

        command.downgrade(config, "base")
        assert "products" not in inspect(create_engine(db_url)).get_table_names()
    finally:
        get_settings.cache_clear()
