"""A katalóguslista lekérdezése (a 03 §3.1, §5.2).

**A JOIN-ek (a 03 §5.2 táblázata):**
- a `vessel` (a `id`, a `slug`, a `status`, az `operating_area`);
- a `vessel_i18n` (a `name`) — a nyelvenkénti JOIN;
- a `vessel_type` + a `vessel_type_i18n` (a `vessel_type_name`);
- a `operator` + a `operator_i18n` (a `operator_name`);
- a `vessel_identifier` (a `identifier`, az `identifier_type`);
- **a `vessel_verification` nézet** (a SZÁMÍTOTT `verification_level`).

**A `verification_level` a SZÁMÍTOTT érték** (a `bori` reviewer C-8
findingje) → **a tárolt `vessel.verification_level`-lal szemben a
nézet a hiteles** → **a `verification_source` jelzi, ha a tárolt
eltér** (`stored_stale`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import ColumnElement

from duna.db.models import (
    Vessel,
    VesselI18n,
    VesselIdentifier,
    VesselPhoto,
    VesselType,
)
from duna.db.views import VESSEL_LAST_POSITION, VESSEL_VERIFICATION
from duna.domain.areas import PUBLISHED_AREA
from duna.domain.mmsi import mmsi_country_code
from duna.domain.text import (
    NAME_WHITESPACE,
    literal_search_matches,
    normalize_literal_search_text,
    normalize_search_text,
)
from duna.repositories.expressions import (
    active_identifier_match,
    display_identifier_id,
    operator_name,
    vessel_category_code,
    vessel_category_name,
    vessel_display_name,
    vessel_name,
    vessel_type_name,
)
from duna.schemas.common import TranslationFallback
from duna.schemas.vessel import VesselListItem

MOVING_FRESHNESS_HOURS = 24


async def vessel_exists(session: AsyncSession, vessel_id: int) -> bool:
    """Létezik-e a hajó **a publikált területen**.

    **A terület-szűrő a publikálási határ** (a `duna.domain.areas`) →
    **a nem publikált (balatoni) hajó a nyilvános API-n nem létezik**
    → **az al-végpontok 404-et adnak rá** (nem 200-at üres adattal).
    """
    return (
        await session.scalar(
            select(Vessel.id).where(
                (Vessel.id == vessel_id) & (Vessel.operating_area == PUBLISHED_AREA)
            )
        )
        is not None
    )


@dataclass(frozen=True, slots=True)
class VesselFilters:
    """A katalóguslista szűrői (a 03 §3.1).

    **Az `area` KÖTELEZŐ** (a F-CAT-01: a két katalógus
    elkülönül) → **a `query` rétegben kötelező.**
    """

    area: str
    lang: str = "hu"
    q: str | None = None
    type_code: str | None = None
    category_code: str | None = None
    operator_id: int | None = None
    status: str | None = None
    verification: str | None = None
    section: int | None = None
    basin: int | None = None
    home_section: int | None = None
    home_basin: int | None = None
    min_passengers: int | None = None
    max_passengers: int | None = None
    moving: bool | None = None
    sort: str = "name"
    order: str = "asc"
    page: int = 1
    per_page: int = 50

    @property
    def offset(self) -> int:
        """A lapozás eltolása."""
        return (self.page - 1) * self.per_page


def _vessel_sort_expressions(
    filters: VesselFilters,
) -> tuple[ColumnElement[Any], ColumnElement[Any]]:
    """A katalóguslista rendezési kulcsai: a név-jelző és a rendezett érték."""
    has_name = case(
        (vessel_name(filters.lang).is_not(None), 0),
        else_=1,
    )
    category_name = func.coalesce(vessel_category_name(filters.lang), vessel_category_code())
    operator = operator_name(filters.lang)
    order_col = cast(
        ColumnElement[Any],
        {
            "name": Vessel.sort_name,
            "type": category_name,
            "operator": operator,
            "length": Vessel.length_m,
            "updated_at": Vessel.last_ais_received_at,
        }.get(filters.sort, Vessel.sort_name),
    )
    return has_name, order_col


def _keyset_after(filters: VesselFilters, last_row: Row[Any]) -> ColumnElement[bool]:
    """A következő adag kezdete a rendezés szerinti (has_name, érték, id) kulcson.

    A rendezés mindhárom irányban determinisztikus: `has_name ASC`, az érték
    a kért irányban `NULLS LAST`, majd `id ASC`. A feltétel pontos ekvivalense
    a soronkénti összehasonlításnak, így nem kell OFFSET-et használni.
    """
    has_name, order_col = _vessel_sort_expressions(filters)
    last_has_name = last_row.sort_key_has_name
    last_value = last_row.sort_key_value
    last_id = last_row.id
    descending = filters.order == "desc"
    if last_value is None:
        after_value = and_(order_col.is_(None), Vessel.id > last_id)
    else:
        comparison = order_col < last_value if descending else order_col > last_value
        after_value = or_(
            order_col.is_(None),
            comparison,
            and_(order_col == last_value, Vessel.id > last_id),
        )
    return or_(
        has_name > last_has_name,
        and_(has_name == last_has_name, after_value),
    )


def build_vessel_query(filters: VesselFilters, *, with_sort_keys: bool = False) -> Select[Any]:
    """A katalóguslista lekérdezése (a szűrőkkel).

    A `q` ékezetfüggetlen névrészletet vagy pontos aktív hajóazonosítót
    keres (MMSI, ENI, IMO, hívójel); egy 9 jegyű szám a `vessel.mmsi`
    oszlopra is illeszkedik. A teljes darabszám kereséskor `None`; a
    lapozás a `has_more` alapján történik.
    """
    name = vessel_name(filters.lang)
    type_name = func.coalesce(vessel_type_name(filters.lang), Vessel.vessel_type_code)
    category_code = vessel_category_code()
    category_name = func.coalesce(vessel_category_name(filters.lang), category_code)
    operator = operator_name(filters.lang)
    stmt = cast(
        Select[Any],
        select(
            Vessel.id,
            Vessel.slug,
            vessel_display_name(filters.lang).label("name"),
            vessel_name(filters.lang, return_language=True).label("name_language"),
            *(
                exists(
                    select(1).where(
                        VesselI18n.vessel_id == Vessel.id,
                        VesselI18n.lang == language,
                        func.trim(VesselI18n.name, NAME_WHITESPACE) != "",
                    )
                ).label(f"has_name_{language}")
                for language in ("hu", "en", "de")
            ),
            type_name.label("vessel_type_name"),
            vessel_type_name(filters.lang, return_language=True).label("vessel_type_language"),
            category_code.label("vessel_category_code"),
            category_name.label("vessel_category_name"),
            vessel_category_name(filters.lang, return_language=True).label(
                "vessel_category_language"
            ),
            VesselIdentifier.value.label("identifier"),
            VesselIdentifier.identifier_type.label("identifier_type"),
            operator.label("operator_name"),
            Vessel.operator_id,
            operator_name(filters.lang, return_language=True).label("operator_language"),
            Vessel.operating_area,
            Vessel.status,
            # **AZ MMSI ORSZÁGKÓDJA** (a `duna.domain.mmsi`): a
            # `vessel.mmsi` a kulcsoszlop -> a listaelem az
            # `mmsi_country_code` mezőt a MID-ből számolja.
            Vessel.mmsi,
            # **A LEGUTALSÓ POZÍCIÓ** (a `0036` migráció utána a
            # `vessel` táblán van -> **a katalóguslista meg tudja
            # mutatni**) -> **a `vessel_list_item` ezeket a sor
            # mezőiből olvassa**.
            Vessel.last_position_ts,
            Vessel.last_ais_received_at,
            # **A KÉPEK SZÁMA** (a szerkesztői Kép hiánylista a 0 értékű
            # hajókat szűri) -> **a `vessel_photo` táblából számolva** ->
            # **a `public_api` a `vessel_id` oszlopot olvashatja**.
            select(func.count(VesselPhoto.vessel_id))
            .where(VesselPhoto.vessel_id == Vessel.id)
            .correlate(Vessel)
            .scalar_subquery()
            .label("photo_count"),
            # **AZ EGYEDI LABEL LÉNYEGES:** a `Vessel.verification_level`
            # (a TÁROLT érték) és a nézet oszlopa ugyanaz a nevű lenne
            # -> **a `row.verification_level` a TÁROLT értéket adná**
            # -> **a label egyedi** -> **a `row.computed_verification_level`
            # a SZÁMÍTOTT érték (a 03 §3.1).
            VESSEL_VERIFICATION.c.computed_verification_level.label("computed_verification_level"),
            VESSEL_VERIFICATION.c.is_stale.label("is_stale"),
        )
        .outerjoin(
            VesselIdentifier,
            VesselIdentifier.id == display_identifier_id(filters.area),
        )
        .outerjoin(
            VESSEL_VERIFICATION,
            VESSEL_VERIFICATION.c.vessel_id == Vessel.id,
        )
        .join(VesselType, VesselType.code == Vessel.vessel_type_code)
        # **A TERÜLET SZERINTI SZŰRÉS** (a `operating_area` a séma szerint
        # `NOT NULL DEFAULT 'duna'`, és csak `'duna'`/`'balaton'` lehet) ->
        # **a duna katalógusban csak a duna hajói vannak.**
        #
        # **A korábbi `or_(..., last_ais_received_at IS NOT NULL)` a
        # terület-szivárgás volt:** a másik terület hajója (a balatoni) a
        # duna katalógusban jelent meg, területjelölés nélkül -> **a
        # funkcióleírás szerint a balatoni adatok NEM publikálódnak.**
        #
        # **A NEVETELEN HAJOK NEM KERULNEK A LISTABA** (a felhasznaloi
        # visszajelzes): a `vessel_display_name` fallbackje a "MMSI ..."
        # string -> **ha nincs neve (sem i18n nev, sem sort_name), a
        # sor nem jelenik meg** -> **a lista nem mutat MMSI-azonositos
        # helyettesito sorokat**. A reszletes oldal tovabbra is elerheto
        # az azonosito alapjan.
        .where(
            Vessel.operating_area == filters.area,
            or_(name.is_not(None), Vessel.sort_name != ""),
        ),
    )

    if filters.type_code:
        stmt = stmt.where(Vessel.vessel_type_code == filters.type_code)
    if filters.category_code:
        stmt = stmt.where(category_code == filters.category_code)
    if filters.operator_id is not None:
        stmt = stmt.where(Vessel.operator_id == filters.operator_id)
    if filters.status:
        stmt = stmt.where(Vessel.status == filters.status)
    if filters.verification:
        stmt = stmt.where(VESSEL_VERIFICATION.c.computed_verification_level == filters.verification)
    for section in (filters.section, filters.home_section):
        if section is not None:
            stmt = stmt.where(Vessel.home_river_section_id == section)
    for basin in (filters.basin, filters.home_basin):
        if basin is not None:
            stmt = stmt.where(Vessel.home_basin_id == basin)
    if filters.min_passengers is not None:
        stmt = stmt.where(Vessel.passenger_capacity >= filters.min_passengers)
    if filters.max_passengers is not None:
        stmt = stmt.where(Vessel.passenger_capacity <= filters.max_passengers)
    if filters.moving is not None:
        moving = func.coalesce(
            (Vessel.status == "active")
            & (Vessel.last_position_ts > func.now() - timedelta(hours=MOVING_FRESHNESS_HOURS))
            & exists(
                select(1).where(
                    VESSEL_LAST_POSITION.c.vessel_id == Vessel.id,
                    VESSEL_LAST_POSITION.c.ts
                    > func.now() - timedelta(hours=MOVING_FRESHNESS_HOURS),
                    VESSEL_LAST_POSITION.c.sog_mps > 0,
                )
            ),
            False,
        )
        stmt = stmt.where(moving if filters.moving else ~moving)
    if filters.q and filters.q.strip():
        # **A `q` a `vessel.sort_name`-re epul** (a F-SRCH-03) ->
        # **a `sort_name` a triggerben `lower(unaccent(name))`** ->
        # **a normalizalt keresokifejezes egyezik vele** ->
        # **a `vessel_sort_name_trgm` index hasznalodik**.
        #
        # **A `vessel_i18n.name` is kell** (a `vessel_i18n_name_trgm`
        # indexen) -> **az eredeti `q`-val** -> **a fejlesztoi
        # `pgserver`-ben (a `unaccent` NELKUL) a `sort_name` ekezetes,
        # igy csak ez talal** -> **a ket forma OR-ja mindket
        # kornyezetben ekezet-fuggetlen keresest ad**.
        raw = filters.q.strip()
        normalized_q = normalize_search_text(raw)
        # **A LAPOS `Vessel.eni`/`Vessel.imo` OSZLOPOK HALOTT VOLTAK**
        # (a 2026-12-07-i hajoadatlap-egyszerusites) -> **egyik loader
        # sem irta oket** -> **a szures SOHA nem talalt** -> **most a
        # `vessel_identifier` tabla a KANONIKUS** -> **az
        # `active_identifier_match` (az `EXISTS` a tablan) fedi le
        # az ENI-t, az IMO-t, az MMSI-t és a hivojelt**.
        exact = [
            active_identifier_match(raw),
        ]
        if "%" in raw or "_" in raw:
            exact_match = or_(*exact)
            display_name = func.coalesce(name, Vessel.sort_name)
            hungarian_name = (
                select(VesselI18n.name)
                .where(
                    VesselI18n.vessel_id == Vessel.id,
                    VesselI18n.lang == "hu",
                    func.trim(VesselI18n.name, NAME_WHITESPACE) != "",
                )
                .limit(1)
                .correlate(Vessel)
                .scalar_subquery()
            )
            symbols = set(raw) & {"%", "_"}
            stmt = stmt.add_columns(
                exact_match.label("literal_exact"),
                hungarian_name.label("literal_hungarian_name"),
            ).where(
                or_(
                    exact_match,
                    and_(*(display_name.contains(symbol, autoescape=True) for symbol in symbols)),
                    and_(*(hungarian_name.contains(symbol, autoescape=True) for symbol in symbols)),
                )
            )
        else:
            matches = [*exact, name.icontains(raw, autoescape=True)]
            if raw.isascii() and len(raw) == 9 and raw.isdigit() and raw[0] != "0":
                matches.append(Vessel.mmsi == int(raw))
            if normalized_q:
                matches.extend(
                    [
                        Vessel.sort_name.contains(normalized_q, autoescape=True),
                        name.icontains(normalized_q, autoescape=True),
                    ]
                )
            stmt = stmt.where(or_(*matches))

    # **a rendezés** (a F-CAT-02: a hajónév az alapértelmezett)
    #
    # **A NEVETELEN HAJOK MAR NINCSENEK A LISTABAN** (a fenti szuro) ->
    # a csak `sort_name`-nel rendelkezo sorok a "van neve?" flag miatt
    # a nevszerinti sorrend UTAN kerulnek.** A lista elejen az igazi
    # nevek vannak.
    has_name, order_col = _vessel_sort_expressions(filters)
    # **A „Frissítés” NEM a `vessel.updated_at`** (a napi betöltő
    # gyakorlatilag minden hajót ugyanazon a napon frissít) -> **a
    # látható AIS-frissesség (`last_ais_received_at`) szerint rendez**
    # -> **az AIS-adat nélküli sorok mindkét irányban a végére
    # kerülnek** (`NULLS LAST`). A `sort=name` a `sort_name` oszlopra
    # rendez (a `vessel_area_sort_name_idx` indexre), nem korrelált
    # al-lekérdezésre.
    direction = order_col.desc() if filters.order == "desc" else order_col.asc()
    direction = direction.nullslast()
    if with_sort_keys:
        stmt = stmt.add_columns(
            has_name.label("sort_key_has_name"),
            order_col.label("sort_key_value"),
        )
    stmt = stmt.order_by(
        has_name.asc(),
        direction,
        Vessel.id.asc(),
    )

    return stmt


def vessel_list_item(row: Row[Any], lang: str) -> VesselListItem:
    """Map a catalog query row consistently for listing and search."""
    return VesselListItem(
        id=row.id,
        slug=row.slug,
        name=row.name,
        name_language=row.name_language,
        name_fallback=row.name_language != lang,
        available_languages=[
            language for language in ("hu", "en", "de") if getattr(row, f"has_name_{language}")
        ],
        vessel_type_name=row.vessel_type_name,
        vessel_type_name_language=row.vessel_type_language,
        vessel_type_name_fallback=row.vessel_type_language != lang,
        vessel_category_code=row.vessel_category_code,
        vessel_category_name=row.vessel_category_name,
        vessel_category_name_language=row.vessel_category_language,
        vessel_category_name_fallback=row.vessel_category_language != lang,
        identifier=row.identifier,
        identifier_type=row.identifier_type,
        operator_name=row.operator_name,
        operator_name_translation=(
            TranslationFallback(
                requested=lang,
                used=row.operator_language,
                fallback=row.operator_language is not None and row.operator_language != lang,
                missing=row.operator_language is None,
            )
            if row.operator_id is not None
            else None
        ),
        operating_area=row.operating_area,
        status=row.status,
        verification_level=row.computed_verification_level,
        verification_source="stored_stale" if row.is_stale else "computed",
        # **A LEGUTALSÓ POZÍCIÓ** (a `0036` migráció utána a
        # `vessel` táblán van -> **a `Vessel.last_position_ts` a
        # `vessel` sorából jön**) -> **a katalóguslista végre meg tudja
        # mutatni** -> **eddig a séma mezője mindig `None` volt, mert a
        # `vessel_list_item` nem töltötte**).
        last_position_ts=row.last_position_ts,
        last_ais_received_at=row.last_ais_received_at,
        mmsi_country_code=mmsi_country_code(row.mmsi),
        photo_count=int(row.photo_count or 0),
    )


async def list_vessels(
    session: AsyncSession, filters: VesselFilters
) -> tuple[list[VesselListItem], int | None, bool]:
    """A katalóguslista (a lapozott elemek + a teljes darabszám).

    **A `meta.total` a szűrés utáni teljes darabszám** (a 03 §5.5) →
    **a `q` keresésnél `None`** (a trigram-alapú keresés nem
    indexelhető a számláláshoz).
    """
    if filters.q and ("%" in filters.q or "_" in filters.q):
        stmt = build_vessel_query(filters, with_sort_keys=True)
        query = normalize_literal_search_text(filters.q.strip())
        matches: list[VesselListItem] = []
        seen = 0
        last_row: Row[Any] | None = None
        while True:
            batch = stmt if last_row is None else stmt.where(_keyset_after(filters, last_row))
            rows = (await session.execute(batch.limit(100))).all()
            if not rows:
                return matches, None, False
            for row in rows:
                if row.literal_exact or any(
                    value is not None and literal_search_matches(value, query)
                    for value in (row.name, row.literal_hungarian_name)
                ):
                    if seen >= filters.offset:
                        matches.append(vessel_list_item(row, filters.lang))
                        if len(matches) > filters.per_page:
                            return matches[: filters.per_page], None, True
                    seen += 1
            if len(rows) < 100:
                return matches, None, False
            last_row = rows[-1]

    stmt = build_vessel_query(filters)

    total: int | None = None
    # **A `q` üres (vagy csak whitespace) -> NINCS keresőfeltétel**
    # (a `build_vessel_query` a `filters.q.strip()`-et nézi) -> **a
    # számláló ugyanaz a teljes katalógus** -> **a `total` nem lehet
    # `None`**, különben a lapa `total: null` mellett érkezne (a
    # trigram-alapú keresés `None`-t ad, de a nem kereső lista nem).
    if filters.q is None or not filters.q.strip():
        count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        total = (await session.execute(count_stmt)).scalar_one()

    paged = stmt.limit(filters.per_page + 1).offset(filters.offset)
    rows = (await session.execute(paged)).all()
    has_more = len(rows) > filters.per_page
    rows = rows[: filters.per_page]

    items = [vessel_list_item(row, filters.lang) for row in rows]
    return items, total, has_more
