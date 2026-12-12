"""A napi betöltő írja a statikus AIS-mezők eredetét a `vessel_data_origin`-ba."""

import importlib.util
import os
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/dev/load_state.py"
spec = importlib.util.spec_from_file_location("load_state", SCRIPT)
assert spec is not None and spec.loader is not None
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)

CSV_HEADER = (
    "mmsi,received_at,first_seen,lat,lon,speed,course,heading,status,"
    "shipname,callsign,shiptype,imo,draught,destination,"
    "to_bow,to_stern,to_port,to_starboard"
)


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


def test_the_state_loader_writes_the_raw_ais_origins(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    assert mmsi is not None
    csv_path = tmp_path / "state-20261201-1000.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/01 10:00:00,,47.5,19.04,0,,,0,"
        "TEST STATE,HG1234,70,,4.5,BUDAPEST,10,15,3,4\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1

    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None
    origins = dict(
        db.execute(
            sa.text("""
                SELECT field_name, value_snapshot FROM vessel_data_origin
                 WHERE vessel_id = :id AND is_current
            """),
            {"id": vessel_id},
        ).all()
    )
    assert origins["ais.5.name"] == "TEST STATE"
    assert origins["ais.5.callsign"] == "HG1234"
    assert origins["ais.5.ship_type"] == "70"
    assert origins["ais.5.length_m"] == "25.0"
    assert origins["ais.5.beam_m"] == "7.0"
    assert origins["ais.5.destination"] == "BUDAPEST"
    # **a nem igazolt egységű / megbízhatatlan CSV-mezők nem kerülnek be**
    assert "ais.5.draught_m" not in origins
    assert "ais.5.imo" not in origins
    # **a kanonikus méretoszlopok kitöltődnek** (a hajótest méretei az
    # AIS-ből) -> **a még üres oszlop**
    dimensions = db.execute(
        sa.text("SELECT length_m, beam_m FROM vessel WHERE id = :id"),
        {"id": vessel_id},
    ).one()
    assert str(dimensions[0]) == "25.00"
    assert str(dimensions[1]) == "7.00"
    # **az eredet forrása és ideje** (a hajóadatlap ezt jeleníti meg)
    origin_row = db.execute(
        sa.text("""
            SELECT o.observed_at, s.code FROM vessel_data_origin o
              JOIN data_source s ON s.id = o.source_id
             WHERE o.vessel_id = :id AND o.field_name = 'ais.5.length_m'
        """),
        {"id": vessel_id},
    ).one()
    assert origin_row[1] == "own-ais-budapest"

    # **az újrafuttatás nem duplikál** (a `frissebb nyer` feltétel)
    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    assert db.scalar(
        sa.text("SELECT count(*) FROM vessel_data_origin WHERE vessel_id = :id"),
        {"id": vessel_id},
    ) == len(origins)


def test_the_state_loader_never_overwrites_an_existing_canonical_dimension(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A meglévő kanonikus érték megmarad** (a szerkesztői javítás és a
    CSV import elsőbbséget kap) -> **a betöltő csak a még üres oszlopot
    tölti**."""
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(871000000, 871000099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    csv_path = tmp_path / "state-20261201-1100.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/01 11:00:00,,47.5,19.04,0,,,0,"
        "TEST STATE,HG1234,70,,4.5,BUDAPEST,10,15,3,4\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None
    # **a szerkesztői érték** (a `vessel_editor` útján kerülne be)
    db.execute(sa.text("UPDATE vessel SET length_m = 88.25 WHERE id = :id"), {"id": vessel_id})

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    row = db.execute(
        sa.text("SELECT length_m, beam_m FROM vessel WHERE id = :id"), {"id": vessel_id}
    ).one()
    assert str(row[0]) == "88.25"
    # **a még üres oszlop kitöltődik**
    assert str(row[1]) == "7.00"
