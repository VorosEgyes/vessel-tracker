"""A custom PostgreSQL image kornyezet-elokeszitese (a PUBLIC jogok).

**A kesz csomagok (a `postgis`, a `topology`, a `pg_cron`) a
telepitesukkor PUBLIC SELECT-et adnak a sajat objektumaikra** ->
**a kesvolegesites-ellenorzes (`has_table_privilege`) a HATEKONY
JOGOKAT NEZI** -> **a PUBLIC-on keresztul a szuk szerep is
"jogosultnak" latszik** -> **a `0005` migracio (a kesz
session-szerep) ELBUKNA** ("vt_session_reader already has database
privileges").

**A MIGRACIO SZANDEKOSAN ELUTASITJA AZ ILYEN KORNYEZETET** -> **a CI
a `scripts/ci/prepare_postgis.sql`-lel kesziti elo a sajat DB-jet** ->
**a production image-nek is el kell keszitenie** -> **a
`/docker-entrypoint-initdb.d/` szkriptje** -> **a postgres image
entrypointje a `POSTGRES_DB` adatbazisban futtatja** (a `duna`).

**A 2026-12-02-i NAS-telepitesen derult ki:** a custom image-en a
`pg_cron` (a PostGIS image nem ad hozza) PUBLIC SELECT-et adott a
`cron.job`-ra -> **a `0005` migracio elbukott** -> **a deploy
megbukott** -> **a CI nem latta** (a stock PostGIS image-en nincs
`pg_cron`, a PostGIS metadata-jogokat pedig a `prepare_postgis.sql`
vonja vissza).
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[4]
INIT_SQL = ROOT / "infra/docker/postgres/init/20-restrict-public.sql"
DOCKERFILE = ROOT / "infra/docker/postgres/Dockerfile"


def test_the_image_prepares_the_environment():
    """**Az init-szkript a `/docker-entrypoint-initdb.d/`-ben** ->
    **a postgres image entrypointje futtatja** -> **a `POSTGRES_DB`
    adatbazisban** -> **a kesz szerepek nem latjak a PUBLIC
    objektumokat**.
    """
    dockerfile = DOCKERFILE.read_text()
    assert (
        "COPY infra/docker/postgres/init/20-restrict-public.sql "
        "/docker-entrypoint-initdb.d/20-restrict-public.sql" in dockerfile
    )


def test_the_public_grants_are_revoked_for_the_cron_and_the_postgis():
    """**A `pg_cron` (a `cron.job` es a szekvenciak) es a PostGIS
    metaadat** -> **mindkettot vissza kell vonni** -> **a kesz
    szerepek nem latjak**.
    """
    sql = INIT_SQL.read_text()
    assert "REVOKE ALL ON cron.job FROM PUBLIC" in sql
    assert "REVOKE ALL ON cron.job_run_details FROM PUBLIC" in sql
    assert "REVOKE ALL ON SEQUENCE cron.jobid_seq FROM PUBLIC" in sql
    assert "REVOKE ALL ON spatial_ref_sys FROM PUBLIC" in sql
    assert "REVOKE ALL ON geography_columns FROM PUBLIC" in sql
    assert "REVOKE ALL ON geometry_columns FROM PUBLIC" in sql


def test_the_cron_extension_is_created_in_the_application_database():
    """**A `pg_cron` extension a `cron.database_name` adatbazisaban
    lehet csak** (a default `postgres`) -> **az init-szkript a
    `POSTGRES_DB`-ben fut** -> **a `CREATE EXTENSION` itt kell** ->
    **a `cron.database_name=duna` a CMD-ben** (a `0001` migracio
    `CREATE EXTENSION IF NOT EXISTS pg_cron` hivasai no-op-ok).
    """
    assert "CREATE EXTENSION IF NOT EXISTS pg_cron" in INIT_SQL.read_text()
    assert "cron.database_name=duna" in DOCKERFILE.read_text()


def test_the_replication_is_allowed_for_the_host_backup():
    """**A `pg_basebackup` a HOSTON fut** (a `09` §3.1) -> **a Docker
    publish miatt a forrascim a bridge gateway** -> **a default hba csak
    a localhostot engedi** -> **a heti mentes elbukna** -> **a kep
    inicializalaskor hozzaadja a szabalyt**.
    """
    dockerfile = DOCKERFILE.read_text()
    assert (
        "COPY infra/docker/postgres/init/25-replication.sh "
        "/docker-entrypoint-initdb.d/25-replication.sh" in dockerfile
    )
    script = (ROOT / "infra/docker/postgres/init/25-replication.sh").read_text()
    assert "host replication all 0.0.0.0/0 scram-sha-256" in script
