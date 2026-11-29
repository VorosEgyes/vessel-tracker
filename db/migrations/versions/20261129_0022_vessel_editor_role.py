"""Restrict the editor vessel writes to a separate database role."""

from alembic import op

revision = "20261129_0022"
down_revision = "20261129_0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_vessel_editor') THEN
                CREATE ROLE vt_vessel_editor NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = 'vt_vessel_editor'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (
                           SELECT 1 FROM pg_auth_members m
                           WHERE m.member = r.oid OR m.roleid = r.oid
                       ))
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_editor')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND has_schema_privilege('vt_vessel_editor', n.oid, 'CREATE')
            ) OR EXISTS (
                SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
                WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_editor'))
                  AND (d.defaclobjtype IN ('r', 'S')
                       OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        'vt_vessel_editor', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        'vt_vessel_editor', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                        'vt_vessel_editor', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION 'vt_vessel_editor must be a restricted, unprivileged NOLOGIN role';
            END IF;
        END;
        $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO vt_vessel_editor")
    op.execute("""
        GRANT SELECT (id, length_m, beam_m, draught_max_m, gross_tonnage, deadweight_t,
                      power_kw, teu, passenger_capacity, build_year,
                      has_enclosed_deck, has_toilet, has_restaurant, has_reported_accessibility,
                      is_passenger_certified, destination, destination_eta,
                      draught_reference, draught_reference_text),
              UPDATE (length_m, beam_m, draught_max_m, gross_tonnage, deadweight_t,
                      power_kw, teu, passenger_capacity, build_year,
                      has_enclosed_deck, has_toilet, has_restaurant, has_reported_accessibility,
                      is_passenger_certified, destination, destination_eta,
                      draught_reference, draught_reference_text,
                      mmsi, eni, imo)
        ON vessel TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (vessel_id, identifier_type, value, valid_to, is_primary)
        ON vessel_identifier TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (vessel_id, field_name, origin, value_snapshot, observed_at, confidence, is_current),
              INSERT (vessel_id, field_name, origin, value_snapshot, observed_at, confidence, is_current),
              UPDATE (value_snapshot, observed_at, confidence)
        ON vessel_data_origin TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (id, email)
        ON app_user TO vt_vessel_editor
    """)
    op.execute("""
        GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON audit_log TO vt_vessel_editor
    """)


def downgrade() -> None:
    op.execute("""
        REVOKE INSERT (actor_id, action, entity_type, entity_id, before, after)
        ON audit_log FROM vt_vessel_editor
    """)
    op.execute("""
        REVOKE SELECT (id, email)
        ON app_user FROM vt_vessel_editor
    """)
    op.execute("""
        REVOKE SELECT (vessel_id, field_name, origin, value_snapshot, observed_at, confidence, is_current),
                INSERT (vessel_id, field_name, origin, value_snapshot, observed_at, confidence, is_current),
                UPDATE (value_snapshot, observed_at, confidence)
        ON vessel_data_origin FROM vt_vessel_editor
    """)
    op.execute("""
        REVOKE SELECT (vessel_id, identifier_type, value, valid_to, is_primary)
        ON vessel_identifier FROM vt_vessel_editor
    """)
    op.execute("""
        REVOKE SELECT (id, length_m, beam_m, draught_max_m, gross_tonnage, deadweight_t,
                       power_kw, teu, passenger_capacity, build_year,
                       has_enclosed_deck, has_toilet, has_restaurant, has_reported_accessibility,
                       is_passenger_certified, destination, destination_eta,
                       draught_reference, draught_reference_text),
                UPDATE (length_m, beam_m, draught_max_m, gross_tonnage, deadweight_t,
                        power_kw, teu, passenger_capacity, build_year,
                        has_enclosed_deck, has_toilet, has_restaurant, has_reported_accessibility,
                        is_passenger_certified, destination, destination_eta,
                        draught_reference, draught_reference_text,
                        mmsi, eni, imo)
        ON vessel FROM vt_vessel_editor
    """)
    op.execute("REVOKE USAGE ON SCHEMA public FROM vt_vessel_editor")
