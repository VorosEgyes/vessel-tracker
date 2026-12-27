import json
import os
import subprocess
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def role_runner(tmp_path):
    env_file = tmp_path / "env"
    log = tmp_path / "psql.json"
    stdin_log = tmp_path / "psql.sql"
    psql = tmp_path / "psql"
    psql.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        'open(os.environ["PSQL_LOG"], "w").write(json.dumps(sys.argv[1:]))\n'
        'open(os.environ["PSQL_STDIN_LOG"], "w").write(sys.stdin.read())\n'
        'print("credential leak from psql", file=sys.stderr)\n'
        'sys.exit(int(os.environ.get("PSQL_FAIL", "0")))\n'
    )
    psql.chmod(0o755)

    def run(url, *, fail=False, extra=""):
        env_file.write_text((f"DATABASE_URL={url}\n" if url else "") + extra)
        result = subprocess.run(
            ["bash", str(ROOT / "infra/create-login-roles.sh")],
            env=os.environ
            | {
                "DUNA_ENV_FILE": str(env_file),
                "PSQL_BIN": str(psql),
                "PSQL_LOG": str(log),
                "PSQL_STDIN_LOG": str(stdin_log),
                "PSQL_FAIL": str(int(fail)),
            },
            capture_output=True,
            text=True,
            check=False,
        )
        args = json.loads(log.read_text()) if log.exists() else None
        sql = stdin_log.read_text() if stdin_log.exists() else ""
        return result, args, sql

    return run


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://%C3%A1r%76%40%3A+user:p%C3%A1%2f%40%25%3a+%20word@host/db",
        "postgresql://user%0A:pass%0A@host/db",
        "postgresql://user:pass:with/slash@host/db",
    ],
)
def test_credentials_match_sqlalchemy(role_runner, url):
    result, args, _ = role_runner(url)
    parsed = make_url(url)
    assert result.returncode == 0, result.stderr
    assert f"duna_login={parsed.username}" in args
    assert f"duna_password={parsed.password}" in args
    assert "duna_role=public_api" in args
    assert "duna_inherit=INHERIT" in args
    assert parsed.username not in result.stdout
    assert parsed.password not in result.stdout
    assert "credential leak" not in result.stderr


@pytest.mark.parametrize("quote", ["'", '"'])
def test_quoted_environment_url(role_runner, quote):
    result, args, _ = role_runner(f"{quote}postgresql://user:pass%40word@host/db{quote}")
    assert result.returncode == 0
    assert "duna_login=user" in args
    assert "duna_password=pass@word" in args


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://host/db",
        "postgresql://user@host/db",
        "postgresql://user:@host/db",
        "postgresql://:secret@host/db",
        "postgresql://user%00:secret@host/db",
        "postgresql://user:secret%00@host/db",
        "postgresql://%ZZuser:secret@host/db",
        "postgresql://user:secret%2G@host/db",
        "postgresql://user:secret%ff@host/db",
    ],
)
def test_missing_or_unusable_credentials_fail_without_psql(role_runner, url):
    result, args, _ = role_runner(url)
    assert result.returncode != 0
    assert args is None
    assert url not in result.stdout + result.stderr
    assert "secret" not in result.stdout + result.stderr


def test_psql_error_does_not_expose_credentials(role_runner):
    result, args, _ = role_runner("postgresql://hiddenuser:hiddenpass@host/db", fail=True)
    assert args is not None
    assert result.returncode != 0
    assert "HIBA" in result.stdout
    assert "hiddenuser" not in result.stdout + result.stderr
    assert "hiddenpass" not in result.stdout + result.stderr
    assert "credential leak" not in result.stdout + result.stderr


def test_the_roles_get_the_safe_error_verbosity(role_runner):
    """**A `log_error_verbosity` a PostgreSQL alapertelmezettje `default`**
    -> **a bejelentkezes-kapcsolat ellenorzese (`editor_login.py`)
    ELUTASITJA** -> **a bejelentkezes 503 lenne a stagingen es a
    productionben** -> **a LOGIN szerep szinten kell beallitani**
    (a teszt fixture-ok igy csinaljak).
    """
    result, _args, sql = role_runner("postgresql://user:pass@host/db")
    assert result.returncode == 0, result.stderr
    assert "ALTER ROLE %I SET log_error_verbosity = %L" in sql
    assert "'terse'" in sql


def test_the_watchdog_login_role_inherits_the_read_only_grants(role_runner):
    """**A watchdog kozvetlenul a LOGIN szereppel kapcsolodik** (nem
    `SET LOCAL ROLE`-lal) -> **a LOGIN szerepnek `INHERIT` kell** ->
    **különben a `vt_watchdog_reader` SELECT jogai nem érvényesülnek**
    (a NAS-on `permission denied for table job_run`).
    """
    result, args, sql = role_runner(
        None,
        extra="WATCHDOG_DATABASE_URL=postgresql://duna_watchdog:ro@host/db\n",
    )
    assert result.returncode == 0, result.stderr
    assert "duna_login=duna_watchdog" in args
    assert "duna_password=ro" in args
    assert "duna_role=vt_watchdog_reader" in args
    assert "duna_inherit=INHERIT" in args
    assert "ro" not in result.stdout
    # **A PostgreSQL 16+ tagsagi opcio**: a puszta `GRANT` a tagsagot a
    # LOGIN szerep akkori `rolinherit` ertekebe allitja -> a kesobbi
    # `ALTER ROLE ... INHERIT` a meglevo tagsagot nem irja at ->
    # a `WITH INHERIT TRUE/FALSE` a tagsagot is a MAPPING szerint allitja.
    assert "GRANT %I TO %I WITH INHERIT %s, SET TRUE" in sql
    assert "CASE WHEN i = 'INHERIT' THEN 'TRUE' ELSE 'FALSE' END" in sql
