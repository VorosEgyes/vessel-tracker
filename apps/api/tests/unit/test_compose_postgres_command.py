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
