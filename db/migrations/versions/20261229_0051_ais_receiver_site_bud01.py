"""A bud01 AIS-vevo telephelye (a watchdog A3 heartbeat-jenek celja).

**Az `ais_receiver_site` tabla a semaban van, de eddig egyetlen sor sem
volt benne** -> **a napi betolto (`scripts/dev/load_state.py`) nem tudta
frissiteni a `last_seen_at` mezot** -> **a watchdog A3 ellenorzese nem
tudott riasztani a vevo kiesesere** (a `docs/fejlesztesi-iranyok.md`
17. pontja).

**A `bud01` sor a `DUNA` vizszonyathoz es az `own-ais-budapest`
adatforrashoz kotodik, `status = 'active'`** -> **a napi betoltes a CSV
legfrissebb `received_at`-jebol irja a `last_seen_at`-et** -> **a
beallitott `STALE_RECEIVER_INTERVAL` (30 ora) melletti A3 riasztas a
vevo kieseset jelzi**.

**A `0001` migracio FAGYASZTOTT** -> minden valtozas uj migracio.
"""

from alembic import op

revision = "20261229_0051"
down_revision = "20261228_0050"
branch_labels = None
depends_on = None

SEED_SQL = """
INSERT INTO public.ais_receiver_site (code, name, waterway_id, status, source_id)
SELECT 'bud01', 'Budapest - bud01', w.id, 'active', s.id
  FROM public.waterway w, public.data_source s
 WHERE w.code = 'DUNA' AND s.code = 'own-ais-budapest'
ON CONFLICT (code) DO NOTHING
"""


def upgrade() -> None:
    op.execute(SEED_SQL)


def downgrade() -> None:
    op.execute("DELETE FROM public.ais_receiver_site WHERE code = 'bud01'")
