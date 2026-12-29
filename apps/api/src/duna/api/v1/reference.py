"""Reference catalog endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from duna.api.params import Language
from duna.api.v1.pagination import PageNumber, PageSize, validate_page_offset
from duna.db.session import get_session
from duna.domain.limits import MAX_INT64
from duna.repositories.reference_repo import (
    list_ais_receivers,
    list_countries,
    list_data_sources,
    list_port_operators,
    list_port_vessels,
)
from duna.schemas.common import Data, Page, PageMeta
from duna.schemas.reference import (
    AisReceiver,
    Basin,
    CargoType,
    Country,
    DataSource,
    Lock,
    LockDetail,
    Operator,
    Port,
    PortDetail,
    PortOperator,
    PortOperatorPage,
    PortVessel,
    PortVesselPage,
    RiverSection,
    Route,
    VesselCategory,
    VesselType,
    Waterway,
)
from duna.services import reference_service


def reject_unknown_query_parameters(request: Request) -> None:
    route = request.scope["route"]
    allowed = {param.alias for param in route.dependant.query_params}
    unknown = set(request.query_params) - allowed
    if unknown:
        raise HTTPException(
            status_code=422, detail=f"nem tamogatott parameterek: {', '.join(sorted(unknown))}"
        )


router = APIRouter(tags=["reference"], dependencies=[Depends(reject_unknown_query_parameters)])
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("/ports", response_model=Page[Port])
async def ports(
    session: Session,
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
    waterway_id: Annotated[int | None, Query(ge=1, le=MAX_INT64)] = None,
    port_type: str | None = None,
    country_code: Annotated[str | None, Query(min_length=2, max_length=2)] = None,
    q: Annotated[str | None, Query(min_length=1)] = None,
) -> Page[Port]:
    validate_page_offset(page, per_page)
    if q is not None and not q.strip():
        raise HTTPException(status_code=422, detail="a keresoszoveg nem lehet ures")
    filters = {
        k: v
        for k, v in {
            "waterway_id": waterway_id,
            "port_type": port_type,
            "country_code": country_code,
            "q": q,
        }.items()
        if v is not None
    }
    return await reference_service.list_items(
        session, "ports", Port, lang, page, per_page, filters=filters
    )


@router.get("/ports/{id}", response_model=Data[PortDetail])
async def port_detail(
    session: Session,
    lang: Language = "hu",
    port_id: int = Path(alias="id", ge=1, le=MAX_INT64),
) -> Data[PortDetail]:
    result = await reference_service.get_item(session, "ports", PortDetail, port_id, lang)
    if result is None:
        raise HTTPException(status_code=404, detail="a kikoto nem talalhato")
    return result


@router.get("/ports/{id}/operators", response_model=PortOperatorPage)
async def port_operators(
    session: Session,
    port_id: int = Path(alias="id", ge=1, le=MAX_INT64),
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
) -> PortOperatorPage:
    validate_page_offset(page, per_page)
    result = await list_port_operators(session, port_id, lang, page, per_page)
    if result is None:
        raise HTTPException(status_code=404, detail="a kikoto nem talalhato")
    items, total, port = result
    return PortOperatorPage(
        data=[PortOperator.model_validate(item) for item in items],
        meta=PageMeta(page=page, per_page=per_page, total=total, has_more=page * per_page < total),
        port_code=port["code"],
        waterway_id=port["waterway_id"],
    )


@router.get("/ports/{id}/vessels", response_model=PortVesselPage)
async def port_vessels(
    session: Session,
    port_id: int = Path(alias="id", ge=1, le=MAX_INT64),
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
) -> PortVesselPage:
    validate_page_offset(page, per_page)
    result = await list_port_vessels(session, port_id, lang, page, per_page)
    if result is None:
        raise HTTPException(status_code=404, detail="a kikoto nem talalhato")
    items, total, port = result
    return PortVesselPage(
        data=[PortVessel.model_validate(item) for item in items],
        meta=PageMeta(page=page, per_page=per_page, total=total, has_more=page * per_page < total),
        port_code=port["code"],
        waterway_id=port["waterway_id"],
    )


@router.get("/locks", response_model=Page[Lock])
async def locks(
    session: Session, lang: Language = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[Lock]:
    validate_page_offset(page, per_page)
    return await reference_service.list_items(session, "locks", Lock, lang, page, per_page)


@router.get("/locks/{id}", response_model=Data[LockDetail])
async def lock_detail(
    session: Session,
    lang: Language = "hu",
    lock_id: int = Path(alias="id", ge=1, le=MAX_INT64),
) -> Data[LockDetail]:
    result = await reference_service.get_item(session, "locks", LockDetail, lock_id, lang)
    if result is None:
        raise HTTPException(status_code=404, detail="a zsilip nem talalhato")
    return result


@router.get("/waterways", response_model=Page[Waterway])
async def waterways(
    session: Session, lang: Language = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[Waterway]:
    validate_page_offset(page, per_page)
    return await reference_service.list_items(session, "waterways", Waterway, lang, page, per_page)


@router.get("/river-sections", response_model=Page[RiverSection])
async def river_sections(
    session: Session, lang: Language = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[RiverSection]:
    validate_page_offset(page, per_page)
    return await reference_service.list_items(
        session, "river-sections", RiverSection, lang, page, per_page
    )


@router.get("/basins", response_model=Page[Basin])
async def basins(
    session: Session, lang: Language = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[Basin]:
    validate_page_offset(page, per_page)
    return await reference_service.list_items(session, "basins", Basin, lang, page, per_page)


@router.get("/countries", response_model=Page[Country])
async def countries(
    session: Session,
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
) -> Page[Country]:
    """Az orszagok listaja (a zaszloorszag valasztohoz).

    A `lang` parameter a tobbi referencia-vegponttal azonos queryszerkezet
    miatt elfogadott (az orszagnevek nem forditottak).
    """
    del lang
    validate_page_offset(page, per_page)
    rows, total = await list_countries(session, page, per_page)
    return Page[Country](
        data=[Country.model_validate(row) for row in rows],
        meta=PageMeta(
            page=page,
            per_page=per_page,
            total=total,
            has_more=page * per_page < total,
        ),
    )


@router.get("/vessel-types", response_model=Page[VesselType])
async def vessel_types(
    session: Session,
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
    has_vessels: bool = False,
) -> Page[VesselType]:
    validate_page_offset(page, per_page)
    # **A HAS_VESSELS A KATALÓGUS TÍPUSLEGÖRDÜLŐJÉHEZ** -> **csak a
    # katalógusban látható hajóval rendelkező típusok** (a
    # `has_vessels` nélkül minden típus, a korábbi viselkedés).
    filters = {"has_vessels": True} if has_vessels else None
    return await reference_service.list_items(
        session, "vessel-types", VesselType, lang, page, per_page, filters=filters
    )


@router.get("/vessel-categories", response_model=Page[VesselCategory])
async def vessel_categories(
    session: Session,
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
    has_vessels: bool = False,
) -> Page[VesselCategory]:
    validate_page_offset(page, per_page)
    filters = {"has_vessels": True} if has_vessels else None
    return await reference_service.list_items(
        session, "vessel-categories", VesselCategory, lang, page, per_page, filters=filters
    )


@router.get("/operators", response_model=Page[Operator])
async def operators(
    session: Session,
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
    has_vessels: bool = False,
) -> Page[Operator]:
    validate_page_offset(page, per_page)
    # **A HAS_VESSELS A KATALOGUS LEGORDULOJEHOZ** -> **csak a
    # publikalt teruleten hajoval rendelkezo operatorok** (a
    # `has_vessels` nelkul minden operator, a korabbi viselkedes).
    filters = {"has_vessels": True} if has_vessels else None
    return await reference_service.list_items(
        session, "operators", Operator, lang, page, per_page, filters=filters
    )


@router.get("/routes", response_model=Page[Route])
async def routes(
    session: Session, lang: Language = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[Route]:
    validate_page_offset(page, per_page)
    return await reference_service.list_items(session, "routes", Route, lang, page, per_page)


@router.get("/cargo-types", response_model=Page[CargoType])
async def cargo_types(
    session: Session, lang: Language = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[CargoType]:
    validate_page_offset(page, per_page)
    return await reference_service.list_items(
        session, "cargo-types", CargoType, lang, page, per_page
    )


@router.get("/ais-receivers", response_model=Page[AisReceiver])
async def ais_receivers(
    session: Session,
    page: PageNumber = 1,
    per_page: PageSize = 50,
) -> Page[AisReceiver]:
    """Az AIS vevok nyilvanos allapota (eltolt, kozelito koordinataval)."""
    validate_page_offset(page, per_page)
    rows, total = await list_ais_receivers(session, page, per_page)
    return Page[AisReceiver](
        data=[AisReceiver.model_validate(row) for row in rows],
        meta=PageMeta(
            page=page,
            per_page=per_page,
            total=total,
            has_more=page * per_page < total,
        ),
    )


@router.get("/data-sources", response_model=Page[DataSource])
async def data_sources(
    session: Session,
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
) -> Page[DataSource]:
    """Az aktiv adatforrasok listaja (forrasmegjeloleshez).

    A `lang` parameter a tobbi referencia-vegponttal azonos queryszerkezet
    miatt elfogadott (a forrasleirasok nem forditottak).
    """
    del lang
    validate_page_offset(page, per_page)
    rows, total = await list_data_sources(session, page, per_page)
    return Page[DataSource](
        data=[DataSource.model_validate(row) for row in rows],
        meta=PageMeta(
            page=page,
            per_page=per_page,
            total=total,
            has_more=page * per_page < total,
        ),
    )
