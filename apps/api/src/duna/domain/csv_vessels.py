"""A hajólista CSV offline validálása (a F-ADM-07 elővalidátora).

**A modul tiszta:** nincs adatbázis-kapcsolat, nincs hálózat → **az
offline CLI és a szerkesztői import ugyanazt a szabályrendszert használja.**
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal
from typing import TypedDict

COLUMNS = (
    "eni",
    "name",
    "area",
    "hajotipus_code",
    "operator_legal_name",
    "length_m",
    "beam_m",
    "draught_max_m",
)
MAX_BYTES = 20_000_000
MAX_RECORDS = 10_000
MAX_FIELD_CHARS = 4096
MAX_FIELDS = 128
NUMERIC_MAXIMA = {
    "length_m": Decimal("9999.99"),
    "beam_m": Decimal("999.99"),
    "draught_max_m": Decimal("99.99"),
}
AREAS = ("duna", "balaton")

PENDING_CHECKS = [
    "database_identity_and_conflicts",
    "reference_codes_and_operator_resolution",
    "name_language_and_provenance",
    "audit_authorization_and_approval",
]


class Issue(TypedDict):
    record_index: int | None
    field: str | None
    code: str


class Report(TypedDict):
    scope: str
    status: str
    records_checked: int
    errors: list[Issue]
    pending_checks: list[str]


def issue(record: int | None, field: str | None, code: str) -> Issue:
    return {"record_index": record, "field": field, "code": code}


def report(records: int, errors: list[Issue]) -> Report:
    return {
        "scope": "structural_value_prevalidation_only",
        "status": "rejected" if errors else "prevalidation_passed",
        "records_checked": records,
        "errors": sorted(
            errors,
            key=lambda item: (
                -1 if item["record_index"] is None else item["record_index"],
                item["field"] or "",
                item["code"],
            ),
        ),
        "pending_checks": PENDING_CHECKS.copy(),
    }


def lexical_error(text: str) -> Issue | None:
    """csv.strict accepts quotes inside unquoted cells; reject these too."""
    state = "start"
    record = field = size = 0
    previous_cr = False
    for char in text:
        if previous_cr and char == "\n":
            previous_cr = False
            continue
        previous_cr = False
        if state != "quoted" and char in "\r\n":
            record += 1
            field = size = 0
            state = "start"
            previous_cr = char == "\r"
            continue
        if record > MAX_RECORDS:
            return issue(record, None, "record_limit")
        field_name = COLUMNS[field] if field < len(COLUMNS) else None
        if state != "quoted" and char == ",":
            field += 1
            if field >= MAX_FIELDS:
                return issue(record, None, "column_limit")
            size = 0
            state = "start"
            continue
        if char == '"':
            if state == "start":
                state = "quoted"
                continue
            if state == "quoted":
                state = "closed"
                continue
            if state == "closed":
                state = "quoted"
            else:
                return issue(record, field_name, "invalid_quoting")
        elif state == "closed":
            return issue(record, field_name, "invalid_quoting")
        elif state == "start":
            state = "unquoted"
        size += 1
        if size > MAX_FIELD_CHARS:
            return issue(record, field_name, "field_limit")
    if state == "quoted":
        return issue(record, COLUMNS[field] if field < len(COLUMNS) else None, "invalid_quoting")
    return None


def parse_rows(data: bytes) -> tuple[list[tuple[int, dict[str, str]]], list[Issue], int]:
    """Parse the CSV and return the usable rows, the issues and the record count.

    **A hibas sorok nem kerulnek a visszaadott sorok koze** -> **a
    hibaellenorzo es az import ugyanazt a szabályrendszert hasznalja.**
    """
    if len(data) > MAX_BYTES:
        return [], [issue(None, None, "input_limit")], 0
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], [issue(None, None, "invalid_utf8")], 0
    if not text:
        return [], [issue(None, None, "empty_input")], 0
    syntax = lexical_error(text)
    if syntax is not None:
        return [], [syntax], 0
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    errors: list[Issue] = []
    seen: dict[str, list[int]] = {}
    records = 0
    parsed: dict[int, dict[str, str]] = {}
    try:
        header = next(reader, None)
        if header != list(COLUMNS):
            return [], [issue(0, None, "invalid_header")], 0
        for records, row in enumerate(reader, 1):
            if records > MAX_RECORDS:
                return [], [issue(records, None, "record_limit")], MAX_RECORDS
            if row:
                eni = row[0].strip()
                if re.fullmatch(r"[0-9]{8}", eni) is None:
                    errors.append(issue(records, "eni", "invalid_eni"))
                elif eni == "00000000":
                    errors.append(issue(records, "eni", "placeholder_eni"))
                else:
                    seen.setdefault(eni, []).append(records)
            if len(row) != len(COLUMNS):
                errors.append(issue(records, None, "invalid_structure"))
                continue
            values = dict(zip(COLUMNS, row, strict=True))
            for field, value in values.items():
                if "\x00" in value:
                    errors.append(issue(records, field, "nul_character"))
            for field in ("name", "area", "hajotipus_code"):
                if not values[field].strip():
                    errors.append(issue(records, field, "required_value"))
            if values["area"].strip() and values["area"].strip() not in AREAS:
                errors.append(issue(records, "area", "invalid_area"))
            for field, maximum in NUMERIC_MAXIMA.items():
                value = values[field].strip()
                if not value:
                    continue
                if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) is None:
                    errors.append(issue(records, field, "invalid_numeric"))
                elif "." in value and len(value.rsplit(".", 1)[1]) > 2:
                    errors.append(issue(records, field, "numeric_scale"))
                elif Decimal(value) > maximum:
                    errors.append(issue(records, field, "numeric_range"))
            parsed[records] = values
    except csv.Error:
        return [], [issue(records + 1, None, "invalid_csv")], records
    if records == 0:
        errors.append(issue(None, None, "empty_records"))
    for indices in seen.values():
        if len(indices) > 1:
            errors.extend(issue(index, "eni", "duplicate_eni") for index in indices)
    broken = {error["record_index"] for error in errors if error["record_index"] is not None}
    rows = [(index, values) for index, values in parsed.items() if index not in broken]
    return rows, errors, records


def validate(data: bytes) -> Report:
    _, errors, records = parse_rows(data)
    return report(records, errors)
