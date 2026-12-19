"""Application settings, loaded from environment variables and the project `.env` file."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "RetailVision AI"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # A full SQLAlchemy URL overrides the DB_* fields below (used by tests, e.g. sqlite).
    database_url: str | None = None
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "retailvision"
    db_password: SecretStr = SecretStr("")
    db_name: str = "retailvision"

    data_dir: Path = PROJECT_ROOT / "data"
    models_dir: Path = PROJECT_ROOT / "models"
    upload_dir: Path = PROJECT_ROOT / "uploads"
    max_upload_mb: int = 10

    # Pricing suggestions (D-48). The price is never suggested below cost x (1 + margin/100).
    # 10% is a placeholder assumption: the retailer should set their own minimum margin.
    pricing_min_margin_pct: Decimal = Field(Decimal("10"), ge=0, le=1000)
    # A freshness check older than this is not used for pricing (result: insufficient_data, check again).
    pricing_max_freshness_age_hours: int = Field(48, gt=0)

    @property
    def sqlalchemy_url(self) -> str | URL:
        if self.database_url:
            return self.database_url
        # URL.create escapes special characters in the password safely.
        return URL.create(
            "mysql+pymysql",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"charset": "utf8mb4"},
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
