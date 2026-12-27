"""Az uzemelteto karbantartas kulon adatbazis-szerepe (vt_operator_editor).

**A cel:** a szerkesztoi felulet uj "Uzemeltetok karbantartasa" menupontja
az `operator` es az `operator_i18n` tablak szerkesztheto mezoit irja.
A repo mintaja szerint minden DB-iras funkcio kulon, szuk NOLOGIN szerepet
kap, amelyet a `create-login-roles.sh` altal letrehozott LOGIN szerep
`SET LOCAL ROLE`-lal hasznal.

**A jogosultsagok:**
- `operator`: SELECT/UPDATE a szerkesztheto oszlopokra (nincs INSERT/DELETE);
- `operator_i18n`: SELECT, INSERT es UPDATE a forditas oszlopaira
  (a hianyzo nyelvi sor pótlásához upsert kell);
- `country` es `language`: csak SELECT (az orszagkod es a nyelvkod
  ellenorzeséhez, valamint a forditasok listazasahoz);
- `app_user`: SELECT (id, email) — az `audit_row_change` trigger
  rendszer-aktor fallbackje miatt, a tobbi szuk szerep mintajara;
- `audit_log`: INSERT (a kezi forditas-audit sorokhoz; az `operator`
  tablat a `trg_operator_audit` trigger auditálja).
"""

from alembic import op

revision = "20261231_0057"
down_revision = "20261231_0056"
branch_labels = None
depends_on = None

_ROLE = "vt_operator_editor"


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
        GRANT SELECT (id, legal_name, country_code, website, founded),
              UPDATE (legal_name, country_code, website, founded)
        ON operator TO {_ROLE}
    """)
    op.execute(f"""
        GRANT SELECT (operator_id, lang, display_name, description),
              INSERT (operator_id, lang, display_name, description),
              UPDATE (display_name, description)
        ON operator_i18n TO {_ROLE}
    """)
    op.execute(f"GRANT SELECT (code, name_local) ON country TO {_ROLE}")
    op.execute(f"GRANT SELECT (code) ON language TO {_ROLE}")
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
    op.execute(f"REVOKE SELECT (code, name_local) ON country FROM {_ROLE}")
    op.execute(f"""
        REVOKE SELECT (operator_id, lang, display_name, description),
               INSERT (operator_id, lang, display_name, description),
               UPDATE (display_name, description)
        ON operator_i18n FROM {_ROLE}
    """)
    op.execute(f"""
        REVOKE SELECT (id, legal_name, country_code, website, founded),
               UPDATE (legal_name, country_code, website, founded)
        ON operator FROM {_ROLE}
    """)
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {_ROLE}")
