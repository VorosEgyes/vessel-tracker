"""Convert the stored position speeds from knots to m/s.

**A `position.sog_mps` oszlop m/s-t vár, de a régi betöltő az
AIS-catcher `speed` mezőjét csomóban írta be** -> **a már betöltött
pozíciók a nyilvános adatlapon ~1,94-szeres értékkel jelentek meg.**

**Ez a migráció egyszer konvertálja a meglévő sorokat:**
- a `0035` előtt betöltött adatok **csomóban** vannak;
- a `0035` után betöltött adatok **m/s-ben** vannak.

**Az egység a séma kommentjében van jelölve** -> **a migráció idempotens**:
a `COMMENT ON COLUMN` már `unit=mps`-t ír, akkor az átváltás nem fut újra.

**A MŰVELETI sorrend:** a `0035` migrációt **a betöltő újrafuttatása előtt**
kell futtatni -> **a már betöltött sorok csomóban vannak**, az utána
betöltek m/s-ben. (Ha fordított sorrendben történik, az új sorokat is
kétszer konvertálná a migráció.)

**A downgrade NEM fordítható vissza biztonságosan:** a már betöltött sorok
közül nem különíthető el, melyiket konvertálta ez a migráció és melyiket
egy későbbi betöltés. **Üres táblánál a downgrade nem csinál semmit**
(a visszafordíthatósági kapu egy friss adatbázison fut); **adatos
táblánál megáll**, hogy a `csomó -> m/s` átváltás ne forduljon vissza
automatikusan egy félkonvertált adathalmazban.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0035"
down_revision = "20261130_0034"
branch_labels = None
depends_on = None

# **egy csomó = 1852/3600 m/s** (a pontos arany) -> **a betöltő
# (`scripts/dev/load_measurement.py`) is ugyanezt az aranyt használja**
# -> **a ket helyen azonos az atváltas.**
#
# **A SQL-ben a `1852.0 / 3600.0` szerepel** (nem a kerekített
# `0.514444` decimal) -> **a szorzas osztas a PostgreSQL-ben pontos**
# -> **a migralt ertek megegyezik a betöltővel.**
KNOTS_NUMERATOR = 1852.0
KNOTS_DENOMINATOR = 3600.0
KNOTS_TO_MPS = KNOTS_NUMERATOR / KNOTS_DENOMINATOR
# **a SQL-beli szorzas/osztas alakja** (a fenti aranybol -> **nem
# divergalhat a `KNOTS_TO_MPS`-tol**)
KNOTS_TO_MPS_SQL = f"{KNOTS_NUMERATOR} / {KNOTS_DENOMINATOR}"
# **az egységjelölő a kommentben** -> **a migráció ezzel idempotens**
UNIT_MARKER = "unit=mps"
COLUMN_COMMENT = (
    "speed over ground; unit=mps; the values imported before migration 0035 "
    "were stored in knots and were converted by that migration"
)


def _unit_comment() -> str | None:
    # **a `col_description` adja az oszlopkommentet** (a kétargumentumos
    # `obj_description` a katalógus nevét várja, nem az oszlopét)
    return (
        op.get_bind()
        .execute(
            sa.text("""
            SELECT col_description('public.position'::regclass, attnum)
              FROM pg_attribute
             WHERE attrelid = 'public.position'::regclass
               AND attname = 'sog_mps'
        """)
        )
        .scalar()
    )


def upgrade() -> None:
    comment = _unit_comment()
    if comment and UNIT_MARKER in comment:
        # **a konvertálás már megtörtént** -> nincs mit tenni
        return
    op.execute(
        f"""
        UPDATE public.position
           SET sog_mps = round(sog_mps * {KNOTS_TO_MPS_SQL}, 2)
         WHERE sog_mps IS NOT NULL
        """
    )
    op.execute(f"COMMENT ON COLUMN public.position.sog_mps IS '{COLUMN_COMMENT}'")


def downgrade() -> None:
    positions = op.get_bind().execute(sa.text("SELECT count(*) FROM public.position")).scalar()
    if positions:
        raise RuntimeError(
            "The position speeds were converted from knots to m/s and cannot be "
            "converted back automatically; restore the backup before downgrading"
        )
    op.execute("COMMENT ON COLUMN public.position.sog_mps IS NULL")
