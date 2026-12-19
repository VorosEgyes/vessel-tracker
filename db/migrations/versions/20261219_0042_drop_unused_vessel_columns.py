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

import sqlalchemy as sa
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


# **A visszaállítandó oszlopok** (a típus a `0001`-gyel egyezik) -> **a
# downgrade csak a struktúrát hozza vissza, az adatot nem** (mint a
# `0036` mintája: a törölt oszlopértékek és a nyers AIS-origin sorok a
# mentésből nyerhetők vissza).
RESTORED_COLUMNS = (
    ("destination", "text"),
    ("destination_port_id", "bigint REFERENCES public.port(id)"),
    ("destination_eta", "timestamptz"),
    ("draught_reference_text", "text"),
    ("gross_tonnage", "numeric(10,2)"),
    ("deadweight_t", "numeric(10,2)"),
    ("teu", "integer"),
    ("ais_class", "char(1)"),
    ("is_passenger_certified", "boolean NOT NULL DEFAULT false"),
    ("has_enclosed_deck", "boolean"),
    ("has_toilet", "boolean"),
    ("has_restaurant", "boolean"),
    ("has_reported_accessibility", "boolean"),
    ("source_id", "bigint REFERENCES public.data_source(id)"),
    ("valid_from", "date"),
    ("valid_to", "date"),
)

# **A `port_vessel` nézet a `0001` definíciója** -> **a `destination`
# és a `home` kapcsolatot adja** (a `destination_port_id` oszlop
# visszaállítása után újra létrehozható).
PORT_VESSEL_VIEW = """
CREATE VIEW public.port_vessel AS
SELECT p.id                AS port_id,
       p.code              AS port_code,
       p.unlocode          AS port_unlocode,
       p.port_type,
       v.id                AS vessel_id,
       v.slug              AS vessel_slug,
       v.sort_name         AS vessel_name,
       v.operator_id,
       'destination'::text AS relation
FROM public.port p
JOIN public.vessel v ON v.destination_port_id = p.id
UNION ALL
SELECT p.id, p.code, p.unlocode, p.port_type,
       v.id, v.slug, v.sort_name, v.operator_id,
       'home'::text
FROM public.port p
JOIN public.vessel v ON v.home_port_id = p.id
"""


def downgrade() -> None:
    # **A struktúra visszaállítása adat nélkül** -> **a `0022`/`0026`
    # downgrade-jeinek a `vt_vessel_editor` oszlopjogokat a felvett,
    # majd el nem dobott oszlopokon kell visszavonniuk** -> **az
    # oszlopoknak és a `destination_port_id` FK-jának léteznie kell**.
    for column, sql_type in RESTORED_COLUMNS:
        op.execute(f"ALTER TABLE public.vessel ADD COLUMN IF NOT EXISTS {column} {sql_type}")

    # **A törölt CHECK-k visszaállítása** (az `ais_class` és a
    # `valid_to >= valid_from` a `0001` szerint).
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                 WHERE conname = 'vessel_ais_class_check'
                   AND conrelid = 'public.vessel'::regclass
            ) THEN
                ALTER TABLE public.vessel
                    ADD CONSTRAINT vessel_ais_class_check
                    CHECK (ais_class IN ('A', 'B', 'C'));
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                 WHERE conname = 'vessel_check'
                   AND conrelid = 'public.vessel'::regclass
            ) THEN
                ALTER TABLE public.vessel
                    ADD CONSTRAINT vessel_check
                    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from);
            END IF;
        END;
        $$
    """)

    # **A `vt_vessel_editor` oszlopjogai** (a `0022` és a `0026`
    # grantjei az újakra) -> **a `DROP COLUMN` a jogokat is eldobta**.
    role_exists = (
        op.get_bind()
        .execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'vt_vessel_editor'"))
        .scalar()
        is not None
    )
    if role_exists:
        op.execute("""
            GRANT SELECT (destination, destination_port_id, destination_eta,
                          draught_reference_text, gross_tonnage, deadweight_t, teu,
                          has_enclosed_deck, has_toilet, has_restaurant,
                          has_reported_accessibility, is_passenger_certified),
                  UPDATE (destination, destination_port_id, destination_eta,
                          draught_reference_text, gross_tonnage, deadweight_t, teu,
                          has_enclosed_deck, has_toilet, has_restaurant,
                          has_reported_accessibility, is_passenger_certified)
            ON public.vessel TO vt_vessel_editor
        """)

    # **A nézet újra létrehozása** (a `destination_port_id` visszatért).
    op.execute("DROP VIEW IF EXISTS public.port_vessel")
    op.execute(PORT_VESSEL_VIEW)
