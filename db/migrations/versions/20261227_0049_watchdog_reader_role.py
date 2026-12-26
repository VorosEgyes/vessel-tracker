"""A watchdog kulon, csak-olvaso DB szerepe.

**A watchdog eddig a superuser (`MIGRATION_DATABASE_URL`) kapcsolattal
futott** (a `job_run` es a `data_quality_event` nem olvashato a
`public_api` szereppel) -> **az API kontenerbol a superuser jelszo
kikerul** (a `docs/fejlesztesi-iranyok.md` 6. pont) -> **a watchdog
sajat, csak-olvaso NOLOGIN szerepet kap** (`vt_watchdog_reader`) ->
**a LOGIN szerep a `WATCHDOG_DATABASE_URL`-bol** (a
`create-login-roles.sh` hozza letre).

**A `0001` migracio FAGYASZTOTT** -> **minden valtozas uj migracio**.
"""

from alembic import op

revision = "20261227_0049"
down_revision = "20261227_0048"
branch_labels = None
depends_on = None

CREATE_ROLE_SQL = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_watchdog_reader') THEN
        CREATE ROLE vt_watchdog_reader NOLOGIN NOINHERIT;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = 'vt_watchdog_reader'
          AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
               OR EXISTS (SELECT 1 FROM pg_auth_members m
                          WHERE m.member = r.oid OR m.roleid = r.oid))
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
        WHERE n.nspname = 'public'
          AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_watchdog_reader')
          AND a.privilege_type = 'USAGE'
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND (
            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
              has_table_privilege(
                'vt_watchdog_reader', c.oid,
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
              )
              OR has_any_column_privilege(
                'vt_watchdog_reader', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
              )
            ))
            OR (c.relkind = 'S' AND has_sequence_privilege(
              'vt_watchdog_reader', c.oid, 'USAGE, SELECT, UPDATE'
            ))
          )
    ) THEN
        RAISE EXCEPTION 'vt_watchdog_reader must be a restricted, unprivileged NOLOGIN role';
    END IF;
END
$$
"""

GRANT_READ_SQL = """
GRANT USAGE ON SCHEMA public TO vt_watchdog_reader;
GRANT SELECT ON job_run, data_quality_event, ais_receiver_site,
    vessel_last_position TO vt_watchdog_reader;
DO $$
BEGIN
    IF to_regclass('public.pg_stat_statements') IS NOT NULL THEN
        EXECUTE 'GRANT SELECT ON public.pg_stat_statements TO vt_watchdog_reader';
    END IF;
END
$$
"""

REVOKE_READ_SQL = """
DO $$
BEGIN
    IF to_regclass('public.pg_stat_statements') IS NOT NULL THEN
        EXECUTE 'REVOKE SELECT ON public.pg_stat_statements FROM vt_watchdog_reader';
    END IF;
END
$$
"""
REVOKE_TABLES_SQL = """
REVOKE SELECT ON job_run, data_quality_event, ais_receiver_site,
    vessel_last_position FROM vt_watchdog_reader;
REVOKE USAGE ON SCHEMA public FROM vt_watchdog_reader;
"""


def upgrade() -> None:
    op.execute(CREATE_ROLE_SQL)
    op.execute(GRANT_READ_SQL)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_auth_members m
                JOIN pg_roles r ON r.oid = m.roleid
                WHERE r.rolname = 'vt_watchdog_reader'
            ) THEN
                RAISE EXCEPTION 'revoke vt_watchdog_reader memberships before downgrade';
            END IF;
        END
        $$
    """)
    op.execute(REVOKE_READ_SQL)
    op.execute(REVOKE_TABLES_SQL)
    op.execute("DROP ROLE IF EXISTS vt_watchdog_reader")
