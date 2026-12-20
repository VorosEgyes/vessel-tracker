#!/usr/bin/env python3
"""A referenciaadat baseline-jának riportja (a 08 §7 regressziós kapu).

**A baseline a jelenlegi készlet:** a migrációban beépült referenciaadat
(checkpoint) → **a regressziós teszt a DB-t ehhez hasonlítja** → **egy
véletlen seed- vagy migrációs elcsúszás (vagy egy kézi referenciaadat-módosítás)
elbukik**.

**A mérési hajók nem a baseline része:** azok az AIS-ingestből jönnek, és
minden importtal változnak → **azok regressziója a hiteles mérési adattal
ellenőrizhető**, nem ezzel a kapuval.

**A checksum a TARTALMAT orzi, nem a fizikai sort:** a szulo kulcs helyett
a szulo **kodja** kerul a hashbe → **a `GENERATED AS IDENTITY` erteke nem
szamit** → **a kapu kornyezetfuggetlen**. (A `river_section` seedje egy
rendezetlen `JOIN`-nel tolti be a sorokat → a sorszamok PostgreSQL-verziononkent
kulonboznek → a korábbi, `t::text` alapu checksum **a CI-ben mindig elbukott**,
mikozben a localis gepen zold volt.)

**A geometria nem szamit:** a `waterway_corridor.geom` PostGIS es a
`text` helyettesito között kulonbozo alakban jelenik meg → **a GIS-t a
`postgis-privileges` CI-kapu es a DDL-ellenorzes igazolja**, nem ez a kapu.

**A rendezes bajt szerinti (`COLLATE "C"`):** a nyelvi collation
(`en_US.UTF-8`) mas sorrendben teszi a sorokat, mint a `C` → **a checksum a
collationtol fuggetlen** (a CI PostGIS image-e es a helyi gep collationje
kulonbozik).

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

# **A `NULL` markere a sor szovegben** (a PostgreSQL textben nem lehet NUL
# bjt, ezert a `\\x01` a unit separator) -> **a `concat_ws` NULL-t nem hagyna
# ki, ezert minden erteket ide kell csomagolni.**
_NULL_MARKER = "E'\\x01'"
# **A sorhatar** -> **a `concat_ws` belso elvalasztoja.**
_VALUE_SEPARATOR = "E'\\x1f'"


class ReferenceTable:
    """Egy referencia tabla tartalmi leképezése.

    **A `values` a hashbe kerulo oszlopok** (a szulo kulcs helyett a szulo
    **kodja**, a geometria helyett semmi) → **a `joins` a kodot hozza el**.
    """

    def __init__(self, name: str, values: tuple[str, ...], joins: tuple[str, ...] = ()):
        self.name = name
        self.values = values
        self.joins = joins


# **A referenciaadat tabellai** (a 02 §12 seed -> a migracio tolti be).
# **Az `audit_log` NINCS benne** -> **minden iras modositana.**
#
# **Az `operator`, az `operator_i18n`, a `content_text` es a
# `content_key` NINCS a baseline-ban** -> **a szerkeszto ezeket
# dinamikusan bontja (az uzemetletok, a forditasok, a tartalomkulcsok)**
# -> **a baseline a statikus referenci adat checkpointja** -> **a
# tesztek nem torelhetik meg.**
REFERENCE_TABLES = (
    ReferenceTable(
        "basin",
        ("t.code", "t.name_key", "w.code"),
        ("LEFT JOIN public.waterway w ON w.id = t.waterway_id",),
    ),
    ReferenceTable(
        "basin_i18n",
        ("b.code", "t.lang", "t.name"),
        ("LEFT JOIN public.basin b ON b.id = t.basin_id",),
    ),
    ReferenceTable(
        "cargo_type",
        ("t.code", "t.nst_code", "t.adn_code", "t.imdg_code", "t.is_bulk", "t.is_container"),
    ),
    ReferenceTable(
        "cargo_type_i18n",
        ("t.cargo_type_code", "t.lang", "t.name", "t.description"),
    ),
    ReferenceTable(
        "country",
        ("t.code", "t.name_local", "t.eu_member"),
    ),
    ReferenceTable(
        "data_source",
        (
            "t.code",
            "t.name",
            "t.provider",
            "t.license_type",
            "t.license_ref",
            "t.coverage_desc",
            "t.quality_tier",
            "t.is_primary",
            "t.active",
        ),
    ),
    ReferenceTable(
        "event_type",
        ("t.code", "t.name_key", "t.severity_default"),
    ),
    ReferenceTable(
        "language",
        ("t.code", "t.name_native", "t.name_en", "t.is_rtl"),
    ),
    ReferenceTable(
        "notice_type",
        ("t.code", "t.name_key", "t.severity_default"),
    ),
    ReferenceTable(
        "river_section",
        (
            "t.code",
            "t.km_from",
            "t.km_to",
            "t.country_code",
            "t.risk_level",
            "t.max_draft_m",
            "t.fairway_code",
            "w.code",
        ),
        ("LEFT JOIN public.waterway w ON w.id = t.waterway_id",),
    ),
    ReferenceTable(
        "river_section_i18n",
        ("r.code", "t.lang", "t.name", "t.description"),
        ("LEFT JOIN public.river_section r ON r.id = t.river_section_id",),
    ),
    ReferenceTable(
        "vessel_category",
        ("t.code", "t.sort_order"),
    ),
    ReferenceTable(
        "vessel_category_i18n",
        ("t.category_code", "t.lang", "t.name", "t.description"),
    ),
    ReferenceTable(
        "vessel_type",
        (
            "t.code",
            "t.un_code_28",
            "t.ais_type_code",
            "t.cargo_category",
            "t.is_self_propelled",
            "t.operating_area",
            "t.category_code",
        ),
    ),
    ReferenceTable(
        "vessel_type_i18n",
        ("t.vessel_type_code", "t.lang", "t.name", "t.description"),
    ),
    ReferenceTable(
        "waterway",
        ("t.code", "t.waterway_type", "t.length_km", "t.is_active"),
    ),
    ReferenceTable(
        "waterway_corridor",
        ("t.code", "t.buffer_m", "t.is_active", "w.code", "d.code"),
        (
            "LEFT JOIN public.waterway w ON w.id = t.waterway_id",
            "LEFT JOIN public.data_source d ON d.id = t.source_id",
        ),
    ),
    ReferenceTable(
        "waterway_i18n",
        ("w.code", "t.lang", "t.name", "t.description"),
        ("LEFT JOIN public.waterway w ON w.id = t.waterway_id",),
    ),
)


def _checksum_sql(table: ReferenceTable) -> str:
    """The row count and the content checksum of one reference table.

    **A `COLLATE "C"` a rendezesre kotelezo:** a nyelvi collation
    (`en_US.UTF-8`) mas sorrendben teszi a sorokat, mint a `C` -> **a
    checksum a collationtol fuggetlen** (a CI PostGIS image-e mas
    collationnel fut, mint a helyi gep).
    """
    values = ", ".join(f"coalesce(({value})::text, {_NULL_MARKER})" for value in table.values)
    joins = "\n            ".join(table.joins)
    return f"""
        SELECT count(*) AS rows,
               md5(coalesce(string_agg(row_text, E'\\n' ORDER BY row_text COLLATE "C"), ''))
        FROM (
            SELECT concat_ws({_VALUE_SEPARATOR}, {values}) AS row_text
            FROM public.{table.name} t
            {joins}
        ) s
    """


def collect_baseline(engine: sa.Engine) -> dict[str, dict[str, object]]:
    """Compute the row count and the content checksum of every reference table."""
    baseline: dict[str, dict[str, object]] = {}
    with engine.connect() as conn:
        for table in REFERENCE_TABLES:
            rows, checksum = conn.execute(sa.text(_checksum_sql(table))).one()
            baseline[table.name] = {"rows": int(rows), "checksum": checksum}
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
