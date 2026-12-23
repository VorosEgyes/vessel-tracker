#!/usr/bin/env python3
"""A mérési SQLite betöltése a PostgreSQL-be (a 04 §8.2 — a backfill).

**A mérési adat** (a Pi-n, hetente a NAS-ra lehúzva) **nyers AIS
üzeneteket** tartalmaz (`ais_message`) → **a parser dekódolja** →
**a normalizált rekordok** (a `04` §5) → **a PostgreSQL**.

**A `bud01` vevő (AIS-catcher v0.71) a `nmea` oszlopban a FIZIKAI
6 bites formát tárolja** (a `04` §4.2) → **a `decoder.py`
`physical=True` kapcsolóval olvassa** → **a hajónév, a hívójell és a
hajótípus olvasható.**

**DE:** a vevő a `mmsi`/`lat`/`lon` mezőket **normalizálja** (a
`04` §11 Q8) → **a `nmea`-ból az MMSI NEM olvasható** → **az MMSI-t
a `ais_message.mmsi` oszlopból vesszük** (a vevő ezt megbízhatóan
tartja).

**A BETÖLTÖTT TÁBLÁK:**
- a `vessel` (a `slug`, a `sort_name`, a `vessel_type_code`, az
  `operating_area`, a `flag_country_code`, a `status`, a
  `verification_level`, a `length_m` / `beam_m` — **a hajótest méretei
  az AIS-ből, CSAK a még üres oszlopba** (a meglévő értéket nem írja
  felül); a belvízi 8/200/10 üzenet **konvoj**-mérete nem a hajóé);
  a `draught_max_m` — **a STATIKUS AIS-merülésből** (a 5-ös üzenet,
  0,1 m) **a `draught_reference` az `RNW`** (a Duna-hajóknál; a
  Balatonnál `unknown` — a `ingest-terv` 9. pont 5);
- a `vessel_i18n` (a `name` — a hivatalos latin név);
- a `vessel_identifier` (az `mmsi` + a hívójell, az `origin='ais'`);
- a belvízi 8/200/10 üzenetek ENI-je,
  forrás- és vételi időjelöléssel;
- a 24/A és 24/B üzenet neve és hívójele, forrás- és vételi idővel;
- a `vessel_alias` (a régi nevek, ha van).

A név nélküli, hajóüzenetként azonosított észlelésekből is létrejön
bejegyzés. Az eltérő vagy más hajóhoz tartozó ENI-t adatminőségi
eseményként rögzíti, nem írja felül.

**A `vessel_type_code`:** **a `shiptype` → az `ais_type_code` → a
`vessel_type.code`** (a `make_type_case.py` `parse_seed` mappingje a
`02` tervből) → **a hajótípus nélküli hajók az ismeretlen típust
kapják** (a `02` seedben van egy `unknown`/8000 típus).

**A `slug` és a `sort_name`:** **az alkalmazás generálja** (a
`duna.domain.slug` + a `duna.domain.text`) → **a `sort_name` a
NORMALIZÁLT alak** (a `02` v1.12: az alkalmazás írja).

Hasznalat:
    uv run python scripts/dev/load_measurement.py --db /path/to/ais.db
    uv run python scripts/dev/load_measurement.py --db ... --limit 100 --source-code own-ais-budapest

A forráskódot csak a mérési fájl igazolt eredete alapján add meg.
Forrás nélkül az új azonosító forrása, valamint az új hajó zászlója ismeretlen.
Az import alatt más hajó- és azonosítóíró ne fusson: a meglévő triggerhez
még nincs minden író által használt közös zárolási protokoll.
"""

from __future__ import annotations

import argparse
import datetime as dt
import itertools
import pathlib
import re
import sqlite3
import sys
from collections.abc import Mapping
from contextlib import closing
from typing import TYPE_CHECKING

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_DB_DIR = pathlib.Path("/opt/data/martin/work/ais-data")

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection


def parse_seed(plan: pathlib.Path) -> dict[int, str]:
    """**A `shiptype` → a magyar hajótípus-név mapping** (a séma forrásfájlból).

    **Ugyanaz a logika**, mint a `scripts/ais-receiver/make_type_case.py`
    `parse_seed` függvényében → **a DB és a riport mindig egyezik.**
    """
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


def _decoder_error_detail(ais_type: int) -> str:
    """**A dekódolási hiba `detail`-je az AIS-üzenet TÍPUSA szerint.**

    **UGYANAZ az üzenet több betöltő-úton is dekódolódik** (a
    type=8-as a belvízi azonosító úton ÉS a megfigyelések útján, a
    type=24-es a nevek/hívójelek útján ÉS a megfigyelések útján) ->
    **a `detail` a hiba OKÁT mondja, nem azt, melyik úton találtuk
    meg** -> **a `data_quality_event` dedup kulcsa
    (`entity_id` + `detail`) így EGY eseményt hagy ugyanarra az
    üzenetre** (különben ugyanazt a hibás AIS-üzenet kétszer
    rögzítjük, a `watchdog` pedig hamis dupla hibát lát).
    """
    if ais_type == 5:
        return "decoder_error: invalid static AIS payload"
    if ais_type == 8:
        return "decoder_error: invalid inland AIS payload"
    return f"decoder_error: invalid AIS {ais_type} payload"


def _record_quality_events(conn: Connection, events: list[Mapping[str, int | str]]) -> None:
    """Persist the current batch's deduplicated data-quality events."""
    if not events:
        return

    import sqlalchemy as sa

    conn.execute(
        sa.text(
            """
            INSERT INTO data_quality_event
                (entity_type, entity_id, severity, detail)
            SELECT 'ais_message', :entity_id, 'warning', :detail
             WHERE NOT EXISTS (
                 SELECT 1
                   FROM data_quality_event
                  WHERE entity_type = 'ais_message'
                    AND entity_id = :entity_id
                    AND detail = :detail
                    AND resolved_at IS NULL
             )
            """
        ),
        events,
    )


# **Az ismeretlen hajótípus** (a `02` seedben az `ERI_8000`, az
# `ais_type_code` = 8000) -> **a hajótípus nélküli hajók ezt kapják**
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
    # `draught_reference` az `RNW`** (a `ingest-terv` 9. pont 5: „a
    # `draught` a RNW-re értendő? igen — a magyar hajóknál értelmes (a
    # Balatonnál nem)") -> **a Balaton-hajóknál `unknown`**.
    "ais.5.draught_m": "draught_max_m",
}

# **a kanonikus méretoszlopok felső határa** (a `vessel` DDL:
# `length_m numeric(6,2)`, `beam_m numeric(5,2)`) -> **a hibás érték
# nem buktatja el a betöltést** (a `numeric` túlcsordulás SQL-hiba lenne).
CANONICAL_DIMENSION_MAX = {
    "length_m": 9999.99,
    "beam_m": 999.99,
    # **a `numeric(4,2)` oszlop határa** (a statikus AIS-merülés 25,5 m
    # lehet -> belefér)
    "draught_max_m": 99.99,
}


def _update_unknown_type(conn: Connection, *, vessel_id: int, type_code: str) -> None:
    """**Az ismeretlen hajótípust a most ismert típusra frissítjük.**

    **A `vessel_type_code`:** **a hajótípus nélkül először látott hajó
    az `UNKNOWN_TYPE` helyőrzőt kapja** (a `02` seed) -> **a később
    megismert valódi típus felülírhatja** -> **a már ismert típust
    SOHA nem írjuk felül**, és **az ismeretlent nem írjuk rá az
    ismertre.**

    **A `type_code` a `02` seedből jön** (a `type_by_ais_code`) ->
    **érvényes `vessel_type` kód** (a FK).
    """
    if type_code == UNKNOWN_TYPE:
        return

    import sqlalchemy as sa

    conn.execute(
        sa.text("""
            UPDATE vessel SET vessel_type_code = :type_code
             WHERE id = :id AND vessel_type_code = :unknown
        """),
        {"id": vessel_id, "type_code": type_code, "unknown": UNKNOWN_TYPE},
    )


def _find_vessel_id(conn: Connection, mmsi: int) -> int | None:
    """**A hajó megkeresése az MMSI alapján** (a `vessel.mmsi` vagy a
    `vessel_identifier` aktív mellék-MMSI-sora).

    **A mellék-MMSI csak akkor old fel**, ha a hajónak van elsődleges
    MMSI-azonosítója is -> **a félkész (primér MMSI nélküli) azonosító
    továbbra is ütközés** (a `_ensure_mmsi_identifier` elutasítja).
    """
    import sqlalchemy as sa

    vessel_id = conn.scalar(sa.text("SELECT id FROM vessel WHERE mmsi = :mmsi"), {"mmsi": mmsi})
    if vessel_id is not None:
        return int(vessel_id)
    alias_owner = conn.scalar(
        sa.text("""
            SELECT i.vessel_id
              FROM vessel_identifier i
             WHERE i.identifier_type = 'mmsi' AND i.value = :mmsi
               AND i.valid_to IS NULL
               AND EXISTS (
                   SELECT 1 FROM vessel_identifier p
                    WHERE p.vessel_id = i.vessel_id
                      AND p.identifier_type = 'mmsi'
                      AND p.is_primary AND p.valid_to IS NULL
               )
        """),
        {"mmsi": str(mmsi)},
    )
    return int(alias_owner) if alias_owner is not None else None


def _find_or_create_vessel(
    conn: Connection,
    *,
    mmsi: int,
    name: str,
    type_code: str,
    slug_name: str | None = None,
) -> int:
    """**A hajó megkeresése az MMSI-je alapján, vagy létrehozása.**

    **A `slug` a NÉVBŐL készül** (a `02` §8.1a) -> **a `slug_name` a
    slug alapja** (ha nincs megadva, a `name`) -> **a névnélkül
    először látott hajónál az MMSI** (a `generate_slug` visszaesése).

    **A `name` a `sort_name`-hez kell** (a `vessel_i18n`-be most nem
    írt névnél üres marad) -> **a `slug_name` ettől független.**

    **A névütközés** (egy másik hajó már ezt a slug-et viseli) ->
    **a `slug-mmsi` toldalék** -> **a meglévő hajóhoz NEM nyúlunk**
    (a mély link, a F-CAT-07).
    """
    import sqlalchemy as sa

    from duna.domain.slug import generate_slug
    from duna.domain.text import normalize_search_text

    vessel_id = _find_vessel_id(conn, mmsi)
    if vessel_id is not None:
        # **a hajótípus később kiderülhet** -> **a helyőrzőt frissítjük**
        _update_unknown_type(conn, vessel_id=int(vessel_id), type_code=type_code)
        return int(vessel_id)

    slug = generate_slug(name if slug_name is None else slug_name, mmsi)
    for candidate in (slug, f"{slug}-{mmsi}"):
        vessel_id = conn.scalar(
            sa.text("""
                INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code,
                                    operating_area, flag_country_code, status, verification_level)
                VALUES (:mmsi, :slug, :sort_name, :type_code, 'duna',
                        NULL, 'active', 'ais_partial')
                ON CONFLICT DO NOTHING
                RETURNING id
            """),
            {
                "mmsi": mmsi,
                "slug": candidate,
                "sort_name": normalize_search_text(name),
                "type_code": type_code,
            },
        )
        if vessel_id is not None:
            return int(vessel_id)
        vessel_id = _find_vessel_id(conn, mmsi)
        if vessel_id is not None:
            return int(vessel_id)
    raise RuntimeError(f"Cannot create a unique slug for MMSI {mmsi}")


def _write_static_vessel(
    conn: Connection,
    *,
    mmsi: int,
    name: str,
    callsign: str | None,
    type_code: str,
    source_id: int | None = None,
    insert_name: bool = True,
) -> None:
    import sqlalchemy as sa

    vessel_id = _find_or_create_vessel(
        conn,
        mmsi=mmsi,
        name=name if insert_name else "",
        type_code=type_code,
        # **a slug a NÉVBŐL készül** (a `02` §8.1a) -> **a névből
        # akkor is, ha a nevet most NEM írjuk be a `vessel_i18n`-be**
        # (az `insert_name=False` a megfigyelési útra bízza a nevet) ->
        # **a `sort_name` viszont üres marad** (azt a megfigyelési út
        # tölti fel).
        slug_name=name,
    )
    _guard_existing_identifiers(conn, vessel_id=vessel_id, mmsi=mmsi)
    if insert_name:
        conn.execute(
            sa.text("""
            INSERT INTO vessel_i18n (vessel_id, lang, name, description)
            VALUES (:vessel_id, 'hu', :name, NULL) ON CONFLICT DO NOTHING
        """),
            {"name": name, "vessel_id": vessel_id},
        )
    _ensure_mmsi_identifier(conn, vessel_id=vessel_id, mmsi=mmsi, source_id=source_id)
    if callsign:
        conn.execute(
            sa.text("""
                INSERT INTO vessel_identifier
                    (vessel_id, identifier_type, value, is_primary, origin, source_id)
                VALUES (:vessel_id, 'callsign', :callsign, false, 'ais', :source_id)
                ON CONFLICT DO NOTHING
            """),
            {"callsign": callsign, "vessel_id": vessel_id, "source_id": source_id},
        )
        # **A LAPOS `vessel.callsign` OSZLOPOT A TRIGGER TOLTI**
        # (a `trg_vessel_sync_identifiers` AFTER trigger) -> **a
        # loadernek nem kell a lapos oszlopot kezelnie** -> **a DB
        # garantalja a konzisztenciat**.


def _ensure_mmsi_identifier(
    conn: Connection, *, vessel_id: int, mmsi: int, source_id: int | None
) -> None:
    import sqlalchemy as sa

    conn.execute(
        sa.text("""
            INSERT INTO vessel_identifier
                (vessel_id, identifier_type, value, is_primary, origin, source_id)
            VALUES (:vessel_id, 'mmsi', :mmsi, true, 'ais', :source_id)
            ON CONFLICT DO NOTHING
        """),
        {"mmsi": str(mmsi), "vessel_id": vessel_id, "source_id": source_id},
    )
    # **A mellék-MMSI is aktív sor** (nem elsődleges) -> **a tulajdonos
    # ellenőrzése az `is_primary` szűrő nélkül** (különben a beérkező
    # mellék-MMSI-t ütközésként utasítaná el).
    identifier_owner = conn.scalar(
        sa.text("""
            SELECT vessel_id FROM vessel_identifier
            WHERE identifier_type = 'mmsi' AND value = :mmsi
              AND valid_to IS NULL
        """),
        {"mmsi": str(mmsi)},
    )
    if identifier_owner != vessel_id:
        raise RuntimeError(f"Active MMSI identifier {mmsi} does not belong to vessel {vessel_id}")


# **A NEM HAJÓ AIS-állomások MMSI-prefixei** (ITU-R M.1371):
# - `99` a segédeszköz (a lámpa, a bója) -> **a mérésben 106 lámpaállomás
#   volt (`992438xxx`)**;
# - `111` a SAR-repülő;
# - `970`/`972`/`974` az AIS SART / MOB / EPIRB vészjelző;
# - `00` a bázisállomás (a parti állomás) -> **ez a kilencjegyű formában
#   `00`-lal kezdődik, így a számértéke kisebb 100 000 000-nál -> **a
#   tartományellenőrzés már kizárja**; a prefix itt a szándékot dokumentálja.
#
# **A `98` NEM szerepel itt:** az a **segédeszköz a szülő hajóhoz** (a
# kikötői vontató, a pilóta hajója) -> **az is hajó** (a `decoder.py` is
# `auxiliary`-ként kezeli).
#
# **Ezek nem hajók** -> **nem kerülnek a `vessel` táblába.**
NON_VESSEL_MMSI_PREFIXES = ("00", "99", "111", "970", "972", "974")

# **A mérési adatbázis vételi-idő oszlopa** (a vevő verziójától függ:
# a `bud01` AIS-catcher v0.71 a `rxtime`-ot írja, a korábbi a
# `received_at`-ot) -> **a betöltő nem hardcode-olhatja egyiket sem.**
RECEPTION_COLUMNS = ("rxtime", "received_at", "rx_time", "timestamp", "ts")


def _is_vessel_mmsi(mmsi: int) -> bool:
    """**Csak a hajók MMSI-jét fogadjuk el** (a lámpa- és bázisállomásokat nem).

    **Csak a 9 jegyű, az ITU MID-táblában szereplő MID-del kezdődő MMSI
    lehet hajó** -> **a nem kiosztott MID** (pl. `444`, `658`, `779`,
    `924`) **és a rövid érték nem hoz létre hajót**.
    """
    from duna.domain.mmsi import mmsi_country_code

    return (
        100_000_000 <= mmsi <= 999_999_999
        and not str(mmsi).startswith(NON_VESSEL_MMSI_PREFIXES)
        and mmsi_country_code(mmsi) is not None
    )


def _reception_column(source: sqlite3.Connection) -> str:
    """**A mérési adatbázis `ais_message` táblájának vételi-idő oszlopa.**

    **A hiányzó oszlop NEM figyelmeztetés, hanem hiba:** csendes átugrással
    a betöltés üres adathalmazt termelne (exit 0), és a hibát csak sokáig
    nem vennénk észre.
    """
    # **a `PRAGMA table_info` a 2. oszlopban adja a nevét** (a sor_factory
    # függetlenül) -> `row[1]`
    columns = {row[1] for row in source.execute("PRAGMA table_info(ais_message)")}
    for candidate in RECEPTION_COLUMNS:
        if candidate in columns:
            return candidate
    raise SystemExit(
        "HIBA: a mérési adatbázis `ais_message` táblájában nincs vételi-idő oszlop "
        f"(a várt nevek: {', '.join(RECEPTION_COLUMNS)}; "
        f"a meglévő oszlopok: {', '.join(sorted(columns)) or 'nincs'})"
    )


def _vessel_id_map(conn: Connection) -> dict[int, int]:
    """A MMSI -> `vessel.id` leképezés **egy lekérdezésből**.

    **Az N+1 query minta elkerülése:** a betöltő több ezer AIS-üzenetet
    olvas -> **mindegyikhez egy külön `SELECT id FROM vessel WHERE mmsi
    = :mmsi` lekérdezés perceket jelentett** -> **a hajó-id-k egyszer
    betöltve egy dictbe** -> **a ciklusban csak egy dict-keresés**.

    **A mellék-MMSI-sorok is bekerülnek** (a `vessel_identifier` aktív
    MMSI-azonosítói, ha a hajónak van elsődleges MMSI-je) -> **a
    másodlagos MMSI üzenetei is a kanonikus hajóhoz kerülnek**.
    """
    import sqlalchemy as sa

    mapping = {
        int(mmsi): int(vessel_id)
        for mmsi, vessel_id in conn.execute(
            sa.text("SELECT mmsi, id FROM vessel WHERE mmsi IS NOT NULL")
        ).all()
    }
    for row in conn.execute(
        sa.text("""
            SELECT i.value, i.vessel_id
              FROM vessel_identifier i
             WHERE i.identifier_type = 'mmsi' AND i.valid_to IS NULL
               AND EXISTS (
                   SELECT 1 FROM vessel_identifier p
                    WHERE p.vessel_id = i.vessel_id
                      AND p.identifier_type = 'mmsi'
                      AND p.is_primary AND p.valid_to IS NULL
               )
        """)
    ):
        try:
            value = int(row[0])
        except (TypeError, ValueError):
            continue
        mapping.setdefault(value, int(row[1]))
    return mapping


def _load_detected_vessels(
    conn: Connection,
    source: sqlite3.Connection,
    source_id: int | None,
    seen: set[int],
    limit: int | None,
) -> int:
    """Create unnamed vessels from vessel-specific AIS reports, not shore stations."""
    loaded = 0
    for row in source.execute("""
        SELECT DISTINCT mmsi FROM ais_message
        WHERE type IN (1, 2, 3, 5, 6, 12, 14, 18, 19, 24, 25, 26, 27)
          AND mmsi IS NOT NULL
        ORDER BY mmsi
    """):
        mmsi = int(row["mmsi"])
        if mmsi in seen:
            continue
        if not _is_vessel_mmsi(mmsi):
            continue
        if limit and len(seen) >= limit:
            break
        vessel_id = _find_or_create_vessel(conn, mmsi=mmsi, name="", type_code=UNKNOWN_TYPE)
        _guard_existing_identifiers(conn, vessel_id=vessel_id, mmsi=mmsi)
        _ensure_mmsi_identifier(conn, vessel_id=vessel_id, mmsi=mmsi, source_id=source_id)
        seen.add(mmsi)
        loaded += 1
    return loaded


def _guard_existing_identifiers(
    conn: Connection,
    *,
    vessel_id: int,
    mmsi: int,
    known: Mapping[int, Mapping[str, object]] | None = None,
) -> None:
    """Refuse writes that would cause the existing sync trigger to discard core identifiers.

    **A `known` a hajok előre betöltött adatai** (a MMSI/ENI/IMO) ->
    **az `N+1` query minta elkerülése** -> **a `FOR UPDATE` a
    tranzakció elején lefutott** (a lock a tranzakció végéig megmarad).
    """
    import sqlalchemy as sa

    if known is not None and vessel_id in known:
        row = known[vessel_id]["vessel"]
        identifiers = known[vessel_id]["identifiers"]
    else:
        row = (
            conn.execute(
                sa.text("SELECT mmsi, eni, imo FROM vessel WHERE id = :id FOR UPDATE"),
                {"id": vessel_id},
            )
            .mappings()
            .one()
        )
        identifiers = dict(
            conn.execute(
                sa.text("""
                    SELECT identifier_type, value FROM vessel_identifier
                    WHERE vessel_id = :id AND is_primary AND valid_to IS NULL
                      AND identifier_type IN ('mmsi', 'eni', 'imo')
                """),
                {"id": vessel_id},
            ).all()
        )
    mmsi_matches = row["mmsi"] == mmsi and (
        "mmsi" not in identifiers or int(identifiers["mmsi"]) == mmsi
    )
    if not mmsi_matches:
        mmsi_matches = bool(
            conn.scalar(
                sa.text("""
                    SELECT 1
                      FROM vessel_identifier i
                     WHERE i.vessel_id = :vessel_id
                       AND i.identifier_type = 'mmsi' AND i.value = :mmsi
                       AND i.valid_to IS NULL
                       AND EXISTS (
                           SELECT 1 FROM vessel_identifier p
                            WHERE p.vessel_id = i.vessel_id
                              AND p.identifier_type = 'mmsi'
                              AND p.is_primary AND p.valid_to IS NULL
                       )
                """),
                {"vessel_id": vessel_id, "mmsi": str(mmsi)},
            )
        )
    if not mmsi_matches or any(
        row[kind] is not None and row[kind] != identifiers.get(kind) for kind in ("eni", "imo")
    ):
        raise RuntimeError(f"Vessel {vessel_id} has conflicting core identifiers; review required")


def _record_ais_observations(
    conn: Connection,
    pending: dict[tuple[int, str], Mapping[str, object]],
    *,
    vessel_id: int,
    source_id: int | None,
    observed_at: dt.datetime,
    values: Mapping[str, object],
) -> None:
    """Egy AIS-megfigyelés rögzítése a `vessel_data_origin`-ba.

    **A gyorsítás:** a `vessel_data_origin` a **hajnónkénti LEGUTOLSÓ**
    AIS-értéket tartja -> **egy régebbi megfigyelés nem írja felül az
    újat** -> **a `WHERE EXCLUDED.observed_at > ...` feltétel a DB-ben
    ismét ugyanazt teszi** -> **a `pending` gyűjtőben a régebbi érték
    eleve kiesik** -> **egy lekérdezés egy hajó minden mezőjére**.
    """

    for field, value in values.items():
        if value is None or value == "":
            continue
        key = (vessel_id, field)
        existing = pending.get(key)
        if existing is not None and existing["observed_at"] >= observed_at:
            # **A mar bent levo megyelgyel FRISSEBB** -> **nem irjuk
            # felul** (a `vessel_data_origin` a legfrissebb erteket tartja).
            continue
        pending[key] = {
            "id": vessel_id,
            "field": field,
            "value": str(value),
            "source_id": source_id,
            "observed_at": observed_at,
        }


def _flush_pending_origins(
    conn: Connection, pending: dict[tuple[int, str], Mapping[str, object]]
) -> int:
    """A felhalmozott AIS-megfigyelések egy lekérdezésben a DB-be.

    **A `ON CONFLICT ... WHERE EXCLUDED.observed_at > ...` feltétel
    megmarad** -> **a DB is eldobja a régebbi értéket**, ha egy másik
    forrás (pl. a kézi javítás) újabbat írt.
    """
    import sqlalchemy as sa

    records = list(pending.values())
    pending.clear()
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


def _record_canonical_dimensions(
    pending: dict[tuple[int, str], Mapping[str, object]],
    *,
    vessel_id: int,
    observed_at: dt.datetime,
    values: Mapping[str, object],
) -> None:
    """**A kanonikus méretek gyűjtése** (a hajótest méretei az AIS-ből).

    **A `vessel_id` + az oszlop a kulcs** -> **a frissebb megfigyelés
    nyer** (a `_record_ais_observations` mintája) -> **a határon túli
    érték kimarad** (a hibás adat nem buktatja el a betöltést).
    """
    for field, value in values.items():
        column = CANONICAL_DIMENSION_FIELDS.get(field)
        if column is None or value is None or value == "":
            continue
        number = float(value)
        if not 0 < number <= CANONICAL_DIMENSION_MAX[column]:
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


def _flush_canonical_dimensions(
    conn: Connection,
    pending: dict[tuple[int, str], Mapping[str, object]],
    *,
    source_id: int | None,
) -> int:
    """**A kanonikus `vessel.length_m` / `beam_m` / `draught_max_m`
    kitöltése az AIS-ből ÉS az eredet rögzítése.**

    **CSAK a még üres oszlop** (a `WHERE ... IS NULL`) -> **a meglévő
    értéket semmi nem írja felül** (a szerkesztői javítás és a CSV import
    elsőbbséget kap).

    **A MERÜLÉS A STATIKUS AIS-ÉRTÉKBŐL JÖN** (a 5-ös üzenet, 0,1 m) ->
    **a `draught_reference` az `RNW`** (a Duna-hajóknál) -> **a Balaton-
    hajóknál `unknown`** (a `ingest-terv` 9. pont 5: a Balatonnál az RNW-
    értelmezés nem érvényes) -> **a hajóadatlap megmondja, mire vonatkozik
    a merülés** -> **a referenciát a `COALESCE` csak az üres helyére
    írja** -> **a szerkesztői referencia megmarad**.

    **A NAPI CSV MERÜLÉSE NEM ERE**: a vevő `ais_state.draught` oszlopa
    **vegyes** (a statikus 0,1 m és a dinamikus 1 cm értékek is benne
    vannak) -> **a jelentése nem egyértelmű** -> **a napi betöltő nem
    írja a kanonikus mezőbe**.

    **A KANONIKUS EREDET-SOR** (a `vessel_data_origin` `length_m` /
    `beam_m` / `draught_max_m` sora, `ais` eredettel) -> **a hajóadatlap
    megmondja, honnan van az érték** -> **a szerkesztő döntése megmarad**
    (a meglévő eredet-sort nem érintjük) -> **nincs örök konfliktus**.

    **A REFERENCIA EREDET-SORA IS** (a `draught_reference` sora) -> **a
    hajóadatlap a "Merülés referencia" soránál is forrást mutat** ->
    **a `NOT EXISTS` miatt a szerkesztő döntése (amelynek van
    eredet-sora) megmarad**.
    """
    import sqlalchemy as sa

    rows = list(pending.values())
    pending.clear()
    if not rows:
        return 0
    for column in ("length_m", "beam_m", "draught_max_m"):
        column_rows = [row for row in rows if row["column"] == column]
        if not column_rows:
            continue
        # **a merülésnél a referenciát is beállítjuk** (a terület dönti
        # el: a Duna -> `RNW`, a Balaton -> `unknown`) -> **de CSAK az
        # üres helyére** (a `COALESCE`) -> **a szerkesztői referencia
        # megmarad** (a szerkesztő mindig ír eredet-sort -> a hiányzó
        # eredet-sor a betöltőt jelöli).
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
                sa.text(f"""
                    UPDATE vessel SET {assignment}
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
            if column != "draught_max_m":
                continue
            # **A REFERENCIA EREDET-SORA** -> **a hajóadatlap a "Merülés
            # referencia" soránál is forrást mutat** (a `draught_max_m`
            # mellett) -> **a `NOT EXISTS` védi a szerkesztő döntését**
            # (a szerkesztő mindig ír eredet-sort -> az eredet-sor a
            # döntés jelölője) -> **a betöltő csak a saját döntését
            # rögzíti** -> **a referencia és a merülés ugyanazt a forrást
            # mutatja** -> **nincs hamis "nincs forrás megadva"**.
            conn.execute(
                sa.text("""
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


def _load_ais_observations(
    conn: Connection,
    source: sqlite3.Connection,
    pending: dict[tuple[int, str], Mapping[str, object]],
    source_id: int | None,
    allowed_mmsis: set[int] | None = None,
    *,
    dimensions: dict[tuple[int, str], Mapping[str, object]],
) -> None:
    """Keep received AIS values distinct from curated vessel characteristics."""

    from duna.domain.text import is_valid_ais_name
    from duna.ingest.decoder import (
        bits_to_int,
        decode_class_b_extended,
        decode_class_b_static,
        decode_inland_static,
        decode_static,
        decode_text_field,
        payload_to_bits,
    )
    from duna.ingest.frames import assemble_frames

    reception_column = _reception_column(source)
    # **A hajó-id-k EGY lekérdezésből** (az `N+1` query minta elkerülése)
    vessel_ids = _vessel_id_map(conn)
    events: list[Mapping[str, int | str]] = []
    for row in source.execute("SELECT * FROM ais_message WHERE type IN (5, 8, 19, 24) ORDER BY id"):
        if len(events) >= 500:
            _record_quality_events(conn, events)
            events.clear()
        if row["mmsi"] is None:
            continue
        mmsi = int(row["mmsi"])
        if not _is_vessel_mmsi(mmsi) or (allowed_mmsis is not None and mmsi not in allowed_mmsis):
            continue
        vessel_id = vessel_ids.get(mmsi)
        if vessel_id is None:
            continue
        frame, invalid = assemble_frames((row["nmea"] or "").split("\n"))
        if invalid or frame is None:
            continue
        try:
            observed_at = _parse_timestamp(row[reception_column])
        except ValueError:
            events.append(
                {"entity_id": int(row["id"]), "detail": "invalid AIS reception timestamp"}
            )
            continue
        try:
            if row["type"] == 5:
                report = decode_static(frame.payload, frame.fill_bits, physical=True)
                if report.message_type != 5:
                    raise ValueError("AIS message type mismatch")
                values = {
                    "ais.5.ais_version": report.ais_version,
                    "ais.5.imo": report.imo,
                    "ais.5.name": report.shipname,
                    "ais.5.callsign": report.callsign,
                    "ais.5.ship_type": report.ship_type or None,
                    "ais.5.length_m": report.length_m,
                    "ais.5.beam_m": report.beam_m,
                    "ais.5.draught_m": report.draught_m,
                    "ais.5.destination": report.destination,
                    "ais.5.eta_month": report.eta_month,
                    "ais.5.eta_day": report.eta_day,
                    "ais.5.eta_hour": report.eta_hour,
                    "ais.5.eta_minute": report.eta_minute,
                    "ais.5.position_device": report.epfd or None,
                    "ais.5.to_bow_m": report.to_bow,
                    "ais.5.to_stern_m": report.to_stern,
                    "ais.5.to_port_m": report.to_port,
                    "ais.5.to_starboard_m": report.to_starboard,
                    "ais.5.dte": int(report.dte),
                }
            elif row["type"] == 8:
                bits = payload_to_bits(frame.payload, frame.fill_bits, physical=True)
                if len(bits) < 56:
                    raise ValueError("short AIS binary header")
                if bits_to_int(bits, 0, 6) != 8:
                    raise ValueError("AIS message type mismatch")
                if bits_to_int(bits, 40, 10) != 200 or bits_to_int(bits, 50, 6) != 10:
                    continue
                inland = decode_inland_static(frame.payload, frame.fill_bits, physical=True)
                values = {
                    "ais.inland.eni": inland.eni,
                    "ais.inland.convoy_length_m": inland.length_m,
                    "ais.inland.convoy_beam_m": inland.beam_m,
                    "ais.inland.vessel_type": inland.vessel_type,
                    "ais.inland.hazardous_cargo": inland.hazardous_cargo,
                    "ais.inland.draught_m": inland.draught_m,
                    "ais.inland.loaded": inland.loaded,
                    "ais.inland.speed_quality": inland.speed_quality,
                    "ais.inland.course_quality": inland.course_quality,
                    "ais.inland.heading_quality": inland.heading_quality,
                }
            elif row["type"] == 19:
                extended = decode_class_b_extended(frame.payload, frame.fill_bits, physical=True)
                bits = payload_to_bits(frame.payload, frame.fill_bits, physical=True)
                values = {
                    "ais.19.name": extended.name,
                    "ais.19.ship_type": extended.vessel_type,
                    "ais.19.length_m": extended.length_m,
                    "ais.19.beam_m": extended.beam_m,
                    "ais.19.position_device": extended.position_device,
                    "ais.19.position_accuracy": bits_to_int(bits, 56, 1),
                    "ais.19.utc_second": bits_to_int(bits, 133, 6),
                    "ais.19.to_bow_m": bits_to_int(bits, 271, 9),
                    "ais.19.to_stern_m": bits_to_int(bits, 280, 9),
                    "ais.19.to_port_m": bits_to_int(bits, 289, 6),
                    "ais.19.to_starboard_m": bits_to_int(bits, 295, 6),
                    "ais.19.raim": extended.raim,
                    "ais.19.dte": extended.dte,
                    "ais.19.assigned": extended.assigned,
                }
            else:
                class_b = decode_class_b_static(frame.payload, frame.fill_bits, physical=True)
                values = {
                    "ais.24.name": class_b.name,
                    "ais.24.callsign": class_b.callsign,
                    "ais.24.ship_type": class_b.vessel_type,
                    "ais.24.length_m": class_b.length_m,
                    "ais.24.beam_m": class_b.beam_m,
                    "ais.24.mothership_mmsi": class_b.mothership_mmsi,
                }
                if class_b.part == 1:
                    bits = payload_to_bits(frame.payload, frame.fill_bits, physical=True)
                    values.update(
                        {
                            "ais.24.vendor_id": decode_text_field(frame.payload, 48, 18),
                            "ais.24.model_code": bits_to_int(bits, 66, 4),
                            "ais.24.serial_code": bits_to_int(bits, 70, 20),
                        }
                    )
                if class_b.part == 1 and not str(class_b.mmsi).startswith("98"):
                    values.update(
                        {
                            "ais.24.to_bow_m": bits_to_int(bits, 132, 9),
                            "ais.24.to_stern_m": bits_to_int(bits, 141, 9),
                            "ais.24.to_port_m": bits_to_int(bits, 150, 6),
                            "ais.24.to_starboard_m": bits_to_int(bits, 156, 6),
                        }
                    )
        except ValueError:
            events.append(
                {
                    "entity_id": int(row["id"]),
                    "detail": _decoder_error_detail(int(row["type"])),
                }
            )
            continue
        for name_field in ("ais.5.name", "ais.19.name", "ais.24.name"):
            name_value = values.get(name_field)
            if name_value is not None and not is_valid_ais_name(str(name_value)):
                values.pop(name_field)
        _record_ais_observations(
            conn,
            pending,
            vessel_id=int(vessel_id),
            source_id=source_id,
            observed_at=observed_at,
            values=values,
        )
        # **a kanonikus méretoszlopok** (a `vessel.length_m` / `beam_m`)
        # -> **csak a még üres oszlop** (a flush feltétele)
        _record_canonical_dimensions(
            dimensions,
            vessel_id=int(vessel_id),
            observed_at=observed_at,
            values=values,
        )
    if events:
        _record_quality_events(conn, events)


def _load_position_observations(
    conn: Connection,
    source: sqlite3.Connection,
    pending: dict[tuple[int, str], Mapping[str, object]],
    source_id: int | None,
    allowed_mmsis: set[int] | None = None,
) -> None:
    """Keep additional raw fields from the latest valid reports of each position family."""

    from duna.ingest.decoder import bits_to_int, payload_to_bits
    from duna.ingest.frames import assemble_frames

    reception_column = _reception_column(source)
    # **A hajó-id-k EGY lekérdezésből** (az `N+1` query minta elkerülése)
    vessel_ids = _vessel_id_map(conn)

    invalid_count = 0
    # **A LEGFRISSEBB üzenet hajónként és családonként** ->
    # **a `MAX(id)` a SQLite-ban** (a `ais_message.id` a beérkezési
    # sorrend) -> **a rendezés NEM kell** -> **a dekódolás a ~1 700
    # legfrissebb üzenetre korlátozódik** (a 1 492 000 helyett).
    #
    # **A `vessel_data_origin` a legfrissebb értéket tartja** -> **a
    # gyűjtő a frissebb `observed_at`-ot tartja** -> **a sorrend nem
    # befolyásolja a végeredményt.**
    # **A CSALÁD az 1/2/3-as üzeneteket vonja össze** (a `family=1`) ->
    # **a `GROUP BY` a családon** (nem a `type`-on) -> **a kulcs egyezik
    # a kereséssel** -> **a legfrissebb üzenet mindegyik családban megvan**.
    # **A CSALÁD az 1/2/3-as üzeneteket vonja össze** (a `family=1`) ->
    # **családonként az első DEKÓDOLHATÓ üzenet nyer**.
    #
    # **A `id DESC` a sorrend** (a beérkezési sorrend fordított) -> **a
    # rendezés az indexen fut** (gyors) -> **a dekódolás csak a ~570
    # utolsó üzenetre korlátozódik** (a hibásak kivételével).
    #
    # **MIÉRT NEM A `MAX(id)`:** **a beérkezési sorrend nem azonos a
    # vételi idővel** -> **ha a legutolsó üzenet hibás (a hibás frame),
    # a jó adata nem kerülne be** -> **a dekódolás sikertelensége nem
    # nyelheti el a jó megfigyelést**.
    #
    # **A `vessel_data_origin` a legfrissebb értéket tartja** -> **a
    # gyűjtő a frissebb `observed_at`-ot tartja** -> **a sorrend nem
    # befolyásolja a végeredményt.**
    seen_families: set[tuple[int, int]] = set()
    for row in source.execute(
        f"SELECT id, mmsi, type, nmea, {reception_column} FROM ais_message "
        "WHERE type IN (1, 2, 3, 18, 27) AND mmsi IS NOT NULL "
        "ORDER BY id DESC"
    ):
        mmsi = int(row["mmsi"])
        message_type = int(row["type"])
        family = 1 if message_type in (1, 2, 3) else message_type
        if (mmsi, family) in seen_families:
            continue
        if not _is_vessel_mmsi(mmsi):
            continue
        if allowed_mmsis is not None and mmsi not in allowed_mmsis:
            continue
        try:
            observed_at = _parse_timestamp(row[reception_column])
            frame, invalid = assemble_frames((row["nmea"] or "").split("\n"))
            if invalid or frame is None:
                raise ValueError("invalid or incomplete AIS frame")
            bits = payload_to_bits(frame.payload, frame.fill_bits, physical=True)
            minimum_length = 96 if message_type == 27 else 168
            if len(bits) < minimum_length or bits_to_int(bits, 0, 6) != message_type:
                raise ValueError("invalid AIS position payload")
        except ValueError:
            invalid_count += 1
            continue
        vessel_id = vessel_ids.get(mmsi)
        if vessel_id is None:
            raise RuntimeError(f"Vessel for AIS position MMSI {mmsi} was not created")
        # **A család megjelölve** (a SIKERES dekódolás után) -> **a
        # következő (régebbi) üzenet már nem kerül feldolgozásra** ->
        # **a hibás üzenet dekódolási hibája nem nyelheti el a jó
        # megfigyelést** (a hiba esetén a család NEM jelölődik meg).
        seen_families.add((mmsi, family))
        if family == 1:
            turn = bits_to_int(bits, 42, 8)
            values = {
                "ais.class_a.nav_status": bits_to_int(bits, 38, 4),
                "ais.class_a.turn_code": turn - 256 if turn >= 128 else turn,
                "ais.class_a.position_accuracy": bits_to_int(bits, 60, 1),
                "ais.class_a.utc_second": bits_to_int(bits, 137, 6),
                "ais.class_a.maneuver": bits_to_int(bits, 143, 2),
                "ais.class_a.raim": bits_to_int(bits, 148, 1),
                "ais.class_a.radio": bits_to_int(bits, 149, 19),
            }
        elif family == 18:
            values = {
                "ais.18.position_accuracy": bits_to_int(bits, 56, 1),
                "ais.18.utc_second": bits_to_int(bits, 133, 6),
                "ais.18.cs": bits_to_int(bits, 141, 1),
                "ais.18.display": bits_to_int(bits, 142, 1),
                "ais.18.dsc": bits_to_int(bits, 143, 1),
                "ais.18.band": bits_to_int(bits, 144, 1),
                "ais.18.msg22": bits_to_int(bits, 145, 1),
                "ais.18.assigned": bits_to_int(bits, 146, 1),
                "ais.18.raim": bits_to_int(bits, 147, 1),
                "ais.18.radio": bits_to_int(bits, 148, 20),
            }
        else:
            values = {
                "ais.27.position_accuracy": bits_to_int(bits, 38, 1),
                "ais.27.raim": bits_to_int(bits, 39, 1),
                "ais.27.nav_status": bits_to_int(bits, 40, 4),
                "ais.27.gnss": bits_to_int(bits, 94, 1),
            }
        _record_ais_observations(
            conn,
            pending,
            vessel_id=int(vessel_id),
            source_id=source_id,
            observed_at=observed_at,
            values=values,
        )
    if invalid_count:
        print(
            f"FIGYELMEZTETÉS: {invalid_count} hibás AIS pozícióüzenet nem használható",
            file=sys.stderr,
        )


def _load_inland_identifiers(
    conn: Connection,
    source: sqlite3.Connection,
    source_id: int | None,
    allowed_mmsis: set[int] | None = None,
) -> int:
    """Add unambiguous ENIs from inland AIS messages."""
    import sqlalchemy as sa

    from duna.ingest.decoder import bits_to_int, decode_inland_static, payload_to_bits
    from duna.ingest.frames import assemble_frames

    events: list[Mapping[str, int | str]] = []
    event_count = 0
    created = 0
    reception_column = _reception_column(source)
    # **A hajok EGY lekérdezésben** (a `FOR UPDATE` a tranzakció elején
    # -> **a konkurencia-védelem változatlan**) -> **a ciklusban nincs
    # kulcslekérdezés** (a 46 647 helyett egy).
    vessel_rows = {
        int(row._mapping["mmsi"]): row._mapping
        for row in conn.execute(
            sa.text("SELECT id, mmsi, eni, imo FROM vessel WHERE mmsi IS NOT NULL FOR UPDATE")
        )
    }
    # **A mellék-MMSI-sorok is** (a `vessel_identifier` aktív MMSI-azonosítói)
    # -> **a másodlagos MMSI üzenetei is a kanonikus hajóhoz kerülnek**.
    rows_by_id = {int(row["id"]): row for row in vessel_rows.values()}
    for identifier_row in conn.execute(
        sa.text("""
            SELECT i.vessel_id, i.value
              FROM vessel_identifier i
             WHERE i.identifier_type = 'mmsi' AND i.valid_to IS NULL
               AND EXISTS (
                   SELECT 1 FROM vessel_identifier p
                    WHERE p.vessel_id = i.vessel_id
                      AND p.identifier_type = 'mmsi'
                      AND p.is_primary AND p.valid_to IS NULL
               )
        """)
    ):
        try:
            alias_mmsi = int(identifier_row[1])
        except (TypeError, ValueError):
            continue
        owner_row = rows_by_id.get(int(identifier_row[0]))
        if owner_row is not None:
            vessel_rows.setdefault(alias_mmsi, owner_row)
    # **Az azonosítók EGY lekérdezésben** -> **a `vessel_id` -> az
    # azonosítók leképezés** -> **a guard N+1 nélkül**.
    identifiers_by_vessel: dict[int, dict[str, object]] = {}
    for ident_row in conn.execute(
        sa.text("""
            SELECT vessel_id, identifier_type, value FROM vessel_identifier
            WHERE is_primary AND valid_to IS NULL
              AND identifier_type IN ('mmsi', 'eni', 'imo')
        """)
    ):
        mapping = ident_row._mapping
        identifiers_by_vessel.setdefault(int(mapping["vessel_id"]), {})[
            str(mapping["identifier_type"])
        ] = mapping["value"]
    # **A `known` a guardhoz** (a `vessel` sor + az azonosítók együtt).
    known_vessels: dict[int, Mapping[str, object]] = {
        int(row["id"]): {
            "vessel": {"mmsi": row["mmsi"], "eni": row["eni"], "imo": row["imo"]},
            "identifiers": identifiers_by_vessel.get(int(row["id"]), {}),
        }
        for row in vessel_rows.values()
    }
    vessels_by_mmsi = vessel_rows
    for row in source.execute("SELECT * FROM ais_message WHERE type = 8 ORDER BY id"):
        if len(events) >= 500:
            _record_quality_events(conn, events)
            event_count += len(events)
            events.clear()
        frame, invalid = assemble_frames((row["nmea"] or "").split("\n"))
        if invalid or frame is None:
            events.append(
                {"entity_id": int(row["id"]), "detail": "parser_error: invalid inland AIS frame"}
            )
            continue
        try:
            bits = payload_to_bits(frame.payload, frame.fill_bits, physical=True)
            if len(bits) < 56:
                raise ValueError("short AIS binary header")
            if bits_to_int(bits, 0, 6) != 8:
                raise ValueError("AIS message type mismatch")
            if bits_to_int(bits, 40, 10) != 200 or bits_to_int(bits, 50, 6) != 10:
                continue
            report = decode_inland_static(frame.payload, frame.fill_bits, physical=True)
        except ValueError:
            events.append(
                {
                    "entity_id": int(row["id"]),
                    "detail": _decoder_error_detail(int(row["type"])),
                }
            )
            continue
        if row["mmsi"] is None:
            continue
        mmsi = int(row["mmsi"])
        if not _is_vessel_mmsi(mmsi) or (allowed_mmsis is not None and mmsi not in allowed_mmsis):
            continue
        try:
            observed_at = _parse_timestamp(row[reception_column])
        except ValueError:
            events.append(
                {"entity_id": int(row["id"]), "detail": "invalid AIS reception timestamp"}
            )
            continue
        vessel = vessels_by_mmsi.get(mmsi)
        if vessel is None:
            vessel_id = _find_or_create_vessel(conn, mmsi=mmsi, name="", type_code=UNKNOWN_TYPE)
            _guard_existing_identifiers(conn, vessel_id=vessel_id, mmsi=mmsi)
            _ensure_mmsi_identifier(conn, vessel_id=vessel_id, mmsi=mmsi, source_id=source_id)
            created += 1
            vessel = conn.execute(
                sa.text("SELECT id, eni FROM vessel WHERE id = :id FOR UPDATE"),
                {"id": vessel_id},
            ).one()
            vessels_by_mmsi[mmsi] = vessel
        if report.eni is None:
            continue
        vessel_id = int(vessel.id)
        _guard_existing_identifiers(conn, vessel_id=vessel_id, mmsi=mmsi, known=known_vessels)
        if vessel.eni is not None and vessel.eni != report.eni:
            events.append(
                {"entity_id": int(row["id"]), "detail": "identifier_conflict: inland AIS ENI"}
            )
            continue
        other_vessel = conn.scalar(
            sa.text("SELECT id FROM vessel WHERE eni = :eni AND id <> :vessel_id"),
            {"eni": report.eni, "vessel_id": vessel_id},
        )
        if other_vessel is not None:
            events.append(
                {"entity_id": int(row["id"]), "detail": "identifier_conflict: inland AIS ENI"}
            )
            continue
        owner = conn.execute(
            sa.text("""
                SELECT vessel_id, is_primary FROM vessel_identifier
                WHERE identifier_type = 'eni' AND value = :eni AND valid_to IS NULL
            """),
            {"eni": report.eni},
        ).one_or_none()
        if owner is not None and (owner.vessel_id != vessel_id or not owner.is_primary):
            events.append(
                {"entity_id": int(row["id"]), "detail": "identifier_conflict: inland AIS ENI"}
            )
            continue
        if owner is None:
            inserted = conn.scalar(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin, source_id)
                    VALUES (:vessel_id, 'eni', :eni, true, 'ais', :source_id)
                    ON CONFLICT DO NOTHING RETURNING vessel_id
                """),
                {"vessel_id": vessel_id, "eni": report.eni, "source_id": source_id},
            )
            if inserted != vessel_id:
                events.append(
                    {"entity_id": int(row["id"]), "detail": "identifier_conflict: inland AIS ENI"}
                )
                continue
        conn.execute(
            sa.text("""
                INSERT INTO vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, source_id, observed_at)
                VALUES (:vessel_id, 'eni', 'ais', :eni, :source_id, :observed_at)
                ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                              source_id = EXCLUDED.source_id,
                              observed_at = EXCLUDED.observed_at
                WHERE EXCLUDED.observed_at > vessel_data_origin.observed_at
            """),
            {
                "vessel_id": vessel_id,
                "eni": report.eni,
                "source_id": source_id,
                "observed_at": observed_at,
            },
        )
    if events:
        _record_quality_events(conn, events)
    event_count += len(events)
    if event_count:
        print(
            f"FIGYELMEZTETÉS: {event_count} belvízi AIS hibát vagy azonosítóütközést rögzítettünk",
            file=sys.stderr,
        )
    return created


def _load_ais_names_and_callsigns(
    conn: Connection,
    source: sqlite3.Connection,
    source_id: int | None,
    allowed_mmsis: set[int] | None = None,
) -> None:
    """Import the latest AIS name and Class B callsign without replacing existing data."""
    import sqlalchemy as sa

    from duna.domain.text import is_valid_ais_name, normalize_search_text
    from duna.ingest.decoder import decode_class_b_extended, decode_class_b_static, decode_static
    from duna.ingest.frames import assemble_frames

    if (
        source.execute("SELECT 1 FROM ais_message WHERE type IN (5, 19, 24) LIMIT 1").fetchone()
        is None
    ):
        return
    reception_column = _reception_column(source)
    # **A hajó-id-k EGY lekérdezésből** (az `N+1` query minta elkerülése)
    vessel_ids = _vessel_id_map(conn)

    def sortable_timestamp(value: object) -> str | None:
        try:
            return _parse_timestamp(value).isoformat(timespec="microseconds")
        except ValueError:
            return None

    source.create_function("ais_reception_order", 1, sortable_timestamp, deterministic=True)
    seen: set[tuple[int, int]] = set()
    events: list[Mapping[str, int | str]] = []
    event_count = 0
    for row in source.execute(
        "SELECT * FROM ais_message WHERE type IN (5, 19, 24) "
        f"ORDER BY ais_reception_order({reception_column}) DESC, id DESC"
    ):
        if len(events) >= 500:
            _record_quality_events(conn, events)
            event_count += len(events)
            events.clear()
        if row["mmsi"] is None:
            continue
        mmsi = int(row["mmsi"])
        if not _is_vessel_mmsi(mmsi) or (allowed_mmsis is not None and mmsi not in allowed_mmsis):
            continue
        try:
            observed_at = _parse_timestamp(row[reception_column])
        except ValueError:
            events.append(
                {"entity_id": int(row["id"]), "detail": "invalid AIS reception timestamp"}
            )
            continue
        frame, invalid = assemble_frames((row["nmea"] or "").split("\n"))
        if invalid or frame is None:
            events.append(
                {
                    "entity_id": int(row["id"]),
                    "detail": (
                        "parser_error: invalid or incomplete AIS frame"
                        if row["type"] == 5
                        else f"parser_error: invalid AIS {row['type']} frame"
                    ),
                }
            )
            continue
        try:
            if row["type"] == 5:
                static = decode_static(frame.payload, frame.fill_bits, physical=True)
                if static.message_type != 5:
                    raise ValueError("AIS message type mismatch")
                part, value = 0, static.shipname
            else:
                decoder = decode_class_b_extended if row["type"] == 19 else decode_class_b_static
                report = decoder(frame.payload, frame.fill_bits, physical=True)
                part = report.part
                value = report.name if part == 0 else report.callsign
        except ValueError:
            events.append(
                {
                    "entity_id": int(row["id"]),
                    "detail": _decoder_error_detail(int(row["type"])),
                }
            )
            continue
        if not value or (mmsi, part) in seen:
            continue
        if part == 0 and not is_valid_ais_name(value):
            events.append(
                {
                    "entity_id": int(row["id"]),
                    "detail": f"invalid AIS {row['type']} name",
                }
            )
            continue
        seen.add((mmsi, part))
        vessel_id = vessel_ids.get(mmsi)
        if vessel_id is None:
            raise RuntimeError(f"Vessel for AIS {row['type']} MMSI {mmsi} was not created")
        if part == 0:
            existing_names = conn.execute(
                sa.text("SELECT lang, name FROM vessel_i18n WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).all()
            if not existing_names:
                conn.execute(
                    sa.text(
                        "INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (:id, 'hu', :name)"
                    ),
                    {"id": vessel_id, "name": value},
                )
                conn.execute(
                    sa.text("UPDATE vessel SET sort_name = :name WHERE id = :id"),
                    {"id": vessel_id, "name": normalize_search_text(value)},
                )
                field_name = "name.hu"
            elif not any(name == value for _, name in existing_names):
                events.append(
                    {
                        "entity_id": int(row["id"]),
                        "detail": f"field_conflict: AIS {row['type']} name",
                    }
                )
                field_name = "name.hu"
            else:
                field_name = f"name.{next(lang for lang, name in existing_names if name == value)}"
        else:
            existing_callsigns = (
                conn.execute(
                    sa.text("""
                    SELECT value FROM vessel_identifier
                    WHERE vessel_id = :id AND identifier_type = 'callsign' AND valid_to IS NULL
                """),
                    {"id": vessel_id},
                )
                .scalars()
                .all()
            )
            if existing_callsigns and value not in existing_callsigns:
                events.append(
                    {"entity_id": int(row["id"]), "detail": "identifier_conflict: AIS 24 callsign"}
                )
            if not existing_callsigns:
                inserted = conn.scalar(
                    sa.text("""
                        INSERT INTO vessel_identifier
                            (vessel_id, identifier_type, value, is_primary, origin, source_id)
                        VALUES (:id, 'callsign', :value, false, 'ais', :source_id)
                        ON CONFLICT DO NOTHING RETURNING vessel_id
                    """),
                    {"id": vessel_id, "value": value, "source_id": source_id},
                )
                if inserted != vessel_id:
                    events.append(
                        {
                            "entity_id": int(row["id"]),
                            "detail": "identifier_conflict: AIS 24 callsign",
                        }
                    )
            field_name = "callsign"
        conn.execute(
            sa.text("""
                INSERT INTO vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, source_id, observed_at)
                VALUES (:id, :field, 'ais', :value, :source_id, :observed_at)
                ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                              source_id = EXCLUDED.source_id,
                              observed_at = EXCLUDED.observed_at
                WHERE EXCLUDED.observed_at > vessel_data_origin.observed_at
            """),
            {
                "id": vessel_id,
                "field": field_name,
                "value": value,
                "source_id": source_id,
                "observed_at": observed_at,
            },
        )
    if events:
        _record_quality_events(conn, events)
    event_count += len(events)
    if event_count:
        print(
            f"FIGYELMEZTETÉS: {event_count} AIS 5/19/24 hibát vagy ütközést rögzítettünk",
            file=sys.stderr,
        )


def _load_last_receptions(
    conn: Connection, source: sqlite3.Connection, allowed_mmsis: set[int] | None = None
) -> None:
    """Keep the latest valid receiver timestamp separately from position timestamps."""
    import sqlalchemy as sa

    reception_column = _reception_column(source)
    latest: dict[int, dt.datetime] = {}
    events: list[Mapping[str, int | str]] = []
    event_count = 0
    for row in source.execute(
        f"SELECT id, mmsi, {reception_column} FROM ais_message WHERE mmsi IS NOT NULL"
    ):
        mmsi = int(row["mmsi"])
        if not _is_vessel_mmsi(mmsi) or (allowed_mmsis is not None and mmsi not in allowed_mmsis):
            continue
        try:
            timestamp = _parse_timestamp(row[reception_column])
        except ValueError:
            events.append(
                {"entity_id": int(row["id"]), "detail": "invalid AIS reception timestamp"}
            )
            if len(events) >= 500:
                _record_quality_events(conn, events)
                event_count += len(events)
                events.clear()
            continue
        if mmsi not in latest or timestamp > latest[mmsi]:
            latest[mmsi] = timestamp
    for mmsi, timestamp in latest.items():
        vessel_id = _find_vessel_id(conn, mmsi)
        if vessel_id is None:
            continue
        vessel = conn.execute(
            sa.text("SELECT id, last_ais_received_at FROM vessel WHERE id = :id FOR UPDATE"),
            {"id": vessel_id},
        ).one_or_none()
        if vessel is None or (
            vessel.last_ais_received_at is not None and vessel.last_ais_received_at >= timestamp
        ):
            continue
        _guard_existing_identifiers(conn, vessel_id=int(vessel.id), mmsi=mmsi)
        conn.execute(
            sa.text("UPDATE vessel SET last_ais_received_at = :ts WHERE id = :id"),
            {"id": vessel.id, "ts": timestamp},
        )
    if events:
        _record_quality_events(conn, events)
    event_count += len(events)
    if event_count:
        print(f"FIGYELMEZTETÉS: {event_count} érvénytelen AIS vételi idő", file=sys.stderr)


def load_measurement(
    db_path: pathlib.Path,
    database_url: str,
    limit: int | None = None,
    *,
    source_code: str | None = None,
) -> int:
    """A mérési adat betöltése a PostgreSQL-be.

    **A `limit` a FELDOLGOZOTT hajók max. száma** (a katalógusban) ->
    **a pozíció-batch-ben ugyanez a `limit` a pozíció-SOROK max.
    száma** (a `load_positions`) -> **a CLI `--help` szövege ezt
    mondja ki.**

    **A pozíciók a `vessel` táblába mennek** (a `0036` migráció utána
    a `position` előzménytábla nem létezik) -> **a `load_positions` a
    `vessel.last_*` mezőit frissíti** -> **a legfrissebb pozíció nyer,
    a régebbi nem írja felül**.

    **A visszatérés:** a FELDOLGOZOTT hajók száma (a már létező hajók
    is beleszámítanak -> **az újonnan létrehozott hajók száma a
    kiírásban külön**).
    """
    sys.path.insert(0, str(REPO_ROOT / "apps" / "api" / "src"))
    import sqlalchemy as sa

    # **A felhalmozott AIS-megfigyelések** (a `vessel_id` + a
    # `field_name` a kulcs) -> **a tranzakció LOKÁLIS változója** ->
    # **egy másik betöltés adatai nem kerülnek bele** ->
    # **a flush a tranzakció végén, egy lekérdezésben**.
    pending_origins: dict[tuple[int, str], Mapping[str, object]] = {}

    # **A felhalmozott kanonikus méretek** (a `vessel_id` + az oszlop a
    # kulcs) -> **ugyanaz a tranzakciós életciklus** (a flush a tranzakció
    # végén, egy lekérdezésben).
    pending_dimensions: dict[tuple[int, str], Mapping[str, object]] = {}

    # **a `shiptype` -> a `vessel_type.code`** (a 02 seedből)
    plan = REPO_ROOT / "db" / "ddl" / "schema-source.md"
    type_by_ais_code = parse_seed(plan)

    # The receiver's message-row MMSI is authoritative for linking;
    # an aggregated ais_state row is not required for a detection.
    sql = """
        SELECT m.id AS message_id,
               m.mmsi,
               m.nmea
          FROM ais_message m
         WHERE m.type = 5 AND m.mmsi IS NOT NULL
          ORDER BY m.id DESC
    """

    from duna.domain.text import is_valid_ais_name
    from duna.ingest.decoder import decode_static
    from duna.ingest.frames import assemble_frames

    seen: set[int] = set()
    invalid_frames = 0
    missing_frames = 0
    decode_errors = 0
    with closing(sqlite3.connect(f"file:{db_path}?immutable=1", uri=True)) as con:
        con.row_factory = sqlite3.Row
        # **A hiányzó vételi-idő oszlop hiba, nem figyelmeztetés:**
        # csendes átugrással üres adathalmaz keletkezne, exit 0-val.
        _reception_column(con)
        raw_rows = iter(con.execute(sql))
        first = next(raw_rows, None)
        engine = sa.create_engine(database_url.replace("+asyncpg", "+psycopg"))
        loaded = 0
        try:
            with engine.begin() as conn:
                source_id = None
                if source_code is not None:
                    source_id = conn.scalar(
                        sa.text("SELECT id FROM data_source WHERE code = :code AND active"),
                        {"code": source_code},
                    )
                    if source_id is None:
                        raise ValueError(f"Unknown or inactive data source: {source_code}")
                # **az újonnan létrehozott hajók száma** (a `vessel`
                # tábla mérete előtte és utána) -> **a feldolgozott és a
                # létrehozott hajónak nem ugyanaz a száma** (a
                # újrafuttatás nem hoz létre új hajót).
                vessels_before = int(conn.scalar(sa.text("SELECT count(*) FROM vessel")) or 0)
                quality_events: list[Mapping[str, int | str]] = []
                initial_rows = () if first is None else (first,)
                for row in itertools.chain(initial_rows, raw_rows):
                    if len(quality_events) >= 500:
                        _record_quality_events(conn, quality_events)
                        quality_events.clear()
                    mmsi = int(row["mmsi"])
                    if not _is_vessel_mmsi(mmsi):
                        continue
                    frame, invalid = assemble_frames((row["nmea"] or "").split("\n"))
                    if invalid:
                        invalid_frames += 1
                    if invalid or frame is None:
                        quality_events.append(
                            {
                                "entity_id": int(row["message_id"]),
                                "detail": "parser_error: invalid or incomplete AIS frame",
                            }
                        )
                    if frame is None:
                        missing_frames += 1
                        continue
                    if mmsi in seen:
                        continue
                    try:
                        report = decode_static(frame.payload, frame.fill_bits, physical=True)
                    except ValueError:
                        decode_errors += 1
                        quality_events.append(
                            {
                                "entity_id": int(row["message_id"]),
                                "detail": "decoder_error: invalid static AIS payload",
                            }
                        )
                        continue
                    raw_name = report.shipname.strip()
                    name = raw_name if raw_name and is_valid_ais_name(raw_name) else ""
                    # **a hajótípus a névtől függetlenül ismert lehet**
                    # -> **a névnélküli üzenet is hordozhatja** ->
                    # **a `vessel_type_code`-ot így nem dobjuk el.**
                    ais_code = int(report.ship_type) if report.ship_type is not None else None
                    type_code = (
                        type_by_ais_code.get(ais_code, UNKNOWN_TYPE)
                        if ais_code is not None
                        else UNKNOWN_TYPE
                    )
                    if not name:
                        vessel_id = _find_or_create_vessel(
                            conn, mmsi=mmsi, name="", type_code=type_code
                        )
                        _guard_existing_identifiers(conn, vessel_id=vessel_id, mmsi=mmsi)
                        _ensure_mmsi_identifier(
                            conn, vessel_id=vessel_id, mmsi=mmsi, source_id=source_id
                        )
                        seen.add(mmsi)
                        loaded += 1
                        if limit and loaded >= limit:
                            break
                        continue
                    seen.add(mmsi)
                    _write_static_vessel(
                        conn,
                        mmsi=mmsi,
                        name=name,
                        callsign=report.callsign.strip() or None,
                        type_code=type_code,
                        source_id=source_id,
                        # **A nevet a megfigyelési út írja be** (a vételi
                        # idővel, a legfrissebb üzenetből) -> **a statikus
                        # körben nem**, különben a régebbi 5-ös üzenet
                        # győzne a 19-es/24-esnél.
                        insert_name=False,
                    )
                    loaded += 1
                    if limit and loaded >= limit:
                        break
                _record_quality_events(conn, quality_events)
                loaded += _load_detected_vessels(conn, con, source_id, seen, limit)
                loaded += _load_inland_identifiers(conn, con, source_id, seen if limit else None)
                _load_ais_names_and_callsigns(conn, con, source_id, seen if limit else None)
                _load_last_receptions(conn, con, seen if limit else None)
                _load_ais_observations(
                    conn,
                    con,
                    pending_origins,
                    source_id,
                    seen if limit else None,
                    dimensions=pending_dimensions,
                )
                _load_position_observations(
                    conn, con, pending_origins, source_id, seen if limit else None
                )
                # **A felhalmozott AIS-megfigyelések kiírása** (egy lekérdezés
                # a hajónkénti legfrissebb értékekre) -> **a ciklusban nem
                # megy DB-munka** -> **a betöltés percek helyett másodpercek**
                written_origins = _flush_pending_origins(conn, pending_origins)
                # **a kanonikus méretek** (a `vessel.length_m` / `beam_m` /
                # `draught_max_m`) -> **csak a még üres oszlop** -> **a
                # meglévő érték megmarad** -> **a kitöltött érték eredete
                # is rögzül** (a `vessel_data_origin`)
                written_dimensions = _flush_canonical_dimensions(
                    conn, pending_dimensions, source_id=source_id
                )
                vessels_after = int(conn.scalar(sa.text("SELECT count(*) FROM vessel")) or 0)

            if invalid_frames or missing_frames or decode_errors:
                print(
                    "FIGYELMEZTETÉS: statikus AIS-üzenetek feldolgozása: "
                    f"{invalid_frames} rekordban hibás fragmentum, "
                    f"{missing_frames} rekordban nincs teljes frame, "
                    f"{decode_errors} dekódolási hiba",
                    file=sys.stderr,
                )
            # **a feldolgozott és az újonnan létrehozott hajók száma
            # külön** -> **az újrafuttatás ugyanazt a feldolgozott
            # számot írja ki, de nem hoz létre új hajót.**
            print(
                f"a feldolgozott hajók: {loaded} "
                f"(ebből {vessels_after - vessels_before} újonnan létrehozott)"
            )
            print(f"a rögzített AIS-mezőértékek: {written_origins}")
            print(f"a kitöltött kanonikus méretek: {written_dimensions}")
            loaded_positions = load_positions(engine, db_path, limit)
            print(f"a betöltött pozíció-megfigyelések: {loaded_positions}")
            return loaded
        finally:
            engine.dispose()


def _parse_timestamp(value) -> dt.datetime:
    """**A mérési SQLite időbélyegének parse-olása**.

    Az időzóna nélküli mérési idő UTC; az időzónás datetime értékeket
    UTC-re alakítjuk.
    """
    import datetime as dt

    if isinstance(value, dt.datetime):
        return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)
    text_value = str(value).strip()
    try:
        parsed = dt.datetime.fromisoformat(text_value)
    except ValueError:
        parsed = None
    if parsed is not None:
        return parsed.replace(tzinfo=dt.UTC) if parsed.tzinfo is None else parsed.astimezone(dt.UTC)
    for fmt in ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return dt.datetime.strptime(text_value, fmt).replace(tzinfo=dt.UTC)
        except ValueError:
            continue
    raise ValueError(f"ismeretlen idoformatum: {text_value!r}")


def load_positions(engine, db_path: pathlib.Path, limit: int | None = None) -> int:
    """**A legutolsó pozíció betöltése** a `vessel` táblába (a `0036`).

    **A `position` előzménytábla megszűnt** (a `0036` migráció) ->
    **a katalógusnak a hajók LEGUTALSÓ pozíciója kell** -> **ez a
    függvény a `vessel.last_*` mezőit frissíti**.

    **A FORRÁS:** a mérési SQLite `ais_position` táblája (a vevő már
    dekódolva adja a lat/lon/speed/course-t) **a `ais_message`-hez
    csatlakoztatva** (a vételi-idő oszlop az időbélyeg; a neve a vevő
    verziójától függ: `rxtime`/`received_at`).

    **A MMSI a `vessel.mmsi`** -> **a `vessel_id` a `vessel.id`** -> **a
    MMSI->id leképezés a betöltés elején**.

    **A `COPY` A GYORS TÖMELEGES BETÖLTÉS** (a `psycopg` `copy()` ->
    a PostgreSQL `COPY ... FROM STDIN`) -> **egy STAGING tábla** (a
    `COPY` ide megy) -> **azután egy `INSERT ... SELECT ... ON CONFLICT
    ... DO UPDATE`** (a dedup + az upsert).

    **A FRISSEBB NYER:** a stagingből a **`DISTINCT ON (vessel_id)`**
    kiválasztja a legfrissebb pozíciót hajónként -> **a `WHERE
    EXCLUDED.last_position_ts > vessel.last_position_ts`** feltétel ->
    **a régebbi megfigyelés NEM írja felül az újat** -> **a két
    telephely átfedése nem veszít adatot**.

    **A fizikailag lehetetlen értékek** (a lat/lon 91-180 fok, a SOG
    0-60 m/s felett, a COG/heading 360) -> **`None`** (a `04` §7) ->
    **a DB `CHECK` constraintjei nem buktathatják el a batch-et**.

    **A `limit` itt SOR-limit** (a betöltendő pozícióüzenetek száma),
    **nem hajószám** -> **a `load_measurement` a hajók számával
    korlátoz.**

    **A hibás időbélyeg nem buktatja el a batch-et** -> **a
    `data_quality_event` esemény a hibás sorra** -> **a sor kimarad, a
    többi betöltődik**.

    **A tranzakciók:** **a katalógus (a hajók, az azonosítók, a
    megfigyelések) és a pozíciók KÜLÖN tranzakcióban** -> **a
    pozíciós batch hibája nem vonja vissza a katalógust** -> **a
    betöltés ezért kétszer futtatható** (a `vessel.last_position_ts`
    feltétel miatt az upsert idempotens).
    """
    sys.path.insert(0, str(REPO_ROOT / "apps" / "api" / "src"))
    import sqlalchemy as sa

    # --- a hajo id-k ---
    with engine.connect() as conn:
        vessel_ids = _vessel_id_map(conn)
    if not vessel_ids:
        return 0

    written = 0
    with (
        closing(sqlite3.connect(f"file:{db_path}?immutable=1", uri=True)) as con,
        engine.begin() as conn,
    ):
        con.row_factory = sqlite3.Row
        reception_column = _reception_column(con)
        sql = f"""
            SELECT m.id,
                   m.mmsi,
                   m.{reception_column},
                   m.type,
                   p.lat,
                   p.lon,
                   p.speed,
                   p.course,
                   p.heading
              FROM ais_message m
              JOIN ais_position p ON p.msg_id = m.id
             WHERE m.type IN (1, 2, 3, 18, 19, 27)
        """
        if limit:
            sql += f" LIMIT {int(limit)}"
        rows = con.execute(sql)

        conn.execute(
            sa.text(
                """
                CREATE TEMP TABLE position_stage (
                    vessel_id bigint NOT NULL,
                    ts timestamptz NOT NULL,
                    msg_type smallint,
                    sog_mps numeric(5,2),
                    cog_deg numeric(5,2),
                    heading_deg numeric(5,2),
                    lat_e7 integer,
                    lon_e7 integer,
                    -- **a pont WKT szövegen** -> **a `ST_` függvények
                    -- nélkül is működik** (a PostGIS nélküli
                    -- fejlesztői `pgserver` esetén is) -> **a
                    -- `geometry` oszlop a szöveges bemenetet elfogadja**.
                    geom_wkt text
                ) ON COMMIT DROP
                """
            )
        )

        raw = conn.connection
        copy_sql = (
            "COPY position_stage "
            "(vessel_id, ts, msg_type, sog_mps, cog_deg, heading_deg, lat_e7, lon_e7, "
            "geom_wkt) "
            "FROM STDIN"
        )
        events: list[Mapping[str, int | str]] = []
        with raw.cursor().copy(copy_sql) as copy:
            for row in rows:
                try:
                    stamp = _parse_timestamp(row[reception_column])
                except ValueError:
                    # **A hibás időbélyeg nem buktatja el a batch-et** ->
                    # **a sor kimarad, az esemény rögzül** (a négy
                    # másik adatminőségi hely ugyanígy jár el) ->
                    # **a többi sor betöltődik.**
                    events.append(
                        {"entity_id": int(row["id"]), "detail": "invalid AIS reception timestamp"}
                    )
                    continue
                vessel_id = vessel_ids.get(int(row["mmsi"]))
                if vessel_id is None:
                    continue
                lat = _sanitize(row["lat"], -90.0, 90.0)
                lon = _sanitize(row["lon"], -180.0, 180.0)
                if lat is None or lon is None:
                    continue
                speed_knots = row["speed"]
                # The highest AIS speed code means "at least", not an exact speed.
                # **A 27-es üzenet SOG mezője 12 bites** (a 10 bites
                # `1022` -> "102.2 csomó vagy több") -> **a legnagyobb
                # kód `4094` -> "409.4 csomó vagy több"** -> **a 409.35
                # csomós limit a 102.15-ös limit 12 bites mintája.**
                speed_limit = 409.35 if row["type"] == 27 else 102.15
                valid_speed = _sanitize(speed_knots, 0.0, speed_limit, inclusive_max=False)
                speed = _sanitize(
                    None if valid_speed is None else valid_speed * (1852 / 3600),
                    0.0,
                    60.0,
                    inclusive_max=False,
                )
                lat_e7 = round(lat * 10_000_000)
                lon_e7 = round(lon * 10_000_000)
                copy.write_row(
                    (
                        vessel_id,
                        stamp,
                        int(row["type"]),
                        speed,
                        _sanitize(row["course"], 0.0, 360.0),
                        _sanitize(row["heading"], 0.0, 360.0),
                        lat_e7,
                        lon_e7,
                        # **a WKT pont** -> **a `ST_` függvények nélkül**
                        f"POINT({lon_e7 / 10_000_000:.7f} {lat_e7 / 10_000_000:.7f})",
                    )
                )
                written += 1

        # **a `COPY` alatt nem futtatható másik parancs** -> **az
        # események a `COPY` után mennek ki** (a többi helyen a
        # `data_quality_event` a hibás üzenetre hivatkozik).
        for index in range(0, len(events), 500):
            _record_quality_events(conn, events[index : index + 500])
        if events:
            print(
                f"FIGYELMEZTETÉS: {len(events)} érvénytelen AIS vételi idő a pozíciók között",
                file=sys.stderr,
            )

        # **A LEGFRISSEBB POZÍCIÓ HAJÓNKÉNT** -> **a `DISTINCT ON`
        # kiválasztja** -> **az upsert a `vessel` táblára** ->
        # **a régebbi megfigyelés nem írja felül az újat**.
        #
        # **A `nav_status` a szöveges AIS navigációs állapot** -> **a
        # `vessel.last_nav_status` egész** -> **az állapot kódja nem
        # áll rendelkezésre** -> **NULL marad** (a `04` §5 a
        # navigációs állapotot szövegként tárolja -> **a termék
        # modellje nem kérdezi**).
        # **A `vessel.id` egy `GENERATED ALWAYS AS IDENTITY` oszlop** ->
        # **nem adhatunk meg neki explicit értéket** -> **a `vessel`
        # meglévő sorát frissítjük** (nem `INSERT`) ->
        # **a stagingből a hajónkénti legfrissebb pozíciót egy
        # `UPDATE ... FROM`-mel írjuk be**.
        #
        # **A FRISSEBB NYER:** a `WHERE` feltétel (a `vessel` jelenlegi
        # `last_position_ts`-e vs. a stagingből jövő `ts`) ->
        # **a régebbi megfigyelés nem írja felül az újat**.
        conn.execute(
            sa.text(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (s.vessel_id)
                           s.vessel_id,
                           s.ts,
                           s.lat_e7,
                           s.lon_e7,
                           s.sog_mps,
                           s.cog_deg,
                           s.heading_deg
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
                       last_ais_received_at = GREATEST(
                           v.last_ais_received_at, l.ts)
                  FROM latest l
                 WHERE l.vessel_id = v.id
                   AND (v.last_position_ts IS NULL OR v.last_position_ts < l.ts)
                """
            )
        )

        # **A pont KÜLÖN update-ben** -> **a `WHERE` feltétel (a
        # `pg_typeof`) a `ST_` hívás ELŐTT** fut -> **ahol nincs
        # PostGIS (a fejlesztői `pgserver`), a `WHERE` hamis** ->
        # **a `ST_MakePoint` nem értékelődik ki** -> **a `last_geom`
        # NULL marad** -> **a koordináták a `last_lat_e7`/`last_lon_e7`
        # oszlopokban vannak** (a termék ezeket használja).
        conn.execute(
            sa.text(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (s.vessel_id)
                           s.vessel_id, s.ts, s.lat_e7, s.lon_e7, s.geom_wkt
                      FROM position_stage s
                     ORDER BY s.vessel_id, s.ts DESC
                )
                UPDATE vessel v
                   SET last_geom = l.geom_wkt
                  FROM latest l
                 WHERE l.vessel_id = v.id
                   AND (v.last_position_ts IS NULL OR v.last_position_ts < l.ts)
                   AND l.geom_wkt IS NOT NULL
                """
            )
        )

    return written


def _sanitize(value, low: float, high: float, inclusive_max: bool = True):
    """**A fizikailag lehetetlen értékek -> `None`** (a `04` §7).

    **A DB `CHECK` constraintjei** (a `position_sog_check` stb.)
    **megérlnek** -> **a betöltés nem hagyhatja, hogy egy hibás sor
    elbuktassa a WHOLE batch-et.**

    **A nem számérték** (a vevő SQLite-jében szöveg is lehet) ->
    **`None`** (ismeretlen) -> **soha nem kivétel.**
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    ok = low <= number <= high if inclusive_max else low <= number < high
    return number if ok else None


def main() -> int:
    """A betöltő."""
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--db",
        type=pathlib.Path,
        help="a mérési SQLite fájl (a default: a legutóbbi a /opt/data/martin/work/ais-data/)",
    )
    ap.add_argument(
        "--limit",
        type=int,
        help=(
            "a betöltendő hajók max. száma a katalógusban; "
            "a pozíció-batch-ben a betöltendő pozíció-SOROK max. száma "
            "(a `vessel.last_*` mezőkre író upsert)"
        ),
    )
    ap.add_argument("--source-code", help="a mérési adat igazolt, aktív data_source kódja")
    args = ap.parse_args()

    db_path = args.db
    if db_path is None:
        candidates = sorted(
            DEFAULT_DB_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        if not candidates:
            print(f"HIBA: nincs mérési adat a {DEFAULT_DB_DIR}-ben")
            return 2
        db_path = candidates[0]

    if not db_path.exists():
        print(f"HIBA: a mérési adat nem létezik: {db_path}")
        return 2

    import os

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("HIBA: a DATABASE_URL nincs beállítva")
        return 2

    print(f"a mérési adat: {db_path}")
    if args.source_code is None:
        print(
            "FIGYELMEZTETÉS: a mérési forrás nincs megadva; az eredet ismeretlen", file=sys.stderr
        )
    load_measurement(db_path, url, args.limit, source_code=args.source_code)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
