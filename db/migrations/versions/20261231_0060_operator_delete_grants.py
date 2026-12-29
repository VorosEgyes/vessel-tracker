"""Az uzemelteto torlesehez szukseges jogok a `vt_operator_editor` szerepnek.

**A cel:** a szerkesztoi felulet "Uzemeltetok karbantartasa" oldalan a
torles gomb utan az `operator` sor torlodik, a hajok megmaradnak, de a
torolt uzemeltetore mutato `vessel.operator_id` NULL lesz. A
`vessel_ownership` sorok (NOT NULL FK) torlodnek, a terminal, a zsilip es
a marina opcionalis `operator_id` mezoje NULL lesz.

**A jogosultsagok:**
- `operator`: DELETE (a teljes sor torlese; a `operator_i18n` sorokat a
  FK `ON DELETE CASCADE` viszi);
- `vessel`: SELECT (id, operator_id), UPDATE (operator_id);
- `vessel_data_origin`: SELECT, INSERT, UPDATE a mezo-eredet sorokhoz
  (a szerkesztoi NULL eredet ugyanugy rogzul, mint a PATCH-nal);
- `vessel_ownership`: SELECT, DELETE;
- `terminal`, `lock`, `marina`: SELECT (id, operator_id),
  UPDATE (operator_id).
"""

from alembic import op

revision = "20261231_0060"
down_revision = "20261231_0059"
branch_labels = None
depends_on = None

_ROLE = "vt_operator_editor"


def upgrade() -> None:
    op.execute(f"GRANT DELETE ON public.operator TO {_ROLE}")
    op.execute(f"GRANT SELECT (id, operator_id), UPDATE (operator_id) ON public.vessel TO {_ROLE}")
    # **A `vessel` BEFORE UPDATE triggerje** (`sync_vessel_from_identifiers`)
    # a `vessel_identifier` aktualis sorait olvassa -> **SELECT kell ra**.
    op.execute(f"""
        GRANT SELECT (id, vessel_id, identifier_type, value, valid_to, is_primary)
        ON public.vessel_identifier TO {_ROLE}
    """)
    op.execute(f"""
        GRANT SELECT (vessel_id, field_name, origin, value_snapshot, observed_at,
                      confidence, is_current),
              INSERT (vessel_id, field_name, origin, value_snapshot, observed_at,
                      confidence, is_current),
              UPDATE (value_snapshot, observed_at, confidence)
        ON public.vessel_data_origin TO {_ROLE}
    """)
    op.execute(f"""
        GRANT SELECT (vessel_id, operator_id, valid_from, valid_to, source_id),
              DELETE
        ON public.vessel_ownership TO {_ROLE}
    """)
    for table in ("terminal", "lock", "marina"):
        op.execute(
            f"GRANT SELECT (id, operator_id), UPDATE (operator_id) ON public.{table} TO {_ROLE}"
        )


def downgrade() -> None:
    for table in ("terminal", "lock", "marina"):
        op.execute(
            f"REVOKE SELECT (id, operator_id), UPDATE (operator_id) ON public.{table} FROM {_ROLE}"
        )
    op.execute(f"""
        REVOKE SELECT (vessel_id, operator_id, valid_from, valid_to, source_id),
               DELETE
        ON public.vessel_ownership FROM {_ROLE}
    """)
    op.execute(f"""
        REVOKE SELECT (vessel_id, field_name, origin, value_snapshot, observed_at,
                       confidence, is_current),
               INSERT (vessel_id, field_name, origin, value_snapshot, observed_at,
                       confidence, is_current),
               UPDATE (value_snapshot, observed_at, confidence)
        ON public.vessel_data_origin FROM {_ROLE}
    """)
    op.execute(f"""
        REVOKE SELECT (id, vessel_id, identifier_type, value, valid_to, is_primary)
        ON public.vessel_identifier FROM {_ROLE}
    """)
    op.execute(
        f"REVOKE SELECT (id, operator_id), UPDATE (operator_id) ON public.vessel FROM {_ROLE}"
    )
    op.execute(f"REVOKE DELETE ON public.operator FROM {_ROLE}")
