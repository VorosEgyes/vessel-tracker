"""A két adatbetöltő (a napi CSV és a heti SQLite) közös segédjei.

**A duplikált logika egy helyen:**
- a numerikus mezők szanálása (`to_float`, `to_int`, `sanitize_number`);
- az MMSI-szűrő (`is_vessel_mmsi`) és a hajótípus-seed (`load_type_seed`);
- a slug és a `sort_name` generálása;
- a név/azonosító index (`VesselIdentityIndex`, `load_vessel_identity_index`) a
  tükörrekordok és a névütközések szűréséhez;
- a nyers AIS-megfigyelések és a kanonikus méretek gyűjtése és flush-olása
  (`vessel_data_origin`, `vessel.length_m` / `beam_m` / `draught_max_m`);
- a legutolsó pozíció frissítése (a frissebb nyer, a lapos mezők és a
  `last_geom` együtt).

A `last_geom` típusa PostGIS mellett `geometry`, PostGIS nélkül `text` ->
a beillesztés a `last_geom_is_geometry` alapján `ST_GeomFromText`, illetve
nyers WKT.
"""

from __future__ import annotations

import datetime as dt
import math
import pathlib
import re
from collections.abc import Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from duna.domain.mmsi import mmsi_country_code
from duna.domain.slug import generate_slug
from duna.domain.text import normalize_search_text

# **a knot -> m/s arany** (a `0035` migrációval azonos)
KNOTS_TO_MPS = 1852.0 / 3600.0

# **a nem hajó AIS-állomások** (a `99` lámpa, a `00` bázisállomás, a
# `111` SAR, a `970`/`972`/`974` vészjelző) -> **nem hajók** -> **nem
# kerülnek a `vessel` táblába**.
NON_VESSEL_MMSI_PREFIXES = ("00", "99", "111", "970", "972", "974")

# **az ismeretlen hajótípus** (a `02` seedben az `ERI_8000`)
UNKNOWN_TYPE = "ERI_8000"

# **A kanonikus méretoszlopok forrásai** (a hajótest méretei) ->
# **a `ais.inland.convoy_*` NEM** (az a konvoj hossza, nem a hajóé).
CANONICAL_DIMENSION_FIELDS = {
    "ais.5.length_m": "length_m",
    "ais.5.beam_m": "beam_m",
    "ais.19.length_m": "length_m",
    "ais.19.beam_m": "beam_m",
    "ais.24.length_m": "length_m",
    "ais.24.beam_m": "beam_m",
    # **A STATIKUS AIS-MERÜLÉS** (a 5-ös üzenet, 0,1 m) -> **a hajó
    # legnagyobb merülése** -> **a kanonikus `draught_max_m`** -> **a
    # `draught_reference` az `RNW`** (a Balaton-hajóknál `unknown`).
    "ais.5.draught_m": "draught_max_m",
}

# **a kanonikus méretoszlopok felső határa** (a `vessel` DDL:
# `length_m numeric(6,2)`, `beam_m numeric(5,2)`, `draught_max_m
# numeric(4,2)`) -> **a hibás érték nem buktatja el a betöltést**.
CANONICAL_DIMENSION_MAX = {
    "length_m": 9999.99,
    "beam_m": 999.99,
    "draught_max_m": 99.99,
}

PendingRecord = dict[str, Any]


def to_float(value: object) -> float | None:
    """A szöveges vagy számérték -> véges `float` (hibás/NaN/Inf -> `None`)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text_value = value.strip()
        if not text_value:
            return None
        try:
            number = float(text_value)
        except (ValueError, OverflowError):
            return None
    elif isinstance(value, (int, float)):
        number = float(value)
    else:
        return None
    return number if math.isfinite(number) else None


def to_int(value: object) -> int | None:
    """A szöveges egész -> `int` (a hibás, NaN vagy Inf érték -> `None`)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text_value = value.strip()
        if not text_value:
            return None
        try:
            return int(text_value)
        except ValueError:
            number = to_float(text_value)
            return int(number) if number is not None else None
    number = to_float(value)
    return int(number) if number is not None else None


def sanitize_number(
    value: object, low: float, high: float, *, inclusive_max: bool = True
) -> float | None:
    """**A fizikailag lehetetlen értékek -> `None`** (a `04` §7).

    **A nem számérték, a NaN és az Inf** -> `None` (ismeretlen) -> soha
    nem kivétel.
    """
    number = to_float(value)
    if number is None:
        return None
    ok = low <= number <= high if inclusive_max else low <= number < high
    return number if ok else None


def is_vessel_mmsi(mmsi: int) -> bool:
    """**Csak a 9 jegyű, az ITU MID-táblában szereplő MMSI lehet hajó.**

    **A nem hajó AIS-állomások** (a `99` lámpa, a `00` bázisállomás, a
    `111` SAR, a `970`/`972`/`974` vészjelző), **a rövid érték** és **a
    nem kiosztott MID** (pl. `444`, `658`, `779`, `924`) nem hoz létre
    hajót.
    """
    if not 100_000_000 <= mmsi <= 999_999_999:
        return False
    # **a `98` NEM szerepel itt:** az a **segédeszköz a szülő hajóhoz**
    # (kikötői vontató, pilóta hajója) -> **az is hajó**.
    if str(mmsi).startswith(NON_VESSEL_MMSI_PREFIXES):
        return False
    return mmsi_country_code(mmsi) is not None


def load_type_seed(plan: pathlib.Path) -> dict[int, str]:
    """**A `shiptype` → a magyar hajótípus-név mapping** (a séma forrásfájlból).

    **Ugyanaz a logika**, mint a `make_type_case.py` `parse_seed`
    függvényében → **a DB és a riport mindig egyezik**.
    """
    source = plan.read_text(encoding="utf-8")
    i = source.find("INSERT INTO vessel_type")
    j = source.find(";", i)
    if i == -1 or j == -1:
        raise SystemExit(f"HIBA: a vessel_type seed nem található a {plan}-ben")
    codes: dict[int, str] = {}
    for row in re.findall(r"\(\s*'([^']+)'\s*,\s*(\d+)\s*,", source[i:j]):
        codes[int(row[1])] = row[0]
    if not codes:
        raise SystemExit(f"HIBA: a vessel_type seed üres a {plan}-ben")
    return codes


def vessel_slug(name: str | None, mmsi: int) -> str:
    """A hajó slug-je (a névből, név nélkül az MMSI-ből)."""
    return generate_slug(name if name else None, mmsi)


def sort_name(name: str | None) -> str:
    """A `sort_name` a normalizált alak (a `02` v1.12: az alkalmazás írja)."""
    return normalize_search_text(name) if name else ""


def normalize_callsign(value: str | None) -> str:
    """A hívójel összehasonlító alakja (kis-nagybetű és szóközök nélkül)."""
    return "".join((value or "").split()).casefold()


class VesselIdentityIndex:
    """**A meglévő hajók neve és aktív azonosítói** (a betöltő
    név/azonosító konzisztencia-ellenőrzése).

    **A cél:** egy ismeretlen MMSI-jű sor ne hozzon létre új hajót, ha a
    név vagy az azonosító (hívójel, IMO) már egy létező hajóhoz tartozik
    -> **a tükörrekordok (tükör-MID) sorozatos duplikátumai ellen** ->
    **nem kell minden új tükör-MMSI-t az `IGNORED_STATE_MMSI` listába
    felvenni**.

    **A név összehasonlítása** a `vessel_i18n` minden nyelvi sorával, az
    ékezet- és kis-nagybetű-független alakon (`normalize_search_text`) ->
    **a `GÖNYŰ` és a `GONYU` ugyanaz**; **a hívójel és az IMO** a
    `vessel_identifier` aktív sorai.
    """

    def __init__(self) -> None:
        self.names: dict[str, set[int]] = {}
        self.callsigns: dict[str, int] = {}
        self.imos: dict[str, int] = {}

    def add_name(self, vessel_id: int, name: str | None) -> None:
        key = normalize_search_text(name) if name else ""
        if key:
            self.names.setdefault(key, set()).add(vessel_id)

    def add_callsign(self, vessel_id: int, callsign: str | None) -> None:
        key = normalize_callsign(callsign)
        if key:
            self.callsigns.setdefault(key, vessel_id)

    def add_imo(self, vessel_id: int, imo: str | None) -> None:
        key = (imo or "").strip()
        if key:
            self.imos.setdefault(key, vessel_id)

    def conflict(self, *, name: str | None, callsign: str | None, imo: str | None) -> str | None:
        """**Az ellentmondás oka**, ha az új MMSI-jű sor egy létező hajóhoz
        tartozónak tűnik; különben `None`.

        **A sorrend:**
        1. **a hívójel** már egy létező hajó aktív azonosítója ->
           ellentmondás (a `GÖNYŰ`-eset: a `HGGU` a kanonikus
           `243070721`-é);
        2. **az IMO** már egy létező hajó aktív azonosítója -> ellentmondás;
        3. **a név** (ékezet és kis-nagybetű nélkül) egyezik egy létező
           hajóéval **és a sornak nincs hívójele** -> ellentmondás;
        4. **a név egyezik, de a sor hívójele más, még nem használt** ->
           **valódi másik hajó** lehet (pl. két `DUNA` vagy `EUROPA`) ->
           nincs ellentmondás, a hívó a `slug-mmsi` toldalékot adja.
        """
        callsign_key = normalize_callsign(callsign)
        if callsign_key and callsign_key in self.callsigns:
            return f"a hívójel ({callsign}) már egy létező hajóé"
        imo_key = (imo or "").strip()
        if imo_key and imo_key in self.imos:
            return f"az IMO ({imo_key}) már egy létező hajóé"
        name_key = normalize_search_text(name) if name else ""
        if name_key and name_key in self.names and not callsign_key:
            return f"a név ({name}) már egy létező hajóé, hívójel nélkül"
        return None


def load_vessel_identity_index(conn: Connection) -> VesselIdentityIndex:
    """A meglévő hajók név- és azonosítóindexe (két lekérdezésből).

    **A név a `vessel_i18n` minden nyelvi sora**, **a hívójel és az IMO a
    `vessel_identifier` aktív sorai** -> **a betöltő a létrehozott új
    hajókkal és azonosítókkal együtt frissíti** (a `load_state.py`).
    """
    index = VesselIdentityIndex()
    for vessel_id, name in conn.execute(text("SELECT vessel_id, name FROM vessel_i18n")).all():
        index.add_name(int(vessel_id), name)
    for vessel_id, identifier_type, value in conn.execute(
        text("""
            SELECT vessel_id, identifier_type, value
              FROM vessel_identifier
             WHERE valid_to IS NULL AND identifier_type IN ('callsign', 'imo')
        """)
    ).all():
        if identifier_type == "callsign":
            index.add_callsign(int(vessel_id), value)
        elif identifier_type == "imo":
            index.add_imo(int(vessel_id), value)
    return index


def record_observations(
    pending: dict[tuple[int, str], PendingRecord],
    *,
    vessel_id: int,
    source_id: int | None,
    observed_at: dt.datetime,
    values: Mapping[str, object],
) -> None:
    """**A nyers AIS-megfigyelések gyűjtése** (a frissebb nyer)."""
    for field, value in values.items():
        if value is None or value == "":
            continue
        key = (vessel_id, field)
        existing = pending.get(key)
        if existing is not None and existing["observed_at"] >= observed_at:
            continue
        pending[key] = {
            "id": vessel_id,
            "field": field,
            "value": str(value),
            "source_id": source_id,
            "observed_at": observed_at,
        }


def flush_origins(conn: Connection, pending: dict[tuple[int, str], PendingRecord]) -> int:
    """**A felhalmozott AIS-megfigyelések a `vessel_data_origin`-ba.**

    **A frissebb megfigyelés nyer** (`WHERE EXCLUDED.observed_at > ...`),
    a régebbi nem írja felül; 1000 soros kötegekben.
    """
    records = list(pending.values())
    pending.clear()
    if not records:
        return 0
    for index in range(0, len(records), 1000):
        conn.execute(
            text("""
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


def record_dimensions(
    pending: dict[tuple[int, str], PendingRecord],
    *,
    vessel_id: int,
    observed_at: dt.datetime,
    dimensions: Mapping[str, object],
) -> None:
    """**A kanonikus méretek gyűjtése** (a `vessel_id` + az oszlop a kulcs).

    **A frissebb megfigyelés nyer** -> **a határon túli vagy nem
    számértékű érték kimarad** (a vevő hibás adata nem buktatja el a
    betöltést).
    """
    for column, raw in dimensions.items():
        limit = CANONICAL_DIMENSION_MAX.get(column)
        if limit is None:
            continue
        number = to_float(raw)
        if number is None or not 0 < number <= limit:
            continue
        key = (vessel_id, column)
        existing = pending.get(key)
        if existing is not None and existing["observed_at"] >= observed_at:
            continue
        pending[key] = {
            "id": vessel_id,
            "column": column,
            "value": str(number),
            "observed_at": observed_at,
        }


def flush_canonical_dimensions(
    conn: Connection,
    pending: dict[tuple[int, str], PendingRecord],
    *,
    source_id: int | None,
) -> int:
    """**A kanonikus `length_m` / `beam_m` / `draught_max_m` kitöltése ÉS
    az eredet rögzítése.**

    **1. A KANONIKUS OSZLOP** -> **CSAK a még üres** (`WHERE ... IS NULL`)
    -> **a meglévő értéket semmi nem írja felül** (a szerkesztői javítás
    és a CSV import elsőbbséget kap).

    **2. AZ EREDET-SOR** (a `vessel_data_origin`, `ais` eredettel) ->
    **a szerkesztő döntése megmarad** (a már létező eredet-sort nem
    érintjük) -> **a hossz/szélesség a meglévő típusából, a merülés
    a `draught_max_m` oszlopából jön** -> **a merülés mellett a
    `draught_reference` eredet-sora is rögzül** (a `COALESCE` csak az
    üres referenciát írja: a Duna `RNW`, a Balaton `unknown`).
    """
    rows = list(pending.values())
    pending.clear()
    if not rows:
        return 0
    for column in ("length_m", "beam_m", "draught_max_m"):
        column_rows = [row for row in rows if row["column"] == column]
        if not column_rows:
            continue
        assignment = (
            f"{column} = CAST(:value AS numeric), "
            "draught_reference = COALESCE(draught_reference, "
            "CASE WHEN operating_area = 'duna' THEN 'RNW' ELSE 'unknown' END)"
            if column == "draught_max_m"
            else f"{column} = CAST(:value AS numeric)"
        )
        for index in range(0, len(column_rows), 1000):
            batch = column_rows[index : index + 1000]
            conn.execute(
                text(f"""
                    UPDATE vessel SET {assignment}
                     WHERE id = :id AND {column} IS NULL
                """),
                batch,
            )
            conn.execute(
                text(f"""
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
            if column != "draught_max_m":
                continue
            conn.execute(
                text("""
                    INSERT INTO vessel_data_origin
                        (vessel_id, field_name, origin, value_snapshot,
                         source_id, observed_at)
                    SELECT v.id, 'draught_reference', 'ais',
                           v.draught_reference::text, :source_id,
                           :observed_at
                      FROM vessel v
                     WHERE v.id = :id
                       AND v.draught_reference IS NOT NULL
                       AND NOT EXISTS (
                            SELECT 1 FROM vessel_data_origin o
                             WHERE o.vessel_id = v.id
                               AND o.field_name = 'draught_reference'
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
                        "source_id": source_id,
                        "observed_at": row["observed_at"],
                    }
                    for row in batch
                ],
            )
    return len(rows)


def last_geom_is_geometry(conn: Connection) -> bool:
    """A `vessel.last_geom` oszlop típusa PostGIS `geometry` (vagy `text`)."""
    column_type = conn.scalar(
        text(
            "SELECT format_type(a.atttypid, a.atttypmod) "
            "FROM pg_attribute a "
            "WHERE a.attrelid = to_regclass('vessel') "
            "AND a.attname = 'last_geom' AND NOT a.attisdropped"
        )
    )
    return isinstance(column_type, str) and column_type.startswith("geometry")


def point_wkt(lat_e7: int, lon_e7: int) -> str:
    """A pont WKT szövege (`POINT(lon lat)`, 7 tizedesjegy)."""
    return f"POINT({lon_e7 / 10_000_000:.7f} {lat_e7 / 10_000_000:.7f})"


def update_last_position(
    conn: Connection,
    *,
    vessel_id: int,
    observed_at: dt.datetime,
    lat_e7: int,
    lon_e7: int,
    sog_mps: float | None,
    cog_deg: float | None,
    heading_deg: float | None,
    geom_is_geometry: bool,
) -> None:
    """**A hajó legutolsó pozíciójának frissítése** (a frissebb nyer).

    **A lapos mezők és a `last_geom` EGYÜTT** -> a pozíció nélküli vagy
    rossz koordinátájú sor a hívóban kimarad, nem törli a korábbi értéket.
    """
    geom_expression = "ST_GeomFromText(:wkt, 4326)" if geom_is_geometry else ":wkt"
    conn.execute(
        text(f"""
            UPDATE vessel
               SET last_position_ts = :ts,
                   last_lat_e7 = :lat_e7,
                   last_lon_e7 = :lon_e7,
                   last_sog_mps = :sog_mps,
                   last_cog_deg = :cog_deg,
                   last_heading_deg = :heading_deg,
                   last_geom = {geom_expression}
             WHERE id = :id
               AND (last_position_ts IS NULL OR last_position_ts < :ts)
        """),
        {
            "id": vessel_id,
            "ts": observed_at,
            "lat_e7": lat_e7,
            "lon_e7": lon_e7,
            "sog_mps": sog_mps,
            "cog_deg": cog_deg,
            "heading_deg": heading_deg,
            "wkt": point_wkt(lat_e7, lon_e7),
        },
    )


def update_last_reception(conn: Connection, *, vessel_id: int, observed_at: dt.datetime) -> None:
    """**A vétel frissessége** (`last_ais_received_at`, a `GREATEST`-tel)."""
    conn.execute(
        text("""
            UPDATE vessel
               SET last_ais_received_at = GREATEST(last_ais_received_at, :ts)
             WHERE id = :id
        """),
        {"id": vessel_id, "ts": observed_at},
    )


def update_last_positions_from_stage(conn: Connection, *, geom_is_geometry: bool) -> None:
    """**A `position_stage` temp táblából a hajónkénti legfrissebb pozíció.**

    **Egy `UPDATE ... FROM`**: a lapos mezők és a `last_geom` ugyanabban
    a frissítésben mennek -> **a korábbi külön `last_geom` UPDATE a
    `last_position_ts < l.ts` feltétellel már mindig 0 sort érintett**
    (a frissítés után a feltétel hamis) -> **ez az egy lépés javítja**.
    **A frissebb nyer:** a `WHERE` feltétel a hajó jelenlegi
    `last_position_ts`-e vs. a stagingből jövő `ts`.
    """
    geom_expression = "ST_GeomFromText(l.geom_wkt, 4326)" if geom_is_geometry else "l.geom_wkt"
    conn.execute(
        text(f"""
            WITH latest AS (
                SELECT DISTINCT ON (s.vessel_id)
                       s.vessel_id,
                       s.ts,
                       s.lat_e7,
                       s.lon_e7,
                       s.sog_mps,
                       s.cog_deg,
                       s.heading_deg,
                       s.geom_wkt
                  FROM position_stage s
                 ORDER BY s.vessel_id, s.ts DESC
            )
            UPDATE vessel v
               SET last_position_ts = l.ts,
                   last_lat_e7 = l.lat_e7,
                   last_lon_e7 = l.lon_e7,
                   last_sog_mps = l.sog_mps,
                   last_cog_deg = l.cog_deg,
                   last_heading_deg = l.heading_deg,
                   last_geom = {geom_expression},
                   last_ais_received_at = GREATEST(
                       v.last_ais_received_at, l.ts)
              FROM latest l
             WHERE l.vessel_id = v.id
               AND (v.last_position_ts IS NULL OR v.last_position_ts < l.ts)
        """)
    )
