"""A hajó-válaszok (a 03 §5.2).

**A `VesselListItem` a katalóguslista eleme** (a F-CAT-03 oszlopai:
a hajónév, a típus, az azonosító, az üzemeltető, az állapot).
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from duna.domain.limits import MAX_INT64
from duna.schemas.common import TranslationFallback

VESSEL_DESCRIPTION_MAX_LENGTH = 1200
MAX_CLAIMED_VALUE_LENGTH = 100
MAX_CLAIMED_NUMBER = 1_000_000_000
# **A kérelemben megadható mezők** (a F-ADM-08) -> **a nyilvanos urlapon
# a szerkesztoi urlap ugyanezeket kinalja** -> **az ismeretlen kulcs a
# CSS-szelektorba kerulne** -> **az API 422-vel elutasitja**.
CLAIM_VALUE_FIELDS = (
    "length_m",
    "beam_m",
    "draught_max_m",
    "passenger_capacity",
)


class VesselListItem(BaseModel):
    """A katalóguslista egy eleme (a F-CAT-03 oszlopai).

    A `GET /api/v1/vessels` és a `GET /api/v1/search` ELEMETJE is
    ez a modell (a F-SRCH-05 ugyanezeket az oszlopokat kéri).
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str = Field(description="a kért vagy fallback nyelven visszaadott hajónév")
    name_language: str | None = Field(description="a megjelenített hajónév nyelve, ha ismert")
    name_fallback: bool = Field(description="a hajónév más nyelvű vagy a nyelve ismeretlen")
    available_languages: list[Literal["hu", "en", "de"]] = Field(
        description="azok a nyelvek, amelyeken a hajónév ténylegesen elérhető"
    )
    vessel_type_name: str = Field(description="a tipus neve (fordul)")
    vessel_type_name_language: str | None = Field(description="a megjelenített típusnév nyelve")
    vessel_type_name_fallback: bool = Field(description="a típusnév más nyelvű vagy hiányzik")
    vessel_category_code: str = Field(
        description="a megjelenítési kategória kódja (a szerkesztői hajófajta vagy a típusból számított)"
    )
    vessel_category_name: str = Field(description="a megjelenítési kategória neve (fordul)")
    vessel_category_name_language: str | None = Field(
        description="a megjelenített kategórianév nyelve"
    )
    vessel_category_name_fallback: bool = Field(
        description="a kategórianév más nyelvű vagy hiányzik"
    )
    identifier: str | None = Field(
        default=None,
        description=(
            "a teruletenkenti azonosito: a Dunan az ENI, "
            "a Balatonon a hajoszam vagy a nemzeti hajoszam"
        ),
    )
    identifier_type: str | None = Field(
        default=None, description="'eni' | 'national_reg_no' | 'callsign' | ..."
    )
    operator_name: str | None = Field(default=None, description="az uzemelteto neve (fordul)")
    operator_name_translation: TranslationFallback | None = Field(
        description="az üzemeltetőnév fordítása; null, ha nincs üzemeltető"
    )
    operating_area: str = Field(description="'duna' | 'balaton'")
    status: str = Field(description="'active' | 'excluded' | 'inactive' | 'scrapped'")
    verification_level: str = Field(
        description="a bizonyossagi szint (a badge) — a SZAMITOTT ertek"
    )
    verification_source: Literal["computed", "stored_stale"] = Field(
        default="computed",
        description="a badge forrasa; a 'stored_stale' az elterest jelzi",
    )
    last_position_ts: datetime | None = Field(
        default=None, description="az utolsó pozíció időbélyege"
    )
    last_ais_received_at: datetime | None = Field(
        default=None, description="az utolsó AIS-üzenet vételének időpontja"
    )
    mmsi_country_code: str | None = Field(
        default=None,
        description=(
            "az MMSI országkódja (ITU MID) ISO 3166-1 alpha-2 kóddal; "
            "null, ha nincs MMSI vagy a MID ismeretlen"
        ),
    )
    photo_count: int = Field(
        default=0,
        ge=0,
        description=(
            "a közzétett képek száma (0-3); a szerkesztői Kép hiánylista "
            "a 0 értékű hajókat listázza"
        ),
    )


class FieldOrigin(BaseModel):
    """A mezőnkénti eredet (a F-DET-15 mezőnkénti eredete).

    **A `value_snapshot` az aktuális érték EBBEN az eredetben** → **a
    konfliktus (a `prof` reviewer C-3 findingje) csak ezzel látható:
    két forrás, két különböző érték.**
    """

    model_config = ConfigDict(from_attributes=True)

    field_name: str
    origin: Literal["ais", "operator_claimed", "official", "editorial"]
    value_snapshot: str | None = Field(
        default=None,
        description="az adott forrástól származó érték (a konfliktus láttatásához)",
    )
    observed_at: datetime
    confidence: float | None = None
    source_name: str | None = None
    source_code: str | None = Field(default=None, description="a kapcsolt forrás nyilvános kódja")
    is_current: bool = Field(
        default=True,
        description="False, ha a forrás már nem aktuális (a történet)",
    )


class OwnershipPeriod(BaseModel):
    """Egy tulajdonos periódus (a F-DET-05 hajtörténet blokkja)."""

    model_config = ConfigDict(from_attributes=True)

    operator_name: str | None = Field(description="az üzemeltető neve (fordul)")
    operator_name_translation: TranslationFallback = Field(
        description="az időszak üzemeltetőnevének kiválasztott nyelve és fordítási állapota"
    )
    valid_from: date
    valid_to: date | None = Field(default=None, description="None = jelenleg is aktuális")


class LocationPart(BaseModel):
    """Az utolsó ismert hely egy önálló, esetleg fordított része."""

    kind: Literal["waterway", "river_km", "section", "basin"]
    text: str | None
    translation: TranslationFallback | None


class VesselPhotoInfo(BaseModel):
    """A közzétett kép forrása és felhasználási joga.

    **A `position` a hely** (1-3) → **az 1-es a fő kép** (a hero) →
    **a 2-es és a 3-as a galéria** → **a `position` szerint rendezve
    jönnek** (a `VesselDetail.photos`).
    """

    id: int
    position: int
    source: str
    rights: str
    updated_at: datetime


class VesselDetail(BaseModel):
    """A hajó adatlapja (a F-DET-01…16).

    **A `verification_level` a SZÁMÍTOTT érték** (a
    `vessel_verification` nézetből) → **nem a tároltból** → **a
    `verification_source` jelzi az eltérést** (`stored_stale`).
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str | None = Field(default=None, description="a hajó rövid történeti leírása")
    identifiers: list[VesselIdentifierDetail] = Field(
        default_factory=list,
        description="a nyilvántartott, aktív hajóazonosítók",
    )
    # **A KEPEK LISTAJA** (a `0039` bovites) -> **hajonkent legfeljebb
    # harom** -> **a `position` 1 a FO KEP** (a hero), **a 2-3 a
    # galeria** -> **a lista a `position` szerint rendezett** ->
    # **a reszletes adatlap egy helyen mutatja mindet**.
    photos: list[VesselPhotoInfo] = Field(
        default_factory=list,
        description="a hajo kepei (a pozicio 1 a fo kep, a 2-3 a galeria)",
    )
    verification_level: str = Field(
        description=(
            "a bizonyossági badge — a SZÁMÍTOTT érték "
            "(ais_identified|ais_partial|operator_claimed|name_only|unverified; "
            "a 02 §6.2 vessel_verification nézet számítja, a 05 §8.2 a badge)"
        )
    )
    verification_source: Literal["computed", "stored_stale"] = Field(
        default="computed",
        description="a badge forrása; a 'stored_stale' az eltérést jelzi",
    )
    status: str
    operating_area: str
    updated_at: datetime = Field(
        description="a vessel törzsadat rekordjának utolsó módosítása, nem a teljes adatlap frissessége"
    )
    is_self_propelled: bool = Field(description="a hajótípus jelzése alapján önjáró-e a hajó")
    vessel_type_code: str = Field(description="a hajótípus pontos azonosítója")
    vessel_type_name: str | None = Field(default=None, description="a típus neve (fordul)")
    vessel_category_code: str = Field(description="a megjelenítési kategória kódja")
    vessel_category_name: str | None = Field(
        default=None, description="a megjelenítési kategória neve (fordul)"
    )
    operator_id: int | None = Field(default=None, description="a jelenlegi üzemeltető azonosítója")
    operator_name: str | None = Field(default=None, description="az üzemeltető neve (fordul)")
    operator_country_code: str | None = Field(
        default=None, description="az üzemeltető nyilvántartott országának kétbetűs kódja"
    )
    home_port_id: int | None = Field(default=None, description="a hazai kikötő azonosítója")
    home_port_name: str | None = Field(default=None, description="a hazai kikötő neve (fordul)")
    flag_country_code: str | None = Field(
        default=None, description="a hajó lobogójának kétbetűs országkódja"
    )
    flag_country_name: str | None = Field(default=None, description="a zászlóország neve")
    mmsi_country_code: str | None = Field(
        default=None,
        description=(
            "az MMSI országkódja (ITU MID) ISO 3166-1 alpha-2 kóddal; "
            "null, ha nincs MMSI vagy a MID ismeretlen"
        ),
    )
    build_year: int | None = None
    length_m: str | None = Field(
        default=None, description="a hossz méterben (a Decimal stringként megy ki)"
    )
    beam_m: str | None = None
    draught_max_m: str | None = None
    draught_reference: Literal["RNW", "lake_operator", "unknown"] | None = None
    power_kw: int | None = Field(default=None, description="teljesítmény kW-ban")
    engine_description: str | None = Field(
        default=None,
        description="a motor leírása (a pl. „2x1544 LE”); a szám a power_kw-ban marad",
    )
    passenger_capacity: int | None = None

    # **A szöveges „hol van"** (a F-DET-06, R1-ben szövegesen) →
    # **a `vessel_last_position` nézetből + a szakasz- és a
    # vízway-nevekből** (a 02 §6.3a)
    location_text: str | None = Field(
        default=None,
        description=(
            'pl. „Duna, 1642–1635 km, Szob–Budapest szakasz"; '
            "None, ha nincs pozícióadat (a F-DET-16 jelölése)"
        ),
    )
    location_parts: list[LocationPart] = Field(
        description="az ismert hely részei és a helynevek fordítási állapota"
    )
    last_position_ts: datetime | None = Field(
        default=None, description="az utolsó pozíció időbélyege"
    )
    last_position_lat_e7: int | None = Field(default=None, description="szélesség, fok × 10⁷")
    last_position_lon_e7: int | None = Field(default=None, description="hosszúság, fok × 10⁷")
    last_position_sog_mps: str | None = Field(
        default=None, description="talajhoz viszonyított sebesség, m/s"
    )
    last_position_cog_deg: str | None = Field(
        default=None, description="talajhoz viszonyított irány, fok"
    )
    last_position_heading_deg: str | None = Field(default=None, description="orrirány, fok")
    last_position_source_kind: Literal["ais", "derived", "manual"] | None = Field(
        default=None, description="a pozíció forrástípusa"
    )
    last_ais_received_at: datetime | None = Field(
        default=None, description="az utolsó AIS-üzenet vételének időpontja"
    )
    last_river_km: str | None = Field(default=None, description="az utolsó folyó-kilométer")

    # **A mezőnkénti eredet** (a F-DET-15) → **a `vessel_data_origin`**
    origins: list[FieldOrigin] = Field(
        default_factory=list,
        description="a mezőnkénti eredet (F-DET-15).",
    )

    # **A hajótörténet** (a F-DET-05): a korábbi nevek külön
    # végponton, a tulajdonosváltások itt.
    ownership: list[OwnershipPeriod] = Field(
        default_factory=list,
        description="a tulajdonosváltások (a dátumtartománnyal)",
    )


class VesselEditingView(BaseModel):
    """A szerkesztoi nezet (a `06` §3.1).

    **Minden szerkesztheto mezot, minden nyelven, az eredettel** ->
    **a felulet a `fields` terkepbol dolgozik, a `PATCH` ugyanezt a
    mezoneveket fogadja** -> **a ketto kozt a `PATCH` a visszafejtett
    ertekeket kuldi, ezert nincs elveszett adat.**
    """

    id: int
    slug: str
    status: str
    mmsi: int | None = None
    eni: str | None = None
    imo: str | None = None
    callsign: str | None = None
    fields: dict[str, str | None] = Field(
        description=(
            "a szerkesztheto mezok aktualis ertekei (a null az ismeretlen); "
            "az azonositok (mmsi, eni, imo, callsign) is ebben a terkepben vannak"
        ),
    )
    translations: dict[str, dict[str, str | None]] = Field(
        description="a nyelvenkenti hivatalos nevek es leirasok",
    )
    certificates: list[VesselCertDetail] = Field(
        default_factory=list,
        description="a hajo engedelyei (a F-DET-02)",
    )
    origins: list[FieldOrigin] = Field(
        default_factory=list,
        description="a mezonkenti eredet (F-DET-15)",
    )
    # **A KEPEK** (a `0039` bovites) -> **a szerkeszto latsija, hogy
    # melyik helyek vannak betolltve** (a fo kep es a ket galeria helye).
    photos: list[VesselPhotoInfo] = Field(
        default_factory=list,
        description="a hajo kepei (a pozicio 1 a fo kep, a 2-3 a galeria)",
    )
    # **Az optimista zaras alapja** -> **a `PATCH` az `expected_updated_at`
    # mezoben ezt kuldi vissza** -> **el avult adatlap 409-cel jelez**.
    updated_at: datetime = Field(
        description="a hajó utolsó módosításának ideje (az optimista záráshoz)",
    )


class ConflictOrigin(BaseModel):
    """Egy mező egyik aktuális eredete."""

    origin: Literal["ais", "operator_claimed", "official", "editorial"]
    value_snapshot: str | None = None
    observed_at: datetime
    confidence: float | None = None


class VesselConflict(BaseModel):
    """Egy mező, ahol tobb aktuális eredet van (a F-ADM-09)."""

    vessel_id: int
    field_name: str
    origins: list[ConflictOrigin]


class ClaimSummary(BaseModel):
    """Egy nyitott kérelem a listaban."""

    id: int
    vessel_id: int
    subject: str
    body: str
    created_at: datetime
    sort_name: str
    slug: str
    has_photo: bool = False


class ClaimDetail(BaseModel):
    """Egy kérelem a hajo aktualis ertekeivel es az eredetekkel."""

    claim: dict[str, object]
    vessel: dict[str, object]
    origins: list[FieldOrigin]
    photo_positions: list[int] = Field(default_factory=list)


class FeedbackPhoto(BaseModel):
    """A visszajelzéshez csatolt kép a forrásával és a jognyilatkozatával."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, description="A kép base64-kódolt tartalma")
    source: str = Field(min_length=1, max_length=500)
    consent: Literal[True] = Field(description="A feltöltő jognyilatkozata")

    @field_validator("source", mode="before")
    @classmethod
    def strip_source(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class FeedbackCreate(BaseModel):
    """A public data correction, optionally not yet linked to a vessel."""

    model_config = ConfigDict(extra="forbid")

    vessel_id: int | None = Field(
        gt=0,
        le=MAX_INT64,
        description="A hajó azonosítója, vagy null, ha nem ismert",
    )
    subject: Literal["data_correction"] = "data_correction"
    category: Literal["data_correction"] = "data_correction"
    body: str = Field(default="", max_length=2000)
    claimed_values: dict[str, str | int | float | bool | None] | None = Field(
        default=None,
        description=(
            "a kérelemben megadott mezőértékek (a F-ADM-08) -> "
            "a szerkesztő a jóváhagyáskor ezeket alkalmazhatja"
        ),
    )
    photo: FeedbackPhoto | None = Field(
        default=None,
        description="A hajóhoz csatolt kép a forrásával és a jognyilatkozattal",
    )

    @field_validator("body")
    @classmethod
    def body_is_trimmed(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def correction_or_photo_required(self) -> FeedbackCreate:
        if self.photo is None and len(self.body) < 3:
            raise ValueError("Feedback must contain at least three non-whitespace characters")
        if self.photo is not None and self.vessel_id is None:
            raise ValueError("A photo requires a vessel")
        return self

    @field_validator("claimed_values")
    @classmethod
    def claimed_values_must_be_known_fields(
        cls, value: dict[str, str | int | float | bool | None] | None
    ) -> dict[str, str | int | float | bool | None] | None:
        if value is None:
            return value
        unknown = sorted(set(value) - set(CLAIM_VALUE_FIELDS))
        if unknown:
            raise ValueError(f"Unknown claimed field: {unknown[0]}")
        for field_name, field_value in value.items():
            if isinstance(field_value, str):
                if len(field_value) > MAX_CLAIMED_VALUE_LENGTH:
                    raise ValueError(f"The claimed value of {field_name} is too long")
            elif isinstance(field_value, float):
                if not math.isfinite(field_value) or abs(field_value) > MAX_CLAIMED_NUMBER:
                    raise ValueError(f"The claimed value of {field_name} is not a finite number")
            elif (
                isinstance(field_value, int)
                and not isinstance(field_value, bool)
                and abs(field_value) > MAX_CLAIMED_NUMBER
            ):
                raise ValueError(f"The claimed value of {field_name} is out of range")
        return value


class FeedbackCreated(BaseModel):
    id: int
    status: Literal["new"]


class VesselAlias(BaseModel):
    """A történeti név (a F-DET-05).

    **A `/aliases` a LEZÁRT neveket adja** (a `03` §3.1: a
    `valid_to IS NOT NULL` = a történet) → **a jelenlegi név a
    `vessel_i18n`-ből jön, nem duplikálódik itt.**
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    name_type: str = Field(description="'former' | 'official' | 'shipyard'")
    valid_from: date | None = None
    valid_to: date | None = None


class VesselIdentifierDetail(BaseModel):
    """A hajó azonosítója (a F-DET-02, a F-DET-15).

    **Az `/identifiers` szűrés nélkül mindent ad** (az aktív + a
    lezárt azonosítók egyaránt) → **a `valid_to` megmutatja, hogy
    aktív-e.**
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    identifier_type: str = Field(
        description="'eni' | 'imo' | 'mmsi' | 'callsign' | 'national_reg_no' | 'internal_code'"
    )
    value: str
    is_primary: bool = False
    origin: str = Field(description="'ais' | 'official' | 'operator_claimed' | 'editorial'")
    valid_from: date | None = None
    valid_to: date | None = None
    source_name: str | None = Field(default=None, description="a forras neve (a `data_source`-bol)")
    source_code: str | None = Field(default=None, description="a kapcsolt forrás nyilvános kódja")


class VesselCertDetail(BaseModel):
    """A hajó engedélye (a F-DET-02)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    cert_type: str
    authority: str | None = None
    issued_at: date | None = None
    expires_at: date | None = None
    document_ref: str | None = None
