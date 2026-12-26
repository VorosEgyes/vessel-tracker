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
3. **a hajó statikus adatai** (a `vessel_data_origin`) — a CSV-ből
   kinyerhető nyers AIS-mezők `ais.5.*` néven (a `load_measurement.py`
   mintája), **a frissebb nyer** (`WHERE EXCLUDED.observed_at > ...`).

> **A kanonikus `vessel.length_m` / `beam_m` CSAK a még üres oszlopot
> tölti** (a `WHERE ... IS NULL`) -> **a meglévő értéket nem írja felül**
> (a szerkesztői javítás és a CSV import elsőbbséget kap); a nyers AIS
> érték az eredettáblába is kerül (a heti betöltővel azonosan).
> **A KANONIKUS MÉRET EREDETE IS RÖGZÜL** (a `vessel_data_origin`
> `length_m` / `beam_m` sora) -> **a hajóadatlap „Műszaki adatok"
> blokkja megmondja, honnan van az érték** -> **csak akkor íródik,
> amikor a betöltő tényleg kitölti az üres oszlopot** (a `RETURNING`
> alapján) -> **a szerkesztő döntése (a már létező eredet-sor) nem
> íródik felül és nem feltámad**.
> **A `draught` NEM kerül be** — a vevő `ais_state.draught` egysége a
> repóban nem igazolt (a heti dekóder méterben számol a nyers bitekből).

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

# **a vevő `ais_state`-táblájában maradt, torz MMSI-jű állapot-sorok** ->
# **nem valódi hajók** (ismert hajók adatai rossz MMSI alatt; a kanonikus
# rekord a helyes MMSI-n van) -> **a napi betöltő ne hozzon létre belőlük
# új hajót** (a 2026-12-19-i takarítás után 2026-12-20-án újra létrejöttek;
# a 2026-12-23-i takarítás után a listát a napi futásokból előkerült
# tükörrekordokkal bővítettük).
IGNORED_STATE_MMSI = frozenset(
    {
        238876317,  # IP torz név (hívójel nélkül)
        242872904,  # BUDAPEST tükörrekord (kanonikus: 243070216)
        243042628,  # LUDWIG tükörrekord (kanonikus: 243042629)
        243048814,  # GONDOLA tükörrekord (kanonikus: 243042670)
        243058774,  # BOGDANY tükörrekord (kanonikus: 243070204)
        243064993,  # MILLENNIUM 2 tükörrekord (kanonikus: 243070123)
        243069981,  # HALASZBASTYAE torz név (kanonikus HALASZBASTYA: 243070621)
        243070078,  # O9OR torz név
        243070832,  # HUNYADI tükörrekord (kanonikus: 243070821)
        243072220,  # VISEGRAD tükörrekord (kanonikus: 243072204)
        243124911,  # RENATE tükörrekord (kanonikus: 243042991)
        255625352,  # BAKONY tükörrekord (kanonikus: 243042440)
        255625438,  # TALTNC torz név
        444369105,  # PRIMUS tükörrekord (kanonikus: 243042513)
        645725240,  # VARHEGY tükörrekord (kanonikus: 243070514)
    }
)

# **a hajótípus nélküli hajók** (a `02` seed placeholderje)
UNKNOWN_TYPE = "ERI_8000"

# **a kanonikus méretoszlopok felső határa** (a `vessel` DDL:
# `length_m numeric(6,2)`, `beam_m numeric(5,2)`) -> **a vevő hibás
# adata nem buktatja el a betöltést** (a `numeric` túlcsordulás SQL-hiba
# lenne) -> **a határon túli érték kimarad**.
CANONICAL_DIMENSION_MAX = {"length_m": 9999.99, "beam_m": 999.99}

# **a CSV oszlopnevei** (a vevő `ais_state` táblája) -> **a fejlécek
# alapján** (nem a sorrend alapján) -> **a vevő egy új oszlopa nem
# rontja el a betöltést**.
REQUIRED_COLUMNS = ("mmsi", "received_at")


def is_vessel_mmsi(mmsi: int) -> bool:
    """**A nem hajó AIS-állomások kizárása** (a `load_measurement.py` mintája).

    **Csak a 9 jegyű, az ITU MID-táblában szereplő MID-del kezdődő MMSI
    lehet hajó** -> **a rövidebb érték** (pl. a `00`-val kezdődő
    bázisállomás számként elvesztett vezető nullája után) **és a nem
    kiosztott MID** (pl. `444`, `658`, `779`, `924`) **nem hoz létre
    hajót** (a torz nevet sugárzó készülékek, pl. `JWKGIA FEL/3CEGNE`).
    """
    from duna.domain.mmsi import mmsi_country_code

    if not 100_000_000 <= mmsi <= 999_999_999:
        return False
    # **a `98` NEM szerepel itt:** az a **segédeszköz a szülő hajóhoz**
    # (kikötői vontató, pilóta hajója) -> **az is hajó**.
    if str(mmsi).startswith(NON_VESSEL_MMSI_PREFIXES):
        return False
    return mmsi_country_code(mmsi) is not None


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


def _ais_dimensions(row: Mapping[str, str]) -> dict[str, float]:
    """**A hajótest méretei a CSV-ből** (a kanonikus oszlopokhoz).

    **A hossz a `to_bow` + a `to_stern`, a szélesség a `to_port` + a
    `to_starboard`** (a heti dekóder `length_m`/`beam_m` tulajdonságával
    azonosan) -> **0 összegnél nincs érték** (a hiányzó méret nem 0).
    """
    to_bow = to_int(row.get("to_bow"))
    to_stern = to_int(row.get("to_stern"))
    to_port = to_int(row.get("to_port"))
    to_starboard = to_int(row.get("to_starboard"))
    dimensions: dict[str, float] = {}
    if to_bow is not None and to_stern is not None and to_bow + to_stern > 0:
        dimensions["length_m"] = float(to_bow + to_stern)
    if to_port is not None and to_starboard is not None and to_port + to_starboard > 0:
        dimensions["beam_m"] = float(to_port + to_starboard)
    return dimensions


def _ais_static_origins(row: Mapping[str, str]) -> dict[str, str]:
    """**A CSV statikus AIS-mezői -> a `vessel_data_origin` mezőnevek.**

    **A nevek a `load_measurement.py` 5-ös üzenet ágával egyeznek** (a
    hajóadatlap „Nyers AIS-mérések" blokkja ezekre a kulcsokra számít) ->
    **a két betöltő ugyanazt a nyers megfigyelést írja**, a frissebb nyer.

    **Amit NEM ír:**
    - az `ais.5.imo`-t — a vevő `ais_state.imo` mezője nem a valódi IMO
      (a 9 jegyű érték az MMSI utolsó 9 számjegye); a valódi IMO a heti
      betöltőből jön;
    - az `ais.5.draught_m`-et — a vevő `ais_state.draught` egysége a
      repóban nem igazolt (a heti dekóder a nyers bitekből métert számol);
    - az ETA mezőket — a CSV-ben nincsenek.

    **A méretek:** a `to_bow`/`to_stern`/`to_port`/`to_starboard` egész
    méter (a `report_vessels.sh` is így összegzi) -> **a hossz és a
    szélesség a `_ais_dimensions` számítása** (a dekóder
    `length_m`/`beam_m` tulajdonságával azonosan, 0 összegnél nincs érték).
    """
    from duna.domain.text import is_valid_ais_name

    values: dict[str, str] = {}
    name = (row.get("shipname") or "").strip()
    if name and is_valid_ais_name(name):
        values["ais.5.name"] = name
    callsign = (row.get("callsign") or "").strip()
    if callsign:
        values["ais.5.callsign"] = callsign
    shiptype = to_int(row.get("shiptype"))
    if shiptype is not None:
        values["ais.5.ship_type"] = str(shiptype)
    to_bow = to_int(row.get("to_bow"))
    to_stern = to_int(row.get("to_stern"))
    to_port = to_int(row.get("to_port"))
    to_starboard = to_int(row.get("to_starboard"))
    for field, value in (
        ("ais.5.to_bow_m", to_bow),
        ("ais.5.to_stern_m", to_stern),
        ("ais.5.to_port_m", to_port),
        ("ais.5.to_starboard_m", to_starboard),
    ):
        if value is not None:
            values[field] = str(value)
    for column, value in _ais_dimensions(row).items():
        values[f"ais.5.{column}"] = str(value)
    destination = (row.get("destination") or "").strip()
    if destination:
        values["ais.5.destination"] = destination
    return values


def _flush_origins(conn, records: list[dict[str, object]]) -> int:
    """**A felhalmozott AIS-megfigyelések a `vessel_data_origin`-ba.**

    **A `load_measurement.py` `_flush_pending_origins` mintája** (azonos
    `ON CONFLICT` és `WHERE EXCLUDED.observed_at > ...` feltétel) ->
    **a frissebb megfigyelés nyer**, a régebbi nem írja felül.
    """
    import sqlalchemy as sa

    if not records:
        return 0
    for index in range(0, len(records), 1000):
        conn.execute(
            sa.text("""
                INSERT INTO vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, source_id, observed_at)
                VALUES (:id, :field, 'ais', :value, :source_id, :observed_at)
                ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                    source_id = EXCLUDED.source_id, observed_at = EXCLUDED.observed_at
                WHERE EXCLUDED.observed_at > vessel_data_origin.observed_at
            """),
            records[index : index + 1000],
        )
    return len(records)


def _record_dimensions(
    records: dict[tuple[int, str], dict[str, object]],
    *,
    vessel_id: int,
    observed_at: dt.datetime,
    dimensions: Mapping[str, float],
) -> None:
    """**A kanonikus méretek gyűjtése** (a `vessel_id` + az oszlop a kulcs).

    **A frissebb megfigyelés nyer** (a `vessel_data_origin` mintája) ->
    **a határon túli érték kimarad** (a vevő hibás adata nem buktatja el
    a betöltést).
    """
    for column, value in dimensions.items():
        if not 0 < value <= CANONICAL_DIMENSION_MAX[column]:
            continue
        key = (vessel_id, column)
        existing = records.get(key)
        if existing is not None and existing["observed_at"] >= observed_at:
            continue
        records[key] = {
            "id": vessel_id,
            "column": column,
            "value": str(value),
            "observed_at": observed_at,
        }


def _flush_dimensions(
    conn, records: dict[tuple[int, str], dict[str, object]], *, source_id: int | None
) -> int:
    """**A kanonikus `vessel.length_m` / `beam_m` kitöltése ÉS az eredet
    rögzítése.**

    **1. A KANONIKUS OSZLOP** -> **CSAK a még üres** (a `WHERE ... IS
    NULL`) -> **a meglévő értéket semmi nem írja felül** (a szerkesztői
    javítás és a CSV import elsőbbséget kap) -> **az oszlop a
    `numeric(6,2)` / `numeric(5,2)` határáig tart**.

    **2. AZ EREDET-SOR** (a `vessel_data_origin` `length_m` / `beam_m`
    sora, `ais` eredettel) -> **a hajóadatlap „Műszaki adatok" blokkja
    megmondja, honnan van az érték** -> **az érték a DB oszlopának alakja**
    (a `::text` a `numeric` formáját adja).

    **A MINDEN más írási út EREDET-SORT ÍR** (a szerkesztő: `editorial`;
    a claim: `operator_claimed`; a CSV import: a saját eredete) ->
    **a `length_m` mezőnél az eredet-sor HIÁNYA egyértelmű jelzés: az
    értéket egy BETÖLTŐ töltötte ki** -> **ezért a betöltő a már
    kitöltött oszlop eredetét is felírhatja** (a `NOT EXISTS` miatt) ->
    **a korábbi betöltések után is helyes lesz az eredet** (a staging
    188 hajója a következő futáskor megkapja) -> **a szerkesztő
    döntése viszont megmarad** (a kikapcsolt vagy más eredetű sorhoz
    nem nyúlunk) -> **nincs örök konfliktus**.
    """
    import sqlalchemy as sa

    rows = list(records.values())
    records.clear()
    if not rows:
        return 0
    for column in ("length_m", "beam_m"):
        column_rows = [row for row in rows if row["column"] == column]
        for index in range(0, len(column_rows), 1000):
            batch = column_rows[index : index + 1000]
            conn.execute(
                sa.text(f"""
                    UPDATE vessel SET {column} = CAST(:value AS numeric)
                     WHERE id = :id AND {column} IS NULL
                """),
                batch,
            )
            conn.execute(
                sa.text(f"""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, value_snapshot,
                         source_id, observed_at)
                    SELECT v.id, :field, 'ais', v.{column}::text, :source_id,
                           :observed_at
                      FROM vessel v
                     WHERE v.id = :id AND v.{column} IS NOT NULL
                       AND NOT EXISTS (
                            SELECT 1 FROM vessel_data_origin o
                             WHERE o.vessel_id = v.id AND o.field_name = :field
                       )
                    ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                    DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                                  source_id = EXCLUDED.source_id,
                                  observed_at = EXCLUDED.observed_at
                    WHERE EXCLUDED.observed_at > vessel_data_origin.observed_at
                """),
                [
                    {
                        "id": row["id"],
                        "field": column,
                        "source_id": source_id,
                        "observed_at": row["observed_at"],
                    }
                    for row in batch
                ],
            )
    return len(rows)


def _update_receiver_heartbeat(conn, *, source_id: int | None, seen_at: dt.datetime | None) -> None:
    """**A vevő heartbeatja** (`ais_receiver_site.last_seen_at`).

    **A `last_seen_at` mezőt eddig semmi nem írta** -> **a watchdog A3
    ellenőrzése nem tudott riasztani a vevő kiesésére** (a
    `docs/fejlesztesi-iranyok.md` 17. pontja) -> **a napi betöltő a
    betöltött CSV legfrissebb `received_at`-jéből írja** -> **a
    `GREATEST` miatt visszafelé nem lép** -> **ha a Pi kiesik és a CSV
    elavul, a `last_seen_at` nem frissül** -> **az A3 riaszt**.

    **Csak a megadott forráshoz tartozó, aktív telephely** -> **a
    több vevő (a későbbi F1) ugyanígy kapja a saját sorát** -> **a
    `source_code` nélküli futás nem ír heartbeatot**.
    """
    import sqlalchemy as sa

    if source_id is None or seen_at is None:
        return
    conn.execute(
        sa.text("""
            UPDATE ais_receiver_site
               SET last_seen_at = GREATEST(last_seen_at, :seen_at)
             WHERE source_id = :source_id AND status = 'active'
        """),
        {"source_id": source_id, "seen_at": seen_at},
    )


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

    from duna.domain.text import is_valid_ais_name

    plan = REPO_ROOT / "db" / "ddl" / "schema-source.md"
    type_by_ais_code = _load_vessel_type_codes(plan)

    engine = sa.create_engine(
        database_url.replace("+asyncpg", "+psycopg"), poolclass=sa.pool.NullPool
    )
    updated = 0
    latest_seen_at: dt.datetime | None = None
    origin_records: list[dict[str, object]] = []
    dimension_records: dict[tuple[int, str], dict[str, object]] = {}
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
                if mmsi is None or not is_vessel_mmsi(mmsi) or mmsi in IGNORED_STATE_MMSI:
                    continue
                observed_at = parse_timestamp(row.get("received_at"))
                if observed_at is None:
                    # **a hibás időbélyeg nem buktatja el a betöltést** ->
                    # **a sor kimarad** (a `load_measurement.py` elve).
                    continue
                if latest_seen_at is None or observed_at > latest_seen_at:
                    latest_seen_at = observed_at

                name = (row.get("shipname") or "").strip() or None
                if name and not is_valid_ais_name(name):
                    name = None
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
                    # **A MÁSODLAGOS MMSI** -> **a `vessel_identifier` a
                    # kanonikus tábla** -> **az aktív MMSI-azonosító a
                    # hajóhoz tartozik** -> **a CSV sora nem hoz létre új
                    # hajót** (pl. a BOGDÁNY második MMSI-je) -> **a régi
                    # állapot naponta újra megjelenik a CSV-ben**.
                    vessel_id = conn.scalar(
                        sa.text(
                            """
                            SELECT vessel_id FROM vessel_identifier
                             WHERE identifier_type = 'mmsi' AND value = :mmsi
                               AND valid_to IS NULL
                            """
                        ),
                        {"mmsi": str(mmsi)},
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
                # --- a mezőeredet (a `vessel_data_origin`) ---
                # **a napi út a beállított statikus AIS-mezők eredetét
                # írja** (a docstring 3. pontja) -> **a heti betöltővel
                # azonos `ais.5.*` nevekkel** -> **a hajóadatlap „Nyers
                # AIS-mérések" blokkja a napi úton is megtelik**.
                for field, value in _ais_static_origins(row).items():
                    origin_records.append(
                        {
                            "id": vessel_id,
                            "field": field,
                            "value": value,
                            "source_id": source_id,
                            "observed_at": observed_at,
                        }
                    )
                # **a kanonikus méretoszlopok** (a `vessel.length_m` /
                # `beam_m`) -> **csak a még üres oszlop** (a flush feltétele)
                _record_dimensions(
                    dimension_records,
                    vessel_id=vessel_id,
                    observed_at=observed_at,
                    dimensions=_ais_dimensions(row),
                )
                updated += 1

            # **A VEVŐ HEARTBEATJA** (`ais_receiver_site.last_seen_at`) a
            # betöltött CSV legfrissebb megfigyeléséből -> a watchdog A3
            # ezt figyeli (a `docs/fejlesztesi-iranyok.md` 17. pontja).
            _update_receiver_heartbeat(conn, source_id=source_id, seen_at=latest_seen_at)

            # **A MEZŐEREDET EGY LEKÉRDEZÉSBEN** (a heti betöltő mintája:
            # 1000 soros kötegekben, a `frissebb nyer` feltétellel).
            _flush_origins(conn, origin_records)

            # **A KANONIKUS MÉRETEK** (a `vessel.length_m` / `beam_m`) ->
            # **csak a még üres oszlop** -> **a meglévő érték megmarad** ->
            # **a betöltött érték eredete is rögzül** (a `vessel_data_origin`
            # `length_m` / `beam_m` sora) -> **a hajóadatlap megmondja,
            # honnan van az érték**.
            _flush_dimensions(conn, dimension_records, source_id=source_id)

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
