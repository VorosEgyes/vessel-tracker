"""A napi betöltő a CSV statikus AIS-mezőiből nyers AIS-eredetet képez."""

import datetime as dt
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/dev/load_state.py"
spec = importlib.util.spec_from_file_location("load_state", SCRIPT)
assert spec is not None and spec.loader is not None
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)


def test_a_full_static_row_maps_to_the_raw_ais_fields() -> None:
    """**A nevek a heti betöltő 5-ös ágával egyeznek** (a hajóadatlap
    „Nyers AIS-mérések" blokkja ezekre a kulcsokra számít)."""
    values = loader._ais_static_origins(
        {
            "shipname": " TEST VESSEL ",
            "callsign": "HG1234",
            "shiptype": "70",
            "to_bow": "10",
            "to_stern": "15",
            "to_port": "3",
            "to_starboard": "4",
            "destination": "BUDAPEST",
        }
    )
    assert values == {
        "ais.5.name": "TEST VESSEL",
        "ais.5.callsign": "HG1234",
        "ais.5.ship_type": "70",
        "ais.5.to_bow_m": "10",
        "ais.5.to_stern_m": "15",
        "ais.5.to_port_m": "3",
        "ais.5.to_starboard_m": "4",
        "ais.5.length_m": "25.0",
        "ais.5.beam_m": "7.0",
        "ais.5.destination": "BUDAPEST",
    }


def test_zero_dimensions_keep_the_raw_values_but_not_the_derived_size() -> None:
    """**A nyers 0 megmarad** (a heti betöltő is írja), **a számított
    hossz/szélesség 0 összegnél nincs** (a dekóder `length_m`/`beam_m`
    tulajdonságával azonosan)."""
    values = loader._ais_static_origins(
        {
            "shipname": "",
            "callsign": "",
            "shiptype": "",
            "to_bow": "0",
            "to_stern": "0",
            "to_port": "0",
            "to_starboard": "0",
            "destination": "",
        }
    )
    assert values == {
        "ais.5.to_bow_m": "0",
        "ais.5.to_stern_m": "0",
        "ais.5.to_port_m": "0",
        "ais.5.to_starboard_m": "0",
    }


def test_the_unreliable_csv_fields_are_never_written() -> None:
    """**A CSV IMO-ja nem a valódi IMO**, a `draught` egysége nem igazolt
    -> egyik sem kerülhet az eredettáblába (a heti út a hiteles forrás)."""
    assert loader._ais_static_origins({"imo": "1234567", "draught": "4.5"}) == {}
    assert loader._ais_static_origins({"shipname": "ONLY NAME"}) == {"ais.5.name": "ONLY NAME"}


@pytest.mark.parametrize(
    ("mmsi", "is_vessel"),
    [
        (243_118_520, True),
        (982_430_000, True),  # a szülő hajóhoz tartozó segédeszköz -> hajó
        (444_457_066, False),  # a `JWKGIA FEL/3CEGNE` torz MMSI-ja (444 nem kiosztott MID)
        (2_441_020, False),  # a bázisállomás (a `00` kezdet elveszett a számként olvasásnál)
    ],
)
def test_only_allocated_nine_digit_vessel_mmsis_are_accepted(mmsi: int, is_vessel: bool) -> None:
    """**A nem létező MID-del kezdődő és a rövid MMSI nem hajó** -> a napi
    betöltő nem hoz létre belőlük hajót."""
    assert loader.is_vessel_mmsi(mmsi) is is_vessel


def test_the_corrupted_ais_shipname_is_not_written_as_origin() -> None:
    """A sérült AIS-név nem kerülhet a nyers megfigyelések közé."""
    assert loader._ais_static_origins({"shipname": 'CSANAD"'}) == {}
    assert loader._ais_static_origins({"shipname": "I +O#SBKSSPK:HLGWP:"}) == {}
    assert loader._ais_static_origins({"shipname": "L'EUROPE"}) == {"ais.5.name": "L'EUROPE"}


def test_the_canonical_dimensions_come_from_the_hull_measurements() -> None:
    """**A kanonikus hossz/szélesség a hajótest mérete** (a `to_bow` +
    a `to_stern`, a `to_port` + a `to_starboard`) -> **a heti dekóder
    `length_m`/`beam_m` tulajdonságával azonosan** (0 összegnél nincs
    érték, a hiányzó méret nem 0)."""
    assert loader._ais_dimensions(
        {"to_bow": "10", "to_stern": "15", "to_port": "3", "to_starboard": "4"}
    ) == {"length_m": 25.0, "beam_m": 7.0}
    assert (
        loader._ais_dimensions(
            {"to_bow": "0", "to_stern": "0", "to_port": "0", "to_starboard": "0"}
        )
        == {}
    )
    assert loader._ais_dimensions({"to_bow": "10"}) == {}


def test_the_dimension_records_keep_the_newest_observation_and_skip_impossible_values() -> None:
    """**A frissebb megfigyelés nyer** (a `vessel_data_origin` mintája) ->
    **a határon túli érték kimarad** (a vevő hibás adata nem buktatja el
    a betöltést)."""
    records: dict = {}
    older = dt.datetime(2026, 12, 1, 10, tzinfo=dt.UTC)
    newer = dt.datetime(2026, 12, 1, 12, tzinfo=dt.UTC)
    loader._record_dimensions(
        records, vessel_id=7, observed_at=older, dimensions={"length_m": 25.0}
    )
    loader._record_dimensions(
        records, vessel_id=7, observed_at=newer, dimensions={"length_m": 30.0}
    )
    loader._record_dimensions(
        records, vessel_id=7, observed_at=older, dimensions={"length_m": 99.0}
    )
    loader._record_dimensions(
        records, vessel_id=7, observed_at=newer, dimensions={"beam_m": 12345.0}
    )
    assert records == {
        (7, "length_m"): {
            "id": 7,
            "column": "length_m",
            "value": "30.0",
            "observed_at": newer,
        }
    }


def test_the_loader_updates_the_receiver_heartbeat_with_the_newest_observation() -> None:
    """**A vevő heartbeatja** (`ais_receiver_site.last_seen_at`) a
    megadott forrás aktív telephelyére íródik, a frissebb időbélyeggel
    (a `GREATEST` miatt visszafelé nem lép)."""

    class Connection:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, object]]] = []

        def execute(self, statement, params) -> None:
            self.calls.append((str(statement), params))

    conn = Connection()
    seen = dt.datetime(2026, 12, 1, 10, tzinfo=dt.UTC)
    loader._update_receiver_heartbeat(conn, source_id=3, seen_at=seen)
    assert len(conn.calls) == 1
    sql, params = conn.calls[0]
    assert "UPDATE ais_receiver_site" in sql
    assert "GREATEST(last_seen_at, :seen_at)" in sql
    assert "source_id = :source_id AND status = 'active'" in sql
    assert params == {"source_id": 3, "seen_at": seen}

    loader._update_receiver_heartbeat(conn, source_id=None, seen_at=seen)
    loader._update_receiver_heartbeat(conn, source_id=3, seen_at=None)
    assert len(conn.calls) == 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12", 12),
        (" 12 ", 12),
        ("12.7", 12),
        ("-12.7", -12),
        ("1e3", 1000),
        ("nan", None),
        ("inf", None),
        ("-inf", None),
        ("1e400", None),
        ("", None),
        ("abc", None),
        (None, None),
        (True, None),
    ],
)
def test_to_int_rejects_the_non_finite_values(value: object, expected: int | None) -> None:
    """**A `nan`/`inf`/`-inf`/túlcsorduló szám -> `None`** (nem ismeretlen
    `int`, nem kivétel) -> **a betöltő kihagyja a mezőt**."""
    assert loader.to_int(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12.5", 12.5),
        ("-3", -3.0),
        (" nan ", None),
        ("inf", None),
        ("-inf", None),
        ("1e400", None),
        (float("nan"), None),
        (float("inf"), None),
        (None, None),
        (True, None),
    ],
)
def test_to_float_rejects_the_non_finite_values(value: object, expected: float | None) -> None:
    """**A nem véges számérték -> `None`** (a sebesség, a koordináta és a
    szög mezőkben sem kerülhet be NaN/Inf)."""
    assert loader.to_float(value) == expected


def test_sanitize_number_rejects_the_upper_bound_for_angles() -> None:
    """**A 360 fok a szög-mezőkben már érvénytelen** (a DB CHECK `< 360`)
    -> **a felső határ zárt a koordinátáknál és nyílt a szögeknél**."""
    assert loader.sanitize_number("360", 0.0, 360.0) == 360.0
    assert loader.sanitize_number("360", 0.0, 360.0, inclusive_max=False) is None
    assert loader.sanitize_number("NaN", 0.0, 360.0) is None


def test_the_identity_index_flags_callsign_imo_and_name_only_conflicts() -> None:
    """**A név/azonosító konzisztencia-ellenőrzés** a tükörrekordok ellen: a
    hívójel vagy az IMO már létező hajóé, illetve a név egyezik és nincs
    hívójel -> ellentmondás; a más, még nem használt hívójel valódi másik
    hajót jelez."""
    from duna.services.loader_common import VesselIdentityIndex

    index = VesselIdentityIndex()
    index.add_name(1, "GONYU")
    index.add_callsign(1, "HGGU")
    index.add_imo(1, "1234567")
    assert index.conflict(name="GÖNYŰ", callsign="HGGU", imo=None) == (
        "a hívójel (HGGU) már egy létező hajóé"
    )
    assert index.conflict(name="OTHER", callsign=None, imo="1234567") == (
        "az IMO (1234567) már egy létező hajóé"
    )
    assert index.conflict(name="GÖNYŰ", callsign=None, imo=None) == (
        "a név (GÖNYŰ) már egy létező hajóé, hívójel nélkül"
    )
    # **a hívójel összehasonlítása kis-nagybetű és szóköz nélkül**
    assert index.conflict(name="OTHER", callsign=" hg gu ", imo=None) == (
        "a hívójel ( hg gu ) már egy létező hajóé"
    )
    # **a más, még nem használt hívójel valódi másik hajó lehet**
    assert index.conflict(name="GÖNYŰ", callsign="HGDIFF", imo=None) is None
    assert index.conflict(name="NEW NAME", callsign=None, imo=None) is None
