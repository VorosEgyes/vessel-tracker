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

    def database_schema():
        assert check_models.os.environ["DATABASE_URL"] == "temporary-url"
        return {"vessel": {"id": True}}, {"vessel": {"id"}}

    monkeypatch.setattr(check_models, "db_schema", database_schema)
    monkeypatch.setattr(check_models, "model_tables", lambda: {"vessel": {"id": False}})
    monkeypatch.setattr(check_models, "model_primary_keys", lambda: {"vessel": {"id"}})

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
    monkeypatch.setattr(
        check_models,
        "db_schema",
        lambda: ({"vessel": {"id": True}}, {"vessel": {"id"}}),
    )
    monkeypatch.setattr(check_models, "model_tables", lambda: {"vessel": {"missing": False}})
    monkeypatch.setattr(check_models, "model_primary_keys", lambda: {"vessel": {"id"}})
    assert check_models.main() == 1


def test_primary_key_drift_fails(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "configured-url")
    monkeypatch.setattr(
        check_models,
        "db_schema",
        lambda: (
            {"vessel_ownership": {"vessel_id": True, "operator_id": True}},
            {"vessel_ownership": {"vessel_id", "valid_from"}},
        ),
    )
    monkeypatch.setattr(
        check_models,
        "model_tables",
        lambda: {"vessel_ownership": {"vessel_id": False, "operator_id": False}},
    )
    monkeypatch.setattr(
        check_models,
        "model_primary_keys",
        lambda: {"vessel_ownership": {"vessel_id", "operator_id"}},
    )
    assert check_models.main() == 1
    assert "vessel_ownership elsődleges kulcsa eltér" in capsys.readouterr().out


def test_model_primary_keys_are_compared_by_column_set():
    primary_keys = check_models.model_primary_keys()
    assert primary_keys["vessel_ownership"] == {"vessel_id", "valid_from"}
    assert primary_keys["vessel_i18n"] == {"vessel_id", "lang"}


def test_model_columns_include_db_only_columns():
    tables = check_models.model_tables()
    assert {"created_at", "updated_at", "geom"} <= set(tables["port"])
    assert tables["port"]["geom"] is True
    assert tables["port"]["created_at"] is False
    assert "password_change_required" in tables["app_user"]


def test_geometry_type_renders_postgis_spec():
    assert check_models.Base.metadata.tables["port"].c.geom.type.get_col_spec() == (
        "geometry(Point,4326)"
    )


def test_database_check_uses_current_url_not_cached_settings(monkeypatch):
    get_settings.cache_clear()
    try:
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user@old.example/old")
        get_settings()
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user@new.example/new")
        create_engine = MagicMock(return_value=MagicMock())
        monkeypatch.setattr(sa, "create_engine", create_engine)
        assert check_models.db_schema() == ({}, {})
        assert create_engine.call_args.args[0] == "postgresql+psycopg://user@new.example/new"
    finally:
        get_settings.cache_clear()
