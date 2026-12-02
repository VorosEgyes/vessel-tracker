-- **A KORNYEZET ELOKESZITESE** (a custom PostgreSQL image) ->
-- **a kesz csomagok (a `postgis`, a `topology`, a `pg_cron`) a
-- telepitesukkor PUBLIC SELECT-et adnak a sajat objektumaikra** ->
-- **a kesvolegesites-ellenorzes (`has_table_privilege`) a HATEKONY
-- JOGOKAT NEZI** -> **a PUBLIC-on keresztul a szuk szerep is
-- "jogosultnak" latszik** -> **a `0005` migracio (a kesz
-- session-szerep) ELBUKNA** ("vt_session_reader already has database
-- privileges") ->
-- **A MIGRACIO SZANDEKOSAN ELUTASITJA AZ ILYEN KORNYEZETET**
-- (a CI `postgis-privileges` jobja ezt ellenorzi: a
-- `scripts/ci/prepare_postgis.sql` a CI DB-jet kesziti elo) ->
-- **A PRODUCTION IMAGE-NAK IS ELKELL KESZITENIE A KORNYEZETET**
-- -> **ez a szkript a `/docker-entrypoint-initdb.d/`-ben** ->
-- **a postgres image entrypointje a `POSTGRES_DB` adatbazisban
-- futtatja** (a `duna`) ->
-- **a `pg_cron` extension itt jon letre** (nem a migracioban) ->
-- **a `cron.database_name` a CMD-ben `duna`** (a `0001` migracio
-- `CREATE EXTENSION IF NOT EXISTS pg_cron` hivasja ekkor no-op).
--
-- **A PUBLIC JOGOK VONSAK VISSZA** -> **a kesz szerepek nem latjak
-- a PostGIS-metaadatot, a cron-tabelakat es a topologiat** ->
-- **ez a kesz szintu ellenorzes lenyomat** (a `07` §9: a szuk
-- szerepek minimalis joguak).

-- **A `pg_cron`** (a custom image csomagja) ->
CREATE EXTENSION IF NOT EXISTS pg_cron;
REVOKE ALL ON cron.job FROM PUBLIC;
REVOKE ALL ON cron.job_run_details FROM PUBLIC;
REVOKE ALL ON SEQUENCE cron.jobid_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE cron.runid_seq FROM PUBLIC;

-- **A PostGIS metaadat** (a `spatial_ref_sys` es a nezetek) ->
REVOKE ALL ON spatial_ref_sys FROM PUBLIC;
REVOKE ALL ON geography_columns FROM PUBLIC;
REVOKE ALL ON geometry_columns FROM PUBLIC;

-- **A PostGIS topologia** (a `topology` schema) ->
DO $$
DECLARE
    obj record;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'topology') THEN
        FOR obj IN
            SELECT n.nspname, c.relname
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'topology'
               AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
        LOOP
            EXECUTE format('REVOKE ALL ON %I.%I FROM PUBLIC', obj.nspname, obj.relname);
        END LOOP;
    END IF;
END
$$;
