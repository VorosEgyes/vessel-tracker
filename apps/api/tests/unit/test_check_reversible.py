"""The destructive migration check must never run without explicit opt-in."""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/ci/check_reversible.py"
spec = importlib.util.spec_from_file_location("check_reversible", SCRIPT)
assert spec is not None and spec.loader is not None
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


@pytest.mark.parametrize(
    ("url", "opt_in"),
    [
        (None, None),
        ("postgresql://localhost/test", None),
        (None, "1"),
        ("postgresql://localhost/test", "true"),
    ],
)
def test_missing_opt_in_or_url_never_connects(
    monkeypatch: pytest.MonkeyPatch, url: str | None, opt_in: str | None
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", raising=False)
    if url is not None:
        monkeypatch.setenv("DATABASE_URL", url)
    if opt_in is not None:
        monkeypatch.setenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", opt_in)
    create_engine = MagicMock()
    monkeypatch.setattr(check.sa, "create_engine", create_engine)
    assert check.main() == 1
    create_engine.assert_not_called()


def test_socket_database_target_matches_migration_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+asyncpg://testuser@/isolated?host=%2Ftmp%2Fpg-socket"
    )
    monkeypatch.setenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", "1")
    engine = MagicMock()
    create_engine = MagicMock(return_value=engine)
    run = MagicMock(return_value=0)
    monkeypatch.setattr(check.sa, "create_engine", create_engine)
    monkeypatch.setattr(check, "check_reversible", run)

    assert check.main() == 0
    url = create_engine.call_args.args[0]
    assert url.drivername == "postgresql+psycopg"
    assert url.username == "testuser"
    assert url.database == "isolated"
    assert url.query["host"] == "/tmp/pg-socket"
    run.assert_called_once_with(engine)
    engine.dispose.assert_called_once()


def test_rejects_non_postgresql_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///test.db")
    monkeypatch.setenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", "1")
    monkeypatch.setattr(check, "check_reversible", MagicMock(side_effect=AssertionError))
    with pytest.raises(ValueError, match="PostgreSQL"):
        check.main()


def test_rejects_driver_marker_in_database_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user@localhost/replay+asyncpg")
    monkeypatch.setenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", "1")
    monkeypatch.setattr(check, "check_reversible", MagicMock(side_effect=AssertionError))
    with pytest.raises(ValueError, match="driverének cseréjekor"):
        check.main()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://localhost/first?dbname=second",
        "postgresql://localhost/first?host=one&host=two",
    ],
)
def test_rejects_query_overrides_before_migrating(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", "1")
    create_engine = MagicMock()
    monkeypatch.setattr(check.sa, "create_engine", create_engine)
    with pytest.raises(ValueError, match="query-paramétert"):
        check.main()
    create_engine.assert_not_called()


@pytest.mark.parametrize(
    "url",
    ["postgresql://localhost/test", "postgresql://user@localhost", "postgresql://user@/test"],
)
def test_rejects_ambiguous_connection_targets(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", "1")
    monkeypatch.setattr(check, "check_reversible", MagicMock(side_effect=AssertionError))
    with pytest.raises(ValueError, match="felhasználó, adatbázis és host"):
        check.main()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://user@authority/test?host=localhost:5433",
        "postgresql+psycopg://user@authority/test?host=one,two",
        "postgresql+psycopg://user@one,two/test",
    ],
)
def test_rejects_host_with_embedded_port_or_multiple_servers(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST", "1")
    monkeypatch.setattr(check, "check_reversible", MagicMock(side_effect=AssertionError))
    with pytest.raises(ValueError, match="egyetlen"):
        check.main()


def _state(
    tables: list[str] | None = None,
    **extra: list[str],
) -> dict[str, list[str]]:
    state = {
        "tables": tables if tables is not None else [],
        "views": [],
        "sequences": [],
        "roles": ["postgres"],
        "extensions": ["plpgsql", "postgis"],
        "schemas": ["ci_postgis", "public"],
    }
    state.update(extra)
    return state


def test_reversible_cycle_compares_full_database_state(monkeypatch: pytest.MonkeyPatch) -> None:
    run = MagicMock()
    monkeypatch.setattr(check, "run_just", run)
    initial = _state()
    upgraded = _state(tables=["alembic_version", "port", "vessel"])
    after_down = _state(tables=["alembic_version"])
    monkeypatch.setattr(
        check, "database_state", MagicMock(side_effect=[initial, upgraded, after_down, upgraded])
    )

    assert check.check_reversible(MagicMock()) == 0
    assert [call.args[0] for call in run.call_args_list] == [
        "db-migrate-down",
        "db-migrate",
        "db-migrate-down",
        "db-migrate",
    ]


@pytest.mark.parametrize(
    "leftover",
    [
        {"roles": ["postgres", "vt_vessel_editor"]},
        {"extensions": ["pg_trgm", "plpgsql", "postgis"]},
        {"views": ["vessel_live"]},
        {"sequences": ["vessel_id_seq"]},
        {"schemas": ["ci_postgis", "public", "vt_feedback_private"]},
        {"tables": ["alembic_version", "vessel"]},
    ],
)
def test_leftover_objects_fail_before_the_rebuild(
    monkeypatch: pytest.MonkeyPatch, leftover: dict[str, list[str]]
) -> None:
    run = MagicMock()
    monkeypatch.setattr(check, "run_just", run)
    initial = _state()
    upgraded = _state(tables=["alembic_version", "port", "vessel"])
    after_down = _state(tables=["alembic_version"])
    after_down.update(leftover)
    monkeypatch.setattr(
        check, "database_state", MagicMock(side_effect=[initial, upgraded, after_down])
    )

    assert check.check_reversible(MagicMock()) == 1
    assert [call.args[0] for call in run.call_args_list] == [
        "db-migrate-down",
        "db-migrate",
        "db-migrate-down",
    ]


def test_rebuild_must_match_the_migrated_state(monkeypatch: pytest.MonkeyPatch) -> None:
    run = MagicMock()
    monkeypatch.setattr(check, "run_just", run)
    initial = _state()
    upgraded = _state(tables=["alembic_version", "port", "vessel"])
    after_down = _state(tables=["alembic_version"])
    after_up = _state(tables=["alembic_version", "port"])
    monkeypatch.setattr(
        check, "database_state", MagicMock(side_effect=[initial, upgraded, after_down, after_up])
    )

    assert check.check_reversible(MagicMock()) == 1
    assert [call.args[0] for call in run.call_args_list] == [
        "db-migrate-down",
        "db-migrate",
        "db-migrate-down",
        "db-migrate",
    ]
