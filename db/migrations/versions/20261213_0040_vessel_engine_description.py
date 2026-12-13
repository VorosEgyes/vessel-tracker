"""A motor leírása a hajón (a pl. "2x1544 LE").

**A felhasználó kérése (2026-12-13):** „A műszaki adatok közé kerüljön
be teljesítmény = ide jön a motor pl 2x1544 LE".

**A `vessel` táblában a `power_kw` egy SZÁM** (kW) -> **a motor leírása
szabad szöveges forma** (a motorok száma és a lóerük együtt) -> **a
`engine_description` oszlop** -> **a szám megmarad** (a szűrésre és az
összehasonlításra), **a szöveg a megjelenítésre** -> **a UI a szöveget
mutatja, ha van, egyébként a kW-ot**.

**A `0001` migráció FAGYASZTOTT** -> **a változás új migráció**.
"""

from alembic import op

revision = "20261213_0040"
down_revision = "20261213_0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.vessel ADD COLUMN engine_description text")
    # **A SZERKESZTOI JOG** -> **a `vt_vessel_editor` oszlopszintu
    # SELECT es UPDATE jogot oszloponként kap** -> **az uj oszlop
    # utan a joglista is bővül** -> **egyebkent a szerkesztoi nezet
    # 503-as valasz lenne** ("permission denied for table vessel").
    op.execute("""
        GRANT SELECT (engine_description), UPDATE (engine_description)
        ON public.vessel TO vt_vessel_editor
    """)


def downgrade() -> None:
    # **A PostgreSQL az oszlop eldobasakor a reszletes oszlopjogokat is
    # eldobja** -> **a `vt_vessel_editor` a kesobbi oszlopokra nem
    # hagy bent felesleges jogot**.
    op.execute("ALTER TABLE public.vessel DROP COLUMN engine_description")
