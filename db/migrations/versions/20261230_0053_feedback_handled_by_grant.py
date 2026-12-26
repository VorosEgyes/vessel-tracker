"""A `feedback.handled_by` írási joga a szerkesztő szerepnek.

**A hiba:** a claim jóváhagyása és elutasítása kitölti a `handled_by`
oszlopot, de a `vt_vessel_editor` csak a `status` és a `handled_at`
oszlopra kapott UPDATE jogot (0026), így a művelet adatbázis-hibával
bukott el.

**A javítás:** a `handled_by` oszlopra is UPDATE jogot kap a
`vt_vessel_editor` szerep.
"""

from alembic import op

revision = "20261230_0053"
down_revision = "20261230_0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT UPDATE (handled_by) ON feedback TO vt_vessel_editor")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (handled_by) ON feedback FROM vt_vessel_editor")
