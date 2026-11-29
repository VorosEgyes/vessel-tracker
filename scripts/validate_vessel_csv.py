#!/usr/bin/env python3
"""Offline structural/value prevalidation only; never connects to a database."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import stat
import sys
from decimal import Decimal
from pathlib import Path
from typing import TypedDict

COLUMNS = (
    "eni",
    "name",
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


def validate(data: bytes) -> Report:
    if len(data) > MAX_BYTES:
        return report(0, [issue(None, None, "input_limit")])
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return report(0, [issue(None, None, "invalid_utf8")])
    if not text:
        return report(0, [issue(None, None, "empty_input")])
    syntax = lexical_error(text)
    if syntax is not None:
        return report(0, [syntax])
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    errors: list[Issue] = []
    seen: dict[str, list[int]] = {}
    records = 0
    try:
        header = next(reader, None)
        if header != list(COLUMNS):
            return report(0, [issue(0, None, "invalid_header")])
        for records, row in enumerate(reader, 1):
            if records > MAX_RECORDS:
                return report(MAX_RECORDS, [issue(records, None, "record_limit")])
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
            for field in ("name", "hajotipus_code"):
                if not values[field].strip():
                    errors.append(issue(records, field, "required_value"))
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
    except csv.Error:
        return report(records, [issue(records + 1, None, "invalid_csv")])
    if records == 0:
        errors.append(issue(None, None, "empty_records"))
    for indices in seen.values():
        if len(indices) > 1:
            errors.extend(issue(index, "eni", "duplicate_eni") for index in indices)
    return report(records, errors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="UTF-8 CSV file; no database is used")
    args = parser.parse_args(argv)
    try:
        # Nonblocking open prevents a named pipe from waiting for a writer.
        with os.fdopen(os.open(args.file, os.O_RDONLY | os.O_NONBLOCK), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                result = report(0, [issue(None, None, "file_error")])
                exit_code = 2
            else:
                data = stream.read(MAX_BYTES + 1)
                result = validate(data)
                exit_code = 1 if result["errors"] else 0
    except OSError:
        result = report(0, [issue(None, None, "file_error")])
        exit_code = 2
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
