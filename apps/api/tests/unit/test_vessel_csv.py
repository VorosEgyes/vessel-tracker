"""The offline CLI validates bounded CSV without claiming import readiness."""

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

# **A szabályrendszer a `duna.domain.csv_vessels` modulban van** ->
# **a CLI es az import ugyanazt hasznalja.**
from duna.domain import csv_vessels as validator

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/validate_vessel_csv.py"

HEADER = b"eni,name,area,hajotipus_code,operator_legal_name,length_m,beam_m,draught_max_m\n"
ROW = b"01234567,NAME,duna,ERI_8000,,9999.99,999.99,99.99\n"


def codes(data: bytes) -> list[str]:
    return [item["code"] for item in validator.validate(data)["errors"]]


def test_valid_optional_values_and_leading_zero_identity():
    result = validator.validate(HEADER + ROW + b"1234567,N,duna,T,,,,\n")
    assert result["errors"] == [
        {"record_index": 2, "field": "eni", "code": "invalid_eni"},
    ]
    result = validator.validate(HEADER + b"01234567,N,duna,T,,,,\n")
    assert result["status"] == "prevalidation_passed"
    assert result["records_checked"] == 1
    assert result["pending_checks"] == [
        "database_identity_and_conflicts",
        "reference_codes_and_operator_resolution",
        "name_language_and_provenance",
        "audit_authorization_and_approval",
    ]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"", "empty_input"),
        (HEADER, "empty_records"),
        (HEADER + b"\n", "invalid_structure"),
        (b"eni,name\n", "invalid_header"),
        (HEADER.replace(b"name,", b"eni,"), "invalid_header"),
        (HEADER.replace(b",draught_max_m", b""), "invalid_header"),
        (HEADER + b"\xff", "invalid_utf8"),
        (HEADER + b'01234567,N"AME,T,,,,\n', "invalid_quoting"),
        (HEADER + b'01234567,"NAME"x,T,,,,\n', "invalid_quoting"),
        (HEADER + b'01234567,"NAME,T,,,,\n', "invalid_quoting"),
        (HEADER + b"01234567,N,duna,T,,,\n", "invalid_structure"),
        (HEADER + b"01234567,N,duna,T,,,,,extra\n", "invalid_structure"),
        (HEADER + b"00000000,N,duna,T,,,,\n", "placeholder_eni"),
        (HEADER + b",N,T,,,,\n", "invalid_eni"),
        (HEADER + "１２３４５６７８,N,T,,,,\n".encode(), "invalid_eni"),
        (HEADER + b"01234567, ,duna,T,,,,\n", "required_value"),
        (HEADER + b"01234567,N, ,duna,,,,\n", "required_value"),
        (HEADER + b"01234567,N\x00,duna,T,,,,\n", "nul_character"),
    ],
)
def test_rejected_inputs(data: bytes, expected: str):
    assert expected in codes(data)


@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
def test_quoted_newlines_and_escaped_quotes_count_one_record(newline: bytes):
    data = HEADER.rstrip(b"\n") + newline
    data += b'01234567,"PRIVATE' + newline + b'""NAME""",duna,T,,,,'
    result = validator.validate(b"\xef\xbb\xbf" + data + newline)
    assert result["errors"] == []
    assert result["records_checked"] == 1


def test_all_duplicate_occurrences_are_reported_without_values():
    data = HEADER + ROW + b"11234567,OTHER,duna,T,,,,\n" + ROW + ROW
    result = validator.validate(data)
    assert result["errors"] == [
        {"record_index": index, "field": "eni", "code": "duplicate_eni"} for index in (1, 3, 4)
    ]
    assert "01234567" not in json.dumps(result)
    assert "NAME" not in json.dumps(result)
    assert validator.validate(data) == result


@pytest.mark.parametrize("invalid_row", [b"01234567,N\n", b"01234567,N,duna,T,,,,,extra\n"])
def test_duplicate_in_structurally_invalid_row_is_not_hidden(invalid_row: bytes):
    result = validator.validate(HEADER + ROW + invalid_row)
    assert result["errors"] == [
        {"record_index": 1, "field": "eni", "code": "duplicate_eni"},
        {"record_index": 2, "field": None, "code": "invalid_structure"},
        {"record_index": 2, "field": "eni", "code": "duplicate_eni"},
    ]


@pytest.mark.parametrize("count", [10_000, 10_001])
def test_record_limit(count: int):
    rows = b"".join(f"{index:08d},N,duna,T,,,,\n".encode() for index in range(1, count + 1))
    result = validator.validate(HEADER + rows)
    if count == 10_000:
        assert result["errors"] == []
        assert result["records_checked"] == count
    else:
        assert result["status"] == "rejected"
        assert result["errors"] == [{"record_index": 10_001, "field": None, "code": "record_limit"}]


@pytest.mark.parametrize(
    "field,maximum", [("length_m", "9999.99"), ("beam_m", "999.99"), ("draught_max_m", "99.99")]
)
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("-1", "invalid_numeric"),
        ("NaN", "invalid_numeric"),
        ("Infinity", "invalid_numeric"),
        ("1e2", "invalid_numeric"),
        ("1.001", "numeric_scale"),
        ("10000", "numeric_range"),
    ],
)
def test_numeric_rejections(field: str, maximum: str, value: str, expected: str):
    row = ["01234567", "N", "duna", "T", "", "", "", ""]
    row[validator.COLUMNS.index(field)] = value
    assert codes(HEADER + (",".join(row) + "\n").encode()) == [expected]
    row[validator.COLUMNS.index(field)] = maximum
    assert codes(HEADER + (",".join(row) + "\n").encode()) == []
    row[validator.COLUMNS.index(field)] = "0.00"
    assert codes(HEADER + (",".join(row) + "\n").encode()) == []
    row[validator.COLUMNS.index(field)] = str(Decimal(maximum) + Decimal("0.01"))
    assert codes(HEADER + (",".join(row) + "\n").encode()) == ["numeric_range"]


def test_field_and_input_limits(monkeypatch: pytest.MonkeyPatch):
    row = b"01234567," + b"N" * 4096 + b",duna,T,,,,\n"
    assert codes(HEADER + row) == []
    assert codes(HEADER + row.replace(b",duna,", b"N,duna,")) == ["field_limit"]
    monkeypatch.setattr(validator, "MAX_BYTES", len(HEADER + ROW))
    assert codes(HEADER + ROW) == []
    assert codes(HEADER + ROW + b"\n") == ["input_limit"]


def test_excess_columns_are_rejected_before_materializing_row(monkeypatch: pytest.MonkeyPatch):
    row = b"01234567,N,duna,T,,,," + b"," * 120 + b"\n"
    assert codes(HEADER + row) == ["invalid_structure"]

    def unexpected_reader(*args, **kwargs):
        raise AssertionError("an oversized row must not be materialized")

    monkeypatch.setattr(validator.csv, "reader", unexpected_reader)
    result = validator.validate(HEADER + row.rstrip(b"\n") + b",")
    assert result["errors"] == [{"record_index": 1, "field": None, "code": "column_limit"}]


def test_actual_twenty_megabyte_boundary_and_cli(tmp_path: Path):
    rows = []
    for index in range(1, 5001):
        prefix = f"{index:08d},".encode()
        suffix = b",duna,T,,,,\n"
        size = 4000 - (len(HEADER) if index == 1 else 0)
        rows.append(prefix + b"N" * (size - len(prefix) - len(suffix)) + suffix)
    data = HEADER + b"".join(rows)
    assert len(data) == 20_000_000
    assert validator.validate(data)["errors"] == []
    path = tmp_path / "bounded.csv"
    path.write_bytes(data + b"\n")
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert completed.returncode == 1
    assert json.loads(completed.stdout)["errors"] == [
        {"record_index": None, "field": None, "code": "input_limit"}
    ]
    assert completed.stderr == ""


@pytest.mark.parametrize(
    ("data", "exit_code"), [(HEADER + ROW, 0), (b"", 1), (HEADER, 1), (HEADER + b"\xff", 1)]
)
def test_cli_output_and_exit_codes(tmp_path: Path, data: bytes, exit_code: int):
    path = tmp_path / "private.csv"
    path.write_bytes(data)
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True, check=False
    )
    assert completed.returncode == exit_code
    result = json.loads(completed.stdout)
    assert result["scope"] == "structural_value_prevalidation_only"
    assert completed.stderr == ""
    assert "private.csv" not in completed.stdout
    assert "NAME" not in completed.stdout


def test_file_error_is_structured_and_redacted(tmp_path: Path):
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path / "secret-name.csv")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 2
    assert json.loads(completed.stdout)["errors"] == [
        {"record_index": None, "field": None, "code": "file_error"}
    ]
    assert completed.stderr == ""
    assert "secret-name" not in completed.stdout


def test_fifo_is_rejected_without_waiting_for_writer(tmp_path: Path):
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), str(fifo)],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
    )
    assert completed.returncode == 2
    assert json.loads(completed.stdout)["errors"][0]["code"] == "file_error"
