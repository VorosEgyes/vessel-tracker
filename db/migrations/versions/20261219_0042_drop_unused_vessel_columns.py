"""Drop the unused vessel columns and the raw AIS origin rows.

**A hajóadatlap minimal változata (a 2026-12-13-i kérés) után a
`vessel` tábla 16 oszlopa nem használt** -> **a törlésük csökkenti a
sémát**:

- a célállomás három mezője (`destination`, `destination_port_id`,
  `destination_eta`),
- a merülés referenciájának szövege (`draught_reference_text`),
- a tonnatartalom (`gross_tonnage`, `deadweight_t`, `teu`),
- a felszereltség és az engedély jelzői (`has_enclosed_deck`,
  `has_toilet`, `has_restaurant`, `has_reported_accessibility`,
  `is_passenger_certified`),
- az AIS-osztály (`ais_class`),
- az általános verziómezők (`source_id`, `valid_from`, `valid_to`).

**A `port_vessel` nézet a `destination_port_id`-re épül** -> **a
nézetet előbb kell eldobni** (a `DROP COLUMN` különben függőségi
hibával bukna). **A nézetet a kód nem használja** -> **a kikötői lista
a `home_port_id` alapján megy tovább**.

**A nyers AIS-forrásadatok** (`vessel_data_origin.field_name LIKE
'ais.%'`) **törlődnek** -> **a forrás (`data_source`) megmarad**, csak
a mezőnkénti nyers AIS-sorok mennek el.

**A MIGRÁCIÓ NEM VISSZAFORDÍTHATÓ** -> **a törölt sorok és oszlopadatok
nem állíthatók vissza** -> **a `downgrade` üres** (a mentésből lehet
visszanyerni).
"""

from alembic import op

revision = "20261219_0042"
down_revision = "20261215_0041"
branch_labels = None
depends_on = None

# **A törlendő oszlopok** (a `vessel` tábláról) -> **a sorrend nem
# számít**, a CHECK (`valid_to >= valid_from`) az oszlopokkal együtt
# tűnik el.
DROPPED_COLUMNS = (
    "destination",
    "destination_port_id",
    "destination_eta",
    "draught_reference_text",
    "gross_tonnage",
    "deadweight_t",
    "teu",
    "ais_class",
    "is_passenger_certified",
    "has_enclosed_deck",
    "has_toilet",
    "has_restaurant",
    "has_reported_accessibility",
    "source_id",
    "valid_from",
    "valid_to",
)


def upgrade() -> None:
    # **A nézet előbb** -> **a `destination_port_id` oszlopfüggősége
    # miatt** (a `DROP COLUMN` a nézetre hivatkozó oszlopot nem engedi
    # eldobni).
    op.execute("DROP VIEW IF EXISTS public.port_vessel")
    for column in DROPPED_COLUMNS:
        op.execute(f"ALTER TABLE public.vessel DROP COLUMN IF EXISTS {column}")
    # **A nyers AIS-forrásadatok törlése** -> **a `data_source` sorok
    # maradnak** (a forrás a jövőben is hivatkozható).
    op.execute(
        """
        DELETE FROM public.vessel_data_origin
         WHERE field_name LIKE 'ais.%'
        """
    )


def downgrade() -> None:
    # **A törölt sorok és oszlopadatok visszaállítása nem lehetséges**
    # -> **a downgrade nem hozza vissza őket**.
    pass
