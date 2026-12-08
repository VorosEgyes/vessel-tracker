"""Make the vessel_identifier table the single source for the identifiers.

The ``vessel`` table carried four flat identifier columns (``mmsi``,
``eni``, ``imo``, ``callsign``) next to the ``vessel_identifier`` table
that holds the same values with their origin, source and validity. The
flat columns were **dead**: no loader ever wrote them.

The staging database (2026-12-07, 477 vessels) proves it:

- ``vessel.callsign``: 0 of 477 filled, while ``vessel_identifier``
  holds a callsign for 171 vessels;
- ``vessel.eni``: 0 of 477 filled;
- ``vessel.imo``: 4 of 477, all four duplicated in the table with no
  difference;
- ``vessel.mmsi``: 477 of 477, duplicated in the table with no
  difference.

Three consumers read the dead columns and therefore returned nothing:
the vessel detail page (an always-empty identifier panel), the global
search (``Vessel.callsign.icontains(...)`` on a NULL column never
matched, so **searching by callsign never found a vessel**) and the
catalog filter (``Vessel.imo == raw`` / ``Vessel.eni == raw``).

This migration makes the table canonical:

- ``vessel.callsign`` and ``vessel.imo`` are **filled from the table**
  (the active row, the primary one) so the columns stop lying;
- ``vessel.eni`` is **dropped** — no source feeds it and the
  ``vessel_verification`` view already reads the table;
- ``vessel.mmsi`` **stays** — it is the key column (the vessel lookup and
  the ``ON CONFLICT (mmsi)`` upsert depend on it).

The **values are kept**: the identifiers stay in ``vessel_identifier``
(they are the canonical copy), the flat columns become a cache of them.

This migration is **reversible**: the downgrade restores the ``eni``
column and clears the cached ``callsign`` and ``imo`` values (the table
still holds every identifier, so nothing is lost).
"""

import sqlalchemy as sa
from alembic import op

revision = "20261207_0037"
down_revision = "20261205_0036"
branch_labels = None
depends_on = None

# **A `vessel_identifier` tabla aktiv soraibol a lapos oszlopokba**
# -> **a `is_primary` elol van, kulonben a `valid_to IS NULL`** ->
# **a hivojel es az IMO a kanonikus erteket kapja**.
FILL_FLAT_IDENTIFIERS = """
UPDATE vessel v
   SET callsign = i.value
  FROM (
        SELECT DISTINCT ON (vessel_id) vessel_id, value
          FROM vessel_identifier
         WHERE identifier_type = 'callsign'
           AND valid_to IS NULL
           AND value IS NOT NULL
           AND trim(value) <> ''
         ORDER BY vessel_id, is_primary DESC, id DESC
       ) i
  WHERE i.vessel_id = v.id
    AND (v.callsign IS NULL OR trim(v.callsign) = '')
"""

FILL_FLAT_IMO = """
UPDATE vessel v
   SET imo = i.value
  FROM (
        SELECT DISTINCT ON (vessel_id) vessel_id, value
          FROM vessel_identifier
         WHERE identifier_type = 'imo'
           AND valid_to IS NULL
           AND value IS NOT NULL
           AND trim(value) <> ''
         ORDER BY vessel_id, is_primary DESC, id DESC
       ) i
  WHERE i.vessel_id = v.id
    AND (v.imo IS NULL OR trim(v.imo) = '')
"""

# **A TRIGGER FUGGVENYEK** (a `0001` migracio hozta letre) ->
# **a `0037` felulirja oket** -> **a hivojel is bekerul a lapos
# `vessel.callsign` oszlopba** (a `0037` elott a trigger CSAK az
# `is_primary=true` sorokat vette -> **a hivojel `is_primary=false`**
# -> **a lapos oszlop HALOTT volt**).
#
# **A `sync_vessel_identifiers`** (a `vessel_identifier` AFTER trigger):
# **a `vessel` lapos oszlopait a kanonikus tabla aktualis ertekeire
# allitja** -> **a DB garantalja a konzisztenciat** -> **a loadernek
# nem kell a lapos oszlopot kezelnie**.
SYNC_VESSEL_IDENTIFIERS = """
CREATE OR REPLACE FUNCTION sync_vessel_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_vessel_id bigint;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_vessel_id := OLD.vessel_id;
    ELSE
        v_vessel_id := NEW.vessel_id;
    END IF;

    UPDATE vessel v
    SET mmsi = src.mmsi, imo = src.imo, callsign = src.callsign
    FROM (
        SELECT
            max(value) FILTER (WHERE identifier_type = 'mmsi')::int AS mmsi,
            max(value) FILTER (WHERE identifier_type = 'imo')    AS imo,
            (SELECT value FROM (
                SELECT value FROM vessel_identifier
                 WHERE vessel_id = v_vessel_id
                   AND identifier_type = 'callsign'
                   AND valid_to IS NULL
                 ORDER BY id DESC LIMIT 1
             ) latest) AS callsign
        FROM vessel_identifier
        WHERE vessel_id = v_vessel_id
          AND valid_to IS NULL
          AND is_primary
    ) src
    WHERE v.id = v_vessel_id;

    RETURN NULL;   -- AFTER trigger
END;
$$;
"""

# **A `sync_vessel_from_identifiers`** (a `vessel` BEFORE UPDATE
# trigger): a NEW-be betolti az aktualis erteket -> **a `vessel`
# UPDATE no-op** -> **a lan nem rekurál**.
SYNC_VESSEL_FROM_IDENTIFIERS = """
CREATE OR REPLACE FUNCTION sync_vessel_from_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT
        max(value) FILTER (WHERE identifier_type = 'mmsi')::int,
        max(value) FILTER (WHERE identifier_type = 'imo'),
        (SELECT value FROM (
            SELECT value FROM vessel_identifier
             WHERE vessel_id = NEW.id
               AND identifier_type = 'callsign'
               AND valid_to IS NULL
             ORDER BY id DESC LIMIT 1
         ) latest)
    INTO NEW.mmsi, NEW.imo, NEW.callsign
    FROM vessel_identifier
    WHERE vessel_id = NEW.id
      AND valid_to IS NULL
      AND is_primary;

    RETURN NEW;
END;
$$;
"""

# **A `0037` ELOTTI TRIGGER FUGGVENYEK** (a `downgrade` ezeket
# teszi vissza) -> **a `NEW.eni` is a NEW-be kerul** -> **a lapos
# `vessel.eni` oszlop is a kanonikus tablabol szinkronizálódik**.
SYNC_VESSEL_IDENTIFIERS_LEGACY = """
CREATE OR REPLACE FUNCTION sync_vessel_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_vessel_id bigint;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_vessel_id := OLD.vessel_id;
    ELSE
        v_vessel_id := NEW.vessel_id;
    END IF;

    UPDATE vessel v
    SET mmsi = src.mmsi, eni = src.eni, imo = src.imo
    FROM (
        SELECT
            max(value) FILTER (WHERE identifier_type = 'mmsi')::int AS mmsi,
            max(value) FILTER (WHERE identifier_type = 'eni')    AS eni,
            max(value) FILTER (WHERE identifier_type = 'imo')    AS imo
        FROM vessel_identifier
        WHERE vessel_id = v_vessel_id
          AND valid_to IS NULL
          AND is_primary
    ) src
    WHERE v.id = v_vessel_id;

    RETURN NULL;   -- AFTER trigger
END;
$$;
"""

SYNC_VESSEL_FROM_IDENTIFIERS_LEGACY = """
CREATE OR REPLACE FUNCTION sync_vessel_from_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT
        max(value) FILTER (WHERE identifier_type = 'mmsi')::int,
        max(value) FILTER (WHERE identifier_type = 'eni'),
        max(value) FILTER (WHERE identifier_type = 'imo')
    INTO NEW.mmsi, NEW.eni, NEW.imo
    FROM vessel_identifier
    WHERE vessel_id = NEW.id
      AND valid_to IS NULL
      AND is_primary;

    RETURN NEW;
END;
$$;
"""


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


def upgrade() -> None:
    # **0. A TRIGGER FUGGVENYEK FELULIRASA** -> **elobb, mint az
    #    `eni` oszlop torlese** -> **a trigger fuggveny a `NEW.eni`-re
    #    hivatkozik** -> **a `DROP COLUMN` utan a trigger elbukna**
    #    -> **a `CREATE OR REPLACE` a `NEW.eni` nélküli valtozatot
    #    teszi be** -> **a hivojel is bekerul a lapos oszlopba**.
    op.execute(SYNC_VESSEL_IDENTIFIERS)
    op.execute(SYNC_VESSEL_FROM_IDENTIFIERS)

    # **1. a lapos oszlopok FELTOLTEse** (a `vessel_identifier`
    #    tablabol) -> **a halott oszlopok nem hazdnak tovabb**.
    if _column_exists("vessel", "callsign"):
        op.execute(FILL_FLAT_IDENTIFIERS)
    if _column_exists("vessel", "imo"):
        op.execute(FILL_FLAT_IMO)

    # **2. a `vessel.eni` oszlop TOROLESE** -> **nincs adatforrasa**
    #    (0 / 477 kitoltve) -> **a `vessel_verification` nezet MAR a
    #    `vessel_identifier` tablabol olvas** -> **a bizonyossagi
    #    szamitas nem serul** -> **a hajoadatlap az `/identifiers`
    #    vegpont listajabol olvas** -> **egy adat, egy hely**.
    #
    # **A `vessel_eni_uniq` INDEXET IS** -> **a `DROP COLUMN` a
    #    PostgreSQL-ben automatikusan eldobja az oszlopra epulo
    #    indexet** -> **a `DROP INDEX IF EXISTS` a kulonleges
    #    index nevet is kezeli** (a `0037` elotti egyedi index).
    if _column_exists("vessel", "eni"):
        op.execute("ALTER TABLE vessel DROP COLUMN IF EXISTS eni")
    op.execute("DROP INDEX IF EXISTS vessel_eni_uniq")


def downgrade() -> None:
    # **a `vessel.eni` oszlop VISSZA** -> **a `vessel_identifier`
    #    tablaban megvan minden ENI** -> **az oszlop ures marad**
    #    (a `0037` elotti allapot) -> **a hivojel es az IMO lapos
    #    ertekei TORLODNEK** -> **az adat a tablaban megmarad**.
    #
    # **A `vessel_eni_uniq` INDEX VISSZA** (a `0037` elotti allapot).
    if not _column_exists("vessel", "eni"):
        op.execute("ALTER TABLE vessel ADD COLUMN eni char(8)")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS vessel_eni_uniq
            ON vessel (eni) WHERE eni IS NOT NULL
        """
    )
    op.execute("UPDATE vessel SET callsign = NULL, imo = NULL")

    # **A TRIGGER FUGGVENYEK VISSZA** (a `0037` elotti valtozat) ->
    # **a `NEW.eni` is a NEW-be kerul** -> **a lapos `vessel.eni`
    # oszlop is a kanonikus tablabol szinkronizálódik** ->
    # **a `0037` elotti allapot**.
    op.execute(SYNC_VESSEL_IDENTIFIERS_LEGACY)
    op.execute(SYNC_VESSEL_FROM_IDENTIFIERS_LEGACY)
