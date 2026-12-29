"""Public reference data returned by the API."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from duna.schemas.common import Page


class LocalizedName(BaseModel):
    name: str
    name_language: str | None
    name_fallback: bool


class Country(BaseModel):
    """Az orszag (a zaszloorszag valasztohoz es az ellenorzeshez)."""

    code: str
    name_local: str
    eu_member: bool


class DataSource(BaseModel):
    """Egy aktiv nyilvanos adatforras (a `data_source` tablabol).

    A forrasmegjeloleshez es a felhasznalasi feltetelek bemutatasahoz:
    a `data-origin` vegpont a mezo eredete mellett a forras nevet adja,
    ez a lista pedig a forrasok leirasat es licencet.
    """

    code: str
    name: str
    provider: str | None
    license_type: Literal["public", "own", "contractual", "unknown"]
    license_ref: str | None
    coverage_desc: str | None
    is_primary: bool


class AisReceiver(BaseModel):
    """Egy AIS vevőhely nyilvános állapota.

    A koordináta a `public_geom` oszlopból jön, amely a valódi helytől
    legfeljebb kb. 500 m-re, véletlenszerű irányban el van tolva; a valódi
    `geom`-ot a publikus API szerep nem olvassa.
    """

    code: str
    name: str
    status: Literal["planned", "active", "maintenance", "retired"]
    last_seen_at: datetime | None
    latitude: float | None
    longitude: float | None
    position_offset_max_m: int = 500


class Port(LocalizedName):
    id: int
    code: str
    unlocode: str | None
    port_type: str
    waterway_id: int
    country_code: str
    river_km: Decimal | None
    is_active: bool
    available_languages: list[Literal["hu", "en", "de"]]


class Lock(LocalizedName):
    id: int
    code: str
    port_id: int
    chamber_count: int | None
    chamber_length_m: Decimal | None
    chamber_width_m: Decimal | None
    max_draft_m: Decimal | None
    operator_id: int | None
    avg_transit_min: int | None
    river_km: Decimal | None
    available_languages: list[Literal["hu", "en", "de"]]


class Waterway(LocalizedName):
    id: int
    code: str
    waterway_type: str
    length_km: Decimal | None
    is_active: bool


class RiverSection(LocalizedName):
    id: int
    code: str
    waterway_id: int
    country_code: str
    km_from: Decimal
    km_to: Decimal
    risk_level: str
    max_draft_m: Decimal | None
    fairway_code: str | None


class Basin(LocalizedName):
    id: int
    code: str
    waterway_id: int


class VesselCategory(LocalizedName):
    code: str
    sort_order: int


class VesselType(LocalizedName):
    code: str
    un_code_28: str | None
    ais_type_code: int | None
    cargo_category: str | None
    is_self_propelled: bool
    operating_area: str
    category_code: str


class Operator(LocalizedName):
    id: int
    legal_name: str
    country_code: str
    website: str | None
    founded: int | None


class RouteStop(BaseModel):
    seq: int
    port_id: int
    typical_offset_h: Decimal | None


class Route(LocalizedName):
    id: int
    code: str
    origin_port_id: int
    dest_port_id: int
    distance_km: Decimal | None
    typical_duration_h: Decimal | None
    cargo_types: list[str] | None
    stops: list[RouteStop]


class CargoType(LocalizedName):
    code: str
    nst_code: str | None
    adn_code: str | None
    imdg_code: str | None
    is_bulk: bool
    is_container: bool


class Berth(BaseModel):
    id: int
    code: str
    length_m: Decimal | None
    depth_m: Decimal | None
    max_draft_m: Decimal | None
    unload_rate_t_h: Decimal | None


class Terminal(BaseModel):
    id: int
    operator_id: int | None
    annual_capacity_t: Decimal | None
    storage_capacity_t: Decimal | None
    rail_access: bool
    gear_types: list[str] | None


class PortDetail(Port):
    berths: list[Berth]
    terminals: list[Terminal]
    locks: list[Lock]


class PortOperator(BaseModel):
    """A missing operator ID represents potentially multiple unknown operators."""

    operator_id: int | None
    name: str | None
    name_language: str | None
    name_fallback: bool
    relations: list[Literal["home", "destination"]]


class PortOperatorPage(Page[PortOperator]):
    port_code: str
    waterway_id: int


class PortVessel(LocalizedName):
    id: int
    slug: str
    operating_area: str
    relations: list[Literal["home", "destination"]]


class PortVesselPage(Page[PortVessel]):
    port_code: str
    waterway_id: int


class LockStatus(BaseModel):
    id: int
    status: str
    valid_from: datetime
    valid_to: datetime | None
    note: str | None
    source: str


class LockDetail(Lock):
    statuses: list[LockStatus]
