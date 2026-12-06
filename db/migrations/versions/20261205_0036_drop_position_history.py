"""Replace the position history table with the last known state on the vessel.

The R1 catalog needs the **last** position of a vessel, not its movement
history: the feature scope has no map and no route planning, and every
query that touches ``position`` asks for the newest row only (the
``vessel_last_position`` view, the ``moving`` filter, the vessel detail).

Keeping the history had three costs that the deployment cannot carry:

- the ``position`` table held 1 488 831 rows and grew ~27 million rows a
  month, which made the VPS disk size a **release blocker**;
- its primary key ``(vessel_id, ts)`` silently dropped the second
  receiver's report for the same vessel and second, so overlapping
  receiver sites lost data;
- the ``DISTINCT ON`` view made every catalog query scan a partition.

The last known state moves onto ``vessel`` itself. The receiver already
publishes exactly that state (the ``ais_state`` table of the AIS-catcher
receiver), so the ingest writes one row per vessel instead of millions of
position rows.

The upsert keeps the **newer** observation: a receiver site that reports
an older position never overwrites a newer one.

This migration is **not reversible by re-creating the dropped rows**: the
downgrade restores the empty ``position`` table and its partitions, but
the history itself is gone. Restore the backup to recover it.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261205_0036"
down_revision = "20261130_0035"
branch_labels = None
depends_on = None

# **a `vessel` új oszlopai** (a legutolsó pozíció)
LAST_POSITION_COLUMNS = (
    ("last_lat_e7", "integer"),
    ("last_lon_e7", "integer"),
    ("last_sog_mps", "numeric(5,2)"),
    ("last_cog_deg", "numeric(5,2)"),
    ("last_heading_deg", "numeric(5,2)"),
    ("last_nav_status", "integer"),
)

# **a `position` tabla oszlopai** (a downgrade a reszket ugyancsak
# visszaallitja, hogy a schema forrasfajl es a migracio egyezzen)
POSITION_COLUMNS = (
    ("vessel_id", "bigint NOT NULL"),
    ("ts", "timestamptz NOT NULL"),
    ("msg_type", "smallint"),
    ("msg_subtype", "smallint"),
    ("geom", "geometry(Point,4326)"),
    ("sog_mps", "numeric(5,2)"),
    ("cog_deg", "numeric(5,2)"),
    ("heading_deg", "numeric(5,2)"),
    ("nav_status", "integer"),
    ("rot_deg", "numeric(5,2)"),
    ("ais_accuracy_m", "numeric(5,1)"),
    ("lat_e7", "integer"),
    ("lon_e7", "integer"),
    ("river_km", "numeric(8,3)"),
    ("river_section_id", "bigint"),
    ("basin_id", "bigint"),
    ("shoreline_km", "numeric(8,3)"),
    ("source_id", "bigint"),
    ("source_kind", "text NOT NULL DEFAULT 'ais'"),
    ("ingested_at", "timestamptz NOT NULL DEFAULT now()"),
)

# **a `vessel_last_position` nezet uj definicioja** (a `vessel` soraira
# mutat -> **a `DISTINCT ON` megszunik** -> a kerdezesek gyorsabbak)
LAST_POSITION_VIEW = """
CREATE VIEW vessel_last_position AS
SELECT id AS vessel_id,
       last_position_ts AS ts,
       last_geom AS geom,
       last_sog_mps AS sog_mps,
       last_river_km AS river_km,
       home_river_section_id AS river_section_id,
       home_basin_id AS basin_id,
       NULL::numeric AS shoreline_km,
       'ais'::text AS source_kind,
       now() - last_position_ts AS age,
       last_lat_e7 AS lat_e7,
       last_lon_e7 AS lon_e7,
       last_cog_deg AS cog_deg,
       last_heading_deg AS heading_deg,
       last_nav_status AS nav_status
FROM vessel
"""
# **A NEZET OSZLOPAI A `db/ddl/schema-source.md`-BEN DEFINIALT
# `vessel_last_position`-NAL EGYEZNEK** -> **a `ddl-validate` a
# schema-source-t validalja (a bővített nézetet)**, de **a migráció
# a `LAST_POSITION_VIEW`-t hozza létre** -> **ha a ketto elter, a
# migracio UTAN a DB nezet mas oszlopokat ad, mint amire a kod
# (a `vessel_detail_repo.py`) epul** -> **a `just ddl-validate` ezt
# NEM fogja meg** (a schema-source-t nez, nem a migraciot).
#
# **A `vessel_detail_repo.py` a `lat_e7`/`lon_e7`/`sog_mps`/`cog_deg`/
# `heading_deg`/`source_kind` oszlopokat keresi a nezetben** -> **a
# migracionak is ezeket kell adnia**.

# **A `downgrade` utani nézet** (a `vessel.last_geom` oszlop NEM létezik
# -> **a nézet a `position` előzménytáblára mutat** (a `0036` előtti
# állapot) -> **a `last_geom` helyett a `position.geom`).
LAST_POSITION_VIEW_LEGACY = """
CREATE VIEW vessel_last_position AS
SELECT DISTINCT ON (vessel_id)
       vessel_id,
       ts,
       geom,
       sog_mps,
       river_km,
       river_section_id,
       basin_id,
       shoreline_km,
       source_kind,
       now() - ts AS age
FROM position
ORDER BY vessel_id, ts DESC
"""


def _has_postgis(conn) -> bool:
    """A `postgis` extension elérhető-e az adatbázisban.

    **A `0001` migráció mintája** -> **ahol nincs PostGIS** (a
    fejlesztői `pgserver`), **a `geometry(Point,4326)` típus `text`-re
    cserélődik** -> **a migráció minden környezetben fut**.
    """
    return (
        conn.execute(
            sa.text(
                """
                SELECT 1
                  FROM pg_extension
                 WHERE extname = 'postgis'
                """
            )
        ).scalar()
        is not None
    )


def _column_exists(table: str, column: str) -> bool:
    return (
        op.get_bind()
        .execute(
            sa.text(
                """
                SELECT 1
                  FROM information_schema.columns
                 WHERE table_schema = 'public'
                   AND table_name = :table
                   AND column_name = :column
                """
            ),
            {"table": table, "column": column},
        )
        .scalar()
        is not None
    )


def _table_exists(table: str) -> bool:
    return (
        op.get_bind()
        .execute(
            sa.text(
                """
                SELECT 1
                  FROM information_schema.tables
                 WHERE table_schema = 'public'
                   AND table_name = :table
                """
            ),
            {"table": table},
        )
        .scalar()
        is not None
    )


def _view_exists(view: str) -> bool:
    return (
        op.get_bind()
        .execute(
            sa.text(
                """
                SELECT 1
                  FROM information_schema.views
                 WHERE table_schema = 'public'
                   AND table_name = :view
                """
            ),
            {"view": view},
        )
        .scalar()
        is not None
    )


def upgrade() -> None:
    # **1. a `vessel` uj oszlopai** (a `last_position_ts` es a
    #    `last_river_km` mar a `0002` migracioban letre jott)
    for name, sql_type in LAST_POSITION_COLUMNS:
        if not _column_exists("vessel", name):
            op.execute(f"ALTER TABLE vessel ADD COLUMN {name} {sql_type}")

    # **a pont geometriaja** (a PostGIS) -> **a `CREATE EXTENSION` a
    # `0001` migracioban mar megtortent** -> **ahol nincs PostGIS**
    # (a fejlesztoi `pgserver`), **a `text` tipusra cserelunk**
    # (a `0001` `_strip_gis` preprocesszora ugyanezt teszi).
    if not _column_exists("vessel", "last_geom"):
        geom_type = "geometry(Point,4326)" if _has_postgis(op.get_bind()) else "text"
        op.execute(f"ALTER TABLE vessel ADD COLUMN last_geom {geom_type}")

    # **2. a `vessel_last_position` nezet eldobása** (a `position` tablan
    #    alapszik -> **elobb a nezet kell torolni**)
    if _view_exists("vessel_last_position"):
        op.execute("DROP VIEW vessel_last_position")

    # **3. a `position` tabla (a particiokkal egyutt) torlese**
    #    (a `DROP TABLE ... CASCADE` a particiokat is eldobja ->
    #    **a `position_default` a `DROP`- utan nem ltezik**)
    if _table_exists("position"):
        op.execute("DROP TABLE position CASCADE")

    # **4. uj nezet a `vessel` soraira**
    op.execute(LAST_POSITION_VIEW)


def downgrade() -> None:
    # **a pozicio-elozmeny a DROP-pal ELVONULT** -> **a `position`
    #    tabla uresen jonnek vissza** -> **a historiat a MENTES
    #    visszaallitasabol lehet visszafejteni**
    if _view_exists("vessel_last_position"):
        op.execute("DROP VIEW vessel_last_position")

    if not _table_exists("position"):
        # **A geometria tipus a PostGIS elerhetosegeről fugg** ->
        # **ahol nincs PostGIS (a fejlesztoi `pgserver`), `text`** ->
        # **a `downgrade` minden kornyezetben fut** (a `0001` mintaja).
        geom_type = "geometry(Point,4326)" if _has_postgis(op.get_bind()) else "text"
        columns = ", ".join(
            f"{name} {geom_type if name == 'geom' else sql_type}"
            for name, sql_type in POSITION_COLUMNS
        )
        op.execute(
            f"""
            CREATE TABLE position (
                {columns},
                PRIMARY KEY (vessel_id, ts)
            )
            """
        )

    # **a `vessel` uj oszlopai** (a `last_geom` a PostGIS-hoz kell ->
    #    **a `DROP COLUMN` a geometriat is eldobja**)
    #
    # **A SORREND:** **a nézetet ELDOBNI** (a `DROP COLUMN` előtt -> **a
    # nézet nem hivatkozhat nem létező oszlopra**) -> **az oszlopokat
    # TÖRÖLNI** -> **a nézetet ÚJRA LÉTREHOZNI** (a `position`
    # előzménytáblára mutatva, mint a `0036` előtti állapot).
    for name, _ in LAST_POSITION_COLUMNS:
        op.execute(f"ALTER TABLE vessel DROP COLUMN IF EXISTS {name}")
    op.execute("ALTER TABLE vessel DROP COLUMN IF EXISTS last_geom")

    op.execute(LAST_POSITION_VIEW_LEGACY)
