"""Frame errors remain visible when loading measurement data."""

import importlib.util
import sqlite3
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import sqlalchemy as sa

from duna.ingest import decoder
from duna.ingest.frames import compute_checksum

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/dev/load_measurement.py"
spec = importlib.util.spec_from_file_location("load_measurement", SCRIPT)
assert spec is not None and spec.loader is not None
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)

PREVIEW_SCRIPT = SCRIPT.with_name("preview.py")
preview_spec = importlib.util.spec_from_file_location("preview", PREVIEW_SCRIPT)
assert preview_spec is not None and preview_spec.loader is not None
preview = importlib.util.module_from_spec(preview_spec)
preview_spec.loader.exec_module(preview)


def sentence(payload: str) -> str:
    body = f"AIVDM,1,1,,A,{payload},0"
    return f"!{body}*{compute_checksum(body):02X}"


# **A valós hajó-MMSI-k** (a betöltő a nem hajó AIS-állomásokat kizárja)
VESSEL_MMSI = 201_000_001
OTHER_VESSEL_MMSI = 201_000_002
THIRD_VESSEL_MMSI = 201_000_003
RECEPTION_TIME = "2026/12/01 00:00:00"


def stub_sub_loaders(monkeypatch: pytest.MonkeyPatch) -> None:
    """**A rész-betöltőket kikapcsoljuk** (ezeket külön teszteli a fájl)."""
    for name in (
        "_load_detected_vessels",
        "_load_inland_identifiers",
        "_load_ais_names_and_callsigns",
        "_load_last_receptions",
        "_load_ais_observations",
        "_load_position_observations",
    ):
        monkeypatch.setattr(loader, name, lambda *_args, **_kwargs: 0)


def quality_events(calls: list) -> list[dict[str, object]]:
    """**A megfigyelési események írása** a hívások között (a sorrend nem biztos)."""
    for call in calls:
        parameters = call.args[1] if len(call.args) > 1 else None
        if isinstance(parameters, list) and parameters and "detail" in parameters[0]:
            return parameters
    raise AssertionError("nem történt adatminőségi esemény írása")


def test_loader_reports_invalid_and_decode_errors_and_processes_single_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        conn.executemany("INSERT INTO ais_state (mmsi) VALUES (?)", [(1,), (2,), (3,)])
        conn.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?, ?)",
            [
                (10, VESSEL_MMSI, sentence("ok"), RECEPTION_TIME),
                (20, OTHER_VESSEL_MMSI, sentence("bad") + "X", RECEPTION_TIME),
                (30, THIRD_VESSEL_MMSI, sentence("short"), RECEPTION_TIME),
                (40, VESSEL_MMSI, sentence("bad") + "X", RECEPTION_TIME),
                (50, VESSEL_MMSI, sentence("new"), RECEPTION_TIME),
            ],
        )

    def decode(payload, fill_bits, *, physical):
        assert fill_bits == 0 and physical
        if payload == "short":
            raise ValueError("short payload")
        return SimpleNamespace(
            shipname="LATEST" if payload == "new" else "TEST",
            callsign="",
            ship_type=None,
            imo=None,
            destination="",
            draught_m=None,
        )

    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value.scalar.return_value = 123
    connect = sqlite3.connect

    class StreamingCursor(sqlite3.Cursor):
        def fetchall(self):
            raise AssertionError("static messages must not be materialized")

    class StreamingConnection(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            return self.cursor(factory=StreamingCursor).execute(sql, parameters)

    monkeypatch.setattr(
        sqlite3,
        "connect",
        lambda *args, **kwargs: connect(*args, factory=StreamingConnection, **kwargs),
    )
    monkeypatch.setattr(sa, "create_engine", lambda _: engine)
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    monkeypatch.setattr(decoder, "decode_static", decode)
    find_or_create = MagicMock(return_value=123)
    monkeypatch.setattr(loader, "_find_or_create_vessel", find_or_create)
    monkeypatch.setattr(loader, "_guard_existing_identifiers", lambda *_args, **_kwargs: None)
    stub_sub_loaders(monkeypatch)
    assert loader.load_measurement(database, "postgresql://test") == 1
    captured = capsys.readouterr()
    assert "2 rekordban hibás fragmentum" in captured.err
    assert "2 rekordban nincs teljes frame" in captured.err
    assert "1 dekódolási hiba" in captured.err
    execute = engine.begin.return_value.__enter__.return_value.execute
    assert execute.call_count == 2
    event_parameters = quality_events(execute.call_args_list)
    assert event_parameters == [
        {
            "entity_id": 40,
            "detail": "parser_error: invalid or incomplete AIS frame",
        },
        {
            "entity_id": 30,
            "detail": "decoder_error: invalid static AIS payload",
        },
        {
            "entity_id": 20,
            "detail": "parser_error: invalid or incomplete AIS frame",
        },
    ]
    # **a név a megfigyelési úton íródik be** -> a statikus körben üres
    # (a `sort_name`-hez) -> **a slug viszont a névből készül**
    assert find_or_create.call_args.kwargs["name"] == ""
    assert find_or_create.call_args.kwargs["slug_name"] == "LATEST"
    assert execute.call_args_list[0].args[1]["vessel_id"] == 123

    execute.reset_mock()
    assert loader.load_measurement(database, "postgresql://test", limit=2) == 1
    captured = capsys.readouterr()
    # **a `limit` a betöltendő HAJÓK számára vonatkozik** (nem a sorokéra):
    # a fixture egyetlen betölthető hajót tartalmaz -> a limit nem állítja meg.
    assert "2 rekordban hibás fragmentum" in captured.err
    assert "1 dekódolási hiba" in captured.err
    assert quality_events(execute.call_args_list) == [
        {"entity_id": 40, "detail": "parser_error: invalid or incomplete AIS frame"},
        {"entity_id": 30, "detail": "decoder_error: invalid static AIS payload"},
        {"entity_id": 20, "detail": "parser_error: invalid or incomplete AIS frame"},
    ]


def test_the_limit_caps_the_number_of_loaded_vessels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A `limit` a betöltött hajók számát korlátozza** (nem a feldolgozott sorokét)."""
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        conn.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?, ?)",
            [
                (10, VESSEL_MMSI, sentence("ok"), RECEPTION_TIME),
                (20, OTHER_VESSEL_MMSI, sentence("ok"), RECEPTION_TIME),
                (30, THIRD_VESSEL_MMSI, sentence("ok"), RECEPTION_TIME),
            ],
        )

    def decode(payload, fill_bits, *, physical):
        assert fill_bits == 0 and physical
        return SimpleNamespace(
            shipname="TEST",
            callsign="",
            ship_type=None,
            imo=None,
            destination="",
            draught_m=None,
        )

    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value.scalar.return_value = 123
    monkeypatch.setattr(sa, "create_engine", lambda _: engine)
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    monkeypatch.setattr(decoder, "decode_static", decode)
    monkeypatch.setattr(loader, "_find_or_create_vessel", MagicMock(return_value=123))
    monkeypatch.setattr(loader, "_guard_existing_identifiers", lambda *_args, **_kwargs: None)
    stub_sub_loaders(monkeypatch)

    assert loader.load_measurement(database, "postgresql://test", limit=2) == 2


def test_static_quality_events_are_written_in_batches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, rxtime);"
        )
        conn.execute("INSERT INTO ais_state (mmsi) VALUES (?)", (VESSEL_MMSI,))
        conn.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?, ?)",
            [(i, VESSEL_MMSI, "invalid", RECEPTION_TIME) for i in range(1, 1002)],
        )
    batches: list[list[dict[str, object]]] = []
    monkeypatch.setattr(sa, "create_engine", lambda _: MagicMock())
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    monkeypatch.setattr(
        loader, "_record_quality_events", lambda _conn, events: batches.append(list(events))
    )
    stub_sub_loaders(monkeypatch)

    assert loader.load_measurement(database, "postgresql://test") == 0
    assert [len(batch) for batch in batches] == [500, 500, 1]
    assert {event["entity_id"] for batch in batches for event in batch} == set(range(1, 1002))


def test_loader_rejects_a_measurement_database_without_a_reception_time_column(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A hiányzó vételi-idő oszlop hiba** -> a betöltés nem indulhat el csendben."""
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea);"
        )
    monkeypatch.setattr(sa, "create_engine", lambda _: MagicMock())

    with pytest.raises(SystemExit) as excinfo:
        loader.load_measurement(database, "postgresql://test")

    message = str(excinfo.value)
    assert "vételi-idő oszlop" in message
    assert "rxtime" in message


@pytest.mark.parametrize("column", loader.RECEPTION_COLUMNS)
def test_every_known_ais_catcher_reception_column_is_accepted(column: str, tmp_path: Path) -> None:
    """**A vevő verziójától függ az oszlop neve** -> mindegyiket fogadjuk el."""
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            f"CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea, {column});"
        )
    with sqlite3.connect(database) as conn:
        assert loader._reception_column(conn) == column


@pytest.mark.parametrize(
    ("mmsi", "is_vessel"),
    [
        (201_000_001, True),
        (243_118_520, True),
        (982_430_000, True),  # a szülő hajóhoz tartozó segédeszköz -> hajó
        (444_457_066, False),  # a nem kiosztott MID (444) -> nem hajó
        (992_438_000, False),  # a lámpa (a NAVTEK `992438xxx`)
        (111_000_000, False),  # a SAR-repülő (`111...`)
        (970_000_000, False),  # az AIS SART (`970...`)
        (972_000_000, False),  # a MOB (`972...`)
        (974_000_000, False),  # az EPIRB (`974...`)
        (2_441_020, False),  # a bázisállomás (a `00...` a 9 jegyű formában)
    ],
)
def test_non_vessel_ais_stations_are_excluded(mmsi: int, is_vessel: bool) -> None:
    assert loader._is_vessel_mmsi(mmsi) is is_vessel


def test_preview_shows_successful_loader_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "measurement.db").touch()
    monkeypatch.setattr(preview, "DEFAULT_DB_DIR", tmp_path)
    monkeypatch.setattr(
        preview.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout="Betöltve", stderr="FIGYELMEZTETÉS: hibás frame"
        ),
    )
    preview._load_measurement("postgresql://test")
    captured = capsys.readouterr()
    assert "Betöltve" in captured.out
    assert "FIGYELMEZTETÉS: hibás frame" in captured.err


def test_preview_stops_on_a_failed_measurement_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A sikertelen betöltés megállítja az előnézetet** (nem üres katalógus mutató)."""
    (tmp_path / "measurement.db").touch()
    monkeypatch.setattr(preview, "DEFAULT_DB_DIR", tmp_path)
    monkeypatch.setattr(
        preview.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1, stdout="", stderr="HIBA: nincs vételi-idő oszlop"
        ),
    )
    with pytest.raises(SystemExit, match="a betöltés nem sikerült"):
        preview._load_measurement("postgresql://test")


def test_preview_stops_when_the_frontend_build_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**A sikertelen build után a régi dist/ nem szolgálható ki** -> a
    preview hibával leáll, nem a stale oldalt mutatja."""
    monkeypatch.setattr(preview.shutil, "which", lambda _: "/usr/bin/pnpm")
    monkeypatch.setattr(
        preview.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=1)
    )
    with pytest.raises(SystemExit) as excinfo:
        preview._build_frontend("http://127.0.0.1:8000", 8000, "http://127.0.0.1:8931")
    assert "a frontend build elbukott" in str(excinfo.value)
    assert "nem szolgalhato ki" in str(excinfo.value)


def test_preview_stops_when_pnpm_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """**A hiányzó pnpm nem némán hagyja ki a buildet** -> a preview nem
    szolgál ki régi dist/-et; a --no-build a tudatos kihagyás útja."""
    monkeypatch.setattr(preview.shutil, "which", lambda _: None)
    with pytest.raises(SystemExit) as excinfo:
        preview._build_frontend("http://127.0.0.1:8000", 8000, "http://127.0.0.1:8931")
    assert "a pnpm nem található" in str(excinfo.value)
    assert "--no-build" in str(excinfo.value)


def test_measurement_timestamps_are_utc() -> None:
    assert loader._parse_timestamp("2026/12/01 00:01:02") == datetime(
        2026, 12, 1, 0, 1, 2, tzinfo=UTC
    )
    local = datetime(2026, 12, 1, tzinfo=timezone(timedelta(hours=2)))
    assert loader._parse_timestamp(local) == datetime(2026, 11, 30, 22, tzinfo=UTC)


def test_the_sanitizer_never_raises_on_a_non_numeric_value() -> None:
    """**A szöveges érték -> `None`** (a batch-et nem buktathatja el)."""
    assert loader._sanitize("abc", 0.0, 60.0) is None
    assert loader._sanitize("", 0.0, 60.0) is None
    assert loader._sanitize(None, 0.0, 60.0) is None
    assert loader._sanitize(12.5, 0.0, 60.0) == 12.5
    assert loader._sanitize(61.0, 0.0, 60.0) is None


def test_the_limit_help_text_describes_both_limits(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**A `--limit` a hajókra ÉS a pozíció-sorokra is vonatkozik.**

    **A súgó pontosan ezt kell mondja** (a `main()`).
    """
    monkeypatch.setattr(sys, "argv", ["load_measurement.py", "--help"])
    with pytest.raises(SystemExit):
        loader.main()
    # **az argparse sortörést tesz a súgóba** -> **a szöveget
    # egységesítjük**
    help_text = " ".join(capsys.readouterr().out.split())
    assert "hajók max. száma" in help_text
    assert "pozíció-SOROK max. száma" in help_text
