#!/usr/bin/env python3
"""A referenciaadat baseline-jának riportja (a 08 §7 regressziós kapu).

**A baseline a jelenlegi készlet:** a migrációban beépült referenciaadat
(checkpoint) → **a regressziós teszt a DB-t ehhez hasonlítja** → **egy
véletlen seed- vagy migrációs elcsúszás (vagy egy kézi referenciaadat-módosítás)
elbukik**.

**A mérési hajók nem a baseline része:** azok az AIS-ingestből jönnek, és
minden importtal változnak → **azok regressziója a hiteles mérési adattal
ellenőrizhető**, nem ezzel a kapuval.

Hasznalat:
    uv run python scripts/ci/report_reference_baseline.py --write
    uv run python scripts/ci/report_reference_baseline.py --check
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

import sqlalchemy as sa

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASELINE_PATH = ROOT / "apps" / "api" / "tests" / "regression" / "baseline.json"

# **A referenciaadat tabellai** (a 02 §12 seed -> a migráció tölti be).
# **Az `audit_log` NINCS benne** -> **minden írás módosítaná.
REFERENCE_TABLES = (
    "basin",
    "basin_i18n",
    "cargo_type",
    "cargo_type_i18n",
    "country",
    "data_source",
    "event_type",
    "language",
    "notice_type",
    "river_section",
    "river_section_i18n",
    "vessel_type",
    "vessel_type_i18n",
    "waterway",
    "waterway_corridor",
    "waterway_i18n",
)

# **Az `operator`, az `operator_i18n`, a `content_text` és a
# `content_key` NINCS a baseline-ban** -> **a szerkeszto ezeket
# dinamikusan bontja (az uzemetletok, a forditasok, a tartalomkulcsok)**
# -> **a baseline a statikus referenci adat checkpointja** -> **a
# tesztek nem torelhetik meg.**


def collect_baseline(engine: sa.Engine) -> dict[str, dict[str, object]]:
    """Compute the row count and the content checksum of every reference table."""
    baseline: dict[str, dict[str, object]] = {}
    with engine.connect() as conn:
        for table in REFERENCE_TABLES:
            rows, checksum = conn.execute(
                sa.text(
                    f"""
                    SELECT count(*) AS rows,
                           md5(coalesce(string_agg(t::text, E'\\n' ORDER BY t::text), ''))
                    FROM public.{table} t
                    """
                )
            ).one()
            baseline[table] = {"rows": int(rows), "checksum": checksum}
    return baseline


def read_baseline(path: pathlib.Path) -> dict[str, dict[str, object]]:
    """Read the committed baseline."""
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _engine() -> sa.Engine:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("HIBA: a baseline-riporthoz DATABASE_URL kell (a migralt PostgreSQL).")
    return sa.create_engine(
        url.replace("postgresql+asyncpg://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="a baseline felirasa")
    group.add_argument("--check", action="store_true", help="a baseline ellenorzese")
    args = parser.parse_args()

    engine = _engine()
    try:
        baseline = collect_baseline(engine)
    finally:
        engine.dispose()

    if args.write:
        BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
        BASELINE_PATH.write_text(
            json.dumps(baseline, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"OK: a baseline kiirva: {BASELINE_PATH}")
        return 0

    expected = read_baseline(BASELINE_PATH)
    if not expected:
        print(
            "HIBA: nincs baseline; a --write kapcsoloval lehet elallitani.",
            file=sys.stderr,
        )
        return 1
    if expected != baseline:
        changed = sorted(
            name
            for name in set(expected) | set(baseline)
            if expected.get(name) != baseline.get(name)
        )
        print(
            f"HIBA: a referenciaadat elcsuszott a baseline-hoz képest: {', '.join(changed)}",
            file=sys.stderr,
        )
        return 1
    print(f"OK: a referenciaadat megegyezik a baseline-nal ({len(baseline)} tabla).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
