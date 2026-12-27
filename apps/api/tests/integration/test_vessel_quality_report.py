"""Vessel quality reporting distinguishes omissions from duplicate candidates."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/ci/report_vessel_quality.py"
spec = importlib.util.spec_from_file_location("report_vessel_quality", SCRIPT)
assert spec is not None and spec.loader is not None
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


def test_vessel_quality_reports_missing_fields_and_name_candidates():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            baseline = report.vessel_quality(conn)
            existing = {(row["operating_area"], row["status"]): row for row in baseline["groups"]}
            ids = []
            for index in range(4):
                ids.append(
                    conn.scalar(
                        sa.text("""
                            INSERT INTO vessel
                                (slug, vessel_type_code, operating_area, flag_country_code, status)
                            VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), :area,
                                    (SELECT code FROM country LIMIT 1), 'inactive')
                            RETURNING id
                        """),
                        {
                            "slug": f"quality-{suffix}-{index}",
                            "area": "duna" if index < 3 else "balaton",
                        },
                    )
                )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    VALUES (:first, 'hu', :name), (:first, 'en', :name),
                           (:second, 'hu', :name), (:third, 'hu', :blank),
                           (:fourth, 'hu', :name)
                """),
                {
                    "first": ids[0],
                    "second": ids[1],
                    "third": ids[2],
                    "fourth": ids[3],
                    "name": f" Duplicate {suffix} ",
                    "blank": "\u00a0 ",
                },
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, valid_to)
                    VALUES (:first, 'national_reg_no', :active, 'official', NULL),
                           (:third, 'national_reg_no', :historic, 'official', DATE '2020-01-01'),
                           (:first, 'eni', :eni, 'official', NULL),
                           (:first, 'imo', :second_imo, 'official', NULL),
                           (:third, 'eni', :historic, 'official', DATE '2020-01-01'),
                           (:third, 'imo', :blank, 'official', NULL),
                           (:fourth, 'imo', :imo, 'official', NULL)
                """),
                {
                    "first": ids[0],
                    "third": ids[2],
                    "fourth": ids[3],
                    "active": suffix,
                    "historic": suffix + "old",
                    "eni": suffix + "eni",
                    "imo": suffix + "imo",
                    "second_imo": suffix + "second-imo",
                    "blank": "\u00a0 ",
                },
            )
            result = report.vessel_quality(conn)
            groups = {(row["operating_area"], row["status"]): row for row in result["groups"]}
            actual = groups[("duna", "inactive")]
            previous = existing.get(("duna", "inactive"), {})
            for key, difference in (
                ("total", 3),
                ("missing_name", 1),
                ("missing_type_code", 0),
                ("missing_identifier", 2),
                ("with_eni", 1),
                ("with_national_reg_no_or_imo", 1),
                ("missing_operator", 3),
                ("missing_length", 3),
            ):
                assert actual[key] - previous.get(key, 0) == difference
            balaton = groups[("balaton", "inactive")]
            previous_balaton = existing.get(("balaton", "inactive"), {})
            assert balaton["with_eni"] - previous_balaton.get("with_eni", 0) == 0
            assert (
                balaton["with_national_reg_no_or_imo"]
                - previous_balaton.get("with_national_reg_no_or_imo", 0)
                == 1
            )
            assert ids[2] in actual["missing_name_ids"]
            assert ids[0] not in actual["missing_identifier_ids"]
            assert ids[1] in actual["missing_identifier_ids"]
            assert ids[2] in actual["missing_identifier_ids"]
            matches = [
                row
                for row in result["possible_duplicate_names"]
                if row["normalized_name"] == f"duplicate {suffix}"
            ]
            assert matches == [
                {
                    "operating_area": "duna",
                    "normalized_name": f"duplicate {suffix}",
                    "vessel_ids": ids[:2],
                }
            ]
            transaction.rollback()
    finally:
        engine.dispose()


def test_unknown_flag_and_type_are_reported_per_area_and_status():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            baseline = {
                (row["operating_area"], row["status"]): row
                for row in report.vessel_quality(conn)["groups"]
            }
            known_type = conn.scalar(
                sa.text(
                    "SELECT code FROM vessel_type WHERE code NOT IN ('UNKNOWN', 'ERI_8000') LIMIT 1"
                )
            )
            assert known_type is not None
            cases = [
                ("duna", "active", "UNKNOWN", None),
                ("duna", "active", "ERI_8000", "HU"),
                ("duna", "active", known_type, None),
                ("duna", "active", known_type, "HU"),
                ("duna", "inactive", known_type, "HU"),
                ("balaton", "active", "ERI_8000", None),
                ("balaton", "scrapped", "UNKNOWN", "HU"),
            ]
            expected: dict[tuple[str, str], dict[str, list[int]]] = {}
            for index, (area, status, type_code, flag) in enumerate(cases):
                vessel_id = conn.scalar(
                    sa.text("""
                        INSERT INTO vessel
                            (slug, vessel_type_code, operating_area, status, flag_country_code)
                        VALUES (:slug, :type, :area, :status, :flag)
                        RETURNING id
                    """),
                    {
                        "slug": f"quality-unknown-{suffix}-{index}",
                        "type": type_code,
                        "area": area,
                        "status": status,
                        "flag": flag,
                    },
                )
                group = expected.setdefault(
                    (area, status), {"unknown_type": [], "missing_flag": []}
                )
                if type_code in ("UNKNOWN", "ERI_8000"):
                    group["unknown_type"].append(vessel_id)
                if flag is None:
                    group["missing_flag"].append(vessel_id)
            groups = {
                (row["operating_area"], row["status"]): row
                for row in report.vessel_quality(conn)["groups"]
            }
            for key, additions in expected.items():
                previous = baseline.get(key, {})
                actual = groups[key]
                for field, added_ids in additions.items():
                    assert actual[field] == previous.get(field, 0) + len(added_ids)
                    assert actual[f"{field}_ids"] == sorted(
                        previous.get(f"{field}_ids", []) + added_ids
                    )
                assert actual["missing_type_code"] == previous.get("missing_type_code", 0)
                assert actual["missing_type_code_ids"] == previous.get("missing_type_code_ids", [])
            transaction.rollback()
    finally:
        engine.dispose()


def test_identifier_missing_source_counts_vessels_with_nonblank_open_rows():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            baseline = next(
                (
                    row
                    for row in report.vessel_quality(conn)["groups"]
                    if row["operating_area"] == "duna" and row["status"] == "inactive"
                ),
                {},
            )
            ids = [
                conn.scalar(
                    sa.text("""
                        INSERT INTO vessel
                            (slug, vessel_type_code, operating_area, flag_country_code, status)
                        VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'duna',
                                (SELECT code FROM country LIMIT 1), 'inactive')
                        RETURNING id
                    """),
                    {"slug": f"quality-source-{suffix}-{index}"},
                )
                for index in range(5)
            ]
            source_id = conn.scalar(
                sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'")
            )
            assert source_id is not None
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, source_id, valid_from, valid_to)
                    VALUES (:first, 'callsign', :first_value, 'ais', NULL, NULL, NULL),
                           (:first, 'internal_code', :other_value, 'official', NULL, NULL, NULL),
                           (:first, 'national_reg_no', :sourced_value, 'official', :source, NULL,
                            NULL),
                           (:second, 'callsign', :second_value, 'ais', :source, NULL, NULL),
                           (:third, 'callsign', :historic_value, 'ais', NULL, NULL,
                            DATE '2020-01-01'),
                           (:third, 'internal_code', :blank, 'official', NULL, NULL, NULL),
                           (:fourth, 'callsign', :future_value, 'ais', NULL,
                            DATE '2099-01-01', NULL)
                """),
                {
                    "first": ids[0],
                    "second": ids[1],
                    "third": ids[2],
                    "fourth": ids[3],
                    "source": source_id,
                    "first_value": f"call-{suffix}",
                    "other_value": f"code-{suffix}",
                    "sourced_value": f"reg-{suffix}",
                    "second_value": f"other-{suffix}",
                    "historic_value": f"historic-{suffix}",
                    "future_value": f"future-{suffix}",
                    "blank": "\u00a0 ",
                },
            )
            group = next(
                row
                for row in report.vessel_quality(conn)["groups"]
                if row["operating_area"] == "duna" and row["status"] == "inactive"
            )
            assert (
                group["identifier_missing_source"]
                == baseline.get("identifier_missing_source", 0) + 2
            )
            assert group["identifier_missing_source_ids"] == sorted(
                [*baseline.get("identifier_missing_source_ids", []), ids[0], ids[3]]
            )
            transaction.rollback()
    finally:
        engine.dispose()


def test_identifier_whitespace_and_unmatched_core_are_reported():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            baseline = next(
                (
                    row
                    for row in report.vessel_quality(conn)["groups"]
                    if row["operating_area"] == "balaton" and row["status"] == "scrapped"
                ),
                {},
            )
            ids = []
            for index, eni in enumerate(
                ("\u00a0", "12345678", None, None, None, None, None, None, None, None)
            ):
                ids.append(
                    conn.scalar(
                        sa.text("""
                            INSERT INTO vessel
                                (slug, vessel_type_code, operating_area, flag_country_code,
                                 status, eni, imo)
                            VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'balaton',
                                    (SELECT code FROM country LIMIT 1), 'scrapped', :eni, :imo)
                            RETURNING id
                        """),
                        {
                            "slug": f"quality-core-{suffix}-{index}",
                            "eni": eni,
                            "imo": "7654321" if index == 9 else None,
                        },
                    )
                )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, is_primary)
                    VALUES (:id, 'national_reg_no', :value, 'official', false)
                """),
                {"id": ids[2], "value": "\u00a0 "},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, is_primary)
                    VALUES (:id, 'mmsi', '012345678', 'ais', true)
                """),
                {"id": ids[3]},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, is_primary)
                    VALUES (:id, 'mmsi', '+023456789', 'ais', true)
                """),
                {"id": ids[4]},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, is_primary)
                    VALUES (:id, 'national_reg_no', :value, 'official', true)
                """),
                {"id": ids[5], "value": "87654321"},
            )
            conn.execute(
                sa.text("""
                    UPDATE vessel_identifier SET identifier_type = 'eni'
                    WHERE vessel_id = :id AND identifier_type = 'national_reg_no'
                """),
                {"id": ids[5]},
            )
            for vessel_id, kind, value in (
                (ids[6], "imo", "9876543"),
                (ids[7], "mmsi", "876543210"),
            ):
                conn.execute(
                    sa.text("""
                        INSERT INTO vessel_identifier
                            (vessel_id, identifier_type, value, origin, is_primary)
                        VALUES (:id, 'national_reg_no', :value, 'official', true)
                    """),
                    {"id": vessel_id, "value": value},
                )
                conn.execute(
                    sa.text("""
                        UPDATE vessel_identifier SET identifier_type = :kind
                        WHERE vessel_id = :id AND identifier_type = 'national_reg_no'
                    """),
                    {"id": vessel_id, "kind": kind},
                )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, is_primary, valid_to)
                    VALUES (:id, 'eni', '12345678', 'official', true, DATE '2020-01-01')
                """),
                {"id": ids[8]},
            )
            # **Az `identifier_type` valtozasa is szinkronizalja a lapos
            # oszlopokat** (a `0055` javitas) -> az `eni`/`imo`/`mmsi`
            # bekerul a `vessel` sorba.
            assert (
                conn.scalar(sa.text("SELECT eni FROM vessel WHERE id = :id"), {"id": ids[5]})
                == "87654321"
            )
            assert (
                conn.scalar(sa.text("SELECT imo FROM vessel WHERE id = :id"), {"id": ids[6]})
                == "9876543"
            )
            assert (
                conn.scalar(sa.text("SELECT mmsi FROM vessel WHERE id = :id"), {"id": ids[7]})
                == 876543210
            )
            # **A regi adatokbol szarmazó elteres** (a lapos oszlop
            # ures, de van aktiv primer azonosito) -> a trigger kikapcsolva
            # allitjuk elo, mert a szinkron mar minden irasnal fut.
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(sa.text("UPDATE vessel SET eni = NULL WHERE id = :id"), {"id": ids[5]})
            conn.execute(sa.text("SET LOCAL session_replication_role = origin"))
            result = report.vessel_quality(conn)
            group = next(
                row
                for row in result["groups"]
                if row["operating_area"] == "balaton" and row["status"] == "scrapped"
            )
            assert ids[0] in group["missing_identifier_ids"]
            assert ids[2] in group["missing_identifier_ids"]
            assert ids[1] not in group["missing_identifier_ids"]
            assert ids[1] in group["unmatched_core_identifier_ids"]
            assert ids[0] not in group["unmatched_core_identifier_ids"]
            assert ids[3] not in group["unmatched_core_identifier_ids"]
            assert ids[4] not in group["unmatched_core_identifier_ids"]
            assert ids[5] in group["missing_core_identifier_ids"]
            assert ids[6] not in group["missing_core_identifier_ids"]
            assert ids[7] not in group["missing_core_identifier_ids"]
            assert ids[3] not in group["missing_core_identifier_ids"]
            assert ids[4] not in group["missing_core_identifier_ids"]
            assert ids[8] not in group["missing_core_identifier_ids"]
            assert group["missing_core_identifier"] == len(group["missing_core_identifier_ids"])
            assert group["with_eni"] - baseline.get("with_eni", 0) == 2
            assert (
                group["with_national_reg_no_or_imo"]
                - baseline.get("with_national_reg_no_or_imo", 0)
                == 2
            )
            transaction.rollback()
    finally:
        engine.dispose()


def test_report_cli_outputs_json():
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = json.loads(result.stdout)
    assert isinstance(output["groups"], list)
    assert isinstance(output["possible_duplicate_names"], list)
    assert isinstance(output["possible_duplicate_identifiers"], list)
    assert isinstance(output["dimension_origin_gaps"], list)


@pytest.mark.parametrize(("area", "status"), [("duna", "inactive"), ("balaton", "scrapped")])
def test_dimension_origin_gaps_preserve_legacy_blocks_and_omit_values(area: str, status: str):
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            ids = [
                conn.scalar(
                    sa.text("""
                        INSERT INTO vessel
                            (slug, vessel_type_code, operating_area, status,
                             length_m, beam_m, draught_max_m)
                        VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), :area, :status,
                                :length, :beam, :draught)
                        RETURNING id
                    """),
                    {
                        "slug": f"dimension-origin-{uuid4().hex}",
                        "area": area,
                        "status": status,
                        "length": length,
                        "beam": beam,
                        "draught": draught,
                    },
                )
                for length, beam, draught in (
                    ("0", "22.22", "3.33"),
                    ("123.45", "33.33", "4.44"),
                    ("111.11", "11.11", "1.11"),
                    (None, None, None),
                )
            ]
            baseline = report.vessel_quality(conn)
            source_id = conn.scalar(
                sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'")
            )
            assert source_id is not None
            origins = {}
            for vessel, field, origin, current, source in (
                (0, "unrelated_field", "editorial", True, None),
                (1, "length_m", "ais", False, source_id),
                (1, "beam_m", "ais", True, None),
                (1, "draught_max_m", "official", True, source_id),
                (2, "length_m", "ais", True, source_id),
                (2, "length_m", "operator_claimed", True, None),
                (2, "beam_m", "editorial", True, None),
                (2, "beam_m", "official", True, None),
                (2, "draught_max_m", "editorial", False, None),
                (2, "draught_max_m", "ais", True, source_id),
                (3, "length_m", "ais", True, None),
                (3, "beam_m", "ais", True, None),
                (3, "draught_max_m", "ais", True, None),
            ):
                origins[(vessel, field, origin)] = conn.scalar(
                    sa.text("""
                        INSERT INTO vessel_data_origin
                            (vessel_id, field_name, origin, value_snapshot, source_id, is_current)
                        VALUES (:vessel, :field, :origin, :snapshot, :source, :current)
                        RETURNING id
                    """),
                    {
                        "vessel": ids[vessel],
                        "field": field,
                        "origin": origin,
                        "snapshot": "PRIVATE-SNAPSHOT-987.65",
                        "source": source,
                        "current": current,
                    },
                )
            result = report.vessel_quality(conn)
            for key in ("groups", "possible_duplicate_names", "possible_duplicate_identifiers"):
                assert result[key] == baseline[key]
            gaps = [row for row in result["dimension_origin_gaps"] if row["vessel_id"] in ids]
            expected = [
                {
                    "vessel_id": ids[vessel],
                    "field": field,
                    "origin_id": (None if origin is None else origins[(vessel, field, origin)]),
                    "issue": (
                        "missing_current_origin"
                        if origin is None
                        else "current_origin_missing_source"
                    ),
                }
                for vessel, field, origin in (
                    (0, "beam_m", None),
                    (0, "draught_max_m", None),
                    (0, "length_m", None),
                    (1, "beam_m", "ais"),
                    (1, "length_m", None),
                    (2, "beam_m", "editorial"),
                    (2, "beam_m", "official"),
                    (2, "length_m", "operator_claimed"),
                )
            ]
            assert gaps == expected
            assert (
                report.vessel_quality(conn)["dimension_origin_gaps"]
                == result["dimension_origin_gaps"]
            )
            encoded = json.dumps(gaps)
            assert "PRIVATE-SNAPSHOT" not in encoded
            assert "123.45" not in encoded
            assert "22.22" not in encoded
            assert "value" not in encoded
            assert "snapshot" not in encoded
            transaction.rollback()
    finally:
        engine.dispose()


def test_inactive_sources_reports_only_current_associations_without_values():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            vessel_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, status)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'duna', 'inactive')
                    RETURNING id
                """),
                {"slug": f"inactive-source-{uuid4().hex}"},
            )
            source_id = conn.scalar(
                sa.text("""
                    UPDATE data_source SET active = false
                    WHERE code = 'own-ais-budapest' RETURNING id
                """)
            )
            identifier_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, source_id)
                    VALUES (:vessel, 'eni', 'PRIVATE', 'official', :source) RETURNING id
                """),
                {"vessel": vessel_id, "source": source_id},
            )
            origin_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, is_current, source_id, value_snapshot)
                    VALUES (:vessel, 'length_m', 'official', true, :source, 'PRIVATE')
                    RETURNING id
                """),
                {"vessel": vessel_id, "source": source_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, source_id, valid_to)
                    VALUES (:vessel, 'eni', 'HISTORY', 'official', :source, DATE '2020-01-01')
                """),
                {"vessel": vessel_id, "source": source_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, is_current, source_id)
                    VALUES (:vessel, 'length_m', 'ais', false, :source),
                           (:vessel, 'beam_m', 'ais', true, NULL)
                """),
                {"vessel": vessel_id, "source": source_id},
            )
            rows = [
                row
                for row in report.vessel_quality(conn)["inactive_sources"]
                if row["vessel_id"] == vessel_id
            ]
            assert rows == [
                {
                    "kind": "identifier",
                    "vessel_id": vessel_id,
                    "record_id": identifier_id,
                    "source_id": source_id,
                },
                {
                    "kind": "origin",
                    "vessel_id": vessel_id,
                    "record_id": origin_id,
                    "source_id": source_id,
                },
            ]
            assert "PRIVATE" not in json.dumps(rows)
            transaction.rollback()
    finally:
        engine.dispose()


def test_possible_origin_conflicts_report_only_distinct_current_nonblank_values():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            vessel_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, status)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'duna', 'inactive')
                    RETURNING id
                """),
                {"slug": f"origin-conflict-{uuid4().hex}"},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, is_current, value_snapshot)
                    VALUES (:vessel, 'length_m', 'ais', true, ' PRIVATE '),
                           (:vessel, 'length_m', 'official', true, 'PRIVATE'),
                           (:vessel, 'length_m', 'operator_claimed', true, 'OTHER'),
                           (:vessel, 'length_m', 'editorial', true, ' '),
                           (:vessel, 'beam_m', 'ais', true, 'ONE'),
                           (:vessel, 'beam_m', 'official', false, 'OLD')
                """),
                {"vessel": vessel_id},
            )
            conflicts = [
                row
                for row in report.vessel_quality(conn)["possible_origin_conflicts"]
                if row["vessel_id"] == vessel_id
            ]
            assert conflicts == [
                {"vessel_id": vessel_id, "field": "length_m", "distinct_values": 2}
            ]
            assert "PRIVATE" not in json.dumps(conflicts)
            assert "OTHER" not in json.dumps(conflicts)
            transaction.rollback()
    finally:
        engine.dispose()


def test_core_origin_gaps_distinguish_missing_data_and_missing_sources():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            vessel_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel
                        (slug, vessel_type_code, operating_area, status, draught_reference)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'balaton',
                            'inactive', 'unknown')
                    RETURNING id
                """),
                {"slug": f"core-origin-{uuid4().hex}"},
            )
            source_id = conn.scalar(
                sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'")
            )
            gap_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, source_id, is_current, value_snapshot)
                    VALUES (:vessel, 'status', 'official', NULL, true, 'PRIVATE')
                    RETURNING id
                """),
                {"vessel": vessel_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, source_id, is_current)
                    VALUES (:vessel, 'operating_area', 'official', :source, true)
                """),
                {"vessel": vessel_id, "source": source_id},
            )
            gaps = [
                row
                for row in report.vessel_quality(conn)["core_origin_gaps"]
                if row["vessel_id"] == vessel_id
            ]
            assert gaps == [
                {
                    "vessel_id": vessel_id,
                    "field": "status",
                    "origin_id": gap_id,
                    "issue": "current_origin_missing_source",
                },
                {
                    "vessel_id": vessel_id,
                    "field": "vessel_type_code",
                    "origin_id": None,
                    "issue": "missing_current_origin",
                },
            ]
            assert "PRIVATE" not in json.dumps(gaps)
            transaction.rollback()
    finally:
        engine.dispose()


def test_invalid_eni_reports_active_candidates_without_values():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            vessel_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, status)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1),
                            'duna', 'inactive')
                    RETURNING id
                """),
                {"slug": f"invalid-eni-{uuid4().hex}"},
            )
            bad_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, is_primary)
                    VALUES (:vessel, 'eni', 'PRIVATE', 'official', true)
                    RETURNING id
                """),
                {"vessel": vessel_id},
            )
            placeholder_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin)
                    VALUES (:vessel, 'eni', ' 00000000 ', 'official')
                    RETURNING id
                """),
                {"vessel": vessel_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, valid_to)
                    VALUES (:vessel, 'eni', '01234567', 'official', NULL),
                           (:vessel, 'eni', 'bad-historic', 'official', DATE '2020-01-01'),
                           (:vessel, 'imo', 'bad-imo', 'official', NULL),
                           (:vessel, 'eni', ' ', 'official', NULL)
                """),
                {"vessel": vessel_id},
            )
            gaps = [
                row
                for row in report.vessel_quality(conn)["invalid_eni"]
                if row["vessel_id"] == vessel_id
            ]
            assert gaps == [
                {"vessel_id": vessel_id, "identifier_id": None, "issue": "invalid_eni"},
                {"vessel_id": vessel_id, "identifier_id": bad_id, "issue": "invalid_eni"},
                {
                    "vessel_id": vessel_id,
                    "identifier_id": placeholder_id,
                    "issue": "placeholder_eni",
                },
            ]
            assert "PRIVATE" not in json.dumps(gaps)
            transaction.rollback()
    finally:
        engine.dispose()


def test_technical_origin_gaps_include_zero_and_false_without_exposing_values():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            vessel_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel
                        (slug, vessel_type_code, operating_area, status, power_kw,
                         passenger_capacity, build_year)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'balaton', 'inactive',
                            0, 100, 1985)
                    RETURNING id
                """),
                {"slug": f"technical-origin-{uuid4().hex}"},
            )
            source_id = conn.scalar(
                sa.text("SELECT id FROM data_source WHERE code = 'own-ais-budapest'")
            )
            missing_source_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, source_id, is_current, value_snapshot)
                    VALUES (:vessel, 'passenger_capacity', 'official', NULL, true, 'PRIVATE')
                    RETURNING id
                """),
                {"vessel": vessel_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, source_id, is_current, value_snapshot)
                    VALUES (:vessel, 'build_year', 'official', :source, true, 'PRIVATE'),
                           (:vessel, 'power_kw', 'ais', :source, false, 'PRIVATE')
                """),
                {"vessel": vessel_id, "source": source_id},
            )
            result = report.vessel_quality(conn)
            gaps = [row for row in result["technical_origin_gaps"] if row["vessel_id"] == vessel_id]
            assert gaps == [
                {
                    "vessel_id": vessel_id,
                    "field": "passenger_capacity",
                    "origin_id": missing_source_id,
                    "issue": "current_origin_missing_source",
                },
                {
                    "vessel_id": vessel_id,
                    "field": "power_kw",
                    "origin_id": None,
                    "issue": "missing_current_origin",
                },
            ]
            assert "PRIVATE" not in json.dumps(gaps)
            transaction.rollback()
    finally:
        engine.dispose()


def test_report_cli_queries_use_read_only_repeatable_read(monkeypatch, capsys):
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    settings = []

    @sa.event.listens_for(engine, "before_cursor_execute")
    def observe_transaction(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith(("SELECT", "WITH")):
            cursor.execute("SHOW transaction_isolation")
            isolation = cursor.fetchone()[0]
            cursor.execute("SHOW transaction_read_only")
            settings.append((isolation, cursor.fetchone()[0]))

    monkeypatch.setattr(report.sa, "create_engine", lambda *args, **kwargs: engine)
    assert report.main() == 0
    assert settings
    assert set(settings) == {("repeatable read", "on")}
    output = json.loads(capsys.readouterr().out)
    assert isinstance(output["dimension_origin_gaps"], list)


def test_identifier_collision_candidates_include_only_distinct_vessels_and_open_rows():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            ids = [
                conn.scalar(
                    sa.text("""
                        INSERT INTO vessel
                            (slug, vessel_type_code, operating_area, flag_country_code)
                        VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), :area,
                                (SELECT code FROM country LIMIT 1))
                        RETURNING id
                    """),
                    {
                        "slug": f"quality-identifier-{suffix}-{index}",
                        "area": "duna" if index == 0 else "balaton",
                    },
                )
                for index in range(5)
            ]
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin, valid_to)
                    VALUES (:first, 'national_reg_no', :first_value, 'official', NULL),
                           (:first, 'national_reg_no', :same_vessel, 'official', NULL),
                           (:second, 'national_reg_no', :second_value, 'official', NULL),
                           (:historic, 'national_reg_no', :historic_value, 'official',
                            DATE '2020-01-01'),
                           (:other_type, 'internal_code', :same_vessel, 'official', NULL),
                           (:single, 'callsign', :single_first, 'official', NULL),
                           (:single, 'callsign', :single_second, 'official', NULL)
                """),
                {
                    "first": ids[0],
                    "second": ids[1],
                    "historic": ids[2],
                    "other_type": ids[3],
                    "single": ids[4],
                    "first_value": f" REG-{suffix.upper()} ",
                    "same_vessel": f"reg-{suffix}",
                    "second_value": f"\u00a0reg-{suffix.upper()}\u00a0",
                    "historic_value": f"Reg-{suffix}",
                    "single_first": f"call-{suffix}",
                    "single_second": f" CALL-{suffix} ",
                },
            )
            conn.execute(
                sa.text("""
                    UPDATE vessel_identifier SET valid_from = DATE '2099-01-01'
                    WHERE vessel_id = :second AND identifier_type = 'national_reg_no'
                """),
                {"second": ids[1]},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, origin)
                    VALUES (:first, 'internal_code', :first_blank, 'official'),
                           (:second, 'internal_code', :second_blank, 'official')
                """),
                {"first": ids[0], "second": ids[1], "first_blank": "\u00a0", "second_blank": " "},
            )
            result = report.vessel_quality(conn)
            assert all(row["normalized_value"] for row in result["possible_duplicate_identifiers"])
            matches = [
                row
                for row in result["possible_duplicate_identifiers"]
                if suffix in row["normalized_value"]
            ]
            assert matches == [
                {
                    "identifier_type": "national_reg_no",
                    "normalized_value": f"reg-{suffix}",
                    "vessel_ids": ids[:2],
                }
            ]
            transaction.rollback()
    finally:
        engine.dispose()
