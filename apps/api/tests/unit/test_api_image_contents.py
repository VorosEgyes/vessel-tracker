"""A runtime image tartalmának ellenorzese (a deploy a kontenerben migrál).

**Az ELSO MIGRACIO (`0001`) a `psql` subprocessszel futtatja a semat**
(a `psycopg` a simple query protokollban nem engedi a tobbos
statementes SQL-t) -> **a `psql`-t a `PGPGBIN`-bol, a PATH-bol vagy a
venv `pgserver` peldanyabol keresi** -> **a `pgserver` csak a DEV
fuggosege** -> **a runtime image-ben nincs** ->
**a deploy migracios lepese a kontenerben elbukna** ("a psql nem
talalhato") -> **a Debian `postgresql-client` csomag kell a
runtime image-be**.

**A 2026-12-02-i NAS-telepitesen derult ki:** a deploy a migracioig
jutott, de a `0001` a kontenerben nem talalta a `psql`-t -> **a CI
nem futtat migraciot a kontenerben** -> **a hiba csak a valodi
telepitesen latta**.
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[4]


def test_the_api_image_has_the_postgres_client():
    """**A runtime image-be kell a `postgresql-client`** -> **a
    migracio a kontenerben futtathato** -> **a deploy mukodik**.
    """
    dockerfile = (ROOT / "apps/api/Dockerfile").read_text()
    runtime = dockerfile.split("\nFROM python:3.14-slim\n", 1)
    assert len(runtime) == 2, "a runtime stage nem lathato a Dockerfile-ban"
    assert "postgresql-client" in runtime[1], (
        "a runtime image-be kell a postgresql-client (a migracio a psql-t a PATH-bol keresi)"
    )


def test_the_api_command_keeps_the_socket_peer_as_the_client_address():
    """**A `--no-proxy-headers`** -> **a bejelentkezési limit és a
    proxykezelés a socket peert látja** (a `uvicorn` ne írja át a
    `X-Forwarded-For` alapján a kliens címet).
    """
    dockerfile = (ROOT / "apps/api/Dockerfile").read_text()
    cmd_line = next(line for line in dockerfile.splitlines() if line.startswith("CMD "))
    assert "--no-proxy-headers" in cmd_line


def test_the_migration_uses_the_psql_subprocess():
    """**A `0001` a psql-t keresi** -> **a PATH-bol, a PGPGBIN-bol vagy a
    pgserverből** -> **a `pgserver` a venvben a DEV fuggosege**.
    """
    migration = (ROOT / "db/migrations/versions/20241124_0001_initial_schema.py").read_text()
    assert "a psql nem talalhato" in migration
    assert "PGPGBIN" in migration
