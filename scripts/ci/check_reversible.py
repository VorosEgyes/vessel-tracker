#!/usr/bin/env python3
"""A migráció visszafordíthatóságának ellenőrzése (a `07` §8.1 8. lépése).

**A ciklus:**
1. a `just db-migrate` → a séma létrejön;
2. a `just db-migrate-down` → a séma eldobódik (csak az
   `alembic_version` marad);
3. a `just db-migrate` újra → a séma újraépül.

**A `mmsi`/`mmsi` ellenőrzés:** a táblák száma a ciklus előtt és
után **azonos** kell lennie → **a migráció determinisztikus**.

Kizárólag eldobható adatbázison szabad futtatni: a `DATABASE_URL`
mellett a `VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST=1` kifejezett opt-in kell.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

import sqlalchemy as sa
from sqlalchemy.engine import Engine, make_url

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def table_count(engine: Engine) -> int:
    """Count base tables on the same connection target as the migration."""
    with engine.connect() as conn:
        return conn.scalar(
            sa.text(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema='public' AND table_type='BASE TABLE'"
            )
        )


def run_just(recipe: str) -> None:
    """A `just` recept futtatása (a `db-migrate` / a `db-migrate-down`)."""
    just = shutil.which("just") or "/opt/data/bin/just"
    result = subprocess.run(
        [just, recipe],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"a `just {recipe}` nem sikerult (exit {result.returncode}):\n"
            f"{result.stdout[-1500:]}\n{result.stderr[-1500:]}"
        )


def main() -> int:
    """A ciklus futtatása és az ellenőrzés."""
    url = os.environ.get("DATABASE_URL")
    if not url or os.environ.get("VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST") != "1":
        print(
            "HIBA: a migrációs teszt törli a sémát; eldobható DATABASE_URL és "
            "VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST=1 szükséges",
            file=sys.stderr,
        )
        return 1

    database_url = make_url(url)
    if database_url.get_backend_name() != "postgresql":
        raise ValueError("A migrációs teszthez PostgreSQL DATABASE_URL szükséges")
    migration_url = make_url(url.replace("+asyncpg", "+psycopg"))
    if migration_url.set(drivername=database_url.drivername) != database_url:
        raise ValueError("A DATABASE_URL módosulna a migráció driverének cseréjekor")
    if set(database_url.query) - {"host", "port"} or any(
        isinstance(value, tuple) for value in database_url.query.values()
    ):
        raise ValueError("A migrációs teszt URL-je csak host és port query-paramétert támogathat")
    if (
        not database_url.username
        or not database_url.database
        or not (database_url.query.get("host") or database_url.host)
    ):
        raise ValueError("A migrációs teszt URL-jében felhasználó, adatbázis és host szükséges")
    query_host = database_url.query.get("host")
    if (query_host is not None and (":" in query_host or "," in query_host)) or (
        database_url.host and "," in database_url.host
    ):
        raise ValueError("A migrációs teszthez egyetlen, külön port nélküli host szükséges")
    engine = sa.create_engine(database_url.set(drivername="postgresql+psycopg"))
    try:
        return check_reversible(engine)
    finally:
        engine.dispose()


def check_reversible(engine: Engine) -> int:
    """Run the destructive migration cycle and compare table counts."""

    print("--- 1. a `just db-migrate` (a séma létrejön) ---")
    run_just("db-migrate")
    before = table_count(engine)
    print(f"    a táblák száma: {before}")
    if before < 2:
        print(f"HIBA: a séma nem jött létre (csak {before} tábla)")
        return 1

    print("--- 2. a `just db-migrate-down` (a séma eldobódik) ---")
    run_just("db-migrate-down")
    after_down = table_count(engine)
    print(f"    a táblák száma: {after_down}")
    if after_down >= before:
        print(f"HIBA: a visszafordítás nem dobta el a sémát ({after_down} >= {before})")
        return 1

    print("--- 3. a `just db-migrate` újra (a séma újraépül) ---")
    run_just("db-migrate")
    after_up = table_count(engine)
    print(f"    a táblák száma: {after_up}")
    if after_up != before:
        print(f"HIBA: a séma nem azonos (előtte {before}, utána {after_up})")
        return 1

    print(f"OK: a migráció visszafordítható ({before} tábla -> {after_down} -> {after_up})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
