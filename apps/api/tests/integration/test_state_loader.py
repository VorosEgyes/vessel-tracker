"""A napi betöltő írja a statikus AIS-mezők eredetét a `vessel_data_origin`-ba."""

import datetime as dt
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
            SELECT candidate FROM generate_series(201003000, 201003099) AS candidate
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
    # **a kanonikus méret eredete is rögzül** (a hajóadatlap
    # „Műszaki adatok" blokkja innen tudja, honnan van az érték) ->
    # **a mező neve a kanonikus oszlop neve** (nem az `ais.5.*` nyers
    # megfigyelés) -> **az érték a DB oszlopának alakja**
    assert origins["length_m"] == "25.00"
    assert origins["beam_m"] == "7.00"
    # **a kanonikus méret eredetének forrása is a vevő** (a CSV a saját
    # AIS-vevő exportja)
    canonical_source = db.scalar(
        sa.text("""
            SELECT s.code FROM vessel_data_origin o
              JOIN data_source s ON s.id = o.source_id
             WHERE o.vessel_id = :id AND o.field_name = 'length_m'
        """),
        {"id": vessel_id},
    )
    assert canonical_source == "own-ais-budapest"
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


def test_the_canonical_origin_is_not_resurrected_after_the_editor_decided(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A szerkesztő kikapcsolja a kanonikus méret AIS-eredetét** ->
    **a betöltő újra kitöltheti az üres oszlopot** -> **a kikapcsolt
    eredet-sor NEM támad fel** -> **a döntés megmarad** (nem lesz minden
    futáskor új konfliktus).
    """
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201003100, 201003199) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    csv_path = tmp_path / "state-20261201-1200.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/01 12:00:00,,47.5,19.04,0,,,0,"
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
    # **a szerkesztő üríti a kanonikus oszlopot és kikapcsolja az
    # AIS-eredetet** (a döntése: ezt a mezőt nem az AIS adja)
    db.execute(sa.text("UPDATE vessel SET length_m = NULL WHERE id = :id"), {"id": vessel_id})
    db.execute(
        sa.text("""
            UPDATE vessel_data_origin SET is_current = false
             WHERE vessel_id = :id AND field_name = 'length_m'
        """),
        {"id": vessel_id},
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    # **az üres oszlop újra kitöltődik** (a betöltő feladata)
    assert (
        str(db.scalar(sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}))
        == "25.00"
    )
    # **a kikapcsolt eredet-sor viszont NEM támad fel** -> **a
    # szerkesztői döntés megmarad** -> **nincs örök konfliktus**
    rows = db.execute(
        sa.text("""
            SELECT count(*), count(*) FILTER (WHERE is_current)
              FROM vessel_data_origin
             WHERE vessel_id = :id AND field_name = 'length_m'
        """),
        {"id": vessel_id},
    ).one()
    assert rows[0] == 1
    assert rows[1] == 0


def test_the_state_loader_never_overwrites_an_existing_canonical_dimension(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A meglévő kanonikus érték megmarad** (a szerkesztői javítás és a
    CSV import elsőbbséget kap) -> **a betöltő csak a még üres oszlopot
    tölti**."""
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201003200, 201003299) AS candidate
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
    # **a szerkesztő javítja az értéket ÉS eldönti a konfliktust** (a
    # `vessel_editor` + a konfliktus-feloldás: a saját `editorial` sor
    # lesz aktuális, az AIS-sor nem)
    db.execute(sa.text("UPDATE vessel SET length_m = 88.25 WHERE id = :id"), {"id": vessel_id})
    db.execute(
        sa.text("""
            UPDATE vessel_data_origin SET is_current = false
             WHERE vessel_id = :id AND field_name = 'length_m'
        """),
        {"id": vessel_id},
    )
    db.execute(
        sa.text("""
            INSERT INTO vessel_data_origin
                (vessel_id, field_name, origin, value_snapshot, observed_at, is_current)
            VALUES (:id, 'length_m', 'editorial', '88.25', now(), true)
        """),
        {"id": vessel_id},
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    row = db.execute(
        sa.text("SELECT length_m, beam_m FROM vessel WHERE id = :id"), {"id": vessel_id}
    ).one()
    assert str(row[0]) == "88.25"
    # **a még üres oszlop kitöltődik**
    assert str(row[1]) == "7.00"
    # **a szerkesztő döntése megmarad** (a betöltő nem ír `ais` eredetet
    # a mezőhöz, mert már van sora) -> **a kikapcsolt AIS-sor nem támad
    # fel** -> **nincs örök konfliktus**
    origins = dict(
        db.execute(
            sa.text("""
                SELECT origin, value_snapshot FROM vessel_data_origin
                 WHERE vessel_id = :id AND field_name = 'length_m' AND is_current
            """),
            {"id": vessel_id},
        ).all()
    )
    assert origins == {"editorial": "88.25"}


def test_the_loader_records_the_origin_of_an_already_filled_dimension(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A hajót egy korábbi betöltés töltötte ki** (érték van, eredet-sor
    nincs) -> **a következő betöltés rögzíti az eredetet** -> **a hajóadatlap
    megmondja, honnan van az érték** -> **a már betöltött érték nem
    változik**.
    """
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201003300, 201003399) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    csv_path = tmp_path / "state-20261201-1300.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/01 13:00:00,,47.5,19.04,0,,,0,"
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
    # **a hajó létezik, a méret megvan, de az eredet-sor még nincs**
    type_code = db.scalar(sa.text("SELECT code FROM vessel_type LIMIT 1"))
    assert type_code is not None
    db.execute(
        sa.text("""
            INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code, length_m, beam_m)
            VALUES (:mmsi, 'test-state-legacy', 'TEST STATE', :type_code, 25.00, 7.00)
        """),
        {"mmsi": mmsi, "type_code": type_code},
    )
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    assert vessel_id is not None

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    # **az érték változatlan** (a betöltő csak az üres oszlopot tölti)
    assert (
        str(db.scalar(sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}))
        == "25.00"
    )
    # **az eredet rögzül** (a `ais` eredet, a vevő forráskódjával)
    row = db.execute(
        sa.text("""
            SELECT o.origin, o.value_snapshot, s.code FROM vessel_data_origin o
              JOIN data_source s ON s.id = o.source_id
             WHERE o.vessel_id = :id AND o.field_name = 'length_m' AND o.is_current
        """),
        {"id": vessel_id},
    ).one()
    assert row[0] == "ais"
    assert row[1] == "25.00"
    assert row[2] == "own-ais-budapest"


def test_the_state_loader_resolves_a_secondary_mmsi_identifier(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A hajó mellék-MMSI-je** (aktív, nem elsődleges identifier) ->
    **a napi CSV sora nem hoz létre új hajót** -> **a kanonikus hajó
    kapja az adatokat** (a BOGDÁNY duplikátum esete)."""
    primary_mmsi, alias_mmsi = db.execute(
        sa.text("""
            SELECT a.candidate, b.candidate
              FROM generate_series(201003400, 201003499) AS a(candidate)
              JOIN generate_series(201003500, 201003599) AS b(candidate) ON true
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
    type_code = db.scalar(sa.text("SELECT code FROM vessel_type WHERE code <> 'ERI_8000' LIMIT 1"))
    assert type_code is not None
    vessel_id = db.scalar(
        sa.text("""
            INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code, length_m, beam_m)
            VALUES (:mmsi, 'test-state-secondary-mmsi', '', :type_code, 39.00, 7.00)
            RETURNING id
        """),
        {"mmsi": primary_mmsi, "type_code": type_code},
    )
    assert vessel_id is not None
    source_id = db.scalar(sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'"))
    db.execute(
        sa.text("""
            INSERT INTO vessel_identifier
                (vessel_id, identifier_type, value, is_primary, origin, source_id)
            VALUES (:id, 'mmsi', :primary, true, 'ais', :source_id),
                   (:id, 'mmsi', :alias, false, 'ais', :source_id)
        """),
        {
            "id": vessel_id,
            "primary": str(primary_mmsi),
            "alias": str(alias_mmsi),
            "source_id": source_id,
        },
    )
    vessels_before = db.scalar(sa.text("SELECT count(*) FROM vessel"))
    csv_path = tmp_path / "state-20261201-1400.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{alias_mmsi},2026/12/01 14:00:00,,47.5,19.04,0,,,0,"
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
                SELECT count(*) FROM vessel_identifier
                 WHERE identifier_type = 'mmsi' AND value = :mmsi AND valid_to IS NULL
            """),
            {"mmsi": str(alias_mmsi)},
        )
        == 1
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
        db.scalar(sa.text("SELECT last_position_ts FROM vessel WHERE id = :id"), {"id": vessel_id})
        is not None
    )
    dimensions = db.execute(
        sa.text("SELECT length_m, beam_m FROM vessel WHERE id = :id"), {"id": vessel_id}
    ).one()
    assert str(dimensions[0]) == "39.00"
    assert str(dimensions[1]) == "7.00"


def test_the_state_loader_skips_corrupted_mmsi_rows(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A vevő `ais_state`-táblájában maradt torz MMSI-jű sorok** ->
    **a betöltő nem hoz létre belőlük új hajót** (a 2026-12-19-i takarítás
    után 2026-12-20-án újra létrejöttek volna)."""
    used = {str(value) for value in db.scalars(sa.text("SELECT mmsi FROM vessel")).all()}
    used |= set(
        db.scalars(
            sa.text(
                """
                SELECT value FROM vessel_identifier
                 WHERE identifier_type = 'mmsi' AND valid_to IS NULL
                """
            )
        ).all()
    )
    mmsi = next(value for value in sorted(loader.IGNORED_STATE_MMSI) if str(value) not in used)
    vessels_before = db.scalar(sa.text("SELECT count(*) FROM vessel"))
    csv_path = tmp_path / "state-20261220-0417.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/11/28 11:02:02,,47.5,19.04,0,,,0,"
        "LUDWIG,LWD2629,69,,0.2,BUDAPEST,2,17,3,3\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 0
    assert db.scalar(sa.text("SELECT count(*) FROM vessel")) == vessels_before
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}) == 0


def test_the_state_loader_skips_unallocated_and_short_mmsi_rows(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A nem kiosztott MID-del kezdődő MMSI-jű sorok** (pl. a 444-es
    `JWKGIA FEL/3CEGNE`) **és a rövid MMSI-jű sorok** (a `00`-val kezdődő
    bázisállomás számként elvesztett vezető nullája) -> **a betöltő nem hoz
    létre belőlük hajót**."""
    vessels_before = db.scalar(sa.text("SELECT count(*) FROM vessel"))
    names_before = db.scalar(
        sa.text("SELECT count(*) FROM vessel_i18n WHERE name = 'JWKGIA FEL/3CEGNE'")
    )
    csv_path = tmp_path / "state-20261221-0417.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        "444457066,2026/12/20 23:48:02,,47.5,19.04,0,,,0,"
        "JWKGIA FEL/3CEGNE,HGPEE,60,,0,K'MARNO,57,11,5,10\n"
        "2430003,2026/12/20 23:48:02,,47.5,19.04,0,,,0,"
        "SHORT MMSI,HG0000,60,,0,BUDAPEST,10,10,3,3\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 0
    assert db.scalar(sa.text("SELECT count(*) FROM vessel")) == vessels_before
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = 444457066")) == 0
    assert db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = 2430003")) == 0
    assert (
        db.scalar(sa.text("SELECT count(*) FROM vessel_i18n WHERE name = 'JWKGIA FEL/3CEGNE'"))
        == names_before
    )


def test_the_loader_updates_the_receiver_heartbeat(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A vevő heartbeatja** (a `fejlesztesi-iranyok` 17. pontja): a
    `bud01` telephely a migrációkból létezik és aktív, a napi betöltő a
    CSV legfrissebb `received_at`-jét írja a `last_seen_at`-be, a régebbi
    betöltés nem írja vissza."""
    site = db.execute(
        sa.text("""
            SELECT s.status, ds.code AS source_code
              FROM ais_receiver_site s
              JOIN data_source ds ON ds.id = s.source_id
             WHERE s.code = 'bud01'
        """)
    ).one()
    assert site.status == "active"
    assert site.source_code == "own-ais-budapest"

    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201004000, 201004099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    newer = tmp_path / "state-20261202-0930.csv"
    newer.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/02 09:30:00,,47.5,19.04,0,,,0,"
        "HEARTBEAT TEST,,70,,0,,0,0,0,0\n",
        encoding="utf-8",
    )
    assert loader.load_state(newer, "postgresql://test", source_code="own-ais-budapest") == 1
    seen = db.scalar(sa.text("SELECT last_seen_at FROM ais_receiver_site WHERE code = 'bud01'"))
    assert seen == dt.datetime(2026, 12, 2, 9, 30, tzinfo=dt.UTC)

    older = tmp_path / "state-20261201-0800.csv"
    older.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/01 08:00:00,,47.5,19.04,0,,,0,"
        "HEARTBEAT TEST,,70,,0,,0,0,0,0\n",
        encoding="utf-8",
    )
    assert loader.load_state(older, "postgresql://test", source_code="own-ais-budapest") == 1
    assert db.scalar(
        sa.text("SELECT last_seen_at FROM ais_receiver_site WHERE code = 'bud01'")
    ) == dt.datetime(2026, 12, 2, 9, 30, tzinfo=dt.UTC)


def free_mmsi(db: Connection, start: int) -> int:
    """A `start`-tól növekvő, még nem használt 9 jegyű MMSI."""
    mmsi = db.scalar(
        sa.text(f"""
            SELECT candidate FROM generate_series({start}, {start + 99}) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    return mmsi


def test_a_fresh_invalid_position_keeps_the_stored_position(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A frissebb, de rossz koordinátájú sor** (lat=95) -> **a vételi idő
    frissül** (`last_ais_received_at`) -> **a korábbi pozíció megmarad**
    (a `last_position_ts`, a lapos mezők és a `last_geom`)."""
    mmsi = free_mmsi(db, 201004100)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    valid = tmp_path / "state-20261201-0800.csv"
    valid.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/01 08:00:00,,47.5,19.04,2.0,123,124,0,"
        "POSITION TEST,HG1234,70,,0,BUDAPEST,10,15,3,4\n",
        encoding="utf-8",
    )
    assert loader.load_state(valid, "postgresql://test", source_code="own-ais-budapest") == 1

    invalid = tmp_path / "state-20261202-0900.csv"
    invalid.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/02 09:00:00,,95,19.04,3.0,200,210,0,"
        "POSITION TEST,HG1234,70,,0,BUDAPEST,10,15,3,4\n",
        encoding="utf-8",
    )
    assert loader.load_state(invalid, "postgresql://test", source_code="own-ais-budapest") == 1

    row = db.execute(
        sa.text("""
            SELECT last_position_ts, last_lat_e7, last_lon_e7, last_sog_mps,
                   last_cog_deg, last_heading_deg, last_geom, last_ais_received_at
              FROM vessel WHERE mmsi = :mmsi
        """),
        {"mmsi": mmsi},
    ).one()
    assert row[0] == dt.datetime(2026, 12, 1, 8, tzinfo=dt.UTC)
    assert row[1] == 475_000_000
    assert row[2] == 190_400_000
    assert str(row[3]) == "1.03"
    assert str(row[4]) == "123.00"
    assert str(row[5]) == "124.00"
    # **A `last_geom` PostGIS mellett `geometry`, nelkule `text`** ->
    # a geometriat a koordinatakkal hasonlitjuk (a psycopg EWKB hexet ad).
    if loader.last_geom_is_geometry(db):
        x, y = db.execute(
            sa.text("SELECT ST_X(last_geom), ST_Y(last_geom) FROM vessel WHERE mmsi = :mmsi"),
            {"mmsi": mmsi},
        ).one()
        assert (x, y) == pytest.approx((19.04, 47.5))
    else:
        assert row[6] == "POINT(19.0400000 47.5000000)"
    assert row[7] == dt.datetime(2026, 12, 2, 9, tzinfo=dt.UTC)


def test_the_state_loader_ignores_non_finite_and_360_degree_values(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A NaN sebesség, a 360 fokos irány és az Inf szög -> `None`** ->
    **a sor betöltődik, a mezők üresek** (a DB CHECK nem bukhat el)."""
    mmsi = free_mmsi(db, 201004200)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    csv_path = tmp_path / "state-20261203-1000.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{mmsi},2026/12/03 10:00:00,,47.5,19.04,nan,360,inf,0,"
        "NUMERIC TEST,,70,,0,,0,0,0,0\n",
        encoding="utf-8",
    )
    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1

    row = db.execute(
        sa.text("""
            SELECT last_lat_e7, last_lon_e7, last_sog_mps, last_cog_deg,
                   last_heading_deg
              FROM vessel WHERE mmsi = :mmsi
        """),
        {"mmsi": mmsi},
    ).one()
    assert row[0] == 475_000_000
    assert row[1] == 190_400_000
    assert row[2] is None
    assert row[3] is None
    assert row[4] is None


def test_the_state_loader_records_the_job_run(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**Minden futás `job_run` sort ír** (a watchdog A2/A10 ellenőrzi):
    sikeres futás `success`, az üres futás és a kivétellel megszakadt futás
    `failed` (a hibaüzenettel)."""
    mmsi = free_mmsi(db, 201004300)
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    def latest_job_run() -> tuple[object, ...]:
        return db.execute(
            sa.text("""
                SELECT status, rows_in, rows_out, error_text, ended_at
                  FROM job_run WHERE job_name = 'load_state'
                 ORDER BY id DESC LIMIT 1
            """)
        ).one()

    success = tmp_path / "state-20261204-1000.csv"
    success.write_text(
        f"{CSV_HEADER}\n{mmsi},2026/12/04 10:00:00,,47.5,19.04,0,,,0,JOB TEST,,70,,0,,0,0,0,0\n",
        encoding="utf-8",
    )
    assert loader.load_state(success, "postgresql://test", source_code="own-ais-budapest") == 1
    row = latest_job_run()
    assert row[0] == "success"
    assert row[1] == 1
    assert row[2] == 1
    assert row[3] is None
    assert row[4] is not None

    empty = tmp_path / "state-20261204-1100.csv"
    empty.write_text(f"{CSV_HEADER}\n", encoding="utf-8")
    assert loader.load_state(empty, "postgresql://test", source_code="own-ais-budapest") == 0
    row = latest_job_run()
    assert row[0] == "failed"
    assert row[1] == 0
    assert row[2] == 0
    assert row[3] == "No vessels were loaded from the CSV"

    broken = tmp_path / "state-broken.csv"
    broken.write_text("mmsi,lat,lon\n243000001,47.5,19.04\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="received_at"):
        loader.load_state(broken, "postgresql://test", source_code="own-ais-budapest")
    row = latest_job_run()
    assert row[0] == "failed"
    assert row[1] is None
    assert row[2] == 0
    assert "SystemExit" in str(row[3])
    assert "received_at" in str(row[3])


def _insert_existing_vessel(
    db: Connection,
    *,
    mmsi: int,
    slug: str,
    name: str | None = None,
    callsign: str | None = None,
    imo: str | None = None,
) -> int:
    """Egy meglévő hajó a név/azonosító konzisztencia tesztekhez."""
    type_code = db.scalar(sa.text("SELECT code FROM vessel_type WHERE code <> 'ERI_8000' LIMIT 1"))
    assert type_code is not None
    vessel_id = db.scalar(
        sa.text("""
            INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code, status)
            VALUES (:mmsi, :slug, :sort_name, :type_code, 'active')
            RETURNING id
        """),
        {"mmsi": mmsi, "slug": slug, "sort_name": slug.replace("-", " "), "type_code": type_code},
    )
    assert vessel_id is not None
    if name is not None:
        db.execute(
            sa.text("INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (:id, 'hu', :name)"),
            {"id": vessel_id, "name": name},
        )
    db.execute(
        sa.text("""
            INSERT INTO vessel_identifier
                (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:id, 'mmsi', :mmsi, true, 'ais')
        """),
        {"id": vessel_id, "mmsi": str(mmsi)},
    )
    if callsign is not None:
        db.execute(
            sa.text("""
                INSERT INTO vessel_identifier
                    (vessel_id, identifier_type, value, is_primary, origin)
                VALUES (:id, 'callsign', :value, false, 'ais')
            """),
            {"id": vessel_id, "value": callsign},
        )
    if imo is not None:
        db.execute(
            sa.text("""
                INSERT INTO vessel_identifier
                    (vessel_id, identifier_type, value, is_primary, origin)
                VALUES (:id, 'imo', :value, true, 'ais')
            """),
            {"id": vessel_id, "value": imo},
        )
    return int(vessel_id)


def test_the_state_loader_skips_an_unknown_mmsi_with_an_existing_callsign(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A tükörrekord elleni általános védelem** (a `GÖNYŰ`-eset, 2026-12-27):
    az ismeretlen MMSI-jű sor ugyanazt a hívójelet hordozza, mint a kanonikus
    hajó -> **nem jön létre új hajó**, a sor kimarad; a valódi új hajó
    betöltődik."""
    canonical_mmsi = free_mmsi(db, 201005000)
    conflict_mmsi = free_mmsi(db, 201005100)
    ok_mmsi = free_mmsi(db, 201005200)
    canonical_id = _insert_existing_vessel(
        db, mmsi=canonical_mmsi, slug="test-gonyu", name="GONYU", callsign="HGTEST1"
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    csv_path = tmp_path / "state-20261227-0418.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{conflict_mmsi},2026/12/26 07:38:42,,47.5,19.04,0,,,0,"
        "GÖNYŰ,HGTEST1,60,,0,BUDAPEST,10,15,3,4\n"
        f"{ok_mmsi},2026/12/27 04:18:00,,47.5,19.04,0,,,0,"
        "CONSISTENCY OK,,70,,0,,0,0,0,0\n",
        encoding="utf-8",
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": conflict_mmsi}
        )
        == 0
    )
    assert db.scalar(sa.text("SELECT count(*) FROM vessel_i18n WHERE name = 'GÖNYŰ'")) == 0
    assert (
        db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": ok_mmsi}) == 1
    )
    # a kanonikus hajó változatlan
    assert (
        db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": canonical_mmsi})
        == canonical_id
    )


def test_the_state_loader_skips_an_unknown_mmsi_with_an_existing_name_and_no_callsign(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A név egyezése ékezet és kis-nagybetű nélkül** (a `GÖNYŰ` / `GONYU`
    ugyanaz) **hívójel nélkül** -> a sor kimarad, nem jön létre duplikátum."""
    canonical_mmsi = free_mmsi(db, 201005300)
    conflict_mmsi = free_mmsi(db, 201005400)
    ok_mmsi = free_mmsi(db, 201005500)
    _insert_existing_vessel(db, mmsi=canonical_mmsi, slug="test-gonyu-name", name="TEST GONYU")
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    csv_path = tmp_path / "state-20261227-0518.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{conflict_mmsi},2026/12/26 08:00:00,,47.5,19.04,0,,,0,"
        "TEST GÖNYŰ,,60,,0,BUDAPEST,10,15,3,4\n"
        f"{ok_mmsi},2026/12/27 05:18:00,,47.5,19.04,0,,,0,"
        "NAME CONSISTENCY OK,,70,,0,,0,0,0,0\n",
        encoding="utf-8",
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": conflict_mmsi}
        )
        == 0
    )
    assert (
        db.scalar(sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": ok_mmsi}) == 1
    )


def test_the_state_loader_skips_an_unknown_mmsi_with_an_existing_imo(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**Az IMO már egy létező hajó aktív azonosítója** -> a sor kimarad."""
    canonical_mmsi = free_mmsi(db, 201005600)
    conflict_mmsi = free_mmsi(db, 201005700)
    ok_mmsi = free_mmsi(db, 201005800)
    _insert_existing_vessel(
        db,
        mmsi=canonical_mmsi,
        slug="test-imo-owner",
        name="TEST IMO OWNER",
        callsign="HGTEST6",
        imo="9876543",
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    csv_path = tmp_path / "state-20261227-0618.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{conflict_mmsi},2026/12/26 09:00:00,,47.5,19.04,0,,,0,"
        "TEST IMO OTHER,HGDIFF7,60,9876543,0,BUDAPEST,10,15,3,4\n"
        f"{ok_mmsi},2026/12/27 06:18:00,,47.5,19.04,0,,,0,"
        "IMO CONSISTENCY OK,,70,,0,,0,0,0,0\n",
        encoding="utf-8",
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM vessel WHERE mmsi = :mmsi"), {"mmsi": conflict_mmsi}
        )
        == 0
    )


def test_the_state_loader_creates_a_distinct_same_named_vessel_with_a_suffixed_slug(
    db: Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**Valódi, másik hajó ugyanazzal a névvel** (pl. két `DUNA` / `EUROPA`):
    más, még nem használt hívójellel -> **létrejön a `slug-mmsi` toldalékkal**,
    a meglévő hajó változatlan."""
    canonical_mmsi = free_mmsi(db, 201005900)
    new_mmsi = free_mmsi(db, 201006000)
    canonical_id = _insert_existing_vessel(
        db,
        mmsi=canonical_mmsi,
        slug="test-shared-name",
        name="TEST SHARED NAME",
        callsign="HGSHARE1",
    )
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )

    csv_path = tmp_path / "state-20261227-0718.csv"
    csv_path.write_text(
        f"{CSV_HEADER}\n"
        f"{new_mmsi},2026/12/27 07:18:00,,47.5,19.04,0,,,0,"
        "TEST SHARED NAME,HGSHARE2,70,,0,BUDAPEST,10,15,3,4\n",
        encoding="utf-8",
    )

    assert loader.load_state(csv_path, "postgresql://test", source_code="own-ais-budapest") == 1
    new_id = db.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": new_mmsi})
    assert new_id is not None and new_id != canonical_id
    assert (
        db.scalar(sa.text("SELECT slug FROM vessel WHERE id = :id"), {"id": new_id})
        == f"test-shared-name-{new_mmsi}"
    )
    assert (
        db.scalar(sa.text("SELECT slug FROM vessel WHERE id = :id"), {"id": canonical_id})
        == "test-shared-name"
    )
    assert (
        db.scalar(
            sa.text("""
                SELECT vessel_id FROM vessel_identifier
                 WHERE identifier_type = 'callsign' AND value = 'HGSHARE2' AND valid_to IS NULL
            """)
        )
        == new_id
    )
    assert (
        db.scalar(
            sa.text(
                "SELECT count(*) FROM vessel_i18n WHERE vessel_id = :id AND name = 'TEST SHARED NAME'"
            ),
            {"id": new_id},
        )
        == 1
    )
