"""A katalógus router (a 03 §3.1).

**A `GET /api/v1/vessels`:** a katalógus listája, szűréssel és
lapozással (a F-CAT-02, a F-CAT-08, a F-CAT-10, a F-CAT-14).

**A szűrők a query stringben** (a 03 §3.1) → **a `area` KÖTELEZŐ**
(a F-CAT-01: a két katalógus elkülönül).
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from duna.api.v1.pagination import PageNumber, PageSize, validate_page_offset
from duna.db.models import VesselPhoto
from duna.db.session import get_session
from duna.repositories.vessel_repo import VesselFilters
from duna.schemas.common import Data, Page, PageMeta
from duna.schemas.vessel import (
    FieldOrigin,
    OwnershipPeriod,
    VesselAlias,
    VesselCertDetail,
    VesselDetail,
    VesselIdentifierDetail,
    VesselListItem,
)
from duna.services import vessel_service

router = APIRouter(prefix="/vessels", tags=["vessels"])


@router.get("", response_model=Page[VesselListItem])
async def list_vessels_endpoint(
    session: Annotated[AsyncSession, Depends(get_session)],
    request: Request,
    area: Annotated[Literal["duna", "balaton"], Query(description="a terulet")],
    lang: Annotated[str, Query(description="a nyelv kódja")] = "hu",
    q: Annotated[str | None, Query(description="a kereso")] = None,
    type_code: Annotated[str | None, Query(alias="type")] = None,
    operator_id: Annotated[int | None, Query(alias="operator")] = None,
    status: Annotated[str | None, Query()] = None,
    verification: Annotated[str | None, Query()] = None,
    section: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    basin: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    home_section: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    home_basin: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    min_passengers: Annotated[int | None, Query(ge=0, le=2147483647)] = None,
    max_passengers: Annotated[int | None, Query(ge=0, le=2147483647)] = None,
    has_enclosed_deck: Annotated[bool | None, Query()] = None,
    has_toilet: Annotated[bool | None, Query()] = None,
    has_restaurant: Annotated[bool | None, Query()] = None,
    has_reported_accessibility: Annotated[bool | None, Query()] = None,
    moving: Annotated[bool | None, Query()] = None,
    sort: Annotated[Literal["name", "type", "operator", "length", "updated_at"], Query()] = "name",
    order: Annotated[Literal["asc", "desc"], Query()] = "asc",
    page: PageNumber = 1,
    per_page: PageSize = 50,
) -> Page[VesselListItem]:
    """A katalóguslista (a F-CAT-02).

    **A `meta.total` a szűrés utáni teljes darabszám** (a 03 §5.5) →
    **a `q` keresésnél `None`** (a trigram-alapú keresés nem
    indexelhető).
    """
    validate_page_offset(page, per_page)
    supported = {
        "area",
        "lang",
        "q",
        "type",
        "operator",
        "status",
        "verification",
        "section",
        "basin",
        "home_section",
        "home_basin",
        "min_passengers",
        "max_passengers",
        "has_enclosed_deck",
        "has_toilet",
        "has_restaurant",
        "has_reported_accessibility",
        "moving",
        "sort",
        "order",
        "page",
        "per_page",
    }
    unsupported = set(request.query_params) - supported
    if unsupported:
        raise HTTPException(
            status_code=422, detail=f"nem tamogatott szurok: {', '.join(sorted(unsupported))}"
        )
    if (min_passengers is not None or max_passengers is not None) and area != "balaton":
        raise HTTPException(
            status_code=422, detail="az utaskapacitas-szuro csak a Balatonon elerheto"
        )
    if (
        has_enclosed_deck is not None
        or has_toilet is not None
        or has_restaurant is not None
        or has_reported_accessibility is not None
    ) and area != "balaton":
        raise HTTPException(status_code=422, detail="a szolgaltatasszuro csak a Balatonon elerheto")
    if (
        min_passengers is not None
        and max_passengers is not None
        and min_passengers > max_passengers
    ):
        raise HTTPException(
            status_code=422, detail="az utaskapacitas minimuma nagyobb a maximumnal"
        )
    filters = VesselFilters(
        area=area,
        lang=lang,
        q=q,
        type_code=type_code,
        operator_id=operator_id,
        status=status,
        verification=verification,
        section=section,
        basin=basin,
        home_section=home_section,
        home_basin=home_basin,
        min_passengers=min_passengers,
        max_passengers=max_passengers,
        has_enclosed_deck=has_enclosed_deck,
        has_toilet=has_toilet,
        has_restaurant=has_restaurant,
        has_reported_accessibility=has_reported_accessibility,
        moving=moving,
        sort=sort,
        order=order,
        page=page,
        per_page=per_page,
    )
    items, total, has_more = await vessel_service.list_catalog(session, filters)
    return Page[VesselListItem](
        data=items,
        meta=PageMeta(
            total=total,
            page=page,
            per_page=per_page,
            has_more=has_more,
        ),
    )


@router.get("/{id}", response_model=Data[VesselDetail])
async def get_vessel_endpoint(
    session: Annotated[AsyncSession, Depends(get_session)],
    lang: Annotated[str, Query(description="a nyelv kódja")] = "hu",
    vessel_id: int = Path(alias="id"),
) -> Data[VesselDetail]:
    """A hajó adatlapja (a F-DET-01…16).

    **A `meta.total` `None`** (egy objektum nincs lapozva) → **a
    `Data[T]` burkoló a `03` §5.5 szerint** (a `Page[T]` csak
    listához való).

    **A `404`, ha nincs ilyen hajó.**
    """
    detail = await vessel_service.get_detail(session, vessel_id, lang)
    if detail is None:
        raise HTTPException(status_code=404, detail="a hajo nem talalhato")
    return detail


@router.get(
    "/{id}/photo",
    response_class=Response,
    responses={
        200: {
            "description": "Vessel photo",
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in ("image/jpeg", "image/png", "image/webp")
            },
        },
        404: {"description": "Photo not found"},
    },
)
async def get_vessel_photo(
    session: Annotated[AsyncSession, Depends(get_session)],
    vessel_id: int = Path(alias="id", ge=1, le=9_223_372_036_854_775_807),
) -> Response:
    photo = (
        await session.execute(
            select(VesselPhoto.content, VesselPhoto.media_type).where(
                VesselPhoto.vessel_id == vessel_id
            )
        )
    ).one_or_none()
    if photo is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    return Response(
        content=photo.content,
        media_type=photo.media_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )


class VesselNotFound(BaseModel):
    detail: str


async def _require_vessel(
    session: Annotated[AsyncSession, Depends(get_session)],
    vessel_id: int = Path(alias="id"),
) -> None:
    if not await vessel_service.exists(session, vessel_id):
        raise HTTPException(status_code=404, detail="a hajo nem talalhato")


@router.get(
    "/{id}/aliases",
    response_model=Page[VesselAlias],
    dependencies=[Depends(_require_vessel)],
    responses={404: {"model": VesselNotFound, "description": "A hajó nem található"}},
)
async def get_vessel_aliases(
    session: Annotated[AsyncSession, Depends(get_session)],
    vessel_id: int = Path(alias="id"),
) -> Page[VesselAlias]:
    """A hajó **történeti** nevei (a F-DET-05).

    **A LEZÁRTak** (`valid_to IS NOT NULL`) → **a jelenlegi név a
    `vessel_i18n`-ből jön** (a `03` §3.1) → **nem duplikálódik.**
    """
    items = await vessel_service.get_aliases(session, vessel_id)
    return Page[VesselAlias](
        data=items,
        meta=PageMeta(total=len(items), page=1, per_page=len(items), has_more=False),
    )


@router.get(
    "/{id}/ownership",
    response_model=Page[OwnershipPeriod],
    dependencies=[Depends(_require_vessel)],
    responses={404: {"model": VesselNotFound, "description": "A hajó nem található"}},
)
async def get_vessel_ownership(
    session: Annotated[AsyncSession, Depends(get_session)],
    lang: Annotated[str, Query(description="a nyelv kódja")] = "hu",
    vessel_id: int = Path(alias="id"),
) -> Page[OwnershipPeriod]:
    """A **tulajdonosváltások** (a F-DET-05) → **a dátumtartománnyal**
    → **a legújabb elöl.**
    """
    items = await vessel_service.get_ownership(session, vessel_id, lang)
    return Page[OwnershipPeriod](
        data=items,
        meta=PageMeta(total=len(items), page=1, per_page=len(items), has_more=False),
    )


@router.get(
    "/{id}/certificates",
    response_model=Page[VesselCertDetail],
    dependencies=[Depends(_require_vessel)],
    responses={404: {"model": VesselNotFound, "description": "A hajó nem található"}},
)
async def get_vessel_certificates(
    session: Annotated[AsyncSession, Depends(get_session)],
    vessel_id: int = Path(alias="id"),
) -> Page[VesselCertDetail]:
    """A hajó engedélyei (a F-DET-02).

    **Szűrés NÉLKÜL** (a `03` §3.1) → **az aktív + a lezárt
    engedélyek egyaránt.**
    """
    items = await vessel_service.get_certificates(session, vessel_id)
    return Page[VesselCertDetail](
        data=items,
        meta=PageMeta(total=len(items), page=1, per_page=len(items), has_more=False),
    )


@router.get(
    "/{id}/identifiers",
    response_model=Page[VesselIdentifierDetail],
    dependencies=[Depends(_require_vessel)],
    responses={404: {"model": VesselNotFound, "description": "A hajó nem található"}},
)
async def get_vessel_identifiers(
    session: Annotated[AsyncSession, Depends(get_session)],
    vessel_id: int = Path(alias="id"),
) -> Page[VesselIdentifierDetail]:
    """Az összes azonosító + eredet (a F-DET-02, a F-DET-15).

    **Szűrés NÉLKÜL** (a `03` §3.1) → **az aktív + a lezárt
    azonosítók egyaránt** → **a `valid_to` megmutatja, melyik aktív.**
    """
    items = await vessel_service.get_identifiers(session, vessel_id)
    return Page[VesselIdentifierDetail](
        data=items,
        meta=PageMeta(total=len(items), page=1, per_page=len(items), has_more=False),
    )


@router.get(
    "/{id}/data-origin",
    response_model=Page[FieldOrigin],
    dependencies=[Depends(_require_vessel)],
    responses={404: {"model": VesselNotFound, "description": "A hajó nem található"}},
)
async def get_vessel_data_origin(
    session: Annotated[AsyncSession, Depends(get_session)],
    vessel_id: int = Path(alias="id"),
) -> Page[FieldOrigin]:
    """A mezőnkénti eredet (a F-DET-15).

    **Csak az aktuális források** (`is_current`) → **a történeti
    források a `vessel_data_origin`-ban maradnak, de nem jelennek meg.**
    """
    items = await vessel_service.get_origins(session, vessel_id)
    return Page[FieldOrigin](
        data=items,
        meta=PageMeta(total=len(items), page=1, per_page=len(items), has_more=False),
    )
