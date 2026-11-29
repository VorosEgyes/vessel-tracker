"""Verify measurement quality events are persisted and deduplicated in PostgreSQL."""

import importlib.util
import os
import sqlite3
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pgserver
import pyais
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from pyais.messages import MessageType5
from sqlalchemy.engine import Connection

from duna.ingest import partitions
from duna.ingest.frames import compute_checksum

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/dev/load_measurement.py"
spec = importlib.util.spec_from_file_location("load_measurement", SCRIPT)
assert spec is not None and spec.loader is not None
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)


@pytest.fixture
def db() -> Iterator[Connection]:
    engine = sa.create_engine(
        os.environ["DATABASE_URL"]
        .replace("postgresql+asyncpg://", "postgresql+psycopg://")
        .replace("postgresql://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()
    engine.dispose()


def test_quality_events_are_persisted_deduplicated_and_reopened(
    db: Connection,
) -> None:
    entity_id = time.time_ns()
    detail = f"parser_error: test {uuid4()}"
    event = {"entity_id": entity_id, "detail": detail}

    loader._record_quality_events(db, [event])
    loader._record_quality_events(db, [event])
    rows = db.execute(
        sa.text("""
        SELECT severity, detail, resolved_at
          FROM data_quality_event
         WHERE entity_type = 'ais_message' AND entity_id = :entity_id
        """),
        {"entity_id": entity_id},
    ).fetchall()
    assert rows == [("warning", detail, None)]

    db.execute(
        sa.text("""
        UPDATE data_quality_event
           SET resolved_at = now()
         WHERE entity_type = 'ais_message' AND entity_id = :entity_id
        """),
        {"entity_id": entity_id},
    )
    loader._record_quality_events(db, [event])
    rows = db.execute(
        sa.text("""
        SELECT resolved_at
          FROM data_quality_event
         WHERE entity_type = 'ais_message' AND entity_id = :entity_id
        """),
        {"entity_id": entity_id},
    ).fetchall()
    assert len(rows) == 2
    assert sum(resolved_at is None for (resolved_at,) in rows) == 1


@pytest.mark.parametrize("source_code", [None, "own-ais-budapest"])
def test_measurement_loader_keeps_mmsi_identity_when_names_collide(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source_code: str | None
) -> None:
    from duna.ingest import decoder

    mmsis = (
        db.execute(
            sa.text("""
            SELECT candidate
            FROM generate_series(800000000, 800000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
            LIMIT 2
        """)
        )
        .scalars()
        .all()
    )
    assert len(mmsis) == 2
    name = f"collision {uuid4().hex}"
    database = tmp_path / "measurement.db"
    body = "AIVDM,1,1,,A,test,0"
    frame = f"!{body}*{compute_checksum(body):02X}"
    with sqlite3.connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea);"
        )
        source.executemany("INSERT INTO ais_state (mmsi) VALUES (?)", [(m,) for m in mmsis])
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?)",
            [(index, mmsi, frame) for index, mmsi in enumerate(mmsis, 1)],
        )
    report = SimpleNamespace(
        shipname=name, callsign="", ship_type=None, imo=None, destination="", draught_m=None
    )
    monkeypatch.setattr(decoder, "decode_static", lambda *args, **kwargs: report)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    assert loader.load_measurement(database, "postgresql://test", source_code=source_code) == 2
    vessels = db.execute(
        sa.text(
            "SELECT id, mmsi, slug, flag_country_code FROM vessel "
            "WHERE mmsi IN :mmsis ORDER BY mmsi"
        ).bindparams(sa.bindparam("mmsis", expanding=True)),
        {"mmsis": mmsis},
    ).all()
    assert len(vessels) == 2
    assert vessels[0].slug != vessels[1].slug
    assert all(v.flag_country_code is None for v in vessels)
    expected_source = (
        db.scalar(sa.text("SELECT id FROM data_source WHERE code = :code"), {"code": source_code})
        if source_code is not None
        else None
    )
    identifiers = db.execute(
        sa.text(
            "SELECT vessel_id, value, source_id FROM vessel_identifier "
            "WHERE vessel_id IN :ids AND identifier_type = 'mmsi' ORDER BY value"
        ).bindparams(sa.bindparam("ids", expanding=True)),
        {"ids": [v.id for v in vessels]},
    ).all()
    assert identifiers == [(v.id, str(v.mmsi), expected_source) for v in vessels]

    report.shipname = f"renamed {uuid4().hex}"
    assert loader.load_measurement(database, "postgresql://test", source_code=source_code) == 2
    assert (
        db.execute(
            sa.text(
                "SELECT id, mmsi, slug, flag_country_code FROM vessel "
                "WHERE mmsi IN :mmsis ORDER BY mmsi"
            ).bindparams(sa.bindparam("mmsis", expanding=True)),
            {"mmsis": mmsis},
        ).all()
        == vessels
    )


@pytest.mark.parametrize("source_code", ["missing-source", "inactive-source"])
@pytest.mark.parametrize("empty", [False, True])
def test_measurement_loader_rejects_unknown_or_inactive_source_before_writing(
    db: Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source_code: str,
    empty: bool,
) -> None:
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea);"
        )
        if not empty:
            source.execute("INSERT INTO ais_state (mmsi) VALUES (812345678)")
            source.execute("INSERT INTO ais_message VALUES (1, 812345678, 5, 'unused')")
    db.execute(
        sa.text("""
            INSERT INTO data_source (code, name, provider, license_type, quality_tier, active)
            VALUES ('inactive-source', 'Test', 'Test', 'own', 'a', false)
        """)
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    with pytest.raises(ValueError, match="Unknown or inactive data source"):
        loader.load_measurement(database, "postgresql://test", source_code=source_code)
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = 812345678")) == 0


@pytest.mark.parametrize(("field", "value"), [("eni", "12345678"), ("imo", "1234567")])
def test_static_import_refuses_to_discard_independent_core_identifier(
    db: Connection, field: str, value: str
) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(840000000, 840000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    vessel_id = db.scalar(
        sa.text(f"""
            INSERT INTO vessel (slug, mmsi, {field}, vessel_type_code, operating_area)
            VALUES (:slug, :mmsi, :value, 'ERI_8000', 'duna') RETURNING id
        """),
        {"slug": f"preserve-core-{uuid4().hex}", "mmsi": mmsi, "value": value},
    )
    with pytest.raises(RuntimeError, match="conflicting core identifiers"):
        loader._write_static_vessel(db, mmsi=mmsi, name="Test", callsign=None, type_code="ERI_8000")
    assert db.execute(
        sa.text(f"SELECT mmsi, {field} FROM vessel WHERE id = :id"), {"id": vessel_id}
    ).one() == (mmsi, value)
    assert not db.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM vessel_identifier WHERE vessel_id = :id)"),
        {"id": vessel_id},
    )


def test_static_import_preserves_matching_identifiers_and_known_flag(db: Connection) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(860000000, 860000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    name = f"preserve-core-{uuid4().hex}"
    source_id = db.scalar(sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'"))
    loader._write_static_vessel(
        db, mmsi=mmsi, name=name, callsign=None, type_code="ERI_8000", source_id=source_id
    )
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    db.execute(
        sa.text("""
            INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:id, 'eni', '12345678', true, 'official'),
                   (:id, 'imo', '1234567', true, 'official')
        """),
        {"id": vessel_id},
    )
    db.execute(
        sa.text("UPDATE vessel SET flag_country_code = 'HU' WHERE id = :id"), {"id": vessel_id}
    )
    callsign = f"call-{uuid4().hex}"
    loader._write_static_vessel(
        db, mmsi=mmsi, name=name, callsign=callsign, type_code="ERI_8000", source_id=source_id
    )
    assert db.execute(
        sa.text("SELECT mmsi, eni, imo, flag_country_code FROM vessel WHERE id = :id"),
        {"id": vessel_id},
    ).one() == (mmsi, "12345678", "1234567", "HU")
    assert (
        db.scalar(
            sa.text("""
                SELECT source_id FROM vessel_identifier
                WHERE vessel_id = :id AND identifier_type = 'callsign' AND value = :value
            """),
            {"id": vessel_id, "value": callsign},
        )
        == source_id
    )


@pytest.mark.parametrize("initial_source_missing", [False, True])
@pytest.mark.parametrize("retry_source_missing", [False, True])
def test_repeated_static_import_does_not_replace_identifier_sources(
    db: Connection, initial_source_missing: bool, retry_source_missing: bool
) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(800000000, 800000099) candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
            LIMIT 1
        """)
    )
    assert mmsi is not None
    initial_source = db.scalar(
        sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'")
    )
    assert initial_source is not None
    other_source = db.scalar(
        sa.text("""
            INSERT INTO data_source (code, name)
            VALUES (:code, 'Synthetic retry source') RETURNING id
        """),
        {"code": f"retry-source-{uuid4().hex}"},
    )
    callsign = f"call-{uuid4().hex}"
    expected_source = None if initial_source_missing else initial_source
    values = {
        "mmsi": mmsi,
        "name": f"source-preservation-{uuid4().hex}",
        "callsign": callsign,
        "type_code": "ERI_8000",
    }
    loader._write_static_vessel(db, **values, source_id=expected_source)
    query = sa.text("""
        SELECT i.id, i.vessel_id, i.identifier_type, i.value, i.source_id, i.origin,
               i.is_primary, i.valid_from, i.valid_to
        FROM vessel_identifier i JOIN vessel v ON v.id = i.vessel_id
        WHERE v.mmsi = :mmsi AND i.identifier_type IN ('mmsi', 'callsign')
        ORDER BY i.identifier_type, i.id
    """)
    before = db.execute(query, {"mmsi": mmsi}).all()
    assert len(before) == 2
    assert {row.identifier_type for row in before} == {"mmsi", "callsign"}
    assert all(row.source_id == expected_source for row in before)
    for _ in range(2):
        loader._write_static_vessel(
            db, **values, source_id=None if retry_source_missing else other_source
        )
        assert db.execute(query, {"mmsi": mmsi}).all() == before


def test_static_import_rejects_mismatched_primary_identifier(db: Connection) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(870000000, 870000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    name = f"conflicting-core-{uuid4().hex}"
    loader._write_static_vessel(db, mmsi=mmsi, name=name, callsign=None, type_code="ERI_8000")
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    db.execute(
        sa.text("""
            INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:id, 'eni', '12345678', true, 'official')
        """),
        {"id": vessel_id},
    )
    db.execute(sa.text("SET LOCAL session_replication_role = replica"))
    db.execute(sa.text("UPDATE vessel SET eni = '87654321' WHERE id = :id"), {"id": vessel_id})
    db.execute(sa.text("SET LOCAL session_replication_role = origin"))
    with pytest.raises(RuntimeError, match="conflicting core identifiers"):
        loader._write_static_vessel(db, mmsi=mmsi, name=name, callsign=None, type_code="ERI_8000")
    assert db.scalar(sa.text("SELECT eni FROM vessel WHERE id = :id"), {"id": vessel_id}) == (
        "87654321"
    )


def test_measurement_slug_collision_fails_without_reassigning_a_vessel(db: Connection) -> None:
    from duna.domain.slug import generate_slug

    mmsi = db.scalar(
        sa.text("""
            SELECT candidate
            FROM generate_series(810000000, 810000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
            LIMIT 1
        """)
    )
    assert mmsi is not None
    name = f"occupied {uuid4().hex}"
    slug = generate_slug(name, mmsi)
    db.execute(
        sa.text("""
            INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code)
            VALUES (:slug, 'ERI_8000', 'duna', (SELECT code FROM country ORDER BY code LIMIT 1))
        """),
        [{"slug": slug}, {"slug": f"{slug}-{mmsi}"}],
    )
    with pytest.raises(RuntimeError, match="Cannot create a unique slug"):
        loader._find_or_create_vessel(db, mmsi=mmsi, name=name, type_code="ERI_8000")
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}) == 0


def test_concurrent_mmsi_and_slug_creation_preserves_identity(db: Connection) -> None:
    schema = f"identity_test_{uuid4().hex}"
    with db.engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        conn.exec_driver_sql(f'CREATE TABLE "{schema}".country (code text PRIMARY KEY)')
        conn.exec_driver_sql(f"INSERT INTO \"{schema}\".country VALUES ('HU')")
        conn.exec_driver_sql(
            f'CREATE TABLE "{schema}".vessel ('
            "id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, "
            "mmsi integer UNIQUE, slug text UNIQUE, sort_name text, "
            "vessel_type_code text, operating_area text, flag_country_code text, "
            "status text, verification_level text)"
        )
    try:

        def create_pair(inputs: list[tuple[int, str]]) -> list[int]:
            barrier = threading.Barrier(2)

            def insert(item: tuple[int, str]) -> int:
                with db.engine.begin() as conn:
                    conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                    barrier.wait(timeout=10)
                    return loader._find_or_create_vessel(
                        conn, mmsi=item[0], name=item[1], type_code="ERI_8000"
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(insert, inputs))

        same_name = create_pair([(850000001, "same name"), (850000002, "same name")])
        assert len(set(same_name)) == 2
        same_mmsi = create_pair([(850000003, "first name"), (850000003, "second name")])
        assert same_mmsi[0] == same_mmsi[1]
        with db.engine.connect() as conn:
            rows = conn.exec_driver_sql(
                f'SELECT id, mmsi, slug FROM "{schema}".vessel ORDER BY mmsi'
            ).all()
        assert len(rows) == 3
        assert [row.id for row in rows] == [*same_name, same_mmsi[0]]
        assert len({row.slug for row in rows}) == 3
    finally:
        with db.engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')


def test_static_import_rejects_mmsi_owned_by_nonprimary_identifier(db: Connection) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(830000000, 830000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    owner = db.scalar(
        sa.text("""
            INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code)
            VALUES (:slug, 'ERI_8000', 'duna', (SELECT code FROM country ORDER BY code LIMIT 1))
            RETURNING id
        """),
        {"slug": f"identifier-owner-{uuid4().hex}"},
    )
    db.execute(
        sa.text("""
            INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:owner, 'mmsi', :mmsi, false, 'official')
        """),
        {"owner": owner, "mmsi": str(mmsi)},
    )
    with pytest.raises(RuntimeError, match="Active MMSI identifier"), db.begin_nested():
        loader._write_static_vessel(
            db,
            mmsi=mmsi,
            name=f"conflict {uuid4().hex}",
            callsign=None,
            type_code="ERI_8000",
        )
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}) == 0
    assert (
        db.scalar(
            sa.text(
                "SELECT vessel_id FROM vessel_identifier WHERE value = :mmsi AND valid_to IS NULL"
            ),
            {"mmsi": str(mmsi)},
        )
        == owner
    )


def test_static_stream_rolls_back_vessels_and_quality_events(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from duna.ingest import decoder

    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(820000000, 820000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate) LIMIT 1
        """)
    )
    event_id = time.time_ns()
    body = "AIVDM,1,1,,A,test,0"
    frame = f"!{body}*{compute_checksum(body):02X}"
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea);"
        )
        source.execute("INSERT INTO ais_state (mmsi) VALUES (?)", (mmsi,))
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?)",
            [(event_id, mmsi, "invalid"), (event_id + 1, mmsi, frame)],
        )
    report = SimpleNamespace(shipname=f"rollback {uuid4().hex}", callsign="", ship_type=None)
    monkeypatch.setattr(decoder, "decode_static", lambda *args, **kwargs: report)

    @contextmanager
    def failing_transaction():
        with db.begin_nested():
            yield db
            assert (
                db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
                == 1
            )
            assert (
                db.scalar(
                    sa.text("SELECT count(*) FROM data_quality_event WHERE entity_id = :id"),
                    {"id": event_id},
                )
                == 1
            )
            raise RuntimeError("injected failure after static writes")

    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=failing_transaction, dispose=lambda: None),
    )
    with pytest.raises(RuntimeError, match="injected failure"):
        loader.load_measurement(database, "postgresql://test")
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}) == 0
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM data_quality_event WHERE entity_id = :id"),
            {"id": event_id},
        )
        == 0
    )


def test_complete_measurement_import_and_retry_on_disposable_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(tmp_path / "postgres", cleanup_mode="delete")
    engine = None
    try:
        url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.chdir(root)
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        config.config_file_name = None
        command.upgrade(config, "head")
        engine = sa.create_engine(url, poolclass=sa.pool.NullPool)

        mmsi = 812345678
        message = MessageType5(
            msg_type=5,
            repeat=0,
            mmsi=mmsi,
            ais_version=0,
            imo=0,
            callsign="TEST123",
            shipname="SYNTHETIC VESSEL",
            ship_type=70,
            to_bow=20,
            to_stern=80,
            to_port=6,
            to_starboard=4,
            epfd=1,
            draught=4.2,
            destination="TEST",
            dte=0,
            month=0,
            day=0,
            hour=0,
            minute=0,
            spare_1=b"",
        )
        frame = "\n".join(pyais.encode_msg(message))
        database = tmp_path / "measurement.db"
        with sqlite3.connect(database) as source:
            source.executescript(
                "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
                "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, received_at);"
                "CREATE TABLE ais_position (msg_id, lat, lon, speed, course, heading);"
            )
            source.execute("INSERT INTO ais_state (mmsi) VALUES (?)", (mmsi,))
            source.executemany(
                "INSERT INTO ais_message VALUES (?, ?, ?, ?, ?)",
                [
                    (1, mmsi, 5, frame, "2040-01-05 00:00:00"),
                    (2, mmsi, 5, "!AIVDM,1,1,,A,broken,0*00", "2040-01-05 00:00:01"),
                    (3, mmsi, 1, None, "2040-01-05 01:00:00"),
                    (4, mmsi, 1, None, "invalid"),
                    (5, mmsi, 1, None, "2040-02-05 01:00:00"),
                ],
            )
            source.executemany(
                "INSERT INTO ais_position VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (3, 47.5, 19.0, 1.5, 30, 40),
                    (4, 47.5, 19.0, 1.5, 30, 40),
                    (5, 48.0, 20.0, 2.5, 60, 70),
                ],
            )

        def snapshot():
            with engine.connect() as conn:
                vessel = conn.execute(
                    sa.text("""
                        SELECT v.id, v.mmsi, v.vessel_type_code, v.flag_country_code, i.name
                        FROM vessel v JOIN vessel_i18n i ON i.vessel_id = v.id AND i.lang = 'hu'
                        WHERE v.mmsi = :mmsi
                    """),
                    {"mmsi": mmsi},
                ).one()
                identifiers = conn.execute(
                    sa.text("""
                        SELECT vi.id, vi.identifier_type, vi.value, vi.origin, ds.code
                        FROM vessel_identifier vi LEFT JOIN data_source ds ON ds.id = vi.source_id
                        WHERE vi.vessel_id = :id ORDER BY vi.identifier_type
                    """),
                    {"id": vessel.id},
                ).all()
                events = conn.execute(
                    sa.text("""
                        SELECT id, entity_type, entity_id, severity, detail, resolved_at
                        FROM data_quality_event
                        WHERE entity_type = 'ais_message' AND entity_id = 2
                    """)
                ).all()
                positions = conn.execute(
                    sa.text("""
                        SELECT ts, msg_type, sog_mps, cog_deg, heading_deg, lat_e7, lon_e7,
                               source_kind
                        FROM position WHERE vessel_id = :id ORDER BY ts
                    """),
                    {"id": vessel.id},
                ).all()
                return vessel, identifiers, events, positions

        with pytest.raises(ValueError):
            loader.load_measurement(database, url, source_code="own-ais-budapest")
        failed = snapshot()
        assert failed[0][1:] == (mmsi, "SOLAS_70", None, "SYNTHETIC VESSEL")
        assert [row[1:] for row in failed[1]] == [
            ("callsign", "TEST123", "ais", "own-ais-budapest"),
            ("mmsi", str(mmsi), "ais", "own-ais-budapest"),
        ]
        assert len(failed[2]) == 1
        assert failed[2][0][1:] == (
            "ais_message",
            2,
            "warning",
            "parser_error: invalid or incomplete AIS frame",
            None,
        )
        assert failed[3] == []
        assert "hibás fragmentum" in capsys.readouterr().err

        with sqlite3.connect(database) as source:
            source.execute(
                "UPDATE ais_message SET received_at = '2040-01-05 01:00:00' WHERE id = 4"
            )
        assert loader.load_measurement(database, url, source_code="own-ais-budapest") == 1
        loaded = snapshot()
        assert loaded[:3] == failed[:3]
        assert loaded[3] == [
            (
                datetime(2040, 1, 5, 1, tzinfo=UTC),
                1,
                Decimal("1.50"),
                Decimal("30.00"),
                Decimal("40.00"),
                475000000,
                190000000,
                "ais",
            ),
            (
                datetime(2040, 2, 5, 1, tzinfo=UTC),
                1,
                Decimal("2.50"),
                Decimal("60.00"),
                Decimal("70.00"),
                480000000,
                200000000,
                "ais",
            ),
        ]
        assert loader.load_measurement(database, url, source_code="own-ais-budapest") == 1
        assert snapshot() == loaded
    finally:
        if engine is not None:
            engine.dispose()
        server.cleanup()


def test_positions_stream_and_replay_transactionally(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class TransactionalEngine:
        fail_after_insert = False

        def connect(self):
            return nullcontext(db)

        @contextmanager
        def begin(self):
            with db.begin_nested():
                yield db
                if self.fail_after_insert:
                    raise RuntimeError("injected failure after insert")
                db.execute(sa.text("DROP TABLE pg_temp.position_stage"))

    engine = TransactionalEngine()
    schema = f"replay_test_{uuid4().hex}"
    db.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    db.exec_driver_sql(
        f'CREATE TABLE "{schema}".position '
        "(LIKE public.position INCLUDING ALL) PARTITION BY RANGE (ts)"
    )
    db.exec_driver_sql(f'CREATE TABLE "{schema}".vessel (id bigint PRIMARY KEY, mmsi bigint)')
    db.exec_driver_sql(f'SET LOCAL search_path TO "{schema}", public')
    mmsi = 100_000_000 + uuid4().int % 800_000_000
    database = tmp_path / "measurement.db"
    connect = sqlite3.connect
    with connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, received_at, type);"
            "CREATE TABLE ais_position (msg_id, lat, lon, speed, course, heading);"
        )
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, ?, ?)",
            [
                (1, mmsi, "2040-01-05 00:00:00", 1),
                (2, mmsi, "2040-01-05 00:00:00", 1),
                (3, mmsi, "2040-03-05 00:00:00", 3),
                (4, 1, "2039-12-05 00:00:00", 1),
                (5, mmsi, "2040-04-05 00:00:00", 1),
                (6, mmsi, "2041-01-05 00:00:00", 5),
            ],
        )
        source.executemany(
            "INSERT INTO ais_position VALUES (?, ?, ?, ?, ?, ?)",
            [
                (1, 47.5, 19.0, 1, 30, 40),
                (2, 47.5, 19.0, 1, 30, 40),
                (3, 48, 20, 60, 361, 361),
                (4, 47.5, 19.0, 1, 30, 40),
                (5, 91, 19.0, 1, 30, 40),
                (6, 47.5, 19.0, 1, 30, 40),
            ],
        )

    class StreamingCursor(sqlite3.Cursor):
        def fetchall(self):
            raise AssertionError("positions must not be materialized")

    class StreamingConnection(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            return self.cursor(factory=StreamingCursor).execute(sql, parameters)

    def streaming_connect(*args, **kwargs):
        return connect(*args, factory=StreamingConnection, **kwargs)

    months_seen: list[list[str]] = []
    ensure_partitions = partitions.ensure_partitions

    def capture_partitions(conn, table, months):
        assert table == "position"
        months_seen.append(months)
        return ensure_partitions(conn, table, months, schema=schema)

    monkeypatch.setattr(sqlite3, "connect", streaming_connect)
    monkeypatch.setattr(partitions, "ensure_partitions", capture_partitions)
    vessel_id = 1
    db.execute(
        sa.text("INSERT INTO vessel (id, mmsi) VALUES (:id, :mmsi)"),
        {
            "id": vessel_id,
            "mmsi": mmsi,
        },
    )

    assert loader.load_positions(engine, database) == 3
    assert loader.load_positions(engine, database) == 3
    assert months_seen == [
        ["203912", "204001", "204002", "204003", "204004"],
        ["203912", "204001", "204002", "204003", "204004"],
    ]
    rows = db.execute(
        sa.text("""
                    SELECT msg_type, sog_mps, cog_deg, heading_deg, lat_e7, lon_e7
                    FROM position WHERE vessel_id = :id ORDER BY ts
                """),
        {"id": vessel_id},
    ).all()
    assert rows == [
        (1, 1, 30, 40, 475000000, 190000000),
        (3, None, None, None, 480000000, 200000000),
    ]
    db.execute(sa.text("DELETE FROM position WHERE vessel_id = :id"), {"id": vessel_id})

    with connect(database) as source:
        source.execute("UPDATE ais_message SET received_at = 'invalid' WHERE id = 4")
    with pytest.raises(ValueError):
        loader.load_positions(engine, database)
    assert len(months_seen) == 2
    assert (
        db.scalar(sa.text("SELECT count(*) FROM position WHERE vessel_id = :id"), {"id": vessel_id})
        == 0
    )

    with connect(database) as source:
        source.execute("UPDATE ais_message SET received_at = '2040-05-05 00:00:00' WHERE id = 4")
    engine.fail_after_insert = True
    with pytest.raises(RuntimeError, match="injected failure"):
        loader.load_positions(engine, database)
    engine.fail_after_insert = False
    assert (
        db.scalar(sa.text("SELECT count(*) FROM position WHERE vessel_id = :id"), {"id": vessel_id})
        == 0
    )
    assert (
        db.scalar(sa.text("SELECT to_regclass(:name)"), {"name": f"{schema}.position_p20400501"})
        is None
    )

    with connect(database) as source:
        source.execute("DELETE FROM ais_message")
    assert loader.load_positions(engine, database) == 0
    assert len(months_seen) == 3
