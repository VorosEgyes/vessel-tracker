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
from pyais.messages import (
    MessageType1,
    MessageType5,
    MessageType8Dac200Fid10,
    MessageType18,
    MessageType24PartA,
    MessageType24PartB,
    MessageType27,
)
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


def static_report(**overrides: object) -> SimpleNamespace:
    """**A teljes 5-ös statikus AIS-jelentés** (a betöltő minden mezőjét olvassa)."""
    values: dict[str, object] = {
        "message_type": 5,
        "ais_version": 0,
        "imo": None,
        "shipname": "TEST VESSEL",
        "callsign": "",
        "ship_type": None,
        "length_m": None,
        "beam_m": None,
        "draught_m": None,
        "destination": "",
        "eta_month": None,
        "eta_day": None,
        "eta_hour": None,
        "eta_minute": None,
        "epfd": 1,
        "to_bow": None,
        "to_stern": None,
        "to_port": None,
        "to_starboard": None,
        "dte": 0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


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


def test_inland_eni_is_imported_with_origin_and_conflicts_are_not_overwritten(
    db: Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201001500, 201001599) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    eni_values = (
        db.execute(
            sa.text("""
            SELECT candidate::text FROM generate_series(91000000, 91000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE eni = candidate::text)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'eni' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 2
        """)
        )
        .scalars()
        .all()
    )
    assert mmsi is not None and len(eni_values) == 2
    loader._write_static_vessel(
        db, mmsi=mmsi, name=f"test {uuid4().hex}", callsign=None, type_code="ERI_8000"
    )
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    source_id = db.scalar(sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'"))

    def message(eni: str) -> str:
        return "\n".join(
            pyais.encode_msg(
                MessageType8Dac200Fid10(
                    msg_type=8,
                    repeat=0,
                    mmsi=mmsi,
                    spare_1=b"",
                    dac=200,
                    fid=10,
                    vin=eni,
                    length=100,
                    beam=10,
                    shiptype=8010,
                    hazard=5,
                    draught=2,
                    loaded=0,
                    speed_q=False,
                    course_q=False,
                    heading_q=False,
                    spare=b"",
                )
            )
        )

    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.execute(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon)"
        )
        source.execute("CREATE TABLE ais_message (id, mmsi, type, nmea, received_at)")
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 8, ?, ?)",
            [
                (1, mmsi, message(eni_values[0]), "2026-11-30 12:00:00"),
                (2, mmsi, message(eni_values[1]), "2026-11-30 13:00:00"),
                (3, mmsi, message(eni_values[0]), "2026-11-30 11:00:00"),
            ],
        )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    with sqlite3.connect(database) as source:
        source.row_factory = sqlite3.Row
        loader._load_inland_identifiers(db, source, source_id, allowed_mmsis=set())
    assert db.scalar(sa.text("SELECT eni FROM vessel WHERE id = :id"), {"id": vessel_id}) is None
    assert (
        loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest") == 0
    )
    assert (
        loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest") == 0
    )

    assert (
        db.scalar(sa.text("SELECT eni FROM vessel WHERE id = :id"), {"id": vessel_id})
        == (eni_values[0])
    )
    origin = db.execute(
        sa.text("""
            SELECT value_snapshot, source_id, observed_at FROM vessel_data_origin
            WHERE vessel_id = :id AND field_name = 'eni' AND origin = 'ais' AND is_current
        """),
        {"id": vessel_id},
    ).one()
    assert origin == (eni_values[0], source_id, datetime(2026, 11, 30, 12, tzinfo=UTC))
    observations = dict(
        db.execute(
            sa.text("""
                SELECT field_name, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name LIKE 'ais.inland.%'
            """),
            {"id": vessel_id},
        ).all()
    )
    assert observations["ais.inland.convoy_length_m"] == "100.0"
    assert observations["ais.inland.draught_m"] == "2.0"
    assert (
        db.scalar(sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}) is None
    )
    assert (
        db.scalar(
            sa.text("""
            SELECT count(*) FROM data_quality_event
            WHERE entity_type = 'ais_message' AND entity_id = 2
              AND detail = 'identifier_conflict: inland AIS ENI' AND resolved_at IS NULL
        """)
        )
        == 1
    )
    assert "azonosítóütközést" in capsys.readouterr().err


def test_inland_only_vessel_is_created(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201001800, 201001899) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    nmea = "\n".join(
        pyais.encode_msg(
            MessageType8Dac200Fid10(
                msg_type=8,
                repeat=0,
                mmsi=mmsi,
                spare_1=b"",
                dac=200,
                fid=10,
                vin="",
                length=100,
                beam=10,
                shiptype=8010,
                hazard=5,
                draught=2,
                loaded=0,
                speed_q=False,
                course_q=False,
                heading_q=False,
                spare=b"",
            )
        )
    )
    database = tmp_path / "inland-only.db"
    with sqlite3.connect(database) as source:
        source.execute(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon)"
        )
        source.execute("CREATE TABLE ais_message (id, mmsi, type, nmea, received_at)")
        source.execute(
            "INSERT INTO ais_message VALUES (1, ?, 8, ?, ?)",
            (mmsi, nmea, "2026-11-30 12:00:00"),
        )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    assert loader.load_measurement(database, "postgresql://test") == 1
    assert loader.load_measurement(database, "postgresql://test") == 0
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None
    assert not db.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM vessel_i18n WHERE vessel_id = :id)"),
        {"id": vessel_id},
    )


def test_broken_inland_message_records_one_quality_event_per_message(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**Egy hibás belvízi (8-as) üzenet -> EGY minőségi esemény.**

    **A BETÖLTŐ KÉT HELYEN dekódolja a 8-as üzenetet** (a
    `_load_inland_identifiers` ÉS a `_load_ais_observations`) ->
    **mindkettő ugyanazt az üzenetet találja hibásnak** ->
    **a `detail` TÍPUSONKÉTI** (nem az útvonalat mondja) ->
    **a dedup (`entity_id` + `detail`) EGY SORBA vonja a kettőt**.

    **A RÉGI viselkedés:** a `_load_ais_observations` a generikus
    `"decoder_error: invalid AIS payload"` szöveget írta -> **a
    `detail` a kulcs része** -> **két külön sor maradt** ugyanarról
    az üzenetről (a production DB 32 098 sora 16 049 hibás üzenetet
    jelentett).

    **A KÉT KÜLÖNBÖZŐ ÜZENET -> KÉT KÜLÖNBÖZŐ esemény** (az
    `entity_id` a kulcs másik része).
    """
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201001200, 201001299) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    # **a hajót ELŐBB meg kell írni** -> **a `_load_ais_observations`
    # a hajó-id nélkül kihagyja az üzenetet** -> **a decoder-hiba
    # nem kerülne eseményként a táblába** (a productionben a hajó már
    # létezik, ezért mindkét út hibát jelez).
    loader._write_static_vessel(
        db, mmsi=mmsi, name=f"broken {uuid4().hex}", callsign=None, type_code="ERI_8000"
    )

    def broken_message() -> str:
        """**A hibás ENI** (a `decode_inland_static` eldobja) ->
        **mindkét betöltő-út ide jut**."""
        return "\n".join(
            pyais.encode_msg(
                MessageType8Dac200Fid10(
                    msg_type=8,
                    repeat=0,
                    mmsi=mmsi,
                    spare_1=b"",
                    dac=200,
                    fid=10,
                    vin="ABCDEFGH",
                    length=100,
                    beam=10,
                    shiptype=8010,
                    hazard=5,
                    draught=2,
                    loaded=0,
                    speed_q=False,
                    course_q=False,
                    heading_q=False,
                    spare=b"",
                )
            )
        )

    database = tmp_path / "broken-inland.db"
    with sqlite3.connect(database) as source:
        source.execute(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon)"
        )
        source.execute("CREATE TABLE ais_message (id, mmsi, type, nmea, received_at)")
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 8, ?, ?)",
            [
                (1, mmsi, broken_message(), "2026-11-30 12:00:00"),
                (2, mmsi, broken_message(), "2026-11-30 12:05:00"),
            ],
        )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    loader.load_measurement(database, "postgresql://test")

    rows = db.execute(
        sa.text("""
            SELECT entity_id, detail, severity, resolved_at
              FROM data_quality_event
             WHERE entity_type = 'ais_message' AND entity_id IN (1, 2)
             ORDER BY entity_id
        """)
    ).all()
    # **KÉT üzenet -> KÉT esemény** (mindkettő a TÍPUSONKÉTI
    # `detail`-lel) -> **NEM NÉGY** (a generikus szöveg duplázta
    # volna mindkettőt).
    assert rows == [
        (1, "decoder_error: invalid inland AIS payload", "warning", None),
        (2, "decoder_error: invalid inland AIS payload", "warning", None),
    ]
    # **a GENERIKUS szöveg egyáltalán nem keletkezik** -> **a
    # `detail` a hibát mondja, nem azt, melyik úton találtuk meg.**
    assert (
        db.scalar(
            sa.text("""
                SELECT count(*) FROM data_quality_event
                WHERE detail = 'decoder_error: invalid AIS payload'
            """)
        )
        == 0
    )


def test_class_b_parts_are_imported_without_replacing_curated_values(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mmsis = (
        db.execute(
            sa.text("""
        SELECT candidate FROM generate_series(201001900, 201001999) AS candidate
        WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
          AND NOT EXISTS (
              SELECT 1 FROM vessel_identifier
              WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
          )
        LIMIT 4
    """)
        )
        .scalars()
        .all()
    )
    assert len(mmsis) == 4
    loader._write_static_vessel(
        db, mmsi=mmsis[1], name="CURATED NAME", callsign=None, type_code=loader.UNKNOWN_TYPE
    )

    def part_a(name: str) -> str:
        return "\n".join(
            pyais.encode_msg(
                MessageType24PartA(
                    msg_type=24, repeat=0, mmsi=243123456, partno=0, shipname=name, spare_1=b""
                )
            )
        )

    part_b = "\n".join(
        pyais.encode_msg(
            MessageType24PartB(
                msg_type=24,
                repeat=0,
                mmsi=243123456,
                partno=1,
                ship_type=60,
                vendorid="ABC",
                model=1,
                serial=123,
                callsign="HG1234",
                to_bow=10,
                to_stern=15,
                to_port=3,
                to_starboard=4,
                spare_1=b"",
            )
        )
    )
    auxiliary_part_b = "\n".join(
        pyais.encode_msg(
            MessageType24PartB(
                msg_type=24,
                repeat=0,
                mmsi=982431234,
                partno=1,
                ship_type=60,
                vendorid="ABC",
                model=0,
                serial=0,
                callsign="HG9999",
                to_bow=10,
                to_stern=15,
                to_port=3,
                to_starboard=4,
                spare_1=b"",
            )
        )
    )
    extended = "\n".join(
        pyais.encode_dict(
            {
                "type": 19,
                "mmsi": 243123456,
                "shipname": "EXTENDED NAME",
                "ship_type": 60,
                "to_bow": 10,
                "to_stern": 15,
                "to_port": 3,
                "to_starboard": 4,
                "epfd": 1,
                "accuracy": 1,
                "second": 61,
                "raim": 1,
                "dte": 0,
                "assigned": 1,
            }
        )
    )
    empty_extended = "\n".join(pyais.encode_dict({"type": 19, "mmsi": 243123456}))

    def type_5(name: str) -> str:
        return "\n".join(
            pyais.encode_dict({"type": 5, "mmsi": 243123456, "shipname": name, "ship_type": 70})
        )

    database = tmp_path / "class-b.db"
    with sqlite3.connect(database) as source:
        source.execute(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon)"
        )
        source.execute("CREATE TABLE ais_message (id, mmsi, type, nmea, received_at)")
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 24, ?, ?)",
            [
                (1, mmsis[0], part_a("NEW NAME"), "2026-11-30 12:00:00"),
                (2, mmsis[0], part_b, "2026-11-30 12:10:00"),
                (3, mmsis[0], part_a("OLD NAME"), "2026-11-30 11:00:00"),
                (4, mmsis[1], part_a("OTHER NAME"), "2026-11-30 12:00:00"),
                (7, mmsis[2], part_a("NEWER 24"), "2026-11-30 12:30:00"),
                (14, mmsis[3], part_a("LATEST 24"), "2026-11-30 12:30:00"),
                (16, mmsis[1], auxiliary_part_b, "2026-11-30 12:10:00"),
            ],
        )
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 19, ?, ?)",
            [
                (5, mmsis[0], extended, "2026-11-30 12:20:00"),
                (6, mmsis[1], extended, "2026-11-30 12:20:00"),
                (8, mmsis[2], extended, "2026-11-30 12:20:00"),
                (9, mmsis[2], empty_extended, "2026-11-30 12:40:00"),
            ],
        )
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?, ?)",
            [
                (10, mmsis[0], type_5("OLDER FIVE"), "2026-11-30 11:55:00"),
                (11, mmsis[2], type_5("LATEST FIVE"), "2026/11/30 12:50:00"),
                (12, mmsis[2], type_5(""), "2026-11-30 13:00:00"),
                (15, mmsis[3], type_5("OLDER FIVE"), "2026-11-30 12:20:00"),
            ],
        )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest")
    loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest")
    rows = db.execute(
        sa.text("""
        SELECT v.mmsi, i.name FROM vessel v JOIN vessel_i18n i ON i.vessel_id = v.id
        WHERE v.mmsi IN :mmsis ORDER BY v.mmsi
    """).bindparams(sa.bindparam("mmsis", expanding=True)),
        {"mmsis": mmsis},
    ).all()
    assert rows == [
        (mmsis[0], "EXTENDED NAME"),
        (mmsis[1], "CURATED NAME"),
        (mmsis[2], "LATEST FIVE"),
        (mmsis[3], "LATEST 24"),
    ]
    observations = dict(
        db.execute(
            sa.text("""
                SELECT o.field_name, o.value_snapshot FROM vessel_data_origin o
                JOIN vessel v ON v.id = o.vessel_id
                WHERE v.mmsi = :mmsi AND o.field_name LIKE 'ais.24.%'
            """),
            {"mmsi": mmsis[0]},
        ).all()
    )
    assert observations["ais.24.name"] == "NEW NAME"
    assert observations["ais.24.callsign"] == "HG1234"
    assert observations["ais.24.ship_type"] == "60"
    assert observations["ais.24.vendor_id"] == "ABC"
    assert observations["ais.24.model_code"] == "1"
    assert observations["ais.24.serial_code"] == "123"
    assert observations["ais.24.length_m"] == "25.0"
    assert observations["ais.24.to_bow_m"] == "10"
    assert observations["ais.24.to_stern_m"] == "15"
    assert observations["ais.24.to_port_m"] == "3"
    assert observations["ais.24.to_starboard_m"] == "4"
    auxiliary_fields = (
        db.execute(
            sa.text("""
            SELECT o.field_name FROM vessel_data_origin o JOIN vessel v ON v.id = o.vessel_id
            WHERE v.mmsi = :mmsi AND o.field_name LIKE 'ais.24.%'
        """),
            {"mmsi": mmsis[1]},
        )
        .scalars()
        .all()
    )
    assert "ais.24.mothership_mmsi" in auxiliary_fields
    assert "ais.24.to_bow_m" not in auxiliary_fields
    assert "ais.24.to_stern_m" not in auxiliary_fields
    assert "ais.24.to_port_m" not in auxiliary_fields
    assert "ais.24.to_starboard_m" not in auxiliary_fields
    device_values = db.execute(
        sa.text("""
            SELECT o.field_name, o.value_snapshot, o.observed_at, s.code
            FROM vessel_data_origin o JOIN vessel v ON v.id = o.vessel_id
            JOIN data_source s ON s.id = o.source_id
            WHERE v.mmsi = :mmsi AND o.field_name IN
                ('ais.24.vendor_id', 'ais.24.model_code', 'ais.24.serial_code')
              AND o.is_current
            ORDER BY o.field_name
        """),
        {"mmsi": mmsis[1]},
    ).all()
    assert device_values == [
        (field, value, datetime(2026, 11, 30, 12, 10, tzinfo=UTC), "own-ais-budapest")
        for field, value in [
            ("ais.24.model_code", "0"),
            ("ais.24.serial_code", "0"),
            ("ais.24.vendor_id", "ABC"),
        ]
    ]
    extended_observations = dict(
        db.execute(
            sa.text("""
                SELECT o.field_name, o.value_snapshot FROM vessel_data_origin o
                JOIN vessel v ON v.id = o.vessel_id
                WHERE v.mmsi = :mmsi AND o.field_name LIKE 'ais.19.%'
            """),
            {"mmsi": mmsis[0]},
        ).all()
    )
    assert extended_observations == {
        "ais.19.name": "EXTENDED NAME",
        "ais.19.ship_type": "60",
        "ais.19.length_m": "25.0",
        "ais.19.beam_m": "7.0",
        "ais.19.position_device": "1",
        "ais.19.position_accuracy": "1",
        "ais.19.utc_second": "61",
        "ais.19.to_bow_m": "10",
        "ais.19.to_stern_m": "15",
        "ais.19.to_port_m": "3",
        "ais.19.to_starboard_m": "4",
        "ais.19.raim": "1",
        "ais.19.dte": "0",
        "ais.19.assigned": "1",
    }
    assert db.execute(
        sa.text("""
            SELECT s.code, o.observed_at, o.origin
            FROM vessel_data_origin o JOIN vessel v ON v.id = o.vessel_id
            JOIN data_source s ON s.id = o.source_id
            WHERE v.mmsi = :mmsi AND o.field_name = 'ais.19.name' AND o.is_current
        """),
        {"mmsi": mmsis[0]},
    ).one() == ("own-ais-budapest", datetime(2026, 11, 30, 12, 20, tzinfo=UTC), "ais")
    assert db.execute(
        sa.text("""
            SELECT o.value_snapshot, o.observed_at, s.code
            FROM vessel_data_origin o JOIN vessel v ON v.id = o.vessel_id
            JOIN data_source s ON s.id = o.source_id
            WHERE v.mmsi = :mmsi AND o.field_name = 'name.hu' AND o.origin = 'ais'
              AND o.is_current
        """),
        {"mmsi": mmsis[2]},
    ).one() == ("LATEST FIVE", datetime(2026, 11, 30, 12, 50, tzinfo=UTC), "own-ais-budapest")
    flags = db.execute(
        sa.text("""
            SELECT o.field_name, o.value_snapshot, s.code, o.observed_at
            FROM vessel_data_origin o JOIN vessel v ON v.id = o.vessel_id
            JOIN data_source s ON s.id = o.source_id
            WHERE v.mmsi = :mmsi AND o.field_name IN
                ('ais.19.raim', 'ais.19.dte', 'ais.19.assigned') AND o.is_current
            ORDER BY o.field_name
        """),
        {"mmsi": mmsis[2]},
    ).all()
    assert flags == [
        (field, "0", "own-ais-budapest", datetime(2026, 11, 30, 12, 40, tzinfo=UTC))
        for field in ("ais.19.assigned", "ais.19.dte", "ais.19.raim")
    ]
    assert (
        db.scalar(sa.text("SELECT sort_name FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsis[0]})
        == "extended name"
    )
    assert (
        db.scalar(
            sa.text("""
        SELECT count(*) FROM vessel_identifier i JOIN vessel v ON v.id = i.vessel_id
        WHERE v.mmsi = :mmsi AND i.identifier_type = 'callsign' AND i.value = 'HG1234'
    """),
            {"mmsi": mmsis[0]},
        )
        == 1
    )
    assert (
        db.scalar(
            sa.text("""
        SELECT count(*) FROM vessel_data_origin o JOIN vessel v ON v.id = o.vessel_id
        WHERE v.mmsi = :mmsi AND o.field_name IN ('name.hu', 'callsign')
          AND o.observed_at IS NOT NULL AND o.source_id IS NOT NULL
    """),
            {"mmsi": mmsis[0]},
        )
        == 2
    )
    assert (
        db.scalar(
            sa.text("""
        SELECT count(*) FROM data_quality_event
        WHERE entity_id = 6 AND detail = 'field_conflict: AIS 19 name' AND resolved_at IS NULL
    """)
        )
        == 1
    )
    newer = "\n".join(pyais.encode_dict({"type": 19, "mmsi": 243123456, "shipname": "LATER NAME"}))
    with sqlite3.connect(database) as source:
        source.execute(
            "INSERT INTO ais_message VALUES (?, ?, 19, ?, ?)",
            (13, mmsis[0], newer, "2026-11-30 14:00:00"),
        )
    loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest")
    assert (
        db.scalar(
            sa.text("""
            SELECT i.name FROM vessel_i18n i JOIN vessel v ON v.id = i.vessel_id
            WHERE v.mmsi = :mmsi AND i.lang = 'hu'
        """),
            {"mmsi": mmsis[0]},
        )
        == "EXTENDED NAME"
    )
    assert db.execute(
        sa.text("""
            SELECT o.value_snapshot, o.observed_at FROM vessel_data_origin o
            JOIN vessel v ON v.id = o.vessel_id
            WHERE v.mmsi = :mmsi AND o.field_name = 'ais.19.name' AND o.is_current
        """),
        {"mmsi": mmsis[0]},
    ).one() == ("LATER NAME", datetime(2026, 11, 30, 14, tzinfo=UTC))
    assert (
        db.scalar(
            sa.text("""
            SELECT count(*) FROM data_quality_event
            WHERE entity_id = 13 AND detail = 'field_conflict: AIS 19 name'
              AND resolved_at IS NULL
        """)
        )
        == 1
    )


def test_last_reception_uses_latest_valid_message_and_never_goes_backwards(
    db: Connection, tmp_path: Path
) -> None:
    mmsi = db.scalar(
        sa.text("""
        SELECT candidate FROM generate_series(201001100, 201001199) AS candidate
        WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
          AND NOT EXISTS (
              SELECT 1 FROM vessel_identifier
              WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
          )
        LIMIT 1
    """)
    )
    assert mmsi is not None
    loader._write_static_vessel(
        db, mmsi=mmsi, name="EXISTING NAME", callsign=None, type_code=loader.UNKNOWN_TYPE
    )
    database = tmp_path / "receptions.db"
    with sqlite3.connect(database) as source:
        source.row_factory = sqlite3.Row
        source.execute("CREATE TABLE ais_message (id, mmsi, type, received_at)")
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, ?, ?)",
            [
                (1, mmsi, 1, "2026/11/30 11:00:00"),
                (2, mmsi, 24, "2026-11-30T14:00:00+01:00"),
                (3, mmsi, 5, "invalid"),
            ],
        )
        loader._load_last_receptions(db, source)
        assert db.scalar(
            sa.text("SELECT last_ais_received_at FROM vessel WHERE mmsi = :mmsi"),
            {"mmsi": mmsi},
        ) == datetime(2026, 11, 30, 13, tzinfo=UTC)
        source.execute("DELETE FROM ais_message WHERE id = 2")
        loader._load_last_receptions(db, source)
    assert db.scalar(
        sa.text("SELECT last_ais_received_at FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}
    ) == datetime(2026, 11, 30, 13, tzinfo=UTC)
    assert (
        db.scalar(
            sa.text("""
        SELECT count(*) FROM data_quality_event
        WHERE entity_id = 3 AND detail = 'invalid AIS reception timestamp' AND resolved_at IS NULL
    """)
        )
        == 1
    )


def test_inland_eni_does_not_conflict_with_other_vessel_core_identifier(db: Connection) -> None:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201001700, 201001799) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    eni = "38601857"
    assert mmsi is not None
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE eni = :eni"), {"eni": eni}) == 0
    loader._write_static_vessel(
        db, mmsi=mmsi, name=f"test {uuid4().hex}", callsign=None, type_code="ERI_8000"
    )
    db.execute(
        sa.text("""
            INSERT INTO vessel (slug, eni, vessel_type_code, operating_area)
            VALUES (:slug, :eni, 'ERI_8000', 'duna')
        """),
        {"slug": f"other-{uuid4().hex}", "eni": eni},
    )
    body = "AIVDM,1,1,,A,83Wj9l@j2dv=d<N=MhO@S@QU3L00,0"
    frame = f"!{body}*{compute_checksum(body):02X}"
    event_id = time.time_ns()
    with sqlite3.connect(":memory:") as source:
        source.row_factory = sqlite3.Row
        source.execute("CREATE TABLE ais_message (id, mmsi, type, nmea, received_at)")
        source.execute(
            "INSERT INTO ais_message VALUES (?, ?, 8, ?, ?)",
            (event_id, mmsi, frame, "2026-11-30 12:00:00"),
        )
        loader._load_inland_identifiers(db, source, None)

    assert db.scalar(sa.text("SELECT eni FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}) is None
    assert (
        db.scalar(
            sa.text("""
            SELECT count(*) FROM data_quality_event
            WHERE entity_id = :id AND detail = 'identifier_conflict: inland AIS ENI'
        """),
            {"id": event_id},
        )
        == 1
    )


def test_position_only_vessels_are_imported_and_later_named(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from duna.ingest import decoder

    mmsis = (
        db.execute(
            sa.text("""
            SELECT candidate FROM generate_series(201001600, 201001699) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 3
        """)
        )
        .scalars()
        .all()
    )
    assert len(mmsis) == 3
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, ?, '', '2026-11-30 12:00:00')",
            [(1, mmsis[0], 1), (2, mmsis[1], 18), (3, mmsis[2], 21)],
        )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    assert loader.load_measurement(database, "postgresql://test") == 2
    assert loader.load_measurement(database, "postgresql://test") == 2
    vessels = db.execute(
        sa.text(
            "SELECT id, mmsi, slug, sort_name FROM vessel WHERE mmsi IN :mmsis ORDER BY mmsi"
        ).bindparams(sa.bindparam("mmsis", expanding=True)),
        {"mmsis": mmsis},
    ).all()
    assert len(vessels) == 2
    assert all(v.slug == str(v.mmsi) and v.sort_name == "" for v in vessels)
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM vessel_i18n WHERE vessel_id = :id"), {"id": vessels[0].id}
        )
        == 0
    )

    body = "AIVDM,1,1,,A,test,0"
    frame = f"!{body}*{compute_checksum(body):02X}"
    with sqlite3.connect(database) as source:
        source.execute("INSERT INTO ais_state (mmsi) VALUES (?)", (mmsis[0],))
        source.execute(
            "INSERT INTO ais_message VALUES (4, ?, 5, ?, '2026-11-30 12:00:00')",
            (mmsis[0], frame),
        )
    monkeypatch.setattr(
        decoder,
        "decode_static",
        lambda *_args, **_kwargs: static_report(ship_type=0),
    )
    assert loader.load_measurement(database, "postgresql://test") == 2
    assert db.execute(
        sa.text("""
            SELECT v.slug, v.sort_name, i.name FROM vessel v
            JOIN vessel_i18n i ON i.vessel_id = v.id AND i.lang = 'hu'
            WHERE v.mmsi = :mmsi
        """),
        {"mmsi": mmsis[0]},
    ).one() == (str(mmsis[0]), "test vessel", "TEST VESSEL")


@pytest.mark.parametrize("source_code", [None, "own-ais-budapest"])
def test_measurement_loader_keeps_mmsi_identity_when_names_collide(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source_code: str | None
) -> None:
    from duna.domain.slug import generate_slug
    from duna.ingest import decoder

    mmsis = (
        db.execute(
            sa.text("""
            SELECT candidate
            FROM generate_series(201001000, 201001099) AS candidate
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
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        source.executemany("INSERT INTO ais_state (mmsi) VALUES (?)", [(m,) for m in mmsis])
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?, '2026-11-30 12:00:00')",
            [(index, mmsi, frame) for index, mmsi in enumerate(mmsis, 1)],
        )
    report = static_report(shipname=name)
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
    # **a slug a NÉVBŐL készül** (a `02` §8.1a) -> **a névütközés
    # esetén az `mmsi` toldalék** (a `m.id` DESC sorrend -> a második
    # üzenet kapja az egyszerű slug-et).
    base = generate_slug(name, mmsis[0])
    slugs = {v.mmsi: v.slug for v in vessels}
    assert base == generate_slug(name, mmsis[1])
    assert slugs[mmsis[1]] == base
    assert slugs[mmsis[0]] == f"{base}-{mmsis[0]}"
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
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        if not empty:
            source.execute("INSERT INTO ais_state (mmsi) VALUES (812345678)")
            source.execute(
                "INSERT INTO ais_message VALUES (1, 812345678, 5, 'unused', '2026-11-30 12:00:00')"
            )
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
            SELECT candidate FROM generate_series(201001400, 201001499) AS candidate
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
            SELECT candidate FROM generate_series(201001600, 201001699) AS candidate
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
            SELECT candidate FROM generate_series(201001000, 201001099) candidate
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
            SELECT candidate FROM generate_series(201001700, 201001799) AS candidate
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
            FROM generate_series(201001100, 201001199) AS candidate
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
        conn.exec_driver_sql(
            f'CREATE TABLE "{schema}".vessel_identifier ('
            "id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, "
            "vessel_id bigint, identifier_type text, value text, "
            "is_primary boolean, valid_to date, source_id bigint)"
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
            SELECT candidate FROM generate_series(201001300, 201001399) AS candidate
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


def test_static_import_resolves_a_secondary_mmsi_identifier(db: Connection) -> None:
    """**A hajó mellék-MMSI-je** (aktív, nem elsődleges identifier) ->
    **a statikus import nem hoz létre új hajót** -> **a kanonikus hajó
    kapja az adatokat**."""
    primary_mmsi, alias_mmsi = db.execute(
        sa.text("""
            SELECT a.candidate, b.candidate
              FROM generate_series(201002000, 201002099) AS a(candidate)
              JOIN generate_series(201002100, 201002199) AS b(candidate) ON true
             WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi IN (a.candidate, b.candidate))
               AND NOT EXISTS (
                   SELECT 1 FROM vessel_identifier
                    WHERE identifier_type = 'mmsi'
                      AND value IN (a.candidate::text, b.candidate::text)
                      AND valid_to IS NULL
               )
             LIMIT 1
        """)
    ).one()
    source_id = db.scalar(sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'"))
    loader._write_static_vessel(
        db,
        mmsi=primary_mmsi,
        name=f"secondary-{uuid4().hex}",
        callsign=None,
        type_code="ERI_8000",
        source_id=source_id,
    )
    vessel_id = db.scalar(
        sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": primary_mmsi}
    )
    assert vessel_id is not None
    db.execute(
        sa.text("""
            INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:id, 'mmsi', :mmsi, false, 'ais')
        """),
        {"id": vessel_id, "mmsi": str(alias_mmsi)},
    )
    vessels_before = db.scalar(sa.text("SELECT count(*) FROM vessel"))
    callsign = f"call-{uuid4().hex}"
    loader._write_static_vessel(
        db,
        mmsi=alias_mmsi,
        name=f"secondary-alias-{uuid4().hex}",
        callsign=callsign,
        type_code="ERI_8000",
        source_id=source_id,
    )
    assert db.scalar(sa.text("SELECT count(*) FROM vessel")) == vessels_before
    assert (
        db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": alias_mmsi})
        == 0
    )
    assert (
        db.scalar(sa.text("SELECT mmsi FROM vessel WHERE id = :id"), {"id": vessel_id})
        == primary_mmsi
    )
    assert (
        db.scalar(
            sa.text("""
                SELECT vessel_id FROM vessel_identifier
                 WHERE identifier_type = 'mmsi' AND value = :mmsi AND valid_to IS NULL
            """),
            {"mmsi": str(alias_mmsi)},
        )
        == vessel_id
    )
    assert (
        db.scalar(
            sa.text("""
                SELECT vessel_id FROM vessel_identifier
                 WHERE identifier_type = 'callsign' AND value = :callsign AND valid_to IS NULL
            """),
            {"callsign": callsign},
        )
        == vessel_id
    )


def test_static_stream_rolls_back_vessels_and_quality_events(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from duna.ingest import decoder

    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201001200, 201001299) AS candidate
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
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        source.execute("INSERT INTO ais_state (mmsi) VALUES (?)", (mmsi,))
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?, '2026-11-30 12:00:00')",
            [(event_id, mmsi, "invalid"), (event_id + 1, mmsi, frame)],
        )
    report = static_report(shipname=f"rollback {uuid4().hex}")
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


def test_class_a_observations_keep_latest_valid_report_and_are_idempotent(
    db: Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    mmsi = 201002300
    vessel_id = loader._find_or_create_vessel(db, mmsi=mmsi, name="", type_code="ERI_8000")
    report = MessageType1(
        msg_type=1,
        repeat=0,
        mmsi=mmsi,
        status=5,
        turn=0,
        speed=0,
        accuracy=1,
        lon=19,
        lat=47,
        course=0,
        heading=0,
        second=60,
        maneuver=0,
        spare_1=b"",
        raim=1,
        radio=0,
    )
    encoded = pyais.encode_msg(report)[0]
    from duna.ingest.decoder import encode_standard_6bit, payload_to_bits

    fields = encoded.split(",")
    bits = payload_to_bits(fields[5])
    bits[42:50] = [1, 0, 0, 0, 0, 0, 0, 0]
    fields[5] = encode_standard_6bit(
        [int("".join(str(bit) for bit in bits[i : i + 6]), 2) for i in range(0, len(bits), 6)]
    )
    body = ",".join(fields)[1:].split("*")[0]
    frame = f"!{body}*{compute_checksum(body):02X}"
    class_b = MessageType18(
        msg_type=18,
        repeat=0,
        mmsi=mmsi,
        reserved_1=0,
        speed=1,
        accuracy=1,
        lon=19,
        lat=47,
        course=2,
        heading=3,
        second=61,
        reserved_2=0,
        cs=1,
        display=0,
        dsc=1,
        band=0,
        msg22=1,
        assigned=0,
        raim=1,
        radio=12345,
    )
    long_range = MessageType27(
        msg_type=27,
        repeat=0,
        mmsi=mmsi,
        accuracy=1,
        raim=0,
        status=15,
        lon=19,
        lat=47,
        speed=1,
        course=2,
        gnss=1,
        spare_1=b"",
    )
    with sqlite3.connect(":memory:") as source:
        source.row_factory = sqlite3.Row
        source.execute(
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, received_at)"
        )
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, ?, ?, ?)",
            [
                (1, mmsi, 1, frame, "2040-01-05T00:00:00+02:00"),
                (2, mmsi, 1, frame, "2040/01/05 00:00:00"),
                (3, mmsi, 1, "!AIVDM,1,1,,A,broken,0*00", "2040-01-06 00:00:00"),
                (4, mmsi, 18, "\n".join(pyais.encode_msg(class_b)), "2040-01-07 00:00:00"),
                (5, mmsi, 27, "\n".join(pyais.encode_msg(long_range)), "2040-01-08 00:00:00"),
            ],
        )
        # **A megfigyelések a gyűjtőbe mennek** (a `0036` utána a
        # `vessel_data_origin` a tranzakció végén, egy batch upserttel
        # frissül) -> **a flush a hívás után**.
        pending: dict = {}
        loader._load_position_observations(db, source, pending, None)
        loader._load_position_observations(db, source, pending, None)
        loader._flush_pending_origins(db, pending)

    observations = db.execute(
        sa.text("""
            SELECT field_name, value_snapshot, observed_at FROM vessel_data_origin
            WHERE vessel_id = :id AND field_name LIKE 'ais.class_a.%'
        """),
        {"id": vessel_id},
    ).all()
    assert {row.field_name: row.value_snapshot for row in observations} == {
        "ais.class_a.nav_status": "5",
        "ais.class_a.turn_code": "-128",
        "ais.class_a.position_accuracy": "1",
        "ais.class_a.utc_second": "60",
        "ais.class_a.maneuver": "0",
        "ais.class_a.raim": "1",
        "ais.class_a.radio": "0",
    }
    assert {row.observed_at for row in observations} == {datetime(2040, 1, 5, tzinfo=UTC)}
    additional = dict(
        db.execute(
            sa.text("""
                SELECT field_name, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND (field_name LIKE 'ais.18.%' OR field_name LIKE 'ais.27.%')
            """),
            {"id": vessel_id},
        ).all()
    )
    assert additional == {
        "ais.18.position_accuracy": "1",
        "ais.18.utc_second": "61",
        "ais.18.cs": "1",
        "ais.18.display": "0",
        "ais.18.dsc": "1",
        "ais.18.band": "0",
        "ais.18.msg22": "1",
        "ais.18.assigned": "0",
        "ais.18.raim": "1",
        "ais.18.radio": "12345",
        "ais.27.position_accuracy": "1",
        "ais.27.raim": "0",
        "ais.27.nav_status": "15",
        "ais.27.gnss": "1",
    }
    assert "1 hibás AIS pozícióüzenet" in capsys.readouterr().err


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

        mmsi = 201002400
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
            month=1,
            day=6,
            hour=14,
            minute=30,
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
                # **A legutolsó pozíció a `vessel` során** (a `0036`
                # migráció utána nincs `position` előzménytábla) ->
                # **egy sor** (nem a pozíciók listája).
                positions = conn.execute(
                    sa.text("""
                        SELECT last_position_ts, last_sog_mps, last_cog_deg,
                               last_heading_deg, last_lat_e7, last_lon_e7
                        FROM vessel WHERE id = :id
                    """),
                    {"id": vessel.id},
                ).all()
                return vessel, identifiers, events, positions

        # **A legutolsó pozíció** (a `0036` utána a `vessel` során) ->
        # **a két megfigyelésből a frissebb marad** (a `2040-02-05`).
        expected_positions = [
            (
                datetime(2040, 2, 5, 1, tzinfo=UTC),
                Decimal("1.29"),
                Decimal("60.00"),
                Decimal("70.00"),
                480000000,
                200000000,
            ),
        ]
        # **a hibás időbélyeg (a 4. üzenet) nem buktatja el a
        # batch-et** -> **a katalógus és a pozíciók is betöltődnek**
        assert loader.load_measurement(database, url, source_code="own-ais-budapest") == 1
        first_run = snapshot()
        assert first_run[0][1:] == (mmsi, "SOLAS_70", None, "SYNTHETIC VESSEL")
        assert [row[1:] for row in first_run[1]] == [
            ("callsign", "TEST123", "ais", "own-ais-budapest"),
            ("mmsi", str(mmsi), "ais", "own-ais-budapest"),
        ]
        assert len(first_run[2]) == 1
        assert first_run[2][0][1:] == (
            "ais_message",
            2,
            "warning",
            "parser_error: invalid or incomplete AIS frame",
            None,
        )
        assert first_run[3] == expected_positions
        assert "hibás fragmentum" in capsys.readouterr().err

        with sqlite3.connect(database) as source:
            source.execute(
                "UPDATE ais_message SET received_at = '2040-01-05 01:00:00' WHERE id = 4"
            )
        assert loader.load_measurement(database, url, source_code="own-ais-budapest") == 1
        loaded = snapshot()
        assert loaded[:3] == first_run[:3]
        with engine.connect() as conn:
            ais_values = dict(
                conn.execute(
                    sa.text("""
                        SELECT field_name, value_snapshot FROM vessel_data_origin
                        WHERE vessel_id = :id AND field_name LIKE 'ais.5.%'
                    """),
                    {"id": loaded[0].id},
                ).all()
            )
        assert ais_values["ais.5.destination"] == "TEST"
        assert ais_values["ais.5.draught_m"] == "4.2"
        assert ais_values["ais.5.eta_month"] == "1"
        assert ais_values["ais.5.eta_day"] == "6"
        assert ais_values["ais.5.eta_hour"] == "14"
        assert ais_values["ais.5.eta_minute"] == "30"
        assert ais_values["ais.5.ais_version"] == "0"
        assert ais_values["ais.5.to_bow_m"] == "20"
        assert ais_values["ais.5.to_stern_m"] == "80"
        assert ais_values["ais.5.to_port_m"] == "6"
        assert ais_values["ais.5.to_starboard_m"] == "4"
        assert ais_values["ais.5.dte"] == "0"
        assert loaded[3] == expected_positions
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
    # **A legutolsó pozíció a `vessel` során** (a `0036` utána nincs
    # `position` előzménytábla és nincs partíció) -> **a `vessel` a
    # `last_*` mezőkkel**.
    db.exec_driver_sql(
        f'CREATE TABLE "{schema}".vessel ('
        "id bigint PRIMARY KEY, mmsi bigint, "
        "last_position_ts timestamptz, last_lat_e7 integer, last_lon_e7 integer, "
        "last_sog_mps numeric(5,2), last_cog_deg numeric(5,2), "
        "last_heading_deg numeric(5,2), last_geom text, "
        "last_ais_received_at timestamptz)"
    )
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
                (7, mmsi, "2040-03-06 00:00:00", 18),
                (8, mmsi, "2040-03-07 00:00:00", 27),
                (9, mmsi, "2040-03-08 00:00:00", 1),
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
                (7, 48, 20, 120, 0, 0),
                (8, 48, 20, 62, 0, 0),
                (9, 48, 20, 102.2, 0, 0),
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

    monkeypatch.setattr(sqlite3, "connect", streaming_connect)
    vessel_id = 1
    db.execute(
        sa.text("INSERT INTO vessel (id, mmsi) VALUES (:id, :mmsi)"),
        {
            "id": vessel_id,
            "mmsi": mmsi,
        },
    )

    assert loader.load_positions(engine, database) == 6
    assert loader.load_positions(engine, database) == 6
    # **A legutolsó pozíció** (a frissebb `ts`-vel) -> **a `vessel`
    # során** -> **egy érték** (a `position` előzmény helyett).
    rows = db.execute(
        sa.text("""
                    SELECT last_position_ts, last_sog_mps, last_cog_deg,
                           last_heading_deg, last_lat_e7, last_lon_e7
                    FROM vessel WHERE id = :id
                """),
        {"id": vessel_id},
    ).all()
    # **A LEGFRISSEBB pozíció** -> **a `2040-03-08` (a 9. üzenet, a
    # `type=1`) a legfrissebb** -> **a sebessége üres** (a `type=1`
    # üzenetben nincs SOG) -> **a `cog`/`heading` nulla**.
    assert rows == [
        (
            datetime(2040, 3, 8, 0, tzinfo=UTC),
            None,
            Decimal("0.00"),
            Decimal("0.00"),
            480000000,
            200000000,
        ),
    ]
    # **a `last_geom` is a legfrissebb pozícióból** (a lapos mezőkkel
    # együtt, ugyanabban az UPDATE-ben) -> **a pont a 9. üzenet WKT-ja**.
    assert (
        db.scalar(sa.text("SELECT last_geom FROM vessel WHERE id = :id"), {"id": vessel_id})
        == "POINT(20.0000000 48.0000000)"
    )
    db.execute(
        sa.text(
            "UPDATE vessel SET last_position_ts = NULL, last_sog_mps = NULL, "
            "last_cog_deg = NULL, last_heading_deg = NULL, "
            "last_lat_e7 = NULL, last_lon_e7 = NULL WHERE id = :id"
        ),
        {"id": vessel_id},
    )

    with connect(database) as source:
        source.execute("UPDATE ais_message SET received_at = 'invalid' WHERE id = 4")
    # **a hibás időbélyeg nem buktatja el a batch-et** -> **a sor
    # kimarad, az esemény rögzül, a többi betöltődik**
    assert loader.load_positions(engine, database) == 6
    assert db.execute(
        sa.text("""
            SELECT entity_id, detail FROM data_quality_event
            WHERE entity_type = 'ais_message' AND entity_id = 4 AND resolved_at IS NULL
        """)
    ).all() == [(4, "invalid AIS reception timestamp")]
    # **a legutolsó pozíció megvan** (a hibás üzenet kimaradt, a többi betöltődött)
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM vessel WHERE id = :id AND last_position_ts IS NOT NULL"),
            {"id": vessel_id},
        )
        == 1
    )

    with connect(database) as source:
        source.execute("UPDATE ais_message SET received_at = '2040-05-05 00:00:00' WHERE id = 4")
    engine.fail_after_insert = True
    with pytest.raises(RuntimeError, match="injected failure"):
        loader.load_positions(engine, database)
    engine.fail_after_insert = False
    # **a meghiúsult betöltés nem hagyott új pozíciót** (a korábbi
    # betöltés sora megmaradt) -> **a `vessel` `last_position_ts`-e a
    # korábbi érték** -> **a `2040-05-05` (a legfrissebb) NEM került be**.
    assert db.scalar(
        sa.text("SELECT last_position_ts FROM vessel WHERE id = :id"),
        {"id": vessel_id},
    ) == datetime(2040, 3, 8, 0, tzinfo=UTC)

    with connect(database) as source:
        source.execute("DELETE FROM ais_message")
    assert loader.load_positions(engine, database) == 0


def test_positions_drop_the_invalid_course_and_heading_values(
    db: Connection, tmp_path: Path
) -> None:
    """**A 360 fokos course/heading -> `None`** -> **a DB `CHECK` nem
    bukhat el** -> **a pozíció betöltődik, a szögek üresek**."""

    class TransactionalEngine:
        def connect(self):
            return nullcontext(db)

        @contextmanager
        def begin(self):
            with db.begin_nested():
                yield db
                db.execute(sa.text("DROP TABLE IF EXISTS pg_temp.position_stage"))

    engine = TransactionalEngine()
    schema = f"angle_test_{uuid4().hex}"
    db.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    db.exec_driver_sql(
        f'CREATE TABLE "{schema}".vessel ('
        "id bigint PRIMARY KEY, mmsi bigint, "
        "last_position_ts timestamptz, last_lat_e7 integer, last_lon_e7 integer, "
        "last_sog_mps numeric(5,2), "
        "last_cog_deg numeric(5,2) "
        "CHECK (last_cog_deg IS NULL OR (last_cog_deg >= 0 AND last_cog_deg < 360)), "
        "last_heading_deg numeric(5,2) "
        "CHECK (last_heading_deg IS NULL OR (last_heading_deg >= 0 AND last_heading_deg < 360)), "
        "last_geom text, last_ais_received_at timestamptz)"
    )
    db.exec_driver_sql(f'SET LOCAL search_path TO "{schema}", public')
    mmsi = 100_000_000 + uuid4().int % 800_000_000
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, received_at, type);"
            "CREATE TABLE ais_position (msg_id, lat, lon, speed, course, heading);"
        )
        source.execute(
            "INSERT INTO ais_message VALUES (?, ?, ?, ?)",
            (1, mmsi, "2040-01-05 00:00:00", 1),
        )
        source.execute(
            "INSERT INTO ais_position VALUES (?, ?, ?, ?, ?, ?)",
            (1, 47.5, 19.0, 10, 360, 360),
        )
    vessel_id = 1
    db.execute(
        sa.text("INSERT INTO vessel (id, mmsi) VALUES (:id, :mmsi)"),
        {"id": vessel_id, "mmsi": mmsi},
    )

    assert loader.load_positions(engine, database) == 1
    row = db.execute(
        sa.text("""
            SELECT last_lat_e7, last_lon_e7, last_sog_mps, last_cog_deg,
                   last_heading_deg
              FROM vessel WHERE id = :id
        """),
        {"id": vessel_id},
    ).one()
    assert row[0] == 475_000_000
    assert row[1] == 190_000_000
    assert str(row[2]) == "5.14"
    assert row[3] is None
    assert row[4] is None


def measurement_db(tmp_path: Path, messages: list[tuple[int, int, str, str]]) -> Path:
    """**A mérési SQLite teszt-adatbázis** (a `ais_message` a `rxtime`-mal)."""
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        source.executemany("INSERT INTO ais_message VALUES (?, ?, ?, ?, ?)", messages)
    return database


def static_frame() -> str:
    """**Egy érvényes 5-ös statikus AIS-keret** (a dekódert a teszt stubolja)."""
    body = "AIVDM,1,1,,A,test,0"
    return f"!{body}*{compute_checksum(body):02X}"


def free_mmsi(db: Connection, start: int) -> int:
    """**Egy még nem használt hajó-MMSI** (a `vessel`/`vessel_identifier` nélkül)."""
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(:start, :start + 99) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """),
        {"start": start},
    )
    assert mmsi is not None
    return int(mmsi)


def test_measurement_vessel_slug_comes_from_the_name_and_never_changes(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A `slug` a NÉVBŐL készül** (a `02` §8.1a) -> **nem az MMSI-ből.**

    **A név a megfigyelési úton íródik be** -> **a statikus körben nem**
    -> **a slugnek akkor is a névből kell lennie.**
    """
    from duna.domain.slug import generate_slug
    from duna.ingest import decoder

    mmsi = free_mmsi(db, 201003600)
    database = measurement_db(tmp_path, [(1, mmsi, 5, static_frame(), "2026-11-30 12:00:00")])
    name = f"Slug Hajo {uuid4().hex}"
    report = static_report(shipname=name)
    monkeypatch.setattr(decoder, "decode_static", lambda *args, **kwargs: report)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    assert loader.load_measurement(database, "postgresql://test") == 1
    slug = db.scalar(sa.text("SELECT slug FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert slug == generate_slug(name, mmsi)
    assert slug != str(mmsi)
    assert (
        db.scalar(
            sa.text("""
                SELECT i.name FROM vessel_i18n i JOIN vessel v ON v.id = i.vessel_id
                WHERE v.mmsi = :mmsi AND i.lang = 'hu'
            """),
            {"mmsi": mmsi},
        )
        == name
    )

    # **a későbbi átnevezés NEM írja át a slug-et** (a mély link, a F-CAT-07)
    report.shipname = f"Uj Hajo {uuid4().hex}"
    assert loader.load_measurement(database, "postgresql://test") == 1
    assert db.scalar(sa.text("SELECT slug FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}) == slug


def test_a_vessel_first_seen_without_a_type_gets_its_real_type_later(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A hajótípus később kiderülhet** -> **a helyőrzőt frissítjük.**

    **A már ismert típust NEM írjuk felül**, és **az ismeretlent sem
    írjuk rá az ismertre.**
    """
    mmsi = free_mmsi(db, 201003700)
    database = measurement_db(tmp_path, [(1, mmsi, 1, "", "2026-11-30 12:00:00")])
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    def vessel_type() -> str:
        return str(
            db.scalar(
                sa.text("SELECT vessel_type_code FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}
            )
        )

    # **a hajót csak egy pozícióüzenetből látjuk** -> **nincs típusa**
    assert loader.load_measurement(database, "postgresql://test") == 1
    assert vessel_type() == loader.UNKNOWN_TYPE

    with sqlite3.connect(database) as source:
        source.execute(
            "INSERT INTO ais_message VALUES (2, ?, 5, ?, '2026-11-30 13:00:00')",
            (
                mmsi,
                "\n".join(
                    pyais.encode_dict(
                        {"type": 5, "mmsi": mmsi, "shipname": "TYPE HAJO", "ship_type": 70}
                    )
                ),
            ),
        )
    assert loader.load_measurement(database, "postgresql://test") == 1
    assert vessel_type() == "SOLAS_70"

    # **a már ismert típust egy másik típus nem írja felül**
    with sqlite3.connect(database) as source:
        source.execute(
            "INSERT INTO ais_message VALUES (3, ?, 5, ?, '2026-11-30 14:00:00')",
            (
                mmsi,
                "\n".join(
                    pyais.encode_dict(
                        {"type": 5, "mmsi": mmsi, "shipname": "TYPE HAJO", "ship_type": 60}
                    )
                ),
            ),
        )
    loader.load_measurement(database, "postgresql://test")
    assert vessel_type() == "SOLAS_70"

    # **a típus nélküli üzenet nem írja rá az ismeretlent az ismertre**
    with sqlite3.connect(database) as source:
        source.execute(
            "INSERT INTO ais_message VALUES (4, ?, 5, ?, '2026-11-30 15:00:00')",
            (
                mmsi,
                "\n".join(pyais.encode_dict({"type": 5, "mmsi": mmsi, "shipname": "TYPE HAJO"})),
            ),
        )
    loader.load_measurement(database, "postgresql://test")
    assert vessel_type() == "SOLAS_70"


def test_the_loader_reports_the_processed_and_the_newly_created_vessel_counts(
    db: Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """**A feldolgozott és az újonnan létrehozott hajók száma külön.**

    **Az újrafuttatás ugyanannyi hajót feldolgoz, de nem hoz létre
    újat** -> **a kiírás ezt megmutatja.**
    """
    from duna.ingest import decoder

    mmsis = [free_mmsi(db, 201003800 + index) for index in range(2)]
    database = measurement_db(
        tmp_path,
        [
            (index, mmsi, 5, static_frame(), "2026-11-30 12:00:00")
            for index, mmsi in enumerate(mmsis, 1)
        ],
    )
    monkeypatch.setattr(
        decoder, "decode_static", lambda *args, **kwargs: static_report(shipname="COUNT HAJO")
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    assert loader.load_measurement(database, "postgresql://test") == 2
    assert "a feldolgozott hajók: 2 (ebből 2 újonnan létrehozott)" in capsys.readouterr().out
    assert loader.load_measurement(database, "postgresql://test") == 2
    assert "a feldolgozott hajók: 2 (ebből 0 újonnan létrehozott)" in capsys.readouterr().out


def test_a_malformed_position_timestamp_or_a_text_value_skips_the_row(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**Egy hibás sor nem buktatja el a pozíciós batch-et.**

    **A hibás időbélyeg** -> **adatminőségi esemény, a sor kimarad** ->
    **a szöveges érték** -> **`None`** (ismeretlen) -> **nem kivétel.**
    """
    schema = f"row_test_{uuid4().hex}"
    db.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    # **A legutolsó pozíció a `vessel` során** (a `0036` utána nincs
    # `position` előzménytábla) -> **a `vessel` a `last_*` mezőkkel**.
    db.exec_driver_sql(
        f'CREATE TABLE "{schema}".vessel ('
        "id bigint PRIMARY KEY, mmsi bigint, "
        "last_position_ts timestamptz, last_lat_e7 integer, last_lon_e7 integer, "
        "last_sog_mps numeric(5,2), last_cog_deg numeric(5,2), "
        "last_heading_deg numeric(5,2), last_geom text, "
        "last_ais_received_at timestamptz)"
    )
    db.exec_driver_sql(f'SET LOCAL search_path TO "{schema}", public')

    class Engine:
        def connect(self):
            return nullcontext(db)

        @contextmanager
        def begin(self):
            with db.begin_nested():
                yield db

    engine = Engine()
    ensure_partitions = partitions.ensure_partitions

    def capture_partitions(conn, table, months):
        return ensure_partitions(conn, table, months, schema=schema)

    monkeypatch.setattr(partitions, "ensure_partitions", capture_partitions)

    mmsi = 100_000_000 + uuid4().int % 800_000_000
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.executescript(
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, received_at, type);"
            "CREATE TABLE ais_position (msg_id, lat, lon, speed, course, heading);"
        )
        source.executemany(
            "INSERT INTO ais_message VALUES (?, ?, ?, ?)",
            [
                (1, mmsi, "2040-01-05 00:00:00", 1),
                (2, mmsi, "not-a-timestamp", 1),
                (3, mmsi, "2040-01-06 00:00:00", 1),
                (4, mmsi, "2040-01-07 00:00:00", 27),
            ],
        )
        source.executemany(
            "INSERT INTO ais_position VALUES (?, ?, ?, ?, ?, ?)",
            [
                (1, 47.5, 19.0, 1, 30, 40),
                (2, 47.5, 19.0, 1, 30, 40),
                (3, "not-a-number", 19.0, 1, 30, 40),
                (4, 48, 20, 62, 0, 0),
            ],
        )
    db.execute(
        sa.text("INSERT INTO vessel (id, mmsi) VALUES (:id, :mmsi)"), {"id": 1, "mmsi": mmsi}
    )

    # **a hibás időbélyeg és a szöveges koordináta kimarad, a többi betöltődik**
    assert loader.load_positions(engine, database) == 2
    assert db.execute(
        sa.text("""
            SELECT entity_id, detail FROM data_quality_event
            WHERE entity_type = 'ais_message' AND entity_id = 2 AND resolved_at IS NULL
        """)
    ).all() == [(2, "invalid AIS reception timestamp")]
    # **A legutolsó pozíció** (a frissebb `ts`-vel) -> **a `vessel` során**.
    rows = db.execute(
        sa.text("""
            SELECT last_position_ts, last_sog_mps, last_lat_e7, last_lon_e7
            FROM vessel WHERE id = 1
        """)
    ).all()
    # **A legfrissebb pozíció** -> **a `2040-01-07` (a `type=18`, a
    # Class B) a legfrissebb** -> **a sebessége üres** (a Class B
    # statikus üzenetben nincs SOG).
    # **A legfrissebb pozíció** -> **a `type=27` (a hosszú hatótávú
    # üzenet) a legfrissebb** -> **a 12 bites SOG-ja érvényes**
    # (**a 62 csomó**) -> **a sebesség m/s-ben** (a `1852/3600` arány).
    assert rows == [
        (
            datetime(2040, 1, 7, 0, tzinfo=UTC),
            # **a 27-es üzenet 12 bites SOG-ja** -> **a 62 csomó érvényes**
            Decimal("31.90"),
            480000000,
            200000000,
        ),
    ]
