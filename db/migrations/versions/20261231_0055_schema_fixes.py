"""A P2 séma-hibák javítása.

**A javítások:**
- az azonosító-szinkron trigger a `vessel_identifier` minden UPDATE-jére
  fut (nem csak a `value`, `is_primary`, `valid_to` oszlopokéra) — a
  `vessel_id` és az `identifier_type` változása is számít;
- a `sync_vessel_from_identifiers` BEFORE UPDATE trigger nem nullázza a
  lapos `mmsi`/`eni`/`imo`/`callsign` oszlopokat, ha a hajónak nincs
  aktív primer azonosítója (eddig minden `vessel` UPDATE törölte őket);
- a `port`, `notice`, `article`, `content_text` táblák `updated_at`
  oszlopa megkapja a `set_updated_at` triggert;
- a hiányzó FK-indexek: `terminal(port_id)`, `lock(port_id)`,
  `vessel_alias(vessel_id)`, `convoy(lead_vessel_id)`,
  `notice(notice_type)`, `event(port_id, vessel_id)`,
  `article(category_id)`;
- az `ais_message_raw_hash_uniq` egyediségi index eldobása: a
  `(msg_hash, received_at)` index a particiós kulcsot is tartalmazza,
  így két azonos hash-ű üzenet külön `received_at`-tel nem ütközik, azaz
  nem deduplikál. A valódi dedup a P3 élő ingest tervezésének része.
"""

from alembic import op

revision = "20261231_0055"
down_revision = "20261230_0054"
branch_labels = None
depends_on = None

SYNC_VESSEL_FROM_IDENTIFIERS = """
CREATE OR REPLACE FUNCTION sync_vessel_from_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_mmsi int;
    v_eni text;
    v_imo text;
    v_callsign text;
BEGIN
    SELECT
        max(value) FILTER (WHERE identifier_type = 'mmsi')::int,
        max(value) FILTER (WHERE identifier_type = 'eni'),
        max(value) FILTER (WHERE identifier_type = 'imo')
    INTO v_mmsi, v_eni, v_imo
    FROM vessel_identifier
    WHERE vessel_id = NEW.id
      AND valid_to IS NULL
      AND is_primary;

    IF v_mmsi IS NOT NULL THEN
        NEW.mmsi := v_mmsi;
    END IF;
    IF v_eni IS NOT NULL THEN
        NEW.eni := v_eni;
    END IF;
    IF v_imo IS NOT NULL THEN
        NEW.imo := v_imo;
    END IF;

    SELECT value INTO v_callsign
    FROM vessel_identifier
    WHERE vessel_id = NEW.id
      AND identifier_type = 'callsign'
      AND valid_to IS NULL
    ORDER BY id DESC
    LIMIT 1;

    IF v_callsign IS NOT NULL THEN
        NEW.callsign := v_callsign;
    END IF;

    RETURN NEW;
END;
$$;
"""

SYNC_VESSEL_FROM_IDENTIFIERS_PREVIOUS = """
CREATE OR REPLACE FUNCTION sync_vessel_from_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT
        max(value) FILTER (WHERE identifier_type = 'mmsi')::int,
        max(value) FILTER (WHERE identifier_type = 'eni'),
        max(value) FILTER (WHERE identifier_type = 'imo'),
        (SELECT value FROM (
            SELECT value FROM vessel_identifier
             WHERE vessel_id = NEW.id
               AND identifier_type = 'callsign'
               AND valid_to IS NULL
             ORDER BY id DESC LIMIT 1
         ) latest)
    INTO NEW.mmsi, NEW.eni, NEW.imo, NEW.callsign
    FROM vessel_identifier
    WHERE vessel_id = NEW.id
      AND valid_to IS NULL
      AND is_primary;

    RETURN NEW;
END;
$$;
"""

UPDATED_AT_TABLES = ("port", "notice", "article", "content_text")

INDEXES = (
    ("terminal_port_idx", "terminal", "port_id"),
    ("lock_port_idx", "lock", "port_id"),
    ("vessel_alias_vessel_idx", "vessel_alias", "vessel_id"),
    ("convoy_lead_vessel_idx", "convoy", "lead_vessel_id"),
    ("notice_type_idx", "notice", "notice_type"),
    ("event_port_vessel_idx", "event", "port_id, vessel_id"),
    ("article_category_idx", "article", "category_id"),
)


def _recreate_sync_trigger(columns: str) -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_vessel_sync_identifiers ON vessel_identifier")
    op.execute(f"""
        CREATE TRIGGER trg_vessel_sync_identifiers
            AFTER INSERT OR UPDATE{columns} ON vessel_identifier
            FOR EACH ROW EXECUTE FUNCTION sync_vessel_identifiers()
    """)


def upgrade() -> None:
    op.execute(SYNC_VESSEL_FROM_IDENTIFIERS)
    _recreate_sync_trigger("")

    for table in UPDATED_AT_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
        op.execute(f"""
            CREATE TRIGGER trg_{table}_updated_at
                BEFORE UPDATE ON {table}
                FOR EACH ROW EXECUTE FUNCTION set_updated_at()
        """)

    for name, table, columns in INDEXES:
        op.execute(f"CREATE INDEX {name} ON {table} ({columns})")

    op.execute("DROP INDEX IF EXISTS ais_message_raw_hash_uniq")


def downgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ais_message_raw_hash_uniq "
        "ON ais_message_raw (msg_hash, received_at)"
    )

    for name, _table, _columns in reversed(INDEXES):
        op.execute(f"DROP INDEX IF EXISTS {name}")

    for table in reversed(UPDATED_AT_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")

    op.execute(SYNC_VESSEL_FROM_IDENTIFIERS_PREVIOUS)
    _recreate_sync_trigger(" OF value, is_primary, valid_to")
