"""Separate read-only editor session verification from admin writes."""

from alembic import op

revision = "20261128_0005"
down_revision = "20261128_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_session_reader') THEN
                CREATE ROLE vt_session_reader NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = 'vt_session_reader'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid))
            ) THEN
                RAISE EXCEPTION 'vt_session_reader must be a restricted NOLOGIN role';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_session_reader')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        'vt_session_reader', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        'vt_session_reader', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                      'vt_session_reader', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION 'vt_session_reader already has database privileges';
            END IF;
        END
        $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO vt_session_reader")
    op.execute("""
        GRANT SELECT (id, role, locale, status, session_token_hash, session_expires_at)
        ON app_user TO vt_session_reader
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_attribute
                WHERE attrelid = 'app_user'::regclass
                  AND attnum > 0 AND NOT attisdropped
                  AND attname NOT IN (
                      'id', 'role', 'locale', 'status', 'session_token_hash', 'session_expires_at'
                  )
                  AND has_column_privilege('vt_session_reader', 'app_user', attname, 'SELECT')
            )
               OR has_any_column_privilege('vt_session_reader', 'app_user', 'UPDATE')
               OR has_table_privilege('vt_session_reader', 'app_user', 'INSERT, DELETE, TRUNCATE')
            THEN
                RAISE EXCEPTION 'vt_session_reader has excessive app_user privileges';
            END IF;
        END
        $$
    """)


def downgrade() -> None:
    op.execute("""
        REVOKE SELECT (id, role, locale, status, session_token_hash, session_expires_at)
        ON app_user FROM vt_session_reader
    """)
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_session_reader")
