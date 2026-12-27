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

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# **Az opcionális kapcsolatok és titkok** -> **az üres `.env`-sor (`VAR=`)
# nem kapcsolat, hanem nincs beállítva** -> **ezt a `None` jelenti** ->
# **a `*_trusted_proxy_cidrs` KIVÉTEL** (az üres lista érvényes konfiguráció:
# a közvetlen peer az ügyfél, nem a proxy).
EMPTY_AS_NONE_FIELDS = (
    "anon_database_url",
    "admin_database_url",
    "feedback_reader_database_url",
    "feedback_review_database_url",
    "translation_reader_database_url",
    "feedback_limiter_database_url",
    "feedback_limiter_secret",
    "password_change_database_url",
    "user_admin_database_url",
    "vessel_editor_database_url",
    "translation_editor_database_url",
    "operator_editor_database_url",
    "vessel_import_database_url",
    "login_session_database_url",
    "login_limiter_database_url",
    "login_limiter_secret",
)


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
    operator_editor_database_url: SecretStr | None = None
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

    @field_validator(*EMPTY_AS_NONE_FIELDS, mode="before")
    @classmethod
    def empty_optional_value_is_none(cls, value: object) -> object:
        """Treat an empty optional URL or secret as not configured."""
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, SecretStr) and not value.get_secret_value().strip():
            return None
        return value

    @property
    def sync_database_url(self) -> str:
        """A szinkron URL (az Alembichez) — a `+asyncpg` -> `+psycopg`."""
        return self.database_url.replace("+asyncpg", "+psycopg")


@lru_cache
def get_settings() -> Settings:
    """A beállítások (a `lru_cache` miatt egyszer olvasódnak be)."""
    return Settings()
