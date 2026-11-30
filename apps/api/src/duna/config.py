"""A konfiguráció (a pydantic-settings, a 07 §2.3).

**A `DATABASE_URL` a környezeti változókból jön** (a `.env`-fájl
vagy a CI service — a 07 §4.2) → **a `duna/config.py` maga a
`pydantic-settings` `BaseSettings` osztály.**

**Az asyncpg URL a futáshoz, a psycopg a szinkron Alembichez** (a
`db/migrations/env.py`) → **a `psycopg` a runtime-függőségek között
van** → **a `postgresql+asyncpg://` a `psycopg`-re cserélés csak az
Alembic `env.py`-jában történik** (a `duna` a `+asyncpg`-t használja).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Az alkalmazás beállításai (a `.env`-ből és a környezetből)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # **az alkalmazás neve** (a FastAPI title-jában)
    app_name: str = "vessel-tracker"
    app_version: str = "0.1.0"

    # **a DB URL** (a 07 §2.3) -> **a `postgresql+asyncpg://` a
    # futáshoz, a `psycopg` az Alembichez (az env.py cseréli)
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/duna"

    # **a CORS** (a 03 §3: a web app a hálózaton belül van)
    anon_database_url: str | None = None
    admin_database_url: str | None = None
    feedback_reader_database_url: str | None = None
    feedback_review_database_url: SecretStr | None = None
    translation_reader_database_url: SecretStr | None = None
    feedback_limiter_mode: str = "local"
    feedback_limiter_database_url: SecretStr | None = None
    feedback_limiter_secret: SecretStr | None = None
    feedback_limiter_trusted_proxy_cidrs: str | None = None
    password_change_database_url: SecretStr | None = None
    user_admin_database_url: SecretStr | None = None
    vessel_editor_database_url: SecretStr | None = None
    translation_editor_database_url: SecretStr | None = None
    vessel_import_database_url: SecretStr | None = None

    cors_origins: list[str] = ["http://localhost:4321"]
    login_origins: list[str] = []
    login_enabled: bool = False
    login_session_database_url: SecretStr | None = None
    login_limiter_database_url: SecretStr | None = None
    login_limiter_secret: SecretStr | None = None
    login_trusted_proxy_cidrs: str | None = None

    # **a log szintje**
    log_level: str = "INFO"

    @property
    def sync_database_url(self) -> str:
        """A szinkron URL (az Alembichez) — a `+asyncpg` -> `+psycopg`."""
        return self.database_url.replace("+asyncpg", "+psycopg")


@lru_cache
def get_settings() -> Settings:
    """A beállítások (a `lru_cache` miatt egyszer olvasódnak be)."""
    return Settings()
