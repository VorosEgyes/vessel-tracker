"""A heti betöltő a hajótest méreteit a kanonikus oszlopokba tölti.

**A kanonikus `vessel.length_m` / `beam_m` csak a még üres oszlopot
tölti** -> **a meglévő értéket semmi nem írja felül**.

**A belvízi 8/200/10 üzenet konvoj-mérete NEM a hajó mérete** -> **a
kanonikus oszlopot nem tölti** (a `test_measurement_quality.py` belvízi
tesztje ezt rögzíti).
"""

import importlib.util
import os
import sqlite3
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pyais
import pytest
import sqlalchemy as sa
from pyais.messages import MessageType5
from sqlalchemy.engine import Connection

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


def _free_mmsi(db: Connection) -> int:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(872000000, 872000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    return int(mmsi)


def _measurement_db(tmp_path: Path, mmsi: int) -> Path:
    """**Egy 5-ös statikus üzenet a mérési SQLite-ben** (a hajótest
    méretei: 20 + 80 = 100 m hossz, 6 + 4 = 10 m szélesség)."""
    message = MessageType5(
        msg_type=5,
        repeat=0,
        mmsi=mmsi,
        ais_version=0,
        imo=0,
        callsign="TEST123",
        shipname="CANONICAL VESSEL",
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
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as source:
        source.execute(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon)"
        )
        source.execute("CREATE TABLE ais_message (id, mmsi, type, nmea, received_at)")
        source.execute("CREATE TABLE ais_position (msg_id, lat, lon, speed, course, heading)")
        source.execute(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?, ?)",
            (1, mmsi, "\n".join(pyais.encode_msg(message)), "2026-12-01 10:00:00"),
        )
    return database


def test_the_measurement_loader_fills_the_empty_canonical_dimensions(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A hajótest méretei a kanonikus oszlopokba kerülnek** (a még
    üres `length_m` / `beam_m`) -> **a nyers AIS-eredet mellett**."""
    mmsi = _free_mmsi(db)
    database = _measurement_db(tmp_path, mmsi)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    assert (
        loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest") == 1
    )

    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None
    row = db.execute(
        sa.text("SELECT length_m, beam_m FROM vessel WHERE id = :id"), {"id": vessel_id}
    ).one()
    assert str(row[0]) == "100.00"
    assert str(row[1]) == "10.00"
    # **a kanonikus méretek eredete is rögzül** (a hajóadatlap
    # megmondja, honnan van az érték)
    origins = dict(
        db.execute(
            sa.text("""
                SELECT field_name, value_snapshot FROM vessel_data_origin
                 WHERE vessel_id = :id AND is_current
                   AND field_name IN ('length_m', 'beam_m')
            """),
            {"id": vessel_id},
        ).all()
    )
    assert origins == {"length_m": "100.00", "beam_m": "10.00"}


def test_the_measurement_loader_fills_the_canonical_draught(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A STATIKUS AIS-merülés a kanonikus `draught_max_m`** (a 5-ös
    üzenet, 0,1 m) -> **a `draught_reference` az `RNW`** (a Duna-hajóknál;
    az `ingest-terv` 9. pont 5) -> **a hajóadatlap megmondja, mire vonatkozik
    a merülés** -> **az eredet is rögzül**.
    """
    mmsi = _free_mmsi(db)
    database = _measurement_db(tmp_path, mmsi)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    assert (
        loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest") == 1
    )

    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None
    row = db.execute(
        sa.text("""
            SELECT draught_max_m, draught_reference FROM vessel WHERE id = :id
        """),
        {"id": vessel_id},
    ).one()
    assert str(row[0]) == "4.20"
    assert row[1] == "RNW"
    origin = db.execute(
        sa.text("""
            SELECT o.value_snapshot, s.code FROM vessel_data_origin o
              JOIN data_source s ON s.id = o.source_id
             WHERE o.vessel_id = :id AND o.field_name = 'draught_max_m'
               AND o.is_current
        """),
        {"id": vessel_id},
    ).one()
    assert origin[0] == "4.20"
    assert origin[1] == "own-ais-budapest"


def test_the_balaton_draught_has_no_rnw_reference(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A Balaton-hajóknál az RNW-értelmezés nem érvényes** (az
    `ingest-terv` 9. pont 5: „a magyar hajóknál értelmes (a Balatonnál
    nem)") -> **a referencia `unknown`**.
    """
    mmsi = _free_mmsi(db)
    type_code = db.scalar(sa.text("SELECT code FROM vessel_type LIMIT 1"))
    assert type_code is not None
    db.execute(
        sa.text("""
            INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code, operating_area)
            VALUES (:mmsi, 'test-balaton-vessel', 'TEST BALATON', :type_code, 'balaton')
        """),
        {"mmsi": mmsi, "type_code": type_code},
    )
    database = _measurement_db(tmp_path, mmsi)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    assert (
        loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest") == 1
    )

    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None
    row = db.execute(
        sa.text("""
            SELECT draught_max_m, draught_reference FROM vessel WHERE id = :id
        """),
        {"id": vessel_id},
    ).one()
    assert str(row[0]) == "4.20"
    assert row[1] == "unknown"


def test_the_measurement_loader_never_overwrites_an_existing_canonical_dimension(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A meglévő kanonikus érték megmarad** (a szerkesztői javítás és a
    CSV import elsőbbséget kap) -> **a betöltő csak a még üres oszlopot
    tölti**."""
    mmsi = _free_mmsi(db)
    database = _measurement_db(tmp_path, mmsi)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda _url: SimpleNamespace(begin=lambda: nullcontext(db), dispose=lambda: None),
    )
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)

    assert (
        loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest") == 1
    )
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None
    # **a szerkesztői érték** (a `vessel_editor` útján kerülne be)
    db.execute(sa.text("UPDATE vessel SET length_m = 88.25 WHERE id = :id"), {"id": vessel_id})

    assert (
        loader.load_measurement(database, "postgresql://test", source_code="own-ais-budapest") == 1
    )
    row = db.execute(
        sa.text("SELECT length_m, beam_m FROM vessel WHERE id = :id"), {"id": vessel_id}
    ).one()
    assert str(row[0]) == "88.25"
    # **a még üres oszlop kitöltődik**
    assert str(row[1]) == "10.00"
