from sqlalchemy.engine import URL

from core.config import Settings


def test_database_url_overrides_mysql_fields():
    settings = Settings(_env_file=None, database_url="sqlite:///x.db")
    assert settings.sqlalchemy_url == "sqlite:///x.db"


def test_mysql_url_built_from_parts_escapes_password():
    settings = Settings(_env_file=None, db_user="rv", db_password="p@ss:/word", db_name="shop")
    url = settings.sqlalchemy_url
    assert isinstance(url, URL)
    assert url.drivername == "mysql+pymysql"
    assert url.password == "p@ss:/word"
    assert url.database == "shop"
    # Rendered URL must hide the password.
    assert "p@ss" not in str(url)


def test_password_not_exposed_in_settings_repr():
    settings = Settings(_env_file=None, db_password="secret-value")
    assert "secret-value" not in repr(settings)
