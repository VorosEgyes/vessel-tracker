"""Restrict the vessel CSV import to a separate database role."""

from alembic import op

revision = "20261130_0029"
down_revision = "20261130_0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_vessel_import') THEN
                CREATE ROLE vt_vessel_import NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = 'vt_vessel_import'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (
                           SELECT 1 FROM pg_auth_members m
                           WHERE m.member = r.oid OR m.roleid = r.oid
                       ))
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_import')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND has_schema_privilege('vt_vessel_import', n.oid, 'CREATE')
            ) OR EXISTS (
                SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
                WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_import'))
                  AND (d.defaclobjtype IN ('r', 'S')
                       OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        'vt_vessel_import', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        'vt_vessel_import', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                        'vt_vessel_import', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION 'vt_vessel_import must be a restricted, unprivileged NOLOGIN role';
            END IF;
        END;
        $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO vt_vessel_import")
    op.execute("""
        GRANT SELECT (id, eni, slug, sort_name, vessel_type_code, operating_area,
                      operator_id, length_m, beam_m, draught_max_m),
              INSERT (eni, slug, sort_name, vessel_type_code, operating_area,
                      operator_id, status, verification_level,
                      length_m, beam_m, draught_max_m),
              -- **a `sync_vessel_identifiers` trigger a vessel azonositoit
              -- szinkronizalja** -> **ezekre is kell a jog.**
              UPDATE (sort_name, operator_id, length_m, beam_m, draught_max_m,
                      mmsi, eni, imo)
        ON vessel TO vt_vessel_import
    """)
    op.execute("""
        GRANT SELECT (vessel_id, lang, name, description),
              INSERT (vessel_id, lang, name, description),
              UPDATE (name, description)
        ON vessel_i18n TO vt_vessel_import
    """)
    op.execute("""
        GRANT SELECT (vessel_id, identifier_type, value, is_primary, valid_to),
              INSERT (vessel_id, identifier_type, value, is_primary, origin)
        ON vessel_identifier TO vt_vessel_import
    """)
    op.execute("""
        GRANT SELECT (vessel_id, field_name, origin, value_snapshot, observed_at,
                      confidence, is_current),
              INSERT (vessel_id, field_name, origin, value_snapshot, observed_at,
                      confidence, is_current),
              UPDATE (value_snapshot, observed_at, confidence, is_current)
        ON vessel_data_origin TO vt_vessel_import
    """)
    op.execute("GRANT SELECT (code) ON vessel_type TO vt_vessel_import")
    op.execute("GRANT SELECT (id, legal_name) ON operator TO vt_vessel_import")
    # **Az `audit_row_change` trigger** a 'system' aktort az `app_user`
    # tabellabol keresi -> **a szerepnek olvasnia kell.**
    op.execute("GRANT SELECT (id, email) ON app_user TO vt_vessel_import")
    op.execute("""
        GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON audit_log TO vt_vessel_import
    """)


def downgrade() -> None:
    op.execute("""
        REVOKE INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON audit_log FROM vt_vessel_import
    """)
    op.execute("REVOKE SELECT (id, legal_name) ON operator FROM vt_vessel_import")
    op.execute("REVOKE SELECT (id, email) ON app_user FROM vt_vessel_import")
    op.execute("REVOKE SELECT (code) ON vessel_type FROM vt_vessel_import")
    op.execute("""
        REVOKE SELECT (vessel_id, field_name, origin, value_snapshot, observed_at,
                       confidence, is_current),
                INSERT (vessel_id, field_name, origin, value_snapshot, observed_at,
                        confidence, is_current),
                UPDATE (value_snapshot, observed_at, confidence, is_current)
        ON vessel_data_origin FROM vt_vessel_import
    """)
    op.execute("""
        REVOKE SELECT (vessel_id, identifier_type, value, is_primary, valid_to),
                INSERT (vessel_id, identifier_type, value, is_primary, origin)
        ON vessel_identifier FROM vt_vessel_import
    """)
    op.execute("""
        REVOKE SELECT (vessel_id, lang, name, description),
                INSERT (vessel_id, lang, name, description),
                UPDATE (name, description)
        ON vessel_i18n FROM vt_vessel_import
    """)
    op.execute("""
        REVOKE SELECT (id, eni, slug, sort_name, vessel_type_code, operating_area,
                       operator_id, length_m, beam_m, draught_max_m),
                INSERT (eni, slug, sort_name, vessel_type_code, operating_area,
                        operator_id, status, verification_level,
                        length_m, beam_m, draught_max_m),
                UPDATE (sort_name, operator_id, length_m, beam_m, draught_max_m,
                        mmsi, eni, imo)
        ON vessel FROM vt_vessel_import
    """)
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_vessel_import")
