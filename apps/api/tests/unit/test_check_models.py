from unittest.mock import MagicMock

import pytest
import sqlalchemy as sa
from scripts.ci import check_models, run_integration

from duna.config import get_settings


def _configure_database(monkeypatch, *, relations, primary_keys=None, kinds=None):
    monkeypatch.setenv("DATABASE_URL", "configured-url")
    monkeypatch.setattr(
        run_integration, "_start_pgserver", lambda: pytest.fail("unexpected temporary database")
    )
    monkeypatch.setattr(
        check_models,
        "db_schema",
        lambda: (
            relations,
            primary_keys if primary_keys is not None else {"vessel": {"id"}},
            kinds if kinds is not None else {"vessel": "r"},
        ),
    )


def test_missing_database_uses_migrated_temporary_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    calls = []
    monkeypatch.setattr(run_integration, "_start_pgserver", lambda: "temporary-url")
    monkeypatch.setattr(run_integration, "_run_migrations", lambda: calls.append("migrated"))

    def database_schema():
        assert check_models.os.environ["DATABASE_URL"] == "temporary-url"
        return ({"vessel": {"id": ("bigint", True)}}, {"vessel": {"id"}}, {"vessel": "r"})

    monkeypatch.setattr(check_models, "db_schema", database_schema)
    monkeypatch.setattr(check_models, "model_tables", lambda: {"vessel": {"id": ("bigint", False)}})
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
    _configure_database(monkeypatch, relations={"vessel": {"id": ("bigint", True)}})
    monkeypatch.setattr(
        check_models, "model_tables", lambda: {"vessel": {"missing": ("bigint", False)}}
    )
    monkeypatch.setattr(check_models, "model_primary_keys", lambda: {"vessel": {"id"}})
    assert check_models.main() == 1


def test_primary_key_drift_fails(monkeypatch, capsys):
    _configure_database(
        monkeypatch,
        relations={
            "vessel_ownership": {"vessel_id": ("bigint", True), "operator_id": ("bigint", True)}
        },
        primary_keys={"vessel_ownership": {"vessel_id", "valid_from"}},
        kinds={"vessel_ownership": "r"},
    )
    monkeypatch.setattr(
        check_models,
        "model_tables",
        lambda: {
            "vessel_ownership": {
                "vessel_id": ("bigint", False),
                "operator_id": ("bigint", False),
            }
        },
    )
    monkeypatch.setattr(
        check_models,
        "model_primary_keys",
        lambda: {"vessel_ownership": {"vessel_id", "operator_id"}},
    )
    assert check_models.main() == 1
    assert "vessel_ownership elsődleges kulcsa eltér" in capsys.readouterr().out


def test_model_only_column_is_reported_in_the_model_direction(monkeypatch, capsys):
    _configure_database(monkeypatch, relations={"vessel": {"id": ("bigint", True)}})
    monkeypatch.setattr(
        check_models,
        "model_tables",
        lambda: {
            "vessel": {
                "id": ("bigint", False),
                "country_name": ("text", True),
            }
        },
    )
    monkeypatch.setattr(check_models, "model_primary_keys", lambda: {"vessel": {"id"}})
    assert check_models.main() == 1
    output = capsys.readouterr().out
    assert "a vessel modell oszlopa nincs a DB-ben: country_name" in output


def test_database_only_column_is_reported_in_the_database_direction(monkeypatch, capsys):
    _configure_database(
        monkeypatch,
        relations={
            "vessel": {
                "id": ("bigint", True),
                "last_geom": ("text", True),
            }
        },
    )
    monkeypatch.setattr(check_models, "model_tables", lambda: {"vessel": {"id": ("bigint", False)}})
    monkeypatch.setattr(check_models, "model_primary_keys", lambda: {"vessel": {"id"}})
    assert check_models.main() == 1
    assert "a vessel DB oszlopa nincs a modellben: last_geom" in capsys.readouterr().out


def test_type_drift_fails(monkeypatch, capsys):
    _configure_database(
        monkeypatch,
        relations={"vessel": {"id": ("bigint", True), "last_river_km": ("numeric(8,2)", True)}},
    )
    monkeypatch.setattr(
        check_models,
        "model_tables",
        lambda: {
            "vessel": {
                "id": ("bigint", False),
                "last_river_km": ("numeric(8,3)", True),
            }
        },
    )
    monkeypatch.setattr(check_models, "model_primary_keys", lambda: {"vessel": {"id"}})
    assert check_models.main() == 1
    assert "a vessel.last_river_km típusa eltér" in capsys.readouterr().out


def test_nullability_drift_fails(monkeypatch, capsys):
    _configure_database(
        monkeypatch,
        relations={"vessel": {"id": ("bigint", True), "slug": ("text", True)}},
    )
    monkeypatch.setattr(
        check_models,
        "model_tables",
        lambda: {"vessel": {"id": ("bigint", False), "slug": ("text", True)}},
    )
    monkeypatch.setattr(check_models, "model_primary_keys", lambda: {"vessel": {"id"}})
    assert check_models.main() == 1
    assert "a vessel.slug nullabilitása eltér" in capsys.readouterr().out


def test_type_normalization_accepts_equivalent_postgres_spellings():
    assert check_models.normalize_type("CHAR(2)") == check_models.normalize_type("character(2)")
    assert check_models.normalize_type("NUMERIC(8, 3)") == "numeric(8,3)"
    assert check_models.normalize_type("VARCHAR") == "text"
    assert check_models.normalize_type("character varying(16)") == "varchar(16)"
    assert check_models.normalize_type("TIMESTAMP WITH TIME ZONE") == "timestamp with time zone"


def test_geometry_type_matches_text_on_a_database_without_postgis():
    assert check_models._types_match("geometry(point,4326)", "text")
    assert check_models._types_match("geometry(point,4326)", "geometry(point,4326)")
    assert not check_models._types_match("geometry(point,4326)", "geometry(point,3857)")
    assert not check_models._types_match("text", "geometry(point,4326)")


def test_view_columns_are_checked_without_nullability_and_primary_key(monkeypatch, capsys):
    _configure_database(
        monkeypatch,
        relations={
            "vessel_last_position": {
                "vessel_id": ("bigint", False),
                "river_km": ("numeric(8,3)", False),
            }
        },
        primary_keys={},
        kinds={"vessel_last_position": "v"},
    )
    monkeypatch.setattr(
        check_models,
        "model_tables",
        lambda: {
            "vessel_last_position": {
                "vessel_id": ("bigint", False),
                "river_km": ("numeric(8,2)", False),
                "geom": ("geometry(point,4326)", True),
            }
        },
    )
    monkeypatch.setattr(
        check_models, "model_primary_keys", lambda: {"vessel_last_position": {"vessel_id"}}
    )
    assert check_models.main() == 1
    output = capsys.readouterr().out
    assert "a vessel_last_position.river_km típusa eltér" in output
    assert "a vessel_last_position modell oszlopa nincs a DB-ben: geom" in output
    # a nézeteken nincs nullabilitás- és PK-ellenőrzés (a DB attnotnull hamis,
    # a pk kulcsot a nézet nem hordozza)
    assert "nullabilitása eltér" not in output
    assert "elsődleges kulcsa eltér" not in output


def test_database_only_tables_are_not_errors(monkeypatch, capsys):
    _configure_database(
        monkeypatch,
        relations={
            "vessel": {"id": ("bigint", True)},
            "audit_log": {"id": ("bigint", True)},
            "vessel_verification": {
                "vessel_id": ("bigint", False),
                "is_stale": ("boolean", False),
            },
        },
        primary_keys={"vessel": {"id"}, "audit_log": {"id"}},
        kinds={"vessel": "r", "audit_log": "r", "vessel_verification": "v"},
    )
    monkeypatch.setattr(
        check_models,
        "model_tables",
        lambda: {
            "vessel": {"id": ("bigint", False)},
            "vessel_verification": {
                "vessel_id": ("bigint", False),
                "is_stale": ("boolean", True),
            },
        },
    )
    monkeypatch.setattr(
        check_models,
        "model_primary_keys",
        lambda: {"vessel": {"id"}, "vessel_verification": {"vessel_id"}},
    )
    assert check_models.main() == 0
    output = capsys.readouterr().out
    assert "1 tabla, 1 nezet" in output
    assert "1 DB-only relacio" in output


def test_model_primary_keys_are_compared_by_column_set():
    primary_keys = check_models.model_primary_keys()
    assert primary_keys["vessel_ownership"] == {"vessel_id", "valid_from"}
    assert primary_keys["vessel_i18n"] == {"vessel_id", "lang"}


def test_model_columns_include_types_and_nullability():
    tables = check_models.model_tables()
    assert tables["port"]["geom"] == ("geometry(point,4326)", True)
    assert tables["port"]["created_at"] == ("timestamp with time zone", False)
    assert "password_change_required" in tables["app_user"]


def test_models_include_the_view_columns():
    tables = check_models.model_tables()
    assert tables["vessel_last_position"]["river_km"] == ("numeric(8,3)", True)
    assert tables["vessel_last_position"]["geom"] == ("geometry(point,4326)", True)
    assert tables["vessel_last_position"]["shoreline_km"] == ("numeric", True)
    assert tables["vessel_last_position"]["age"] == ("interval", True)
    assert tables["vessel"]["last_geom"] == ("geometry(point,4326)", True)
    assert tables["vessel"]["last_river_km"] == ("numeric(8,3)", True)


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
        assert check_models.db_schema() == ({}, {}, {})
        assert create_engine.call_args.args[0] == "postgresql+psycopg://user@new.example/new"
    finally:
        get_settings.cache_clear()
