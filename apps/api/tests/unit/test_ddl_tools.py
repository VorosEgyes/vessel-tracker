"""A DDL-eszközök (gen_ddl, validate_ddl) blokk-kivonásának és GIS-ellenőrzésének tesztjei."""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, REPO / relative)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen_ddl = _load("gen_ddl", "db/tools/gen_ddl.py")
validate_ddl = _load("validate_ddl", "db/tools/validate_ddl.py")


def test_real_source_has_the_expected_number_of_sql_blocks():
    md = gen_ddl.DEFAULT_PLAN.read_text(encoding="utf-8")
    assert len(gen_ddl.extract_blocks(md)) == gen_ddl.SQL_BLOCK_COUNT == 44
    assert len(validate_ddl.extract_blocks(md)) == validate_ddl.SQL_BLOCK_COUNT == 44
    assert gen_ddl.extract_ddl(md) == validate_ddl.extract_ddl(md)


def test_block_regex_accepts_case_whitespace_and_crlf(tmp_path):
    block = "```SQL  \r\nSELECT 1;\r\n```\r\n"
    md = "".join(block for _ in range(gen_ddl.SQL_BLOCK_COUNT))
    assert gen_ddl.extract_blocks(md) == ["SELECT 1;\r\n"] * gen_ddl.SQL_BLOCK_COUNT
    assert validate_ddl.extract_blocks(md) == ["SELECT 1;\r\n"] * validate_ddl.SQL_BLOCK_COUNT
    # elírt címke: nem számít sql blokknak
    assert gen_ddl.SQL_BLOCK_RE.findall("```sqll\nSELECT 1;\n```\n") == []


def test_missing_or_misspelled_block_is_an_error():
    with pytest.raises(SystemExit) as gen_error:
        gen_ddl.extract_blocks("```sql\nSELECT 1;\n```\n")
    assert gen_error.value.code is not None
    with pytest.raises(SystemExit) as validator_error:
        validate_ddl.extract_blocks("```sqll\nSELECT 1;\n```\n")
    assert validator_error.value.code == 2


def test_generated_ddl_equals_the_checked_in_file():
    assert gen_ddl.build(gen_ddl.DEFAULT_PLAN) == gen_ddl.DEFAULT_OUT.read_text(encoding="utf-8")


def test_check_and_stdout_are_mutually_exclusive(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["gen_ddl.py", "--check", "--stdout"])
    with pytest.raises(SystemExit) as error:
        gen_ddl.main()
    assert error.value.code == 2


def test_expected_gis_objects_from_the_real_source():
    md = validate_ddl.PLAN.read_text(encoding="utf-8")
    ddl = validate_ddl.extract_ddl(md)
    geoms = validate_ddl.expected_geometry_columns(ddl)
    assert len(geoms) == 10
    assert geoms[("vessel", "last_geom")] == "geometry(point,4326)"
    assert geoms[("basin", "geo_extent")] == "geometry(polygon,4326)"
    gist = validate_ddl.expected_indexes(ddl, "GIST")
    assert len(gist) == 7
    assert gist["port_geom_gix"][0] == "port"
    gin = validate_ddl.expected_indexes(ddl, "GIN")
    assert len(gin) == 7
    assert gin["vessel_sort_name_trgm"][1] == "sort_name gin_trgm_ops"
    assert validate_ddl.expected_views(ddl) == {
        "vessel_data_origin_conflicts",
        "vessel_data_origin_current",
        "vessel_last_position",
        "vessel_verification",
    }


def test_from_migrations_database_url_forms():
    env = {"DATABASE_URL": "postgresql+asyncpg://user:pw@/db?host=%2Ftmp%2Fpg&port=5433"}
    assert validate_ddl._apply_database_url_to_env(env) is True
    assert env["PGHOST"] == "/tmp/pg"
    assert env["PGPORT"] == "5433"
    assert env["PGUSER"] == "user"
    assert env["PGPASSWORD"] == "pw"
    assert env["PGDATABASE"] == "db"

    env = {"DATABASE_URL": "postgresql+psycopg://postgres@localhost:5434/test"}
    assert validate_ddl._apply_database_url_to_env(env) is True
    assert env["PGHOST"] == "localhost"
    assert env["PGPORT"] == "5434"

    assert validate_ddl._apply_database_url_to_env({}) is False


def test_from_migrations_requires_postgis(monkeypatch, capsys):
    monkeypatch.setattr(validate_ddl, "run_psql_url", lambda sql: "0\n")
    assert validate_ddl.run_from_migrations(validate_ddl.PLAN) == 2
    assert "PostGIS" in capsys.readouterr().out


def _fake_migrated_database(monkeypatch):
    md = validate_ddl.PLAN.read_text(encoding="utf-8")
    ddl = validate_ddl.extract_ddl(md)
    geoms = validate_ddl.expected_geometry_columns(ddl)
    gist = validate_ddl.expected_indexes(ddl, "GIST")
    gin = validate_ddl.expected_indexes(ddl, "GIN")
    views = validate_ddl.expected_views(ddl)

    def run(sql: str) -> str:
        if "pg_extension" in sql:
            return "1\n"
        if "postgis_typmod_srid" in sql:
            return "".join(
                f"{table}|{column}|{type_name}|4326\n"
                for (table, column), type_name in geoms.items()
            )
        if "pg_get_indexdef" in sql:
            lines = []
            for name, (table, expression, _method) in gist.items():
                lines.append(
                    f"{name}|gist|create index {name} on public.{table} using gist ({expression})\n"
                )
            for name, (table, expression, _method) in gin.items():
                lines.append(
                    f"{name}|gin|create index {name} on public.{table} using gin ({expression})\n"
                )
            return "".join(lines)
        if "information_schema.views" in sql:
            return "".join(f"{view}\n" for view in views)
        raise AssertionError(f"unexpected query: {sql}")

    monkeypatch.setattr(validate_ddl, "run_psql_url", run)


def test_from_migrations_accepts_a_consistent_database(monkeypatch, capsys):
    _fake_migrated_database(monkeypatch)
    assert validate_ddl.run_from_migrations(validate_ddl.PLAN) == 0
    output = capsys.readouterr().out
    assert "OK: a migralt DB GIS-reszei egyeznek a forrassal" in output
    assert "10 geometria-oszlop, 7 GIST index, 7 GIN index, 4 nezet" in output


def test_from_migrations_reports_a_missing_geometry_column(monkeypatch, capsys):
    _fake_migrated_database(monkeypatch)
    original = validate_ddl.run_psql_url

    def run(sql: str) -> str:
        result = original(sql)
        if "postgis_typmod_srid" in sql:
            return "\n".join(line for line in result.splitlines() if not line.startswith("vessel|"))
        return result

    monkeypatch.setattr(validate_ddl, "run_psql_url", run)
    assert validate_ddl.run_from_migrations(validate_ddl.PLAN) == 1
    assert "vessel.last_geom geometria-oszlop nincs a DB-ben" in capsys.readouterr().out
