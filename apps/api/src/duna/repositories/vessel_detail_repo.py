"""A hajóadatlap lekérdezése (a 03 §3.1, §5.4 — a F-DET-01…16).

**A `GET /api/v1/vessels/{id}`** → **a `vessel` + a `vessel_i18n` +
a `vessel_type_i18n` + az `operator_i18n` + a `port` +
a `country` + a `vessel_verification` nézet** (az alapadatok) →
**a `vessel_data_origin` + a `data_source`** (a mezőnkénti eredet) →
**a `vessel_ownership` + az `operator_i18n`** (a hajtörténet) →
**a `vessel_last_position` nézet** (a „hol van").

**A `Decimal` -> `string` a válaszban** (a `prof` reviewer M-4
findingje) → **a `str()` konverzió a `VesselDetail` feltöltésekor.**
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal, cast

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from duna.db.models import (
    Country,
    Operator,
    Vessel,
    VesselPhoto,
    VesselType,
)
from duna.db.views import VESSEL_LAST_POSITION, VESSEL_VERIFICATION
from duna.domain.areas import PUBLISHED_AREA
from duna.domain.text import NAME_WHITESPACE
from duna.repositories.expressions import (
    operator_name,
    port_name,
    vessel_display_name,
    vessel_type_name,
)
from duna.repositories.vessel_sub_repo import list_data_origins, list_ownership
from duna.schemas.common import Data, ObjectMeta, TranslationFallback
from duna.schemas.vessel import LocationPart, VesselDetail, VesselPhotoInfo


def _decimal_to_str(value: Decimal | None) -> str | None:
    """A `Decimal` -> `string` (a `prof` reviewer M-4 findingje).

    **A JSON-ban a `Decimal` nem szabványos** → **a Pydantic stringként
    adja vissza** → **a `None` megmarad `None`-nek.**
    """
    return None if value is None else str(value)


def build_detail_query(vessel_id: int, lang: str) -> Select[Any]:
    """A hajóadatlap alapadatainak lekérdezése."""
    # **A `Select` tipusparametere INVARIANS** -> **a `select()` a
    # konret oszlopok miatt `Select[int, str, ...]`-t ad** ->
    # **a `Select[Any]` annotacio nem eleg** -> **a `cast` a
    # tipust szabaditja fel** (a `vessel_repo`-ban ugyanez a
    # megoldas).
    stmt = cast(
        Select[Any],
        select(
            Vessel.id,
            Vessel.slug,
            vessel_display_name(lang).label("name"),
            # **A LAPOS AZONOSITOK NEM JONNEK A RESZLETES ADATLAPBA**
            # (a 2026-12-07-i hajoadatlap-egyszerusites) -> **a
            # `vessel_identifier` tabla a KANONIKUS** -> **a hivojel,
            # az ENI, az IMO, az MMSI az `/identifiers` vegpont
            # listajaban van** -> **egy adat, egy hely** -> **a
            # `vessel_verification` nezet MAR a tablabol olvas** ->
            # **a bizonyossagi szamitas nem serul**.
            Vessel.status,
            Vessel.operating_area,
            Vessel.updated_at,
            VesselType.is_self_propelled,
            Vessel.vessel_type_code,
            func.coalesce(vessel_type_name(lang), Vessel.vessel_type_code).label(
                "vessel_type_name"
            ),
            operator_name(lang).label("operator_name"),
            Operator.country_code.label("operator_country_code"),
            port_name(lang, Vessel.home_port_id).label("home_port_name"),
            port_name(lang, Vessel.destination_port_id).label("destination_port_name"),
            vessel_type_name(lang, return_language=True).label("vessel_type_language"),
            operator_name(lang, return_language=True).label("operator_language"),
            port_name(lang, Vessel.home_port_id, return_language=True).label("home_port_language"),
            port_name(lang, Vessel.destination_port_id, return_language=True).label(
                "destination_port_language"
            ),
            Vessel.operator_id,
            Vessel.home_port_id,
            Vessel.destination_port_id,
            Vessel.flag_country_code,
            Country.name_local.label("flag_country_name"),
            Vessel.build_year,
            Vessel.length_m,
            Vessel.beam_m,
            Vessel.draught_max_m,
            Vessel.draught_reference,
            Vessel.draught_reference_text,
            Vessel.gross_tonnage,
            Vessel.deadweight_t,
            Vessel.power_kw,
            Vessel.engine_description,
            Vessel.teu,
            Vessel.passenger_capacity,
            Vessel.has_enclosed_deck,
            Vessel.has_toilet,
            Vessel.has_restaurant,
            Vessel.has_reported_accessibility,
            Vessel.is_passenger_certified,
            Vessel.destination,
            Vessel.destination_eta,
            VESSEL_VERIFICATION.c.computed_verification_level.label("computed_verification_level"),
            VESSEL_VERIFICATION.c.is_stale.label("is_stale"),
            VESSEL_LAST_POSITION.c.ts.label("last_position_ts"),
            Vessel.last_ais_received_at,
            VESSEL_LAST_POSITION.c.river_km.label("last_river_km"),
            VESSEL_LAST_POSITION.c.river_section_id.label("river_section_id"),
            VESSEL_LAST_POSITION.c.basin_id.label("basin_id"),
            VESSEL_LAST_POSITION.c.lat_e7,
            VESSEL_LAST_POSITION.c.lon_e7,
            VESSEL_LAST_POSITION.c.sog_mps,
            VESSEL_LAST_POSITION.c.cog_deg,
            VESSEL_LAST_POSITION.c.heading_deg,
            VESSEL_LAST_POSITION.c.source_kind.label("position_source_kind"),
        )
        .outerjoin(Country, Country.code == Vessel.flag_country_code)
        .outerjoin(Operator, Operator.id == Vessel.operator_id)
        .join(VesselType, VesselType.code == Vessel.vessel_type_code)
        .outerjoin(
            VESSEL_VERIFICATION,
            VESSEL_VERIFICATION.c.vessel_id == Vessel.id,
        )
        .outerjoin(
            VESSEL_LAST_POSITION,
            VESSEL_LAST_POSITION.c.vessel_id == Vessel.id,
        )
        .where(
            (Vessel.id == vessel_id) & (Vessel.operating_area == PUBLISHED_AREA),
        ),
    )
    return stmt


async def get_vessel_detail(
    session: AsyncSession, vessel_id: int, lang: str = "hu"
) -> Data[VesselDetail] | None:
    """A hajóadatlap (a F-DET-01…16).

    **`None`, ha nincs ilyen hajó** → **a router 404-et ad.**

    **A TERÜLET-SZŰRŐ A `build_detail_query`-ban** (a
    `duna.domain.areas`) → **a nem publikált (balatoni) hajó
    adatlapja nem létezik a nyilvános API-n** → **a router 404-et ad
    rá, nem üres adatlapot.**
    """
    stmt = build_detail_query(vessel_id, lang)
    row = (await session.execute(stmt)).first()
    if row is None:
        return None

    origins = await list_data_origins(session, vessel_id)
    ownership = await list_ownership(session, vessel_id, lang)
    # **A KEPEK LISTAJA** (a `0039` bovites) -> **legfeljebb harom** ->
    # **a `position` szerint rendezve** (a fo kep elso) -> **a reszletes
    # adatlap egy helyen mutatja a fo kepet es a galeriat is**.
    photos = (
        await session.execute(
            select(
                VesselPhoto.id,
                VesselPhoto.position,
                VesselPhoto.source,
                VesselPhoto.rights,
                VesselPhoto.updated_at,
            )
            .join(Vessel, Vessel.id == VesselPhoto.vessel_id)
            .where((VesselPhoto.vessel_id == vessel_id) & (Vessel.operating_area == PUBLISHED_AREA))
            .order_by(VesselPhoto.position)
        )
    ).all()
    location_text = None
    location_parts: list[LocationPart] = []
    if row.last_position_ts is not None:
        location = (
            await session.execute(
                text("""
                    WITH waterway_names AS (
                      SELECT *, row_number() OVER (PARTITION BY waterway_id
                        ORDER BY CASE WHEN lang = :lang THEN 0
                                      WHEN lang = 'en' THEN 1 ELSE 2 END) AS rank
                      FROM waterway_i18n
                      WHERE lang IN (:lang, 'en', 'hu') AND trim(name, :whitespace) <> ''
                        AND waterway_id = COALESCE(
                          (SELECT waterway_id FROM river_section WHERE id = :section_id),
                          (SELECT waterway_id FROM basin WHERE id = :basin_id))
                    ), section_names AS (
                      SELECT *, row_number() OVER (PARTITION BY river_section_id
                        ORDER BY CASE WHEN lang = :lang THEN 0
                                      WHEN lang = 'en' THEN 1 ELSE 2 END) AS rank
                      FROM river_section_i18n
                      WHERE lang IN (:lang, 'en', 'hu') AND trim(name, :whitespace) <> ''
                        AND river_section_id = :section_id
                    ), basin_names AS (
                      SELECT *, row_number() OVER (PARTITION BY basin_id
                        ORDER BY CASE WHEN lang = :lang THEN 0
                                      WHEN lang = 'en' THEN 1 ELSE 2 END) AS rank
                      FROM basin_i18n
                      WHERE lang IN (:lang, 'en', 'hu') AND trim(name, :whitespace) <> ''
                        AND basin_id = :basin_id
                    )
                    SELECT COALESCE(rs.waterway_id, b.waterway_id) AS waterway_id,
                           rs.id AS section_id, b.id AS basin_id,
                           wi.name AS waterway_name, wi.lang AS waterway_language,
                           ri.name AS section_name, ri.lang AS section_language,
                           bi.name AS basin_name, bi.lang AS basin_language
                    FROM (SELECT 1) base
                    LEFT JOIN river_section rs ON rs.id = :section_id
                    LEFT JOIN basin b ON b.id = :basin_id
                    LEFT JOIN waterway_names wi
                      ON wi.waterway_id = COALESCE(rs.waterway_id, b.waterway_id) AND wi.rank = 1
                    LEFT JOIN section_names ri ON ri.river_section_id = rs.id AND ri.rank = 1
                    LEFT JOIN basin_names bi ON bi.basin_id = b.id AND bi.rank = 1
                """),
                {
                    "lang": lang,
                    "section_id": row.river_section_id,
                    "basin_id": row.basin_id,
                    "whitespace": NAME_WHITESPACE,
                },
            )
        ).one()

        def place(kind: Literal["waterway", "section", "basin"]) -> LocationPart | None:
            if getattr(location, f"{kind}_id") is None:
                return None
            used = getattr(location, f"{kind}_language")
            return LocationPart(
                kind=kind,
                text=getattr(location, f"{kind}_name"),
                translation=TranslationFallback(
                    requested=lang,
                    used=used,
                    fallback=used is not None and used != lang,
                    missing=used is None,
                ),
            )

        waterway = place("waterway")
        if waterway is not None:
            location_parts.append(waterway)
        if row.last_river_km is not None:
            location_parts.append(
                LocationPart(kind="river_km", text=f"{row.last_river_km:.0f} km", translation=None)
            )
        for part in (place("section"), place("basin")):
            if part is not None:
                location_parts.append(part)
        location_text = ", ".join(part.text for part in location_parts if part.text) or None

    detail = VesselDetail(
        id=row.id,
        photos=[
            VesselPhotoInfo(
                id=photo.id,
                position=photo.position,
                source=photo.source,
                rights=photo.rights,
                updated_at=photo.updated_at,
            )
            for photo in photos
        ],
        name=row.name,
        slug=row.slug,
        verification_level=row.computed_verification_level,
        verification_source="stored_stale" if row.is_stale else "computed",
        status=row.status,
        operating_area=row.operating_area,
        updated_at=row.updated_at,
        is_self_propelled=row.is_self_propelled,
        vessel_type_code=row.vessel_type_code,
        vessel_type_name=row.vessel_type_name,
        operator_id=row.operator_id,
        operator_name=row.operator_name,
        operator_country_code=row.operator_country_code,
        home_port_id=row.home_port_id,
        home_port_name=row.home_port_name,
        destination_port_id=row.destination_port_id,
        destination_port_name=row.destination_port_name,
        flag_country_code=row.flag_country_code,
        flag_country_name=row.flag_country_name,
        build_year=row.build_year,
        length_m=_decimal_to_str(row.length_m),
        beam_m=_decimal_to_str(row.beam_m),
        draught_max_m=_decimal_to_str(row.draught_max_m),
        draught_reference=row.draught_reference,
        draught_reference_text=row.draught_reference_text,
        gross_tonnage=_decimal_to_str(row.gross_tonnage),
        deadweight_t=_decimal_to_str(row.deadweight_t),
        power_kw=row.power_kw,
        engine_description=row.engine_description,
        teu=row.teu,
        passenger_capacity=row.passenger_capacity,
        has_enclosed_deck=row.has_enclosed_deck,
        has_toilet=row.has_toilet,
        has_restaurant=row.has_restaurant,
        has_reported_accessibility=row.has_reported_accessibility,
        is_passenger_certified=row.is_passenger_certified,
        destination=row.destination,
        destination_eta=row.destination_eta,
        location_text=location_text,
        location_parts=location_parts,
        last_position_ts=row.last_position_ts,
        last_position_lat_e7=row.lat_e7,
        last_position_lon_e7=row.lon_e7,
        last_position_sog_mps=_decimal_to_str(row.sog_mps),
        last_position_cog_deg=_decimal_to_str(row.cog_deg),
        last_position_heading_deg=_decimal_to_str(row.heading_deg),
        last_position_source_kind=row.position_source_kind,
        last_ais_received_at=row.last_ais_received_at,
        last_river_km=_decimal_to_str(row.last_river_km),
        origins=origins,
        ownership=ownership,
    )
    languages = {"vessel_type_name": row.vessel_type_language}
    if row.operator_id is not None:
        languages["operator_name"] = row.operator_language
    if row.home_port_id is not None:
        languages["home_port_name"] = row.home_port_language
    if row.destination_port_id is not None:
        languages["destination_port_name"] = row.destination_port_language
    return Data[VesselDetail](
        data=detail,
        meta=ObjectMeta(
            total=1,
            translation_fallback={
                field: TranslationFallback(
                    requested=lang,
                    used=used,
                    fallback=used is not None and used != lang,
                    missing=used is None,
                )
                for field, used in languages.items()
            },
        ),
    )
