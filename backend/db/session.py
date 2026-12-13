"""Engine and session management. The engine is created lazily from settings."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings


MYSQL_UTC_INIT = "SET time_zone = '+00:00'"


def engine_options(url: str | URL) -> dict:
    """MySQL sessions use UTC, so NOW()/server defaults match the app's UTC timestamps (D-44).

    DATETIME values are stored as given and are not affected by time_zone; only functions such as
    NOW() and CURRENT_TIMESTAMP change. Other clients (e.g. MySQL Workbench) keep the server zone.
    """
    options: dict = {"pool_pre_ping": True}
    if make_url(url).get_backend_name() == "mysql":
        options["connect_args"] = {"init_command": MYSQL_UTC_INIT}
    return options


@lru_cache
def get_engine() -> Engine:
    url = get_settings().sqlalchemy_url
    return create_engine(url, **engine_options(url))


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session that is always closed."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
