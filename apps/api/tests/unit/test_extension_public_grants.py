"""A PUBLIC jogok visszavonása az extension-objektumokról (a `0001`).

**A `pg_cron` (a custom PostgreSQL image) a `cron.job`-ra SELECT-et ad
a PUBLIC-nak** -> **a `postgis` a `spatial_ref_sys`-ra (a
`geometry_columns`/`geography_columns` nezeteire)**, **a `topology` a
sajat objektumaira** ->
**A KESVOLEGITEG-ELLENORZES (`has_table_privilege`) a HATEKONY
JOGOKAT NEZI** -> **a PUBLIC-on keresztul a szuk szerep is
"jogosultnak" latszik** -> **a kesvolegesites-migracio (a `0005` es a
további 11) elbukna** ("vt_session_reader already has database
privileges").

**A CI NEM LATTA:** a CI a stock PostGIS image-en futtatja a
migraciot (a `postgis` metadata-jogokat a
`scripts/ci/prepare_postgis.sql` vonja vissza, a `pg_cron` pedig nincs
is) -> **a hiba a custom image-en jelentkezik** -> **a valodi
telepitesen (a NAS-deploy) derult ki**.
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[4]
MIGRATION = ROOT / "db/migrations/versions/20241124_0001_initial_schema.py"


def test_the_migration_revokes_the_public_extension_grants():
    """**A visszavonas a `0001`-ben** -> **a kesvolegesites-migracio
    elott** -> **a linc a custom image-en is sikeres**.
    """
    source = MIGRATION.read_text()
    assert "_revoke_public_extension_grants" in source
    assert "REVOKE ALL ON %I.%I FROM PUBLIC" in source
    # **A CSAK AZ EXTENSION-OBJEKTUMOKRA** -> **az alkalmazas sajat
    # objektumaihoz nem** (azokon nincs PUBLIC grant).
    assert "'postgis', 'topology', 'pg_cron'" in source


def test_the_public_grants_are_revoked_before_the_privilege_checks():
    """**A visszavonas a `0001`-ben** -> **a kesvolegesites-migracio
    (`0005`) UTAN** -> **a linc a custom image-en is sikeres**.
    """
    source = MIGRATION.read_text()
    revoke = source.index("_revoke_public_extension_grants()")
    run_schema = source.index("_run_sql(_strip_cron(sql))")
    assert revoke < run_schema, "a visszavonasnak a sema UTAN kell jonnie"
