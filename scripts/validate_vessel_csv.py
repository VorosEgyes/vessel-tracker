#!/usr/bin/env python3
"""A hajólista CSV offline elővalidálója (a F-ADM-07).

**Ez a parancssori belépő:** a szabályrendszer a
`duna.domain.csv_vessels` modulban van → **az offline ellenőrzés és a
szerkesztői import ugyanazt használja.**

**A CSV a lehetséges import formátuma** (a 06 §3.6): az ENI, a név, a
vízterület, a hajtípus kódja, az üzemeltető jogi neve és a méretek.

Hasznalat:
    uv run python scripts/validate_vessel_csv.py hajok.csv
"""

from __future__ import annotations

import json
import os
import pathlib
import stat
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))

from duna.domain.csv_vessels import MAX_BYTES, issue, report, validate


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=pathlib.Path, help="UTF-8 CSV file; no database is used")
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
    raise SystemExit(main())
