"""Az optimista zárás `updated_at` oszlopa és a kapcsolat-ellenőrzés joga.

**A hiba:** a `GET /api/admin/v1/vessels/{id}` és a `PATCH` a
`vessel.updated_at`-et olvassa (a várható verzió ellenőrzéséhez), a
`PATCH` pedig az `operator`/`port` táblán ellenőrzi a megadott `id`-t
(hogy a hiányzó kapcsolat 422 legyen, ne 503). A `vt_vessel_editor`
szerep oszlopszintű SELECT joga viszont egyik oszlopot sem tartalmazta,
így a kérés 503-mal bukott el.

**A javítás:** a `vt_vessel_editor` SELECT jogot kap a
`vessel.updated_at`, valamint az `operator.id` és a `port.id` oszlopra.
"""

from alembic import op

revision = "20261230_0054"
down_revision = "20261230_0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT SELECT (updated_at) ON vessel TO vt_vessel_editor")
    op.execute("GRANT SELECT (id) ON operator TO vt_vessel_editor")
    op.execute("GRANT SELECT (id) ON port TO vt_vessel_editor")


def downgrade() -> None:
    op.execute("REVOKE SELECT (id) ON port FROM vt_vessel_editor")
    op.execute("REVOKE SELECT (id) ON operator FROM vt_vessel_editor")
    op.execute("REVOKE SELECT (updated_at) ON vessel FROM vt_vessel_editor")
