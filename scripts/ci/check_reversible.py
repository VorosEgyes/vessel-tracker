#!/usr/bin/env python3
"""A migráció visszafordíthatóságának ellenőrzése (a `07` §8.1 8. lépése).

**A ciklus:**
1. a `just db-migrate` → a séma létrejön;
2. a `just db-migrate-down` → a séma eldobódik (csak az
   `alembic_version` marad);
3. a `just db-migrate` újra → a séma újraépül.

**Az ellenőrzés:** a ciklus előtti állapot (`database_state`: táblák,
nézetek, szekvenciák, szerepkörök, extensionök, sémák) a
visszafordítás után az `alembic_version` táblán kívül **azonos** kell
legyen, az újraépítés után pedig **teljesen azonos** a migráció utáni
állapottal → a migráció determinisztikus és nem hagy hátra
szerepköröket/extensionöket.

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

_STATE_QUERIES = {
    "tables": (
        "SELECT table_name::text FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
    ),
    "views": (
        "SELECT table_name::text FROM information_schema.views WHERE table_schema = 'public'"
    ),
    "sequences": (
        "SELECT sequence_name::text FROM information_schema.sequences "
        "WHERE sequence_schema = 'public'"
    ),
    "roles": "SELECT rolname::text FROM pg_roles WHERE rolname NOT LIKE 'pg\\_%'",
    "extensions": "SELECT extname::text FROM pg_extension",
    "schemas": (
        "SELECT nspname::text FROM pg_namespace "
        "WHERE nspname NOT LIKE 'pg\\_%' AND nspname <> 'information_schema'"
    ),
}


def database_state(engine: Engine) -> dict[str, list[str]]:
    """A migrációs ciklus összehasonlítható állapotlenyomata."""
    with engine.connect() as conn:
        return {
            name: sorted(str(row) for row in conn.scalars(sa.text(query)) if row is not None)
            for name, query in _STATE_QUERIES.items()
        }


def state_difference(expected: dict[str, list[str]], actual: dict[str, list[str]]) -> str | None:
    """Az eltérő állapotrészek leírása (`None`, ha azonos)."""
    parts: list[str] = []
    for key in sorted(set(expected) | set(actual)):
        wanted = expected.get(key, [])
        found = actual.get(key, [])
        if wanted != found:
            parts.append(f"{key}: elvárt {wanted}, tényleges {found}")
    return "; ".join(parts) if parts else None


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
    """Run the destructive migration cycle and compare schema states.

    **A kiinduló állapot a bázis** -> előtte mindig `db-migrate-down`
    fut (a már migrált DB-n is) -> a `db-migrate` utáni állapot a
    referencia, a downgrade után a bázis + `alembic_version`, az
    újramigráció után pedig a migráció utáni állapot.
    """

    print("--- 0. a `just db-migrate-down` (a kiinduló bázis) ---")
    run_just("db-migrate-down")
    initial = database_state(engine)
    print(f"    a kiinduló táblák száma: {len(initial['tables'])}")

    print("--- 1. a `just db-migrate` (a séma létrejön) ---")
    run_just("db-migrate")
    before = database_state(engine)
    print(f"    a táblák száma: {len(before['tables'])}")
    if len(before["tables"]) < 2:
        print(f"HIBA: a séma nem jött létre (csak {len(before['tables'])} tábla)")
        return 1

    print("--- 2. a `just db-migrate-down` (a séma eldobódik) ---")
    run_just("db-migrate-down")
    after_down = database_state(engine)
    print(f"    a táblák száma: {len(after_down['tables'])}")
    expected_down = {key: list(values) for key, values in initial.items()}
    expected_down["tables"] = sorted(set(initial["tables"]) | {"alembic_version"})
    difference = state_difference(expected_down, after_down)
    if difference is not None:
        print(f"HIBA: a visszafordítás után eltér az állapot: {difference}")
        return 1

    print("--- 3. a `just db-migrate` újra (a séma újraépül) ---")
    run_just("db-migrate")
    after_up = database_state(engine)
    print(f"    a táblák száma: {len(after_up['tables'])}")
    difference = state_difference(before, after_up)
    if difference is not None:
        print(f"HIBA: a séma nem azonos: {difference}")
        return 1

    print(
        f"OK: a migráció visszafordítható "
        f"({len(before['tables'])} tábla -> {len(after_down['tables'])} -> "
        f"{len(after_up['tables'])})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
