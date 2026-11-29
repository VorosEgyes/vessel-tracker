"""Store bounded login attempt reservations for all API workers."""

from alembic import op

revision = "20261128_0006"
down_revision = "20261128_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_login_limiter') THEN
                CREATE ROLE vt_login_limiter NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = 'vt_login_limiter'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid))
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_login_limiter')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        'vt_login_limiter', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        'vt_login_limiter', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                      'vt_login_limiter', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION 'vt_login_limiter must be a restricted, unprivileged NOLOGIN role';
            END IF;
        END
        $$
    """)
    op.execute("""
        CREATE TABLE login_attempt_limit (
            scope text NOT NULL CHECK (scope IN ('ip', 'account')),
            key_hash text NOT NULL CHECK (key_hash ~ '^[0-9a-f]{64}$'),
            attempts integer NOT NULL CHECK (attempts > 0),
            expires_at timestamptz NOT NULL,
            PRIMARY KEY (scope, key_hash)
        )
    """)
    op.execute("CREATE INDEX login_attempt_limit_expiry_idx ON login_attempt_limit (expires_at)")
    op.execute("""
        REVOKE ALL ON login_attempt_limit FROM
            PUBLIC, anon, public_api, admin_api, app_user_role, editor, admin, etl, api_client
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO vt_login_limiter")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON login_attempt_limit TO vt_login_limiter")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_class c, LATERAL aclexplode(c.relacl) a
                WHERE c.oid = 'public.login_attempt_limit'::regclass
                  AND a.grantee NOT IN (
                      c.relowner, (SELECT oid FROM pg_roles WHERE rolname = 'vt_login_limiter')
                  )
            ) THEN
                RAISE EXCEPTION 'unexpected login_attempt_limit privileges';
            END IF;
        END
        $$
    """)


def downgrade() -> None:
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_login_limiter")
    op.execute("DROP TABLE login_attempt_limit")
