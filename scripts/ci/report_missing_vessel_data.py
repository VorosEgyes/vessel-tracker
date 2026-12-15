#!/usr/bin/env python3
"""A hajónkénti hiányzó adatok listája (a CSV a bevitelhez).

**A CEL:** a `vessel-tracker` minden hajója teljes legyen → **a CSV
megmondja, hogy konkrétan MELYIK hajóhoz MELYIK adat hiányzik**, és
**honnan szerezhető be**.

**A NORMALIZALT OSZLOPOK:**
- `vessel_id` — a DB belső kulcsa
- `mmsi` — a hajó azonosítója (a kereső kulcsa)
- `name` — a megjelenített név (a `vessel_i18n`-ből, különben a
  `sort_name`, különben a `MMSI xxxxx` fallback)
- `vessel_type_code` / `vessel_type_name` — a jelenlegi hajótípus
- `operating_area` — a terület
- `last_ais_received_at` — az utolsó AIS-érkezés (a frissesség)
- `missing_count` — hány mező hiányzik
- `missing_fields` — a hiányzó mezők vesszővel
- `priority` — a priorizás (a „minden" a név, az azonosítók és a
  méretek miatt kell; a többi a teljesség kedvéért)

**A FORRAS OSZLOPOK** (`source_hint_<mező>`) → **hol szerezhető be
az adat**:
- a `name` → az AIS `shipname` (a saját vevőnk), a hajós nyilvántartás,
  az üzemeltető
- az `eni` → a belvízi hajós nyilvántartás (a hazai ENI)
- a `callsign` → az AIS `callsign` mező (a saját vevőnk), a rádióengedély
- az `imo` → az IMO-szám a hajótesttől vagy az üzemeltetőtől
- a `vessel_type_code` → az AIS `ship_type` (a saját vevőnk), a hajós
  nyilvántartás
- a `flag_country_code` → a hajós nyilvántartás
- az `operator_id` → az AIS `callsign` prefix / a hajós nyilvántartás /
  a hajótest
- a `home_port_id` → a hajós nyilvántartás (a be- és kirakodási hely)
- a méretek (`length_m`, `beam_m`, `draught_max_m`) → a AIS `5` üzenet
  méretei (a saját vevőnk) + a hajótest
- a `gross_tonnage` / `deadweight_t` → a hajótest (a hajós nyilvántartás)
- a `passenger_capacity` → a hajós nyilvántartás (a személyszállító
  engedély)
- a `build_year` → a hajótest (a hajós nyilvántartás)
- a `teu` → a hajótest
- a `power_kw` → a hajótest (a motor adatai)
- a `photo` → a fénykép (a szerkesztőn keresztül, a forrással és a
  felhasználási joggal)
- a `cert` → az engedély (a hatóság)
- az `ownership` → az üzemeltető (a tulajdonosi kör)
- az `alias` → a korábbi nevek (a hajós nyilvántartás)
- a `schedule` → a menetrend (a hajós nyilvántartás)

**A HASZNALAT:**
    DATABASE_URL=... python scripts/ci/report_missing_vessel_data.py --output missing.csv

**A FORRAS-OSZLOPOK** a `SOURCE_HINTS` dictbol jonnek → **egy helyen
módosítható** (a dokumentáció is ezt használja).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

import sqlalchemy as sa

# **A MEZOK FORRASA** (a mezőnév → a hol szerezhető be)
SOURCE_HINTS: dict[str, str] = {
    "name": "AIS shipname (sajat AIS-vevo) / hajos nyilvantartas / uzemetelteto",
    "eni": "belvizi hajos nyilvantartas (ENI) / uzemetelteto",
    "callsign": "AIS callsign (sajat AIS-vevo) / radioengedly",
    "imo": "IMO-szam a hajotestnel / uzemetelteto",
    "vessel_type_code": "AIS ship_type (sajat AIS-vevo) / hajos nyilvantartas",
    "flag_country_code": "hajos nyilvantartas / uzemetelteto",
    "operator_id": "AIS callsign prefix / hajos nyilvantartas / hajotest",
    "home_port_id": "hajos nyilvantartas (be- es kirakodasi hely)",
    "length_m": "AIS 5. uzenet hossz (sajat AIS-vevo) / hajotest",
    "beam_m": "AIS 5. uzenet szelesseg (sajat AIS-vevo) / hajotest",
    "draught_max_m": "AIS 5. uzenet merules + draught reference / hajotest",
    "gross_tonnage": "hajotest (brutto urtartalom) / hajos nyilvantartas",
    "deadweight_t": "hajotest (hordkepesség) / hajos nyilvantartas",
    "passenger_capacity": "hajos nyilvantartas / szemelyszallito engedely",
    "build_year": "hajotest (epitesi ev) / hajos nyilvantartas",
    "teu": "hajotest (kontenerkapacitas)",
    "power_kw": "hajotest (motor teljesitmene)",
    "photo": "fenykep (a szerkeszton at, forrassal es felhasznalasi joggal)",
    "cert": "engedely (a hatosag) / uzemetelteto",
    "ownership": "uzemetelteto (a tulajdonosi kor)",
    "alias": "korabbi nevek (a hajos nyilvantartas)",
    "schedule": "menetrend (a hajos nyilvantartas)",
}

# **A MEZOK SULYA** (a priorizashoz) → **a "minden" elso a
# megjelenites miatt kell**, a "teljesség" masodik.
FIELD_PRIORITY: dict[str, int] = {
    "name": 1,
    "vessel_type_code": 1,
    "length_m": 1,
    "beam_m": 1,
    "draught_max_m": 1,
    "callsign": 1,
    "eni": 2,
    "flag_country_code": 2,
    "operator_id": 2,
    "home_port_id": 2,
    "imo": 3,
    "gross_tonnage": 3,
    "deadweight_t": 3,
    "passenger_capacity": 3,
    "build_year": 3,
    "teu": 3,
    "power_kw": 3,
    "photo": 3,
    "cert": 3,
    "ownership": 4,
    "alias": 4,
    "schedule": 4,
}

MISSING_SQL = sa.text(
    """
    WITH vessel_base AS (
        SELECT v.id AS vessel_id, v.mmsi, v.eni, v.sort_name, v.vessel_type_code,
               v.operating_area, v.flag_country_code, v.operator_id, v.home_port_id,
               v.length_m, v.beam_m, v.draught_max_m, v.gross_tonnage, v.deadweight_t,
               v.passenger_capacity, v.build_year, v.teu, v.power_kw,
               v.last_ais_received_at,
               (SELECT i.name FROM vessel_i18n i
                 WHERE i.vessel_id = v.id AND btrim(i.name) <> ''
                 ORDER BY CASE i.lang WHEN 'hu' THEN 0 ELSE 1 END, i.lang LIMIT 1) AS name_hu,
               (SELECT count(*) FROM vessel_identifier vi
                 WHERE vi.vessel_id = v.id AND vi.identifier_type = 'callsign'
                   AND vi.valid_to IS NULL) AS has_callsign,
               (SELECT count(*) FROM vessel_identifier vi
                 WHERE vi.vessel_id = v.id AND vi.identifier_type = 'imo'
                   AND vi.valid_to IS NULL) AS has_imo,
               (SELECT count(*) FROM vessel_photo p WHERE p.vessel_id = v.id) AS has_photo,
               (SELECT count(*) FROM vessel_cert c WHERE c.vessel_id = v.id) AS has_cert,
               (SELECT count(*) FROM vessel_ownership o WHERE o.vessel_id = v.id) AS has_owner,
               (SELECT count(*) FROM vessel_alias a WHERE a.vessel_id = v.id) AS has_alias,
               (SELECT count(*) FROM vessel_schedule s WHERE s.vessel_id = v.id) AS has_schedule
          FROM vessel v
    ),
    fields AS (
        SELECT v.*,
               array_remove(ARRAY[
                   CASE WHEN v.name_hu IS NULL THEN 'name' END,
                   CASE WHEN v.eni IS NULL OR btrim(v.eni) = '' THEN 'eni' END,
                   CASE WHEN v.has_callsign = 0 THEN 'callsign' END,
                   CASE WHEN v.has_imo = 0 THEN 'imo' END,
                   CASE WHEN v.vessel_type_code = 'ERI_8000' THEN 'vessel_type_code' END,
                   CASE WHEN v.flag_country_code IS NULL THEN 'flag_country_code' END,
                   CASE WHEN v.operator_id IS NULL THEN 'operator_id' END,
                   CASE WHEN v.home_port_id IS NULL THEN 'home_port_id' END,
                   CASE WHEN v.length_m IS NULL THEN 'length_m' END,
                   CASE WHEN v.beam_m IS NULL THEN 'beam_m' END,
                   CASE WHEN v.draught_max_m IS NULL THEN 'draught_max_m' END,
                   CASE WHEN v.gross_tonnage IS NULL THEN 'gross_tonnage' END,
                   CASE WHEN v.deadweight_t IS NULL THEN 'deadweight_t' END,
                   CASE WHEN v.passenger_capacity IS NULL THEN 'passenger_capacity' END,
                   CASE WHEN v.build_year IS NULL THEN 'build_year' END,
                   CASE WHEN v.teu IS NULL THEN 'teu' END,
                   CASE WHEN v.power_kw IS NULL THEN 'power_kw' END,
                   CASE WHEN v.has_photo = 0 THEN 'photo' END,
                   CASE WHEN v.has_cert = 0 THEN 'cert' END,
                   CASE WHEN v.has_owner = 0 THEN 'ownership' END,
                   CASE WHEN v.has_alias = 0 THEN 'alias' END,
                   CASE WHEN v.has_schedule = 0 THEN 'schedule' END
               ], NULL) AS missing
          FROM vessel_base v
    )
    SELECT f.vessel_id,
           f.mmsi,
           coalesce(f.name_hu, f.sort_name, 'MMSI ' || f.mmsi) AS display_name,
           f.vessel_type_code,
           f.operating_area,
           f.last_ais_received_at,
           coalesce(array_length(f.missing, 1), 0) AS missing_count,
           coalesce(array_to_string(f.missing, ','), '') AS missing_fields
      FROM fields f
     WHERE coalesce(array_length(f.missing, 1), 0) > 0
     ORDER BY f.vessel_id
    """
)

TYPE_NAMES_SQL = sa.text(
    """
    SELECT t.code, i.name
      FROM vessel_type t
      LEFT JOIN vessel_type_i18n i
        ON i.vessel_type_code = t.code AND i.lang = :lang
     ORDER BY t.code
    """
)


def priority_of(missing: list[str]) -> int:
    """A hajonkenti prioritas → **a legfontosabb hianyo sulya**."""
    if not missing:
        return 0
    return min(FIELD_PRIORITY.get(field, 5) for field in missing)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="A hajonkenti hianyo adatok listaja (CSV a bevitelhez)."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("missing_vessel_data.csv"),
        help="a CSV kimenet (alap: missing_vessel_data.csv)",
    )
    parser.add_argument(
        "--lang",
        default="hu",
        help="a hajotipus-nevek nyelve (alap: hu)",
    )
    args = parser.parse_args()

    # **A riport a teljes adatbazist latja** (a `vessel_schedule`,
    # a `vessel_cert` stb. a `public_api` szerep NEM latja) ->
    # **a `MIGRATION_DATABASE_URL` (a superuser) az elsodleges** ->
    # **a `DATABASE_URL` csak a visszaeses**.
    # **A `DATABASE_URL` asyncpg-t hasonlal**
    # (`postgresql+asyncpg://`) -> **a szinkron `create_engine` nem tud
    # asyncpg-vel** -> **a psycopg3-ra valtas** (a `psycopg` a projekt
    # fuggosege).
    database_url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not database_url:
        print("MIGRATION_DATABASE_URL (or DATABASE_URL) is required", file=sys.stderr)
        return 2
    if "+asyncpg" in database_url:
        database_url = database_url.replace("+asyncpg", "+psycopg")

    engine = sa.create_engine(database_url)
    with engine.connect() as conn:
        rows = conn.execute(MISSING_SQL).mappings().all()
        type_names = dict(conn.execute(TYPE_NAMES_SQL, {"lang": args.lang}))

    fieldnames = [
        "vessel_id",
        "mmsi",
        "name",
        "vessel_type_code",
        "vessel_type_name",
        "operating_area",
        "last_ais_received_at",
        "missing_count",
        "priority",
        "missing_fields",
    ]
    fieldnames += [f"source_hint_{field}" for field in SOURCE_HINTS]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            missing = [field for field in row["missing_fields"].split(",") if field]
            record = {
                "vessel_id": row["vessel_id"],
                "mmsi": row["mmsi"],
                "name": row["display_name"],
                "vessel_type_code": row["vessel_type_code"],
                "vessel_type_name": type_names.get(row["vessel_type_code"], ""),
                "operating_area": row["operating_area"],
                "last_ais_received_at": row["last_ais_received_at"],
                "missing_count": row["missing_count"],
                "priority": priority_of(missing),
                "missing_fields": ",".join(missing),
            }
            for field in SOURCE_HINTS:
                record[f"source_hint_{field}"] = SOURCE_HINTS[field] if field in missing else ""
            writer.writerow(record)

    print(f"{args.output}: {len(rows)} hajo (a hianyozo mezokkel)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
