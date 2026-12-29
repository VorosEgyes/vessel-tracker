"""A hajo torlesehez szukseges jogok a `vt_vessel_editor` szerepnek.

**A cel:** a szerkesztoi adatlapon a torles gomb utan a `vessel` sor (es a
rajta CASCADE/SET NULL FK-val fuggő sorok) torlodik. A harom NO ACTION FK
miatt a szolgalat eloszor felszabaditja az utat:
- `convoy.lead_vessel_id` (NOT NULL) -> a hajó által vezetett konvojok
  torlodnek (a tagjaik CASCADE);
- `convoy_member.vessel_id` (NOT NULL) -> a hajó tagsagi sorai torlodnek;
- `event.vessel_id` (nullable) -> NULL lesz, az esemeny megmarad.

**A jogosultsagok:**
- `vessel`: DELETE (a teljes sor torlese);
- `convoy`: SELECT (id, lead_vessel_id), DELETE;
- `convoy_member`: SELECT (convoy_id, vessel_id), DELETE;
- `event`: SELECT (id, vessel_id), UPDATE (vessel_id).
"""

from alembic import op

revision = "20261231_0061"
down_revision = "20261231_0060"
branch_labels = None
depends_on = None

_ROLE = "vt_vessel_editor"


def upgrade() -> None:
    op.execute(f"GRANT DELETE ON public.vessel TO {_ROLE}")
    op.execute(f"GRANT SELECT (id, lead_vessel_id), DELETE ON public.convoy TO {_ROLE}")
    op.execute(f"GRANT SELECT (convoy_id, vessel_id), DELETE ON public.convoy_member TO {_ROLE}")
    op.execute(f"GRANT SELECT (id, vessel_id), UPDATE (vessel_id) ON public.event TO {_ROLE}")


def downgrade() -> None:
    op.execute(f"REVOKE SELECT (id, vessel_id), UPDATE (vessel_id) ON public.event FROM {_ROLE}")
    op.execute(f"REVOKE SELECT (convoy_id, vessel_id), DELETE ON public.convoy_member FROM {_ROLE}")
    op.execute(f"REVOKE SELECT (id, lead_vessel_id), DELETE ON public.convoy FROM {_ROLE}")
    op.execute(f"REVOKE DELETE ON public.vessel FROM {_ROLE}")
