"""Restrict editor feedback reads to a separate database role."""

from alembic import op

revision = "20261129_0016"
down_revision = "20261129_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_feedback_reader') THEN
                CREATE ROLE vt_feedback_reader NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = 'vt_feedback_reader'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (SELECT 1 FROM pg_auth_members m
                                  WHERE m.member = r.oid OR m.roleid = r.oid))
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_feedback_reader')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        'vt_feedback_reader', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        'vt_feedback_reader', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                      'vt_feedback_reader', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION 'vt_feedback_reader must be a restricted, unprivileged NOLOGIN role';
            END IF;
        END
        $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO vt_feedback_reader")
    op.execute("""
        GRANT SELECT (id, vessel_id, subject, category, body, status, created_at, handled_at)
        ON feedback TO vt_feedback_reader
    """)
    op.execute("""
        DO $$
        BEGIN
            IF has_table_privilege('vt_feedback_reader', 'feedback',
                                   'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
               OR has_any_column_privilege('vt_feedback_reader', 'feedback', 'UPDATE, INSERT')
               OR EXISTS (
                   SELECT 1 FROM pg_attribute
                   WHERE attrelid = 'public.feedback'::regclass
                     AND attnum > 0 AND NOT attisdropped
                     AND attname NOT IN (
                         'id', 'vessel_id', 'subject', 'category', 'body',
                         'status', 'created_at', 'handled_at'
                     )
                     AND has_column_privilege('vt_feedback_reader', 'feedback', attname, 'SELECT')
               )
            THEN
                RAISE EXCEPTION 'vt_feedback_reader has excessive feedback privileges';
            END IF;
        END
        $$
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_auth_members m
                JOIN pg_roles r ON r.oid = m.roleid
                WHERE r.rolname = 'vt_feedback_reader'
            ) THEN
                RAISE EXCEPTION 'revoke vt_feedback_reader memberships before downgrade';
            END IF;
        END
        $$
    """)
    op.execute("""
        REVOKE SELECT (id, vessel_id, subject, category, body, status, created_at, handled_at)
        ON feedback FROM vt_feedback_reader
    """)
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_feedback_reader")
