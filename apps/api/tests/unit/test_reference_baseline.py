"""The reference baseline must hash the content, not the physical row."""

import importlib.util
from pathlib import Path


def _module():
    root = Path(__file__).resolve().parents[4]
    spec = importlib.util.spec_from_file_location(
        "report_reference_baseline", root / "scripts/ci/report_reference_baseline.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_checksum_never_hashes_a_surrogate_key():
    """A szulo kulcs helyett a szulo **kodja** kerul a hashbe.

    A `GENERATED AS IDENTITY` erteke a betoltes sorrendjetol fugg -> **a
    fizikai sorszam nem stabil a PostgreSQL-verzionok között** -> **a
    kapu kornyezetfuggetlen csak igy**.
    """
    baseline = _module()
    for table in baseline.REFERENCE_TABLES:
        for value in table.values:
            column = value.split(".")[-1]
            assert column != "id", f"{table.name}: a fizikai sorszam a hashbe kerul"
            assert not column.endswith("_id"), (
                f"{table.name}: a szulo kulcs ({column}) a hashbe kerul"
            )


def test_the_checksum_never_hashes_a_geometry():
    """A geometria alakja a PostGIS es a text helyettesito kozott kulonbozik."""
    baseline = _module()
    for table in baseline.REFERENCE_TABLES:
        for value in table.values:
            assert "geom" not in value, f"{table.name}: a geometria a hashbe kerul"


def test_the_checksum_orders_the_rows_by_bytes():
    """A rendezes bajt szerinti -> **a checksum a collationtol fuggetlen**.

    A nyelvi collation (`en_US.UTF-8`) mas sorrendben teszi a sorokat,
    mint a `C` -> **a CI PostGIS image-e es a helyi gep collationje
    kulonbozik** -> **a rendezest a `COLLATE "C"` szabja meg**.
    """
    baseline = _module()
    for table in baseline.REFERENCE_TABLES:
        sql = baseline._checksum_sql(table)
        assert 'ORDER BY row_text COLLATE "C"' in sql, f"{table.name}: a rendezes nem bajt szerinti"


def test_the_committed_baseline_covers_every_reference_table():
    """A baseline fajlban minden referencia tabla szerepel."""
    baseline = _module()
    committed = baseline.read_baseline(baseline.BASELINE_PATH)
    assert committed, "a baseline fajl hianyzik vagy ures"
    assert set(committed) == {table.name for table in baseline.REFERENCE_TABLES}
    for entry in committed.values():
        assert entry["rows"] >= 0
        assert len(entry["checksum"]) == 32
