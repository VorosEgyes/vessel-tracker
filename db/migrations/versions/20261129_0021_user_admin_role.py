"""Restrict editor account disabling to a separate database role."""

from alembic import op

revision = "20261129_0021"
down_revision = "20261129_0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_user_admin') THEN
                CREATE ROLE vt_user_admin NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = 'vt_user_admin'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (
                           SELECT 1 FROM pg_auth_members m
                           WHERE m.member = r.oid OR m.roleid = r.oid
                       ))
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_user_admin')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND has_schema_privilege('vt_user_admin', n.oid, 'CREATE')
            ) OR EXISTS (
                SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
                WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_user_admin'))
                  AND (d.defaclobjtype IN ('r', 'S')
                       OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        'vt_user_admin', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        'vt_user_admin', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                        'vt_user_admin', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION 'vt_user_admin must be a restricted, unprivileged NOLOGIN role';
            END IF;
        END;
        $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO vt_user_admin")
    op.execute("""
        GRANT SELECT (id, auth_provider, status, role, session_token_hash, session_expires_at),
              UPDATE (status, session_token_hash, session_expires_at)
        ON app_user TO vt_user_admin
    """)
    op.execute("""
        GRANT INSERT (actor_id, action, entity_type, entity_id, after)
        ON audit_log TO vt_user_admin
    """)


def downgrade() -> None:
    op.execute("""
        REVOKE INSERT (actor_id, action, entity_type, entity_id, after)
        ON audit_log FROM vt_user_admin
    """)
    op.execute("""
        REVOKE SELECT (id, auth_provider, status, role, session_token_hash, session_expires_at),
               UPDATE (status, session_token_hash, session_expires_at)
        ON app_user FROM vt_user_admin
    """)
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_user_admin")
