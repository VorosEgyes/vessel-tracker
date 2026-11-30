"""Restrict the editor translation writes to a separate database role."""

from alembic import op

revision = "20261130_0024"
down_revision = "20261130_0023"
branch_labels = None
depends_on = None

_ROLE = "vt_translation_editor"


def upgrade() -> None:
    op.execute(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{_ROLE}') THEN
                CREATE ROLE {_ROLE} NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = '{_ROLE}'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (
                           SELECT 1 FROM pg_auth_members m
                           WHERE m.member = r.oid OR m.roleid = r.oid
                       ))
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = '{_ROLE}')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND has_schema_privilege('{_ROLE}', n.oid, 'CREATE')
            ) OR EXISTS (
                SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
                WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = '{_ROLE}'))
                  AND (d.defaclobjtype IN ('r', 'S')
                       OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        '{_ROLE}', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        '{_ROLE}', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                        '{_ROLE}', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION '{_ROLE} must be a restricted, unprivileged NOLOGIN role';
            END IF;
        END;
        $$
    """)
    op.execute(f"GRANT USAGE ON SCHEMA public TO {_ROLE}")
    op.execute(f"""
        GRANT SELECT (content_key, lang, text, status, author_id, reviewed_by, updated_at),
              INSERT (content_key, lang, text, status, author_id, updated_at),
              UPDATE (text, status, author_id, reviewed_by, updated_at)
        ON content_text TO {_ROLE}
    """)
    op.execute(f"GRANT SELECT (key) ON content_key TO {_ROLE}")
    op.execute(f"GRANT SELECT (code) ON language TO {_ROLE}")
    # **Az `audit_row_change` trigger** a 'system' aktort az `app_user`
    # tabellabol keresi -> **a szerepnek olvasnia kell**.
    op.execute(f"GRANT SELECT (id, email) ON app_user TO {_ROLE}")
    op.execute(f"""
        GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON audit_log TO {_ROLE}
    """)


def downgrade() -> None:
    op.execute(f"""
        REVOKE INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON audit_log FROM {_ROLE}
    """)
    op.execute(f"REVOKE SELECT (id, email) ON app_user FROM {_ROLE}")
    op.execute(f"REVOKE SELECT (code) ON language FROM {_ROLE}")
    op.execute(f"REVOKE SELECT (key) ON content_key FROM {_ROLE}")
    op.execute(f"""
        REVOKE SELECT (content_key, lang, text, status, author_id, reviewed_by, updated_at),
                INSERT (content_key, lang, text, status, author_id, updated_at),
                UPDATE (text, status, author_id, reviewed_by, updated_at)
        ON content_text FROM {_ROLE}
    """)
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {_ROLE}")
