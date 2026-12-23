"""A havi partíciók létrehozásának integrációs tesztje (a `02` §8.1).

**A `02` csak egy konkrét partíciót definiál** -> **a betöltés
előtt a havi partíciókat létre kell hozni** -> **a `default`
partícióba nem írunk** (a TTL azt üríti).

**A `position` a `ts` szerint partícionált** -> **a partíció neve
`position_pYYYYMMDD`** (a `02` §8.1 konvenciója).

**A `0036` migráció utána a `position` előzménytábla nem létezik** ->
**a `vessel` tábla hordozza a legutolsó pozíciót** -> **a partíciós
teszt egy másik partícionált táblán fut** -> **az `ais_message_raw`**
(a `pg_cron` retention jobja is azt kezeli).
"""

import os
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from duna.ingest.partitions import ensure_partitions

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="a DATABASE_URL nincs beállítva -> az integrációs teszt kihagyva",
)


@pytest.fixture(scope="module")
def conn():
    """Egy szinkron kapcsolat (a `ensure_partitions` szinkron)."""
    import sqlalchemy as sa

    from duna.config import get_settings

    engine = sa.create_engine(get_settings().sync_database_url, poolclass=sa.pool.NullPool)
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def test_a_particio_letrejon(conn):
    """**A havi partíció létrejön** -> **a nézetben a helyes határ.**"""
    created = ensure_partitions(conn, "ais_message_raw", ["202612"])
    assert "ais_message_raw_p20261201" in created

    rows = conn.execute(
        sa.text(
            "SELECT pg_get_expr(c.relpartbound, c.oid) AS bound "
            "FROM pg_class c WHERE c.relname = 'ais_message_raw_p20261201'"
        )
    ).all()
    assert rows
    assert "2026-12-01" in rows[0].bound


def test_a_mar_letezo_particio_nem_ujul_kul(conn):
    """**A már létező partíció** -> **nem hozzuk újra** (a `CREATE
    TABLE` elbukna a „already exists" hibával)."""
    ensure_partitions(conn, "ais_message_raw", ["202612"])
    created = ensure_partitions(conn, "ais_message_raw", ["202612"])
    assert "ais_message_raw_p20261201" not in created


def test_a_pozicio_bekerul_a_particioba(conn):
    """**A pozíció a konkrét havi partícióba kerül** (nem a
    `default`-ba) -> **a TTL nem törli.**"""

    ensure_partitions(conn, "ais_message_raw", ["202612"])

    vessel_id = conn.execute(
        sa.text(
            "INSERT INTO vessel (slug, sort_name, vessel_type_code, "
            "operating_area, flag_country_code, status, verification_level) "
            "SELECT 'particio-teszt', 'particio teszt', "
            "(SELECT code FROM vessel_type LIMIT 1), 'duna', "
            "(SELECT code FROM country LIMIT 1), 'active', 'name_only' "
            "ON CONFLICT (slug) DO NOTHING RETURNING id"
        )
    ).first()
    if vessel_id is None:
        vessel_id = conn.execute(
            sa.text("SELECT id FROM vessel WHERE slug = 'particio-teszt'")
        ).first()
    vessel_id = vessel_id[0]

    conn.execute(
        sa.text(
            "INSERT INTO ais_message_raw "
            "(vessel_id, received_at, msg_type, raw_nmea, msg_hash) "
            "VALUES (:vessel_id, '2026-12-15 12:00:00+00', 3, '!AIVDM,1,1,,A,13aG', :msg_hash) "
            "ON CONFLICT DO NOTHING"
        ),
        {"vessel_id": vessel_id, "msg_hash": b"particio-teszt-hash"},
    )

    where = conn.execute(
        sa.text(
            "SELECT tableoid::regclass::text AS part FROM ais_message_raw "
            "WHERE vessel_id = :vessel_id AND received_at = '2026-12-15 12:00:00+00'"
        ),
        {"vessel_id": vessel_id},
    ).first()
    assert where
    assert "ais_message_raw_p20261201" in where.part


@pytest.fixture
def partition_schema(conn):
    conn.execute(sa.text('CREATE SCHEMA "partition test"'))
    conn.execute(
        sa.text(
            'CREATE TABLE "partition test".water_level (ts timestamptz) PARTITION BY RANGE (ts)'
        )
    )
    conn.execute(
        sa.text(
            'CREATE TABLE "partition test".water_level_default '
            'PARTITION OF "partition test".water_level DEFAULT'
        )
    )
    yield "partition test"
    conn.rollback()


def test_schema_and_utc_boundaries_independent_of_session_timezone(conn, partition_schema):
    conn.execute(sa.text("SET LOCAL TIME ZONE 'Europe/Budapest'"))
    assert ensure_partitions(conn, "water_level", ["202612"], schema=partition_schema) == [
        "water_level_p20261201"
    ]
    assert ensure_partitions(conn, "water_level", ["202612"], schema=partition_schema) == []
    conn.execute(
        sa.text('INSERT INTO "partition test".water_level VALUES (:before), (:start), (:end)'),
        {
            "before": datetime(2026, 11, 30, 23, 59, tzinfo=UTC),
            "start": datetime(2026, 12, 1, tzinfo=UTC),
            "end": datetime(2027, 1, 1, tzinfo=UTC),
        },
    )
    rows = conn.execute(
        sa.text('SELECT ts, tableoid::regclass::text FROM "partition test".water_level ORDER BY ts')
    ).all()
    assert [row[1].split(".")[-1] for row in rows] == [
        "water_level_default",
        "water_level_p20261201",
        "water_level_default",
    ]


def test_existing_bounds_with_non_iso_datestyle(conn, partition_schema):
    ensure_partitions(conn, "water_level", ["202612"], schema=partition_schema)
    conn.execute(sa.text("SET LOCAL DateStyle TO 'SQL, DMY'"))
    assert ensure_partitions(conn, "water_level", ["202612"], schema=partition_schema) == []


def test_same_name_in_another_schema_does_not_hide_partition(conn, partition_schema):
    conn.execute(sa.text("CREATE TEMP TABLE water_level_p20270101 (ts timestamptz)"))
    assert ensure_partitions(conn, "water_level", ["202701"], schema=partition_schema) == [
        "water_level_p20270101"
    ]


def test_unrelated_same_name_is_rejected(conn, partition_schema):
    conn.execute(sa.text('CREATE TABLE "partition test".water_level_p20270101 (ts timestamptz)'))
    with pytest.raises(ValueError, match="ütköző objektum"):
        ensure_partitions(conn, "water_level", ["202701"], schema=partition_schema)


def test_existing_partition_with_wrong_bounds_is_rejected(conn, partition_schema):
    conn.execute(
        sa.text(
            'CREATE TABLE "partition test".water_level_p20270101 '
            'PARTITION OF "partition test".water_level '
            "FOR VALUES FROM ('2027-01-02 00:00+00') TO ('2027-02-01 00:00+00')"
        )
    )
    with pytest.raises(ValueError, match="eltérő partícióhatár"):
        ensure_partitions(conn, "water_level", ["202701"], schema=partition_schema)


def test_default_rows_in_new_range_raise_without_losing_data(conn, partition_schema):
    conn.execute(
        sa.text("""INSERT INTO "partition test".water_level VALUES ('2027-01-15 00:00+00')""")
    )
    with conn.begin_nested() as savepoint:
        with pytest.raises(sa.exc.DBAPIError, match="default partition"):
            ensure_partitions(conn, "water_level", ["202701"], schema=partition_schema)
        savepoint.rollback()
    assert (
        conn.execute(
            sa.text('SELECT count(*) FROM "partition test".water_level_default')
        ).scalar_one()
        == 1
    )
