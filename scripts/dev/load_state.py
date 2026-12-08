#!/usr/bin/env python3
"""A hajok LEGUTOLSÓ állapotának betöltése a CSV-ből a PostgreSQL-be.

**A `0036` migráció után a `position` előzménytábla nem létezik** ->
**a katalógusnak a hajók legutolsó pozíciója kell** -> **a vevő (az
AIS-catcher) ezt már előállítja** az `ais_state` táblában -> **a napi
lehúzás a CSV exportját küldi** -> **ez a betöltő dolgozza fel**.

**A CSVs a termékmezőket adja** (nem a nyers NMEA-t) -> **nincs
dekódolás** -> **a betöltés másodpercek alatt kész**.

**A MIT CSINÁL:**
1. **a hajóvéglegesítés** (a `vessel` + `vessel_i18n` + `vessel_identifier`)
   — ugyanaz, mint a `load_measurement.py`-ben (a slug a névből, a MMSI
   a tartalék);
2. **a legutolsó pozíció** (a `vessel.last_*` mezők) — **a frissebb nyer**
   (a `WHERE vessel.last_position_ts < :ts` feltétel);
3. **a hajó statikus adatai** (a `vessel_data_origin`).

**A SEBESSÉG:** **a vevő a knotban adja** -> **a `1852/3600` arány**
(ugyanaz, mint a `0035` migrációban és a `load_measurement.py`-ben).

Hasznalat:
    uv run python scripts/dev/load_state.py --csv /path/to/state-YYYYMMDD-HHMM.csv
    uv run python scripts/dev/load_state.py --csv ... --source-code own-ais-budapest

A forráskódot csak a mérési fájl igazolt eredete alapján add meg.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import pathlib
import sys
from collections.abc import Mapping

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

# **a knot -> m/s arany** (a `0035` migrációval azonos) ->
# **a `load_measurement.py` is ugyanezt használja** -> **a két helyen
# azonos az átváltás.**
KNOTS_TO_MPS = 1852.0 / 3600.0

# **a nem hajó AIS-állomások** (a `99` lámpa, a `00` bázisállomás, a
# `111` SAR, a `970`/`972`/`974` vészjelző) -> **nem hajók** ->
# **nem kerülnek a `vessel` táblába** (a `load_measurement.py` mintája).
NON_VESSEL_MMSI_PREFIXES = ("00", "99", "111", "970", "972", "974")

# **a hajótípus nélküli hajók** (a `02` seed placeholderje)
UNKNOWN_TYPE = "ERI_8000"

# **a CSV oszlopnevei** (a vevő `ais_state` táblája) -> **a fejlécek
# alapján** (nem a sorrend alapján) -> **a vevő egy új oszlopa nem
# rontja el a betöltést**.
REQUIRED_COLUMNS = ("mmsi", "received_at")


def is_vessel_mmsi(mmsi: int) -> bool:
    """**A nem hajó AIS-állomások kizárása** (a `load_measurement.py` mintája)."""
    text = str(mmsi)
    # **a `98` NEM szerepel itt:** az a **segédeszköz a szülő hajóhoz**
    # (kikötői vontató, pilóta hajója) -> **az is hajó**.
    return not text.startswith(NON_VESSEL_MMSI_PREFIXES)


def parse_timestamp(value: str | None) -> dt.datetime | None:
    """A CSV időbélyegének parse-olása (a vevő formátumai).

    **A vevő a `received_at`-ot `"%Y/%m/%d %H:%M:%S"` formában írja** ->
    **a mérési idő UTC** (a `timezone` nélküli datetime UTC-t jelent).
    """
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    for fmt in (
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y/%m/%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S.%f",
    ):
        try:
            return dt.datetime.strptime(text, fmt).replace(tzinfo=dt.UTC)
        except ValueError:
            continue
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.UTC)
    return parsed.astimezone(dt.UTC)


def to_float(value: str | None) -> float | None:
    """A szöveges szám -> `float` (a hibás érték -> `None`)."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def to_int(value: str | None) -> int | None:
    """A szöveges egész -> `int` (a hibás érték -> `None`)."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        number = to_float(text)
        return int(number) if number is not None else None


def _slug_for(name: str | None, mmsi: int) -> str:
    """A hajó slug-je (a `load_measurement.py` mintája)."""
    from duna.domain.slug import generate_slug

    candidate = generate_slug(name if name else None, mmsi)
    if not candidate:
        candidate = generate_slug(None, mmsi)
    return candidate


def _sort_name(name: str | None) -> str:
    """A `sort_name` a normalizált alak (a `02` v1.12: az alkalmazás írja)."""
    from duna.domain.text import normalize_search_text

    return normalize_search_text(name) if name else ""


def _load_vessel_type_codes(plan: pathlib.Path) -> dict[int, str]:
    """**a `shiptype` -> a magyar hajótípus-nev** (a `02` seedből).

    **Ugyanaz a logika**, mint a `make_type_case.py` `parse_seed`
    függvényében -> **a DB és a riport mindig egyezik**.
    """
    import re

    text = plan.read_text(encoding="utf-8")
    i = text.find("INSERT INTO vessel_type")
    j = text.find(";", i)
    if i == -1 or j == -1:
        raise SystemExit(f"HIBA: a vessel_type seed nem található a {plan}-ben")
    codes: dict[int, str] = {}
    for row in re.findall(r"\(\s*'([^']+)'\s*,\s*(\d+)\s*,", text[i:j]):
        codes[int(row[1])] = row[0]
    if not codes:
        raise SystemExit(f"HIBA: a vessel_type seed üres a {plan}-ben")
    return codes


def _shiptype_to_code(shiptype: int | None, type_by_ais_code: Mapping[int, str]) -> str:
    """**a vevő `shiptype` -> a `vessel_type.code`** (a `02` seed mappingje).

    **A hajótípus nélküli hajók az ismeretlen típust kapják** ->
    **a `02` seedben van egy `unknown`/8000 típus**.
    """
    if shiptype is None:
        return UNKNOWN_TYPE
    return type_by_ais_code.get(int(shiptype), UNKNOWN_TYPE)


def load_state(
    csv_path: pathlib.Path,
    database_url: str,
    *,
    source_code: str | None = None,
) -> int:
    """A CSV beolvasása és a `vessel` tábla frissítése.

    **A visszatérés:** a **frissített hajók száma**.
    """
    sys.path.insert(0, str(REPO_ROOT / "apps" / "api" / "src"))
    import sqlalchemy as sa

    plan = REPO_ROOT / "db" / "ddl" / "schema-source.md"
    type_by_ais_code = _load_vessel_type_codes(plan)

    engine = sa.create_engine(
        database_url.replace("+asyncpg", "+psycopg"), poolclass=sa.pool.NullPool
    )
    updated = 0
    try:
        with csv_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                raise SystemExit(
                    f"HIBA: a CSV fejléceiből hiányzik: {', '.join(missing)} "
                    f"(a meglévők: {', '.join(reader.fieldnames or [])})"
                )
            rows = list(reader)

        with engine.begin() as conn:
            # **A `last_geom` oszlop tipusa** -> **`geometry` (PostGIS
            # mellett) vagy `text` (PostGIS nelkul)** -> **a pont beiras
            # modja** -> **Egy lekérdezés a betoltes elejen** (nem
            # hajonkent).
            geom_type = conn.scalar(
                sa.text(
                    """
                    SELECT udt_name FROM information_schema.columns
                     WHERE table_schema = 'public' AND table_name = 'vessel'
                       AND column_name = 'last_geom'
                    """
                )
            )
            geom_is_geometry = geom_type == "geometry"

            source_id = None
            if source_code is not None:
                source_id = conn.scalar(
                    sa.text("SELECT id FROM data_source WHERE code = :code AND active"),
                    {"code": source_code},
                )
                if source_id is None:
                    raise SystemExit(f"HIBA: az ismeretlen vagy inaktív adatforrás: {source_code}")

            for row in rows:
                mmsi = to_int(row.get("mmsi"))
                if mmsi is None or not is_vessel_mmsi(mmsi):
                    continue
                observed_at = parse_timestamp(row.get("received_at"))
                if observed_at is None:
                    # **a hibás időbélyeg nem buktatja el a betöltést** ->
                    # **a sor kimarad** (a `load_measurement.py` elve).
                    continue

                name = (row.get("shipname") or "").strip() or None
                callsign = (row.get("callsign") or "").strip() or None
                # **AZ IMO NEM A CSV-BŐL JÖN** -> **a vevő
                # `ais_state.imo` mezője SZÁM**, és a 9 jegyű érték az
                # MMSI utolsó 9 számjegye (NEM a valódi IMO) -> **a
                # `vessel.imo` (`char(7)`) oszlopba nem fér** ->
                # **csak a pontosan 7 számjegyű érték fogadható el**
                # -> **a valódi IMO a `load_measurement.py`-ből jön**
                # (a NMEA dekódolásból, a heti teljes betöltéskor).
                imo = (row.get("imo") or "").strip() or None
                if imo is not None and not (imo.isdigit() and len(imo) == 7):
                    imo = None
                type_code = _shiptype_to_code(to_int(row.get("shiptype")), type_by_ais_code)

                # --- a hajóvéglegesítés ---
                vessel_id = conn.scalar(
                    sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi}
                )
                if vessel_id is None:
                    slug = _slug_for(name, mmsi)
                    vessel_id = conn.scalar(
                        sa.text(
                            """
                            INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code,
                                                operating_area, flag_country_code, status,
                                                verification_level)
                            VALUES (:mmsi, :slug, :sort_name, :type_code, 'duna',
                                    NULL, 'active', 'ais_partial')
                            ON CONFLICT DO NOTHING
                            RETURNING id
                            """
                        ),
                        {
                            "mmsi": mmsi,
                            "slug": slug,
                            "sort_name": _sort_name(name),
                            "type_code": type_code,
                        },
                    )
                    if vessel_id is None:
                        # **a slug-ütközés** -> **a `slug-mmsi` toldalék**
                        vessel_id = conn.scalar(
                            sa.text(
                                """
                                INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code,
                                                    operating_area, flag_country_code, status,
                                                    verification_level)
                                VALUES (:mmsi, :slug, :sort_name, :type_code, 'duna',
                                        NULL, 'active', 'ais_partial')
                                ON CONFLICT DO NOTHING
                                RETURNING id
                                """
                            ),
                            {
                                "mmsi": mmsi,
                                "slug": f"{slug}-{mmsi}",
                                "sort_name": _sort_name(name),
                                "type_code": type_code,
                            },
                        )
                    if vessel_id is None:
                        raise SystemExit(
                            f"HIBA: nem sikerült egyedi slug-et létrehozni az MMSI "
                            f"{mmsi}-hez (a név: {name!r})"
                        )
                    # **a MMSI azonosító** (a `load_measurement.py` mintája)
                    conn.execute(
                        sa.text(
                            """
                            INSERT INTO vessel_identifier
                                (vessel_id, identifier_type, value, is_primary, origin, source_id)
                            VALUES (:id, 'mmsi', :value, true, 'ais', :source_id)
                            ON CONFLICT DO NOTHING
                            """
                        ),
                        {"id": int(vessel_id), "value": str(mmsi), "source_id": source_id},
                    )
                else:
                    # **a hajótípus később kiderülhet** -> **a helyőrzőt
                    # frissítjük** (a `load_measurement.py` mintája)
                    conn.execute(
                        sa.text(
                            """
                            UPDATE vessel SET vessel_type_code = :type_code
                            WHERE id = :id AND vessel_type_code = :unknown
                            """
                        ),
                        {
                            "id": int(vessel_id),
                            "type_code": type_code,
                            "unknown": UNKNOWN_TYPE,
                        },
                    )

                vessel_id = int(vessel_id)

                # --- a név és a hívójel ---
                if name:
                    conn.execute(
                        sa.text(
                            """
                            INSERT INTO vessel_i18n (vessel_id, lang, name, description)
                            VALUES (:id, 'hu', :name, NULL)
                            ON CONFLICT DO NOTHING
                            """
                        ),
                        {"id": vessel_id, "name": name},
                    )
                if callsign:
                    conn.execute(
                        sa.text(
                            """
                            INSERT INTO vessel_identifier
                                (vessel_id, identifier_type, value, is_primary, origin, source_id)
                            VALUES (:id, 'callsign', :value, false, 'ais', :source_id)
                            ON CONFLICT DO NOTHING
                            """
                        ),
                        {"id": vessel_id, "value": callsign, "source_id": source_id},
                    )
                    # **A LAPOS `vessel.callsign` OSZLOPOT A TRIGGER TOLTI**
                    # (a `trg_vessel_sync_identifiers` AFTER trigger ->
                    # **a `sync_vessel_identifiers` a legutolobi aktiv
                    # hivojelet irja a lapos oszlopba**) -> **a loadernek
                    # NEM KELL a lapos oszlopot kezelnie** -> **a DB
                    # garantalja a konzisztenciat** -> **a hivojelre
                    # kereses es a hajoadatlap azonositoja is helyes**.
                if imo:
                    # **az IMO az azonosítók között** (a
                    # `vessel_verification` nézet `ais_identified` ága a
                    # ENI/IMO alapján dönt) -> **a `load_measurement.py`
                    # mintája**.
                    conn.execute(
                        sa.text(
                            """
                            INSERT INTO vessel_identifier
                                (vessel_id, identifier_type, value, is_primary, origin, source_id)
                            VALUES (:id, 'imo', :value, true, 'ais', :source_id)
                            ON CONFLICT DO NOTHING
                            """
                        ),
                        {"id": vessel_id, "value": imo, "source_id": source_id},
                    )
                    # **A LAPOS `vessel.imo` OSZLOPOT A TRIGGER TOLTI**
                    # (az IMO `is_primary=true`) -> **a loadernek nem
                    # kell a lapos oszlopot kezelnie**.

                # --- a legutolsó pozíció ---
                # **a vevő a knotban adja a sebességet** -> **m/s-re
                # konvertáljuk** (a `0035` aránya).
                speed_knots = to_float(row.get("speed"))
                sog_mps = None
                if speed_knots is not None and speed_knots >= 0:
                    sog_mps = round(speed_knots * KNOTS_TO_MPS, 2)
                    # **a fizikai határ** (a `position` CHECK-je) -> **a
                    # hibás érték nem kerül be**.
                    if sog_mps > 60:
                        sog_mps = None

                lat = to_float(row.get("lat"))
                lon = to_float(row.get("lon"))
                lat_e7 = None
                lon_e7 = None
                if lat is not None and -90.0 <= lat <= 90.0:
                    lat_e7 = round(lat * 10_000_000)
                if lon is not None and -180.0 <= lon <= 180.0:
                    lon_e7 = round(lon * 10_000_000)

                geom_wkt = (
                    None
                    if lat_e7 is None or lon_e7 is None
                    else f"POINT({lon_e7 / 10_000_000:.7f} {lat_e7 / 10_000_000:.7f})"
                )

                cog = to_float(row.get("course"))
                cog_deg = cog if cog is not None and 0.0 <= cog < 360.0 else None
                heading = to_float(row.get("heading"))
                heading_deg = heading if heading is not None and 0.0 <= heading < 360.0 else None

                # **A FRISSEBB NYER** -> **a régebbi megfigyelés nem
                # írja felül az újat** -> **a multi-node átfedés nem
                # veszít adatot**.
                conn.execute(
                    sa.text(
                        """
                        UPDATE vessel
                           SET last_position_ts = :ts,
                               last_lat_e7 = :lat_e7,
                               last_lon_e7 = :lon_e7,
                               last_sog_mps = :sog_mps,
                               last_cog_deg = :cog_deg,
                               last_heading_deg = :heading_deg,
                               -- **A pont NEM itt keszul el** -> **a
                               -- `CASE` agai tipusai (`text` vs
                               -- `geometry`) nem egyeztethetok** ->
                               -- **kulon `UPDATE` kell** ->
                               -- **a `pg_typeof` alapjan dont a
                               -- ketto kozott** (latsd a kovetkezo
                               -- blokkot).
                               last_ais_received_at = GREATEST(
                                   last_ais_received_at, :ts)
                         WHERE id = :id
                           AND (last_position_ts IS NULL OR last_position_ts < :ts)
                        """
                    ),
                    {
                        "id": vessel_id,
                        "ts": observed_at,
                        "lat_e7": lat_e7,
                        "lon_e7": lon_e7,
                        "sog_mps": sog_mps,
                        "cog_deg": cog_deg,
                        "heading_deg": heading_deg,
                        # **a pont WKT szövegen** -> **a `geometry` oszlop
                        # a `ST_GeomFromText`-tel, a `text` oszlop a nyers
                        # WKT-t kapja**
                    },
                )

                # **A PONT KÜLÖN UPDATE-BEN** -> **a `CASE` ágai
                # (`text` vs `geometry`) nem egyeztethetők** ->
                # **a `pg_typeof` alapján dönt a kettő között**:
                # - a `geometry` oszlop (PostGIS mellett) ->
                #   `ST_GeomFromText(:wkt, 4326)`;
                # - a `text` oszlop (PostGIS nélkül) -> a nyers WKT.
                if geom_wkt is not None:
                    # **a `geometry` oszlop a `ST_GeomFromText`-tel, a
                    # `text` oszlop a nyers WKT-t kapja**
                    geom_sql = "ST_GeomFromText(:wkt, 4326)" if geom_is_geometry else ":wkt"
                    conn.execute(
                        sa.text(
                            f"""
                            UPDATE vessel SET last_geom = {geom_sql}
                             WHERE id = :id
                               AND (last_position_ts IS NULL
                                    OR last_position_ts <= :ts)
                            """
                        ),
                        {"id": vessel_id, "wkt": geom_wkt, "ts": observed_at},
                    )
                updated += 1

            # **A `job_run` bejegyezes** -> **a watchdog A10 ellenőrzi**
            # ("24 óra alatt nem futott egyetlen job_run sem") ->
            # **a napi betoltes a rendszer egyetlen rendszeres munkaja**
            # -> **a futasa itt rogzul** (a `rows_in` a feldolgozott
            # hajok szama, a `rows_out` a frissitett poziciok).
            #
            # **A `job_name` a betoltes neve** -> **a watchdog a
            # `failed`/`partial` statuszt figyeli** -> **a sikeres futas
            # `success`**.
            conn.execute(
                sa.text(
                    """
                    INSERT INTO job_run (job_name, started_at, ended_at, status,
                                         rows_in, rows_out)
                    VALUES ('load_state', now(), now(), 'success', :rows_in, :rows_out)
                    """
                ),
                {"rows_in": len(rows), "rows_out": updated},
            )

        return updated
    finally:
        engine.dispose()


def main() -> int:
    """A betöltő."""
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--csv",
        type=pathlib.Path,
        help=(
            "a hajóállapot CSV (a default: a legutóbbi a /opt/data/martin/work/ais-data/ mappában)"
        ),
    )
    ap.add_argument("--source-code", help="a mérési adat igazolt, aktív data_source kódja")
    args = ap.parse_args()

    csv_path = args.csv
    if csv_path is None:
        candidates = sorted(
            pathlib.Path("/opt/data/martin/work/ais-data").glob("state-*.csv"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            print(
                "HIBA: nincs hajóállapot CSV a /opt/data/martin/work/ais-data/ mappában",
                file=sys.stderr,
            )
            return 2
        csv_path = candidates[0]

    if not csv_path.exists():
        print(f"HIBA: a hajóállapot CSV nem létezik: {csv_path}", file=sys.stderr)
        return 2

    import os

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("HIBA: a DATABASE_URL nincs beállítva", file=sys.stderr)
        return 2

    print(f"a hajóállapot: {csv_path}")
    if args.source_code is None:
        print(
            "FIGYELMEZTETÉS: a mérési forrás nincs megadva; az eredet ismeretlen",
            file=sys.stderr,
        )
    updated = load_state(csv_path, url, source_code=args.source_code)
    print(f"a frissített hajók: {updated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
