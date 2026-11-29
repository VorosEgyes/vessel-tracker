-- Only for a fresh, disposable CI database. Keep PostGIS outside public so
-- the destructive migration round trip does not recreate its default grants.
DROP EXTENSION IF EXISTS postgis CASCADE;
CREATE SCHEMA ci_postgis;
CREATE EXTENSION postgis WITH SCHEMA ci_postgis;
GRANT USAGE ON SCHEMA ci_postgis TO PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA ci_postgis FROM PUBLIC;

DO $$
BEGIN
    EXECUTE format('ALTER DATABASE %I SET search_path = public, ci_postgis', current_database());
END
$$;
