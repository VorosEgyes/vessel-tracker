#!/usr/bin/env python3
"""A `models-check` futtatása egy ideiglenes `pgserver`-rel.

A `just models-check` a valós DB-ből olvas → **a CI-ben a PostgreSQL
service-re mutat** → **lokálisan nincs service** -> **a `pgserver`
indít egy ideiglenes PostgreSQL-t** (a `scripts/ci/run_integration.py`
mintája) -> **a migráció fut** -> **a `check_models.py` ellenőriz**.

Hasznalat:
    python scripts/ci/run_models_check.py
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _start_pgserver() -> str:
    """Egy ideiglenes PostgreSQL a `pgserver`-rel -> a `DATABASE_URL`."""
    import tempfile

    import pgserver

    pgdata = pathlib.Path(tempfile.mkdtemp(prefix="vt-models-pgdata-"))
    server = pgserver.get_server(str(pgdata), cleanup_mode="delete")
    url = server.get_uri()
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    return url


def _run_migrations() -> None:
    """A migráció futtatása a `DATABASE_URL`-en."""
    import alembic.command
    import alembic.config

    ini = REPO_ROOT / "alembic.ini"
    config = alembic.config.Config(str(ini))
    cwd = pathlib.Path.cwd()
    try:
        os.chdir(ini.parent)
        alembic.command.upgrade(config, "head")
    finally:
        os.chdir(cwd)


def main() -> int:
    if not os.environ.get("DATABASE_URL"):
        url = _start_pgserver()
        os.environ["DATABASE_URL"] = url
        print(f"a ideiglenes PostgreSQL: {url.split('@')[-1]}")
        _run_migrations()

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "ci" / "check_models.py")],
        cwd=str(REPO_ROOT),
    )
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
