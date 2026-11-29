"""Frame errors remain visible when loading measurement data."""

import importlib.util
import sqlite3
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


def test_loader_reports_invalid_and_decode_errors_and_processes_single_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea);"
        )
        conn.executemany("INSERT INTO ais_state (mmsi) VALUES (?)", [(1,), (2,), (3,)])
        conn.executemany(
            "INSERT INTO ais_message VALUES (?, ?, 5, ?)",
            [
                (10, 1, sentence("ok")),
                (20, 2, sentence("bad") + "X"),
                (30, 3, sentence("short")),
                (40, 1, sentence("bad") + "X"),
                (50, 1, sentence("new")),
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
    assert loader.load_measurement(database, "postgresql://test") == 1
    captured = capsys.readouterr()
    assert "2 rekordban hibás fragmentum" in captured.err
    assert "2 rekordban nincs teljes frame" in captured.err
    assert "1 dekódolási hiba" in captured.err
    execute = engine.begin.return_value.__enter__.return_value.execute
    assert execute.call_count == 3
    event_parameters = execute.call_args_list[2].args[1]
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
    assert find_or_create.call_args.kwargs["name"] == "LATEST"
    assert execute.call_args_list[0].args[1]["vessel_id"] == 123

    execute.reset_mock()
    assert loader.load_measurement(database, "postgresql://test", limit=2) == 1
    captured = capsys.readouterr()
    assert "1 rekordban hibás fragmentum" in captured.err
    assert "0 dekódolási hiba" in captured.err
    assert execute.call_args_list[2].args[1] == [
        {"entity_id": 40, "detail": "parser_error: invalid or incomplete AIS frame"}
    ]


def test_static_quality_events_are_written_in_batches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "measurement.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(
            "CREATE TABLE ais_state (mmsi, shiptype, imo, destination, draught, lat, lon);"
            "CREATE TABLE ais_message (id INTEGER PRIMARY KEY, mmsi, type, nmea);"
        )
        conn.execute("INSERT INTO ais_state (mmsi) VALUES (1)")
        conn.executemany(
            "INSERT INTO ais_message VALUES (?, 1, 5, ?)",
            [(i, "invalid") for i in range(1, 1002)],
        )
    batches: list[list[dict[str, object]]] = []
    monkeypatch.setattr(sa, "create_engine", lambda _: MagicMock())
    monkeypatch.setattr(loader, "load_positions", lambda *_: 0)
    monkeypatch.setattr(
        loader, "_record_quality_events", lambda _conn, events: batches.append(list(events))
    )

    assert loader.load_measurement(database, "postgresql://test") == 0
    assert [len(batch) for batch in batches] == [500, 500, 1]
    assert {event["entity_id"] for batch in batches for event in batch} == set(range(1, 1002))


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


def test_measurement_timestamps_are_utc() -> None:
    assert loader._parse_timestamp("2026/12/01 00:01:02") == datetime(
        2026, 12, 1, 0, 1, 2, tzinfo=UTC
    )
    local = datetime(2026, 12, 1, tzinfo=timezone(timedelta(hours=2)))
    assert loader._parse_timestamp(local) == datetime(2026, 11, 30, 22, tzinfo=UTC)
