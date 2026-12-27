#!/usr/bin/env python3
"""Az integrációs tesztek futtatása a valódi PostgreSQL-lel.

**A `DATABASE_URL` nélkül a `pgserver` indít egy ideiglenes
PostgreSQL-t** -> **a 70%-os alkalmazasreteg-coverage-kapu is merhető**
(a 08 §8.1). Indítási vagy migrációs hiba esetén a futás sikertelen.

**A `pgserver` a dev-függőségek között van** (a `just setup` ->
`uv sync --extra dev`) -> **a `just ddl-validate` is ezt hasalja**
(a `db/tools/validate_ddl.py`).

**A `DATABASE_URL` MEGADVA** (a CI-ben a PostgreSQL service) ->
**azt hasznaljuk** -> **a service-en fut az is** (a CI-ben nincs
pgserver, de a service megvan).

**Az integrációs tesztek a `skipif` miatt kihagyjak magukat**, ha
nincs DB -> **de itt MINDIG van DB** -> **a gate mindig ervenyes.**

Hasznalat:
    uv run python scripts/ci/run_integration.py <pytest-argumentumok...>
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys


def _start_pgserver() -> str:
    """Egy ideiglenes PostgreSQL a `pgserver`-rel -> **a
    `DATABASE_URL`**.

    A `pgdata` egy ideiglenes könyvtárban van; a pgserver kilépéskor
    leállítja a szervert és eltávolítja ezt a könyvtárat.
    """
    import tempfile

    import pgserver

    pgdata = pathlib.Path(tempfile.mkdtemp(prefix="vt-pgdata-"))
    server = pgserver.get_server(str(pgdata), cleanup_mode="delete")

    # **a socket konyvtara** -> **a `postgresql+asyncpg://user@/db?host=...`
    url = server.get_uri()
    # **a `pgserver` a `postgresql://` formatumot adja** -> **a
    # `+asyncpg` driver kell** (a `duna/db/session.py` azt hasznalja)
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    return url


def _run_migrations() -> None:
    """**A migráció futtatása** a `DATABASE_URL`-en.

    **A `pgserver` egy ÜRES DB** -> **a teszteknek kell a séma** ->
    **az Alembic `upgrade head`** (a `db/migrations/`) -> **a `just
    db-migrate` ugyanezt csinalja** (a `07` §8.1).

    **A `DATABASE_URL` a `postgresql+asyncpg://` formaban van** -> **a
    `db/migrations/env.py` atalakitja `+psycopg`-ra** -> **a migracio
    a `psql`-lel fut** (a `env.py` a `PGHOST`/`PGPORT` env-et allitja
    be) -> **a `pgserver` socketen elerheto** -> **mukodik.**
    """
    import alembic.command
    import alembic.config

    ini = pathlib.Path(__file__).resolve().parents[2] / "alembic.ini"
    config = alembic.config.Config(str(ini))
    # **a `script_location`-t a `alembic.ini` tartalmazza** (a repo
    # gyokereben van) -> **a `chdir` a repo gyokere**
    cwd = pathlib.Path.cwd()
    try:
        os.chdir(ini.parent)
        alembic.command.upgrade(config, "head")
    finally:
        os.chdir(cwd)


def main() -> int:
    """A `pytest` futtatása a DB-vel.

    **Az ideiglenes `DATABASE_URL` a futás után visszaáll** (a
    `check_models` mintája) -> **a hívó folyamat környezete nem
    változik meg** -> **a később futó tesztek nem látják a pgserver
    URL-jét**.
    """
    original_url = os.environ.get("DATABASE_URL")
    try:
        if not original_url:
            url = _start_pgserver()
            os.environ["DATABASE_URL"] = url
            print(f"a ideiglenes PostgreSQL: {url.split('@')[-1]}")
            _run_migrations()

        proc = subprocess.run([sys.executable, "-m", "pytest", *sys.argv[1:]])
        return proc.returncode
    finally:
        if original_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = original_url


if __name__ == "__main__":
    raise SystemExit(main())
