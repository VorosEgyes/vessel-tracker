"""A compose fajlok postgres `command` argumentumanak ellenorzese.

**A POSTGRES GUC-OT CSAK A `-c <nev>=<ertek>` ALAKBAN FOGADJA** ->
**egy pozicios `restore_command=...` argumentum a SERVERT EL SEM
INDITANA** ("invalid argument") -> **a hiba csak a compose inditásakor
latja** -> **a CI nem inditja a compose-ot** -> **ez a teszt a
regressziot fogja meg** (a 2026-12-02-i NAS-telepitesen derult ki:
a `restore_command` `-c` nelkul volt -> **a postgres kontener
unhealthy**).
"""

from __future__ import annotations

import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[4]
COMPOSE_FILES = (
    ROOT / "infra/compose/local.yml",
    ROOT / "infra/compose/staging.yml",
    ROOT / "infra/compose/production.yml",
)


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda path: path.name)
def test_the_postgres_command_is_a_valid_argument_list(path):
    """**Minden GUC a `-c` UTAN jon** -> **a PostgreSQL argumentumai
    validak** -> **a szerver elindul**.
    """
    document = yaml.safe_load(path.read_text())
    command = document["services"]["postgres"].get("command")
    if command is None:
        # **a `local.yml` a custom command nelkul is elindul** ->
        # **a helyi probahoz nincs WAL** -> **nincs mit ellenorizni**.
        assert path.name == "local.yml"
        return
    assert command[0] == "postgres"
    index = 1
    settings: list[str] = []
    while index < len(command):
        argument = command[index]
        assert argument == "-c", (
            f"{path.name}: a postgres GUC-ok a '-c' flag után következnek, "
            f"de ez a '{argument}' nem az (a parancs: {command})"
        )
        index += 1
        assert index < len(command), f"{path.name}: a '-c' flag utan nincs ertek"
        settings.append(command[index])
        index += 1
    assert settings, f"{path.name}: a postgres commandnak van beallitasa kell"


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda path: path.name)
def test_the_archive_and_the_restore_command_are_set(path):
    """**A WAL archivum es a PITR** -> **a `09` §3** -> **a ket GUC
    a stagingen es a productionben is kell** (a `local.yml` a helyi
    probahoz nincs WAL).
    """
    document = yaml.safe_load(path.read_text())
    command = document["services"]["postgres"].get("command")
    if command is None:
        assert path.name == "local.yml"
        return
    # **a `postgres` utan a `-c` flagok es a GUC-ok valtakoznak** ->
    # **a GUC-ok a 2., 4., 6. ... helyen vannak**.
    settings = [command[index] for index in range(2, len(command), 2)]
    if path.name == "local.yml":
        return
    assert any(setting.startswith("archive_command=") for setting in settings)
    assert any(setting.startswith("restore_command=") for setting in settings)


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda path: path.name)
def test_the_cron_database_matches_the_database(path):
    """**A `pg_cron` a `cron.database_name`-ban megadott adatbazisban
    fut** (a default `postgres`) -> **a `CREATE EXTENSION pg_cron` csak
    abban az adatbazisban sikerul** -> **ha a GUC nem a `POSTGRES_DB`,
    a retenciós jobok (a `02` §12) SOSEM lesznek utemezve** ->
    **a DB korlatlanul hizik** (a `09` §10 Q6) ->
    **a GUC-nak a `POSTGRES_DB`-vel egyeznie kell**.
    """
    document = yaml.safe_load(path.read_text())
    postgres = document["services"]["postgres"]
    database = postgres["environment"]["POSTGRES_DB"]
    command = postgres.get("command")
    if command is None:
        # **a `local.yml` a custom image CMD-jet hasznalja** ->
        # **az image CMD-je tartalmazza a GUC-ot** (a
        # `test_the_image_cron_database` ellenorzi).
        return
    settings = [command[index] for index in range(2, len(command), 2)]
    assert f"cron.database_name={database}" in settings, (
        f"{path.name}: a cron.database_name-nak a POSTGRES_DB-nek kell "
        f"egyeznie ({database}); a beallitasok: {settings}"
    )


def test_the_image_cron_database_matches_the_database():
    """**A custom image CMD-je** -> **a `local.yml` a CMD-et hasznalja**
    -> **a GUC itt is a `duna` kell legyen**.
    """
    dockerfile = (ROOT / "infra/docker/postgres/Dockerfile").read_text()
    assert "cron.database_name=duna" in dockerfile


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda path: path.name)
def test_the_health_check_uses_the_tcp_socket(path):
    """**A postgres image a TEMPORARY SERVERT a socketen inditja**
    (`listen_addresses=''`) -> **a socketes `pg_isready` AZ
    INICIALIZALAS ALATT IS SIKERES** -> **a health check a DB kesz-e
    el** -> **a deploy a migraciot a DB INDULASA ELOTT futtatja** ->
    **"the database system is starting up"** -> **a TCP (`-h
    127.0.0.1`) csak a VEGSO szerveren mukodik**.
    """
    document = yaml.safe_load(path.read_text())
    healthcheck = document["services"]["postgres"]["healthcheck"]
    test = " ".join(healthcheck["test"])
    assert "pg_isready" in test
    assert "-h 127.0.0.1" in test, (
        f"{path.name}: a health check TCP-n kell szoljon, külonben az "
        f"inicializalas alatt is sikeres (a test: {test})"
    )
    assert healthcheck.get("start_period"), (
        f"{path.name}: a start_period nelkul az inicializalas alatti "
        f"hibak retry-nak szamitanak"
    )
