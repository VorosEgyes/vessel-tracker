from unittest.mock import MagicMock

import pytest
import sqlalchemy as sa
from scripts.ci import check_models, run_integration

from duna.config import get_settings


def test_missing_database_uses_migrated_temporary_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    calls = []
    monkeypatch.setattr(run_integration, "_start_pgserver", lambda: "temporary-url")
    monkeypatch.setattr(run_integration, "_run_migrations", lambda: calls.append("migrated"))

    def database_columns():
        assert check_models.os.environ["DATABASE_URL"] == "temporary-url"
        return {"vessel": {"id": True}}

    monkeypatch.setattr(check_models, "db_columns", database_columns)
    monkeypatch.setattr(check_models, "model_tables", lambda: {"vessel": {"id": False}})

    assert check_models.main() == 0
    assert "DATABASE_URL" not in check_models.os.environ
    assert calls == ["migrated"]


def test_temporary_migration_failure_is_not_reported_as_success(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(run_integration, "_start_pgserver", lambda: "temporary-url")

    def fail():
        raise RuntimeError("migration failed")

    monkeypatch.setattr(run_integration, "_run_migrations", fail)
    with pytest.raises(RuntimeError, match="migration failed"):
        check_models.main()
    assert "DATABASE_URL" not in check_models.os.environ


def test_empty_database_url_is_restored_after_failure(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setattr(run_integration, "_start_pgserver", lambda: "temporary-url")
    monkeypatch.setattr(
        run_integration,
        "_run_migrations",
        MagicMock(side_effect=RuntimeError("migration failed")),
    )
    with pytest.raises(RuntimeError, match="migration failed"):
        check_models.main()
    assert check_models.os.environ["DATABASE_URL"] == ""


def test_configured_database_is_checked_and_drift_fails(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "configured-url")
    monkeypatch.setattr(
        run_integration, "_start_pgserver", lambda: pytest.fail("unexpected temporary database")
    )
    monkeypatch.setattr(check_models, "db_columns", lambda: {"vessel": {"id": True}})
    monkeypatch.setattr(check_models, "model_tables", lambda: {"vessel": {"missing": False}})
    assert check_models.main() == 1


def test_database_check_uses_current_url_not_cached_settings(monkeypatch):
    get_settings.cache_clear()
    try:
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user@old.example/old")
        get_settings()
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user@new.example/new")
        create_engine = MagicMock(return_value=MagicMock())
        monkeypatch.setattr(sa, "create_engine", create_engine)
        assert check_models.db_columns() == {}
        assert create_engine.call_args.args[0] == "postgresql+psycopg://user@new.example/new"
    finally:
        get_settings.cache_clear()
