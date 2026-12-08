"""Global vessel search, with area isolation and identifier priority."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import ColumnElement

from duna.db.models import Vessel, VesselIdentifier
from duna.domain.text import (
    literal_search_matches,
    normalize_literal_search_text,
    normalize_search_text,
)
from duna.repositories.expressions import active_identifier_match, vessel_name
from duna.repositories.vessel_repo import VesselFilters, build_vessel_query, vessel_list_item
from duna.schemas.vessel import VesselListItem


def _callsign_match(raw: str) -> ColumnElement[bool]:
    """**A HIVOJEL RESZLEGES EGYEZESE** (a 2026-12-07-i
    hajoadatlap-egyszerusites) -> **a hivojel a `vessel_identifier`
    tablaban van** -> **a lapos `vessel.callsign` oszlop HALOTT
    volt** (egyik loader sem irta) -> **a `icontains` NULL-on SOHA
    nem talalt** -> **a hivojelre keresés nem mukodott**.

    **A `EXISTS` alforma** -> **a `vessel_identifier_active_uniq` indexet
    hasznalja** (nem egy JOIN-t a `Vessel`-hez) -> **a keresés a
    `Vessel` halo sugaraban marad** (a korábbi `Vessel.callsign`
    oszlopra nem kell index).
    """
    return exists(
        select(VesselIdentifier.id)
        .where(
            VesselIdentifier.vessel_id == Vessel.id,
            VesselIdentifier.valid_to.is_(None),
            VesselIdentifier.identifier_type == "callsign",
            VesselIdentifier.value.icontains(raw, autoescape=True),
        )
        .correlate(Vessel)
    )


@dataclass(frozen=True, slots=True)
class SearchParams:
    area: str
    q: str
    lang: str = "hu"
    limit: int = 20


def _base_select(params: SearchParams) -> Select[Any]:
    return build_vessel_query(VesselFilters(area=params.area, lang=params.lang)).order_by(None)


def _name_match(raw: str, lang: str) -> ColumnElement[bool]:
    normalized = normalize_search_text(raw)
    name = vessel_name(lang)
    conditions: list[ColumnElement[bool]] = [
        name.icontains(raw, autoescape=True),
        # **A HIVOJEL A `vessel_identifier` TABLABAN VAN** (a 2026-12-07-i
        # hajoadatlap-egyszerusites) -> **a lapos `vessel.callsign`
        # oszlop HALOTT volt** (egyik loader sem irta) -> **a
        # `icontains` NULL-on SOHA nem talalt** -> **a hivojelre
        # keresés nem mukodott** -> **most a tablabol jon** ->
        # **a `vessel_identifier_active_uniq` indexet hasznalja**.
        active_identifier_match(raw),
        _callsign_match(raw),
    ]
    if normalized:
        conditions.extend(
            [
                Vessel.sort_name.contains(normalized, autoescape=True),
                name.icontains(normalized, autoescape=True),
            ]
        )
    return or_(*conditions)


async def _literal_matches(
    session: AsyncSession, params: SearchParams, raw: str, limit: int
) -> list[VesselListItem]:
    name = func.coalesce(vessel_name(params.lang), Vessel.sort_name)
    symbols = set(raw) & {"%", "_"}
    # **A HIVOJEL A `vessel_identifier` TABLABAN VAN** (a 2026-12-07-i
    # hajoadatlap-egyszerusites) -> **a lapos `vessel.callsign` oszlop
    # HALOTT volt** (egyik loader sem irta) -> **a jokeres egyezes
    # (a `%`/`_`) is a lapos oszlopon futott** -> **a hivojelre
    # keresés nem mukodott** -> **a hivojel most alkquestion jon**
    # -> **a `vessel_identifier_active_uniq` indexet hasznalja**.
    callsign = (
        select(VesselIdentifier.value)
        .where(
            VesselIdentifier.vessel_id == Vessel.id,
            VesselIdentifier.valid_to.is_(None),
            VesselIdentifier.identifier_type == "callsign",
        )
        .limit(1)
        .correlate(Vessel)
        .scalar_subquery()
    )
    stmt = (
        _base_select(params)
        .add_columns(
            name.label("search_name"),
            callsign.label("search_callsign"),
            Vessel.sort_name.label("search_sort_name"),
        )
        .where(
            or_(
                and_(*(name.contains(symbol, autoescape=True) for symbol in symbols)),
                and_(*(callsign.contains(symbol, autoescape=True) for symbol in symbols)),
            )
        )
        .order_by(Vessel.sort_name, Vessel.id)
    )
    query = normalize_literal_search_text(raw)
    matches: list[VesselListItem] = []
    last_sort: str | None = None
    last_id = 0
    while True:
        page = stmt
        if last_sort is not None:
            page = page.where(
                or_(
                    Vessel.sort_name > last_sort,
                    and_(Vessel.sort_name == last_sort, Vessel.id > last_id),
                )
            )
        rows = (await session.execute(page.limit(100))).all()
        for row in rows:
            if any(
                text is not None and literal_search_matches(text, query)
                for text in (row.search_name, row.search_callsign)
            ):
                matches.append(vessel_list_item(row, params.lang))
                if len(matches) == limit:
                    return matches
        if len(rows) < 100:
            return matches
        last_sort, last_id = rows[-1].search_sort_name, rows[-1].id


async def search(
    session: AsyncSession, params: SearchParams
) -> tuple[list[VesselListItem], int | None, bool]:
    """A globális kereső.

    **A visszatérés:** `(a találatok, a teljes darabszám vagy None, van-e
    több oldal)`.

    **NINCS MÁSIK TERÜLET-LEKÉRDEZÉS** (a korábbi `area_hint` ág) →
    **az R1-ben egyetlen terület publikálódik** (a `funkcio-leiras` §1)
    → **a másik terület létezése sem árulkodhat** → **a `meta`-ban
    nincs `area_hint`** → **a kliens nem tudja meg, hogy a Balatonon
    van-e találat.**
    """
    raw = params.q.strip()
    if not raw:
        raise ValueError("a keresoszoveg nem lehet ures")

    identifier_stmt = _base_select(params).where(active_identifier_match(raw)).order_by(Vessel.id)
    rows = (await session.execute(identifier_stmt.limit(params.limit + 1))).all()
    if rows:
        count_stmt = select(func.count()).select_from(identifier_stmt.order_by(None).subquery())
        total = (await session.execute(count_stmt)).scalar_one()
        return (
            [vessel_list_item(row, params.lang) for row in rows[: params.limit]],
            total,
            len(rows) > params.limit,
        )

    if "%" in raw or "_" in raw:
        items = await _literal_matches(session, params, raw, params.limit + 1)
        return items[: params.limit], None, len(items) > params.limit

    name_stmt = (
        _base_select(params)
        .where(_name_match(raw, params.lang))
        .order_by(Vessel.sort_name, Vessel.id)
    )
    rows = (await session.execute(name_stmt.limit(params.limit + 1))).all()
    items = [vessel_list_item(row, params.lang) for row in rows[: params.limit]]
    return items, None, len(rows) > params.limit
