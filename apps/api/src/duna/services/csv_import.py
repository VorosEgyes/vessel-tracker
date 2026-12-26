"""A hajólista CSV importja (a F-ADM-07).

**Egy lépéses:** a feltöltés azonnal írja a hibátlan sorokat → **a hibás
sorok kimaradnak, és a válasz felsorolja őket** → **nincs staging és
nincs külön jóváhagyás**.

**A szabályrendszer** (a fejléc, az ENI, a méretek, a vízterület) a
`duna.domain.csv_vessels` modulból jön → **az offline elővalidátor és az
import ugyanazt használja**.

**A konvenciók** a mérési betöltő mintáját követik (a `scripts/dev/
load_measurement.py`): a név a `'hu'` sorba kerül, a `sort_name` a
normalizált név, a `slug` a normalizált név (ütközésnél az ENI-utótag), és
az eredet `operator_claimed` (az üzemeltető maga állítja).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)
from duna.domain.csv_vessels import Issue, issue, parse_rows
from duna.domain.slug import generate_slug
from duna.domain.text import normalize_search_text

# **A CSV-ből beírható mezők** (a `vessel` oszlopai) -> **az üres érték
# nem módosít semmit** -> **csak a kitöltött mezők íródnak.**
NUMERIC_FIELDS = ("length_m", "beam_m", "draught_max_m")
IMPORT_FIELDS = NUMERIC_FIELDS


@dataclass
class ImportResult:
    """Az import eredménye (a hibák a hibás sorokat jelölik)."""

    written: int = 0
    skipped: int = 0
    records: int = 0
    errors: list[Issue] = field(default_factory=list)


async def import_vessel_csv(
    factory: async_sessionmaker[AsyncSession], *, data: bytes, actor_id: int
) -> ImportResult:
    """Write the usable CSV rows and report the skipped ones."""
    if actor_id <= 0:
        raise ValueError("An actor is required")
    rows, errors, records = parse_rows(data)
    result = ImportResult(records=records, errors=list(errors))
    if not rows:
        result.skipped = records
        return result
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        for index, row in rows:
            outcome = await _write_row(session, index=index, row=row)
            if outcome == "written":
                result.written += 1
                continue
            # **A HIBA MEZŐJE** -> **a hiba oka is a kimenetel**
            # (a `07` §3.6: a sor es a hibaja is a valaszban).
            field = {
                "unknown": None,
                "unknown_type": "hajotipus_code",
                "unknown_operator": "operator_legal_name",
                "ambiguous_operator": "operator_legal_name",
                "invalid_name": "name",
                "slug_conflict": "name",
            }.get(outcome)
            code = "unknown_reference" if outcome == "unknown" else outcome
            result.errors.append(issue(index, field, code))
        # **A `skipped` a validáción elesett sorokat is számolja** ->
        # **a `records` és a `written` különbsége** (a validációs hibák
        # a `parse_rows`-ból, a referencihibák a `_write_row`-ból jönnek).
        result.skipped = max(result.records - result.written, 0)
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'INSERT', 'vessel_import', CAST(NULL AS bigint),
                        jsonb_build_object('operation', 'csv_import',
                                           'written', CAST(:written AS integer),
                                           'skipped', CAST(:skipped AS integer),
                                           'records', CAST(:records AS integer)))
            """),
            {
                "actor_id": actor_id,
                "written": result.written,
                "skipped": result.skipped,
                "records": result.records,
            },
        )
    return result


async def _write_row(session: AsyncSession, *, index: int, row: dict[str, str]) -> str:
    """Write one CSV row; a row with an unknown reference is skipped."""
    type_code = row["hajotipus_code"].strip()
    known_type = await session.scalar(
        text("SELECT code FROM public.vessel_type WHERE code = :code"),
        {"code": type_code},
    )
    if known_type is None:
        return "unknown_type"
    operator_id = None
    operator_name = row["operator_legal_name"].strip()
    if operator_name:
        # **A `legal_name` nem egyedi** -> **a kétértelmű találat nem ír
        # véletlenszerű üzemeltetőt** -> **a sor kimarad**.
        operator_ids = (
            (
                await session.execute(
                    text(
                        "SELECT id FROM public.operator WHERE legal_name = :name "
                        "ORDER BY id LIMIT 2"
                    ),
                    {"name": operator_name},
                )
            )
            .scalars()
            .all()
        )
        if not operator_ids:
            return "unknown_operator"
        if len(operator_ids) > 1:
            return "ambiguous_operator"
        operator_id = operator_ids[0]

    eni = row["eni"].strip()
    name = row["name"].strip()
    area = row["area"].strip()
    sort_name = normalize_search_text(name)
    if not sort_name:
        # **A NEV NORMALIZALAS UTAN IS URES** (pl. a "!!!" vagy a "___")
        # -> **a slug nem generalhato** -> **a sor hibas, NEM a fajl**
        # -> **a hiba sor-szintu eredmeny** (a `07` §3.6: "a hibas sorok
        # kimaradnak") -> **a fajl tobbi sora megmarad**.
        return "invalid_name"
    vessel_id = await session.scalar(
        text("SELECT id FROM public.vessel WHERE eni = :eni"), {"eni": eni}
    )
    if vessel_id is None:
        slug = generate_slug(name)
        for candidate in (slug, f"{slug}-{eni}"):
            vessel_id = await session.scalar(
                text("""
                    INSERT INTO public.vessel
                        (eni, slug, sort_name, vessel_type_code, operating_area,
                         operator_id, status, verification_level)
                    VALUES (:eni, :slug, :sort_name, :type_code, :area,
                            CAST(:operator_id AS bigint), 'active', 'operator_claimed')
                    ON CONFLICT DO NOTHING
                    RETURNING id
                """),
                {
                    "eni": eni,
                    "slug": candidate,
                    "sort_name": sort_name,
                    "type_code": type_code,
                    "area": area,
                    "operator_id": operator_id,
                },
            )
            if vessel_id is not None:
                break
        if vessel_id is None:
            vessel_id = await session.scalar(
                text("SELECT id FROM public.vessel WHERE eni = :eni"), {"eni": eni}
            )
            if vessel_id is None:
                # **A SLUG-UGYODES** (a ket jeloltevaronyj egymasba
                # csuszik) -> **a hiba oka NEM az ismeretlen referencia**
                # -> **a kulon kimenetel megmondja, hol a hiba**.
                return "slug_conflict"

    await session.execute(
        text("""
            INSERT INTO public.vessel_i18n (vessel_id, lang, name, description)
            VALUES (:vessel_id, 'hu', :name, NULL)
            ON CONFLICT (vessel_id, lang) DO UPDATE SET name = EXCLUDED.name
        """),
        {"vessel_id": vessel_id, "name": name},
    )
    # **A MEGLEVO HAJO ATNEVEZESE** -> **a `sort_name` a KERESES KULCS**
    # (a `vessel_repo.py` a `sort_name`-et illeszti az ekezet-foldt
    # kereshez) -> **a trigger CSAK az URES `sort_name`-t tolti** ->
    # **a regi kulcs masat nem keresheti az uj neven** -> **a normalizalt
    # alapot itt frissiteni kell**.
    await session.execute(
        text("UPDATE public.vessel SET sort_name = :sort_name WHERE id = :vessel_id"),
        {"sort_name": sort_name, "vessel_id": vessel_id},
    )
    await session.execute(
        text("""
            INSERT INTO public.vessel_identifier
                (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:vessel_id, 'eni', :value, true, 'operator_claimed')
            ON CONFLICT DO NOTHING
        """),
        {"vessel_id": vessel_id, "value": eni},
    )

    measurements = {
        field: Decimal(row[field].strip()) for field in NUMERIC_FIELDS if row[field].strip()
    }
    if measurements:
        assignments = ", ".join(f"{field} = :{field}" for field in measurements)
        await session.execute(
            text(f"UPDATE public.vessel SET {assignments} WHERE id = :vessel_id"),
            {"vessel_id": vessel_id, **measurements},
        )
    if operator_id is not None:
        await session.execute(
            text(
                "UPDATE public.vessel SET operator_id = CAST(:operator_id AS bigint) "
                "WHERE id = :vessel_id"
            ),
            {"operator_id": operator_id, "vessel_id": vessel_id},
        )

    origins: dict[str, str | None] = dict.fromkeys(NUMERIC_FIELDS)
    for field_name, value in measurements.items():
        origins[field_name] = str(value)
    if operator_id is not None:
        origins["operator_id"] = str(operator_id)
    # **A név eredete is rögzül** -> **ha más forrásból már van aktív
    # eredet**, a konfliktus listája mutatja (az `operator_claimed`
    # melletti `editorial`/`ais` sor megmarad).
    origins["name.hu"] = name
    for field_name, snapshot in origins.items():
        if snapshot is None:
            continue
        await session.execute(
            text("""
                INSERT INTO public.vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, observed_at,
                     confidence, is_current)
                VALUES (:vessel_id, :field_name, 'operator_claimed',
                        CAST(:value_snapshot AS text), now(), 1.0, true)
                ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                              observed_at = EXCLUDED.observed_at,
                              confidence = EXCLUDED.confidence
            """),
            {
                "vessel_id": vessel_id,
                "field_name": field_name,
                "value_snapshot": snapshot,
            },
        )
    return "written"
