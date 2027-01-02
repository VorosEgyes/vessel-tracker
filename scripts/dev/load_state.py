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
   a tartalék); **egy ismeretlen MMSI-jű sor nem hoz létre új hajót, ha a
   hívójele, a 7 jegyű IMO-ja vagy a neve már egy létező hajóé** (a
   név/azonosító konzisztencia-ellenőrzés a tükörrekordok ellen); **a
   valódi, azonos nevű, más hívójelű hajó a `slug-mmsi` toldalékot
   kapja**;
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
sys.path.insert(0, str(REPO_ROOT / "apps" / "api" / "src"))

from duna.services.loader_common import (  # noqa: E402
    KNOTS_TO_MPS,
    UNKNOWN_TYPE,
    PendingRecord,
    flush_canonical_dimensions,
    flush_origins,
    is_vessel_mmsi,
    last_geom_is_geometry,
    load_type_seed,
    load_vessel_identity_index,
    record_dimensions,
    record_observations,
    sanitize_number,
    sort_name,
    to_float,
    to_int,
    update_last_position,
    update_last_reception,
    vessel_slug,
)

# **a vevő `ais_state`-táblájában maradt, torz MMSI-jű állapot-sorok** ->
# **nem valódi hajók** (ismert hajók adatai rossz MMSI alatt; a kanonikus
# rekord a helyes MMSI-n van) -> **a napi betöltő ne hozzon létre belőlük
# új hajót** (a 2026-12-19-i takarítás után 2026-12-20-án újra létrejöttek;
# a 2026-12-23-i takarítás után a listát a napi futásokból előkerült
# tükörrekordokkal bővítettük; a 2026-12-31-i takarítás után a
# DNKDANY/SZ'DLIGET/PEST-JUFA/GONYU tükörrekordokkal bővítettük; a
# 2027-01-02-i takarítás után az L.ZSA (243058434, egyetlen AIS-statikus
# üzenet, semmilyen nyilvántartás nem ismeri) is felkerült).
IGNORED_STATE_MMSI = frozenset(
    {
        238876317,  # IP torz név (hívójel nélkül)
        242872904,  # BUDAPEST tükörrekord (kanonikus: 243070216)
        243042628,  # LUDWIG tükörrekord (kanonikus: 243042629)
        243048814,  # GONDOLA tükörrekord (kanonikus: 243042670)
        243058434,  # L.ZSA (nincs ENI/IMO/hívójel, nyilvántartás nem ismeri)
        243058774,  # BOGDANY tükörrekord (kanonikus: 243070204)
        243064993,  # MILLENNIUM 2 tükörrekord (kanonikus: 243070123)
        243067000,  # DNKDANY tükörrekord (kanonikus: 243070204 BOGDANY)
        243069352,  # SZ'DLIGET tükörrekord (kanonikus: 243071920 SZODLIGET)
        243069981,  # HALASZBASTYAE torz név (kanonikus HALASZBASTYA: 243070621)
        243070078,  # O9OR torz név
        243070481,  # PEST-JUFA tükörrekord (kanonikus: 243070513 PEST-BUDA)
        243070754,  # GONYU tükörrekord (kanonikus: 243070721 GONYU)
        243070832,  # HUNYADI tükörrekord (kanonikus: 243070821)
        243072220,  # VISEGRAD tükörrekord (kanonikus: 243072204)
        243124911,  # RENATE tükörrekord (kanonikus: 243042991)
        255625352,  # BAKONY tükörrekord (kanonikus: 243042440)
        255625438,  # TALTNC torz név
        444369105,  # PRIMUS tükörrekord (kanonikus: 243042513)
        645725240,  # VARHEGY tükörrekord (kanonikus: 243070514)
    }
)

# **a kanonikus méretoszlopok felső határa** és a hajótípus nélküli
# hajók típusa (`ERI_8000`) a közös modulból jön -> **a napi és a heti
# betöltő azonos szabályt használ**.

# **a CSV oszlopnevei** (a vevő `ais_state` táblája) -> **a fejlécek
# alapján** (nem a sorrend alapján) -> **a vevő egy új oszlopa nem
# rontja el a betöltést**.
REQUIRED_COLUMNS = ("mmsi", "received_at")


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


def _record_dimensions(
    records: dict[tuple[int, str], PendingRecord],
    *,
    vessel_id: int,
    observed_at: dt.datetime,
    dimensions: Mapping[str, object],
) -> None:
    """**A kanonikus méretek gyűjtése** (a közös `record_dimensions`)."""
    record_dimensions(records, vessel_id=vessel_id, observed_at=observed_at, dimensions=dimensions)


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


def _shiptype_to_code(shiptype: int | None, type_by_ais_code: Mapping[int, str]) -> str:
    """**a vevő `shiptype` -> a `vessel_type.code`** (a `02` seed mappingje).

    **A hajótípus nélküli hajók az ismeretlen típust kapják** ->
    **a `02` seedben van egy `unknown`/8000 típus**.
    """
    if shiptype is None:
        return UNKNOWN_TYPE
    return type_by_ais_code.get(int(shiptype), UNKNOWN_TYPE)


def _record_job_run(
    conn,
    *,
    started_at: dt.datetime,
    status: str,
    rows_in: int | None,
    rows_out: int,
    error_text: str | None = None,
) -> None:
    """**A futás `job_run` sora** (a watchdog A2/A10 ellenőrzi)."""
    import sqlalchemy as sa

    conn.execute(
        sa.text("""
            INSERT INTO job_run (job_name, started_at, ended_at, status,
                                 rows_in, rows_out, error_text)
            VALUES ('load_state', :started_at, now(), :status,
                    :rows_in, :rows_out, :error_text)
        """),
        {
            "started_at": started_at,
            "status": status,
            "rows_in": rows_in,
            "rows_out": rows_out,
            "error_text": error_text,
        },
    )


def load_state(
    csv_path: pathlib.Path,
    database_url: str,
    *,
    source_code: str | None = None,
) -> int:
    """A CSV beolvasása és a `vessel` tábla frissítése.

    **A visszatérés:** a **frissített hajók száma**.

    **A `job_run` sor mindig megszületik:** sikeres futás `success`, üres
    futás (nem töltődött be hajó) `failed`, a kivétellel megszakadt futás
    szintén `failed` (`error_text`-tel) -> **a watchdog A2 riaszt**.
    """
    import sqlalchemy as sa

    from duna.domain.text import is_valid_ais_name

    plan = REPO_ROOT / "db" / "ddl" / "schema-source.md"
    type_by_ais_code = load_type_seed(plan)
    started_at = dt.datetime.now(dt.UTC)

    engine = sa.create_engine(
        database_url.replace("+asyncpg", "+psycopg"), poolclass=sa.pool.NullPool
    )
    updated = 0
    rows_in: int | None = None
    latest_seen_at: dt.datetime | None = None
    pending_origins: dict[tuple[int, str], PendingRecord] = {}
    pending_dimensions: dict[tuple[int, str], PendingRecord] = {}
    # **a név/azonosító ellentmondás miatt kihagyott sorok** (MMSI, név, ok)
    skipped_conflicts: list[tuple[int, str | None, str]] = []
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
        rows_in = len(rows)

        with engine.begin() as conn:
            # **A `last_geom` oszlop tipusa** (`geometry` PostGIS mellett,
            # `text` PostGIS nélkül) -> **a közös modul dönt**.
            geom_is_geometry = last_geom_is_geometry(conn)
            # **A meglévő hajók neve és aktív azonosítói** -> **a
            # név/azonosító konzisztencia-ellenőrzéshez** (a
            # tükörrekordok kiszűrése); **a futás közben létrehozott új
            # hajókkal és azonosítókkal frissül**.
            identity_index = load_vessel_identity_index(conn)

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
                    # **A NÉV/AZONOSÍTÓ KONZISZTENCIA-ELLENŐRZÉS** ->
                    # **egy ismeretlen MMSI-jű sor ne hozzon létre új
                    # hajót, ha a hívójele, az IMO-ja vagy a neve már
                    # egy létező hajóhoz tartozik** -> **a tükörrekordok
                    # elleni általános védelem** (nem kell minden
                    # tükör-MMSI-t az `IGNORED_STATE_MMSI` listába
                    # felvenni) -> **az ellentmondó sor kimarad** (nem
                    # frissül pozíció és eredet sem a hamis MMSI alatt).
                    conflict = identity_index.conflict(name=name, callsign=callsign, imo=imo)
                    if conflict is not None:
                        skipped_conflicts.append((mmsi, name, conflict))
                        continue
                    slug = vessel_slug(name, mmsi)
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
                            "sort_name": sort_name(name),
                            "type_code": type_code,
                        },
                    )
                    if vessel_id is None:
                        # **a slug-ütközés** -> **a konzisztencia-
                        # ellenőrzés a tükörrekordot már kiszűrte** ->
                        # **valódi, másik hajó lehet ugyanazzal a
                        # névvel** (pl. két `DUNA` / `EUROPA`) -> **a
                        # `slug-mmsi` toldalék**.
                        vessel_id = conn.scalar(
                            sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"),
                            {"mmsi": mmsi},
                        )
                    if vessel_id is None:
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
                                "sort_name": sort_name(name),
                                "type_code": type_code,
                            },
                        )
                    if vessel_id is None:
                        raise SystemExit(
                            f"HIBA: nem sikerült egyedi slug-et létrehozni az MMSI "
                            f"{mmsi}-hez (a név: {name!r})"
                        )
                    identity_index.add_name(int(vessel_id), name)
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
                    inserted_name = conn.scalar(
                        sa.text(
                            """
                            INSERT INTO vessel_i18n (vessel_id, lang, name, description)
                            VALUES (:id, 'hu', :name, NULL)
                            ON CONFLICT DO NOTHING
                            RETURNING vessel_id
                            """
                        ),
                        {"id": vessel_id, "name": name},
                    )
                    if inserted_name is not None:
                        identity_index.add_name(vessel_id, name)
                if callsign:
                    inserted_callsign = conn.scalar(
                        sa.text(
                            """
                            INSERT INTO vessel_identifier
                                (vessel_id, identifier_type, value, is_primary, origin, source_id)
                            VALUES (:id, 'callsign', :value, false, 'ais', :source_id)
                            ON CONFLICT DO NOTHING
                            RETURNING vessel_id
                            """
                        ),
                        {"id": vessel_id, "value": callsign, "source_id": source_id},
                    )
                    if inserted_callsign is not None:
                        identity_index.add_callsign(vessel_id, callsign)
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
                    inserted_imo = conn.scalar(
                        sa.text(
                            """
                            INSERT INTO vessel_identifier
                                (vessel_id, identifier_type, value, is_primary, origin, source_id)
                            VALUES (:id, 'imo', :value, true, 'ais', :source_id)
                            ON CONFLICT DO NOTHING
                            RETURNING vessel_id
                            """
                        ),
                        {"id": vessel_id, "value": imo, "source_id": source_id},
                    )
                    if inserted_imo is not None:
                        identity_index.add_imo(vessel_id, imo)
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
                    # **a fizikai határ** (a `vessel` CHECK-je) -> **a
                    # hibás érték nem kerül be**.
                    if sog_mps > 60:
                        sog_mps = None

                lat = sanitize_number(row.get("lat"), -90.0, 90.0)
                lon = sanitize_number(row.get("lon"), -180.0, 180.0)
                lat_e7 = round(lat * 10_000_000) if lat is not None else None
                lon_e7 = round(lon * 10_000_000) if lon is not None else None
                cog_deg = sanitize_number(row.get("course"), 0.0, 360.0, inclusive_max=False)
                heading_deg = sanitize_number(row.get("heading"), 0.0, 360.0, inclusive_max=False)

                # **A VÉTEL FRISSESSÉGE** a pozíciótól függetlenül frissül.
                update_last_reception(conn, vessel_id=vessel_id, observed_at=observed_at)

                # **A FRISSEBB NYER**, és **a pozíció nélküli vagy rossz
                # koordinátájú sor NEM törli a korábbi pozíciót** ->
                # **a napi és a heti betöltő azonos szabályt követ**.
                if lat_e7 is not None and lon_e7 is not None:
                    update_last_position(
                        conn,
                        vessel_id=vessel_id,
                        observed_at=observed_at,
                        lat_e7=lat_e7,
                        lon_e7=lon_e7,
                        sog_mps=sog_mps,
                        cog_deg=cog_deg,
                        heading_deg=heading_deg,
                        geom_is_geometry=geom_is_geometry,
                    )

                # --- a mezőeredet (a `vessel_data_origin`) ---
                # **a napi út a beállított statikus AIS-mezők eredetét
                # írja** (a docstring 3. pontja) -> **a heti betöltővel
                # azonos `ais.5.*` nevekkel** -> **a hajóadatlap „Nyers
                # AIS-mérések" blokkja a napi úton is megtelik**.
                record_observations(
                    pending_origins,
                    vessel_id=vessel_id,
                    source_id=source_id,
                    observed_at=observed_at,
                    values=_ais_static_origins(row),
                )
                # **a kanonikus méretoszlopok** (a `vessel.length_m` /
                # `beam_m`) -> **csak a még üres oszlop** (a flush feltétele)
                _record_dimensions(
                    pending_dimensions,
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
            flush_origins(conn, pending_origins)

            # **A KANONIKUS MÉRETEK** (a `vessel.length_m` / `beam_m`) ->
            # **csak a még üres oszlop** -> **a meglévő érték megmarad** ->
            # **a betöltött érték eredete is rögzül** (a `vessel_data_origin`
            # `length_m` / `beam_m` sora) -> **a hajóadatlap megmondja,
            # honnan van az érték**.
            flush_canonical_dimensions(conn, pending_dimensions, source_id=source_id)

            # **A `job_run` bejegyezes** -> **a watchdog A2 a
            # `failed`/`partial` sorokat, az A10 pedig a 24 órán belüli
            # futástfigyeli** -> **minden futás ír sort**: sikeres futás
            # `success`, üres futás (nincs betöltött hajó) `failed`.
            if updated > 0:
                _record_job_run(
                    conn,
                    started_at=started_at,
                    status="success",
                    rows_in=rows_in,
                    rows_out=updated,
                )
            else:
                _record_job_run(
                    conn,
                    started_at=started_at,
                    status="failed",
                    rows_in=rows_in,
                    rows_out=updated,
                    error_text="No vessels were loaded from the CSV",
                )

        if skipped_conflicts:
            listed = ", ".join(
                f"{mmsi} ({name or 'névtelen'}: {reason})"
                for mmsi, name, reason in skipped_conflicts[:10]
            )
            rest = len(skipped_conflicts) - 10
            more = f" és további {rest} sor" if rest > 0 else ""
            print(
                f"FIGYELMEZTETÉS: {len(skipped_conflicts)} sor kimaradt "
                f"név/azonosító ellentmondás miatt: {listed}{more}",
                file=sys.stderr,
            )
        return updated
    except (Exception, SystemExit) as exc:
        # **A hibás futás is ír `job_run` sort** -> a fő tranzakció
        # visszagördült, ezért külön kapcsolaton/tranzakcióban.
        try:
            with engine.begin() as conn:
                _record_job_run(
                    conn,
                    started_at=started_at,
                    status="failed",
                    rows_in=rows_in,
                    rows_out=updated,
                    error_text=f"{type(exc).__name__}: {exc}",
                )
        except Exception:
            print(
                "FIGYELMEZTETÉS: a sikertelen futas job_run bejegyzese nem irhato",
                file=sys.stderr,
            )
        raise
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
