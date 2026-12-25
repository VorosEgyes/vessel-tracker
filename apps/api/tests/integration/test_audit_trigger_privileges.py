"""Az audit-trigger a szuk szerepek alatt is mukodjon (a 0045).

**A hiba (a 2026-12-25-i 503):** a PostGIS 3.7-ben van a
`geometry -> json` cast -> **a `to_jsonb(NEW)` a `spatial_ref_sys`
metaadatot olvassa** -> **a szuk szerep (a `vt_vessel_editor`, az `etl`)
nem latja a tablat** -> **a trigger elhal** -> **a keszulekesztoi
felulet 503-at ad**.

**A javitas:** a `public.audit_row_change()` triggerfugveny
`SECURITY DEFINER` (a tulajdonos a `postgres`) -> **a metaadat-olvasas a
trigger tulajdonosának a jogaval tortenik** -> **a szuk szerepeknek nem
kell a PostGIS-metaadatra** (a `20-restrict-public.sql` hardeningje
megmarad) -> **a `PUBLIC` EXECUTE-jog visszavonva** (a bejelentkezesi
ellenorzes a `prosecdef` fuggvenyek elerhetosegere vonatkozo resze nem
bukhat el).

**A teszt mechanizmusa:** a `to_jsonb` a nem beepitett tipushoz az
explicit `json` castot használja (a `pg_catalog.jsonb_categorize_type`)
-> **a PostGIS-castot itt egy enum + explicit `json` cast utalja**,
aminek a fuggvenye egy PUBLIC-tol revoke-olt tablat olvas ->
**a szuk szerep irasa a javitas NELKUL elhasal**, a javitassal sikeres
-> **a teszt a valtozo viselkedest ved**.

**A pgserver-peldanyok szama:** a `initdb` a gep eroforrasaianak
fogyasa miatt elbukhat, ha tuzetlen postgres peldany fut egyszerre ->
**a harom ellenorzo teszt egy modul-szintu fixture-t oszt** (a
`test_editor_login_http.py` mintaja), **a downgrade-tesztenek kulon
szervere van** (a sajat allapot kell).
"""

import os
import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[4]


def _config(url: str) -> Config:
    """Az Alembic konfiguracio a sajat URL-jel."""
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    return config


def _server(prefix: str):
    """Egy ideiglenes PostgreSQL (a `pgserver`) -> a sajat URL-je."""
    server = pgserver.get_server(tempfile.mkdtemp(prefix=prefix), cleanup_mode="delete")
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    return server, url


# **A PostGIS `geometry -> json` cast utalasa:** az enum tipus nem
# beepitett -> **a `to_jsonb` az explicit `json` castjat hasalja** ->
# **a cast fuggvenye a PUBLIC-tol revoke-olt metaadatot olvas** ->
# **a szuk szerep alatt elhal** (ugyanaz, mint a productionben).
_PROBE_SETUP = """
CREATE TYPE public.vt_probe_geo AS ENUM ('POINT');
CREATE TABLE public.vt_probe_srs (srid int, auth_name text);
REVOKE ALL ON public.vt_probe_srs FROM PUBLIC;
INSERT INTO public.vt_probe_srs VALUES (4326, 'EPSG:4326');
CREATE FUNCTION public.vt_probe_geo_to_json(v public.vt_probe_geo) RETURNS json
    LANGUAGE sql STABLE AS $$
    SELECT json_build_object('crs', auth_name)
    FROM public.vt_probe_srs WHERE srid = 4326
$$;
CREATE CAST (public.vt_probe_geo AS json)
    WITH FUNCTION public.vt_probe_geo_to_json(public.vt_probe_geo);
CREATE TABLE public.vt_probe_row (id int PRIMARY KEY, geo public.vt_probe_geo);
CREATE TRIGGER vt_probe_audit
    AFTER INSERT ON public.vt_probe_row
    FOR EACH ROW EXECUTE FUNCTION public.audit_row_change();
GRANT INSERT ON public.vt_probe_row TO vt_vessel_editor;
"""


def _insert_as_the_editor(conn) -> None:
    """A probe sort a szuk szereppel irja (a valodi keszulekesztoi ut)."""
    conn.execute(sa.text("SET LOCAL ROLE vt_vessel_editor"))
    conn.execute(sa.text("SET LOCAL app.user_id = '1'"))
    conn.execute(sa.text("INSERT INTO public.vt_probe_row (id, geo) VALUES (1, 'POINT')"))
    # **A szuk szerep nem olvashatja az `audit_log`-ot** ->
    # **a visszaolvasas a trigger tulajdonosának a jogaval kell**.
    conn.execute(sa.text("RESET ROLE"))


@pytest.fixture(scope="module")
def migrated():
    """**Egy modul-szintu PostgreSQL** (a `0045`-ig migrált) ->
    **a harom ellenorzo teszt osztja** -> **a gep terhelese kisebb**."""
    server, url = _server("vt-audit-privileges-")
    previous = os.environ.get("DATABASE_URL")
    try:
        os.environ["DATABASE_URL"] = url
        command.upgrade(_config(url), "20261225_0045")
        yield url
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        server.cleanup()


def test_the_audit_trigger_runs_with_the_owner_rights(migrated):
    engine = sa.create_engine(migrated, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(sa.text(_PROBE_SETUP))
            # **A szuk szerep irasa a triggeren keresztul** ->
            # **a metaadat-olvasas a trigger tulajdonosának a jogaval** ->
            # **nem elhasal** (a javitas nelkul elhasalna).
            _insert_as_the_editor(conn)
            audit = conn.scalar(
                sa.text(
                    "SELECT count(*) FROM public.audit_log "
                    "WHERE entity_type = 'vt_probe_row' AND entity_id = 1"
                )
            )
            assert audit == 1
    finally:
        engine.dispose()


def test_the_audit_trigger_is_security_definer_and_not_publicly_executable(migrated):
    engine = sa.create_engine(migrated, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            security_definer = conn.scalar(
                sa.text(
                    "SELECT p.prosecdef FROM pg_catalog.pg_proc AS p "
                    "WHERE p.oid = 'public.audit_row_change()'::regprocedure"
                )
            )
            config_setting = conn.scalar(
                sa.text(
                    "SELECT p.proconfig::text FROM pg_catalog.pg_proc AS p "
                    "WHERE p.oid = 'public.audit_row_change()'::regprocedure"
                )
            )
            public_execute = conn.scalar(
                sa.text(
                    "SELECT count(*) FROM pg_catalog.pg_proc AS p, "
                    "LATERAL pg_catalog.aclexplode(p.proacl) AS a "
                    "WHERE p.oid = 'public.audit_row_change()'::regprocedure "
                    "AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'"
                )
            )
            editor_execute = conn.scalar(
                sa.text(
                    "SELECT pg_catalog.has_function_privilege("
                    "'vt_vessel_editor', 'public.audit_row_change()', 'EXECUTE')"
                )
            )
        assert security_definer is True
        assert "search_path=pg_catalog, pg_temp" in (config_setting or "")
        assert public_execute == 0
        assert editor_execute is False
    finally:
        engine.dispose()


def test_the_restricted_roles_keep_the_postgis_metadata_closed(migrated):
    engine = sa.create_engine(migrated, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            readable = conn.scalar(
                sa.text(
                    "SELECT count(*) FROM pg_catalog.pg_roles AS r "
                    "WHERE r.rolname IN ('vt_vessel_editor', 'vt_vessel_import', "
                    "'vt_translation_editor', 'etl') "
                    "AND pg_catalog.to_regclass('public.spatial_ref_sys') IS NOT NULL "
                    "AND pg_catalog.has_table_privilege("
                    "r.rolname, 'public.spatial_ref_sys', 'SELECT')"
                )
            )
        assert readable == 0
    finally:
        engine.dispose()


def test_the_downgrade_restores_the_invoker_trigger():
    """**A downgrade a sajat allapotot** -> **a kulon PostgreSQL**."""
    server, url = _server("vt-audit-downgrade-")
    previous = os.environ.get("DATABASE_URL")
    try:
        os.environ["DATABASE_URL"] = url
        config = _config(url)
        command.upgrade(config, "20261225_0045")
        engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
        try:
            with engine.begin() as conn:
                conn.execute(sa.text(_PROBE_SETUP))
            command.downgrade(config, "20261224_0044")
            with engine.connect() as conn:
                security_definer = conn.scalar(
                    sa.text(
                        "SELECT p.prosecdef FROM pg_catalog.pg_proc AS p "
                        "WHERE p.oid = 'public.audit_row_change()'::regprocedure"
                    )
                )
            assert security_definer is False
            # **A visszaallitott (SECURITY INVOKER) trigger a szuk szerep
            # alatt elhasal** -> **a hiba a javitas nelkul is elbukik**.
            with pytest.raises(sa.exc.DBAPIError), engine.begin() as conn:
                _insert_as_the_editor(conn)
        finally:
            engine.dispose()
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        server.cleanup()
