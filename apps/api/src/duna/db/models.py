"""Az ORM modellek (a SQLAlchemy 2.0, a 01 §4.2).

**A `03` szerint a modellek a DB-sémából generálódnak** (a
`datamodel-code-generator`) → **egyelőre kézzel vannak megírva**
(a `03` §5.1a: "a `response_model` NEM kézzel írt másolat — a
DB-sémából generálódik") → **a `just ddl-diff` (a `02` §11) a
séma-driftet ellenőrzi** → **a modellek kézi karbantartása a
generálás bevezetéséig elfogadható.**

**Az itt definiált táblák (a `02` §5.1):** a `language`, a
`vessel_type`, a `vessel`, a `vessel_i18n`, a `operator`,
a `operator_i18n` → **a katalóguslista (a `03` §3.1
`GET /api/v1/vessels`) ezeket használja.**
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import UserDefinedType


class Geometry(UserDefinedType[str]):
    """A PostGIS `geometry(tipus, SRID)` oszloptipus a modellekhez.

    A `geoalchemy2` nem fuggoseg -> a tipus sajat `UserDefinedType`,
    ami a DDL-ben a `geometry(Point,4326)` szoveget adja.
    """

    cache_ok = True

    def __init__(self, geometry_type: str = "Point", srid: int = 4326) -> None:
        self.geometry_type = geometry_type
        self.srid = srid

    def get_col_spec(self, **kw: object) -> str:
        return f"geometry({self.geometry_type},{self.srid})"


class Base(DeclarativeBase):
    """A deklaratív alap (a SQLAlchemy 2.0)."""


class Language(Base):
    """A nyelv (a `02` §5.1)."""

    __tablename__ = "language"

    code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    name_native: Mapped[str] = mapped_column(String)
    name_en: Mapped[str] = mapped_column(String)
    is_rtl: Mapped[bool] = mapped_column(Boolean, default=False)


class VesselCategory(Base):
    """A megjelenítési hajókategória (a gyűjtőkategória), a `0043` migráció."""

    __tablename__ = "vessel_category"

    code: Mapped[str] = mapped_column(String, primary_key=True)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)


class VesselCategoryI18n(Base):
    """A hajókategória neve (a `0043` migráció)."""

    __tablename__ = "vessel_category_i18n"

    category_code: Mapped[str] = mapped_column(
        String, ForeignKey("vessel_category.code"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(CHAR(2), ForeignKey("language.code"), primary_key=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String, nullable=True)


class VesselType(Base):
    """A hajótípus (a `02` §5.1)."""

    __tablename__ = "vessel_type"

    code: Mapped[str] = mapped_column(String, primary_key=True)
    un_code_28: Mapped[str | None] = mapped_column(String, nullable=True)
    ais_type_code: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    cargo_category: Mapped[str | None] = mapped_column(String, nullable=True)
    is_self_propelled: Mapped[bool] = mapped_column(Boolean, default=True)
    operating_area: Mapped[str] = mapped_column(String, default="duna")
    category_code: Mapped[str] = mapped_column(String, ForeignKey("vessel_category.code"))


class VesselTypeI18n(Base):
    """A hajótípus neve (a `02` §5.1) — fordított."""

    __tablename__ = "vessel_type_i18n"

    vessel_type_code: Mapped[str] = mapped_column(
        String, ForeignKey("vessel_type.code"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(CHAR(2), ForeignKey("language.code"), primary_key=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String, nullable=True)


class Operator(Base):
    """Az üzemeltető (a `02` §4.5).

    **A `legal_name` a hivatalos neve** (a `operator_i18n` a megjelenített
    fordított név).
    """

    __tablename__ = "operator"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    legal_name: Mapped[str] = mapped_column(String)
    country_code: Mapped[str] = mapped_column(CHAR(2))
    website: Mapped[str | None] = mapped_column(String, nullable=True)
    founded: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class OperatorI18n(Base):
    """Az üzemeltető neve (a `02` §5.1)."""

    __tablename__ = "operator_i18n"

    operator_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("operator.id", ondelete="CASCADE"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(CHAR(2), ForeignKey("language.code"), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)


class Country(Base):
    """Az ország (a `02` §5.1) — a `flag_country_code` hivatkozik rá.

    **Az oszlop `name_local`** (a `02` §4.2) — **nem `name`**.
    """

    __tablename__ = "country"

    code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    name_local: Mapped[str] = mapped_column(String)
    eu_member: Mapped[bool] = mapped_column(Boolean, default=False)


class Port(Base):
    """A kikötő (a `02` §4.3) — a `home_port_id` hivatkozik rá.

    **A NÉV a `port_i18n`-ben van** (a `02` §4.2) → **a `Port` maga
    nem tartalmaz `name`-et** → **a `PortI18n` a fordított név.**
    """

    __tablename__ = "port"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    unlocode: Mapped[str | None] = mapped_column(CHAR(5), nullable=True)
    port_type: Mapped[str] = mapped_column(String)
    waterway_id: Mapped[int] = mapped_column(BigInteger)
    country_code: Mapped[str] = mapped_column(CHAR(2))
    river_km: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    geom: Mapped[str | None] = mapped_column(Geometry("Point", 4326), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class PortI18n(Base):
    """A kikötő neve (a `02` §4.2) — fordított."""

    __tablename__ = "port_i18n"

    port_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("port.id", ondelete="CASCADE"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(CHAR(2), ForeignKey("language.code"), primary_key=True)
    name: Mapped[str] = mapped_column(String)
    address: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)


class VesselIdentifier(Base):
    """A hajó azonosítója (a `02` §5.1).

    **A `valid_to IS NULL` az AKTÍV** (a 03 §3.1: a `/aliases` a
    lezártakat adja, a `/identifiers` mindet).
    """

    __tablename__ = "vessel_identifier"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    vessel_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vessel.id", ondelete="CASCADE"))
    identifier_type: Mapped[str] = mapped_column(String)
    value: Mapped[str] = mapped_column(String)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    origin: Mapped[str] = mapped_column(String)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("data_source.id"), nullable=True
    )


class Vessel(Base):
    """A hajó (a `02` §5.1).

    **A `verification_level` a TÁROLT érték** (a `03` §3.1: a szűrő
    a tárolt értékre épül) → **az adatlap a számítottat adja** (a
    `vessel_verification` nézet, a `02` §6.2).
    """

    __tablename__ = "vessel"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    mmsi: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # **A LAZOS AZONOSITO OSZLOPOK** (a `0037` migracio utan) ->
    # **a kanonikus masolat a `vessel_identifier` tablaban van**
    # -> **a `callsign` es az `imo` a tablabol VAN FELTOLTVE**
    # -> **a `vessel.eni` oszlop IS MARAD** (a static import es a
    # minosegi riport olvassa) -> **a trigger szinkronizalja**.
    eni: Mapped[str | None] = mapped_column(CHAR(8), nullable=True)
    imo: Mapped[str | None] = mapped_column(CHAR(7), nullable=True)
    callsign: Mapped[str | None] = mapped_column(String, nullable=True)
    slug: Mapped[str] = mapped_column(String, unique=True)
    sort_name: Mapped[str] = mapped_column(String, default="")
    vessel_type_code: Mapped[str] = mapped_column(String, ForeignKey("vessel_type.code"))
    # **A szerkesztői hajófajta** -> **NULL = a típusból számított
    # gyűjtőkategória** (a `0043` migráció).
    category_code: Mapped[str | None] = mapped_column(
        String, ForeignKey("vessel_category.code"), nullable=True
    )
    operating_area: Mapped[str] = mapped_column(String, default="duna")
    flag_country_code: Mapped[str | None] = mapped_column(
        CHAR(2), ForeignKey("country.code"), nullable=True
    )
    operator_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("operator.id"), nullable=True
    )
    home_port_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("port.id"), nullable=True
    )
    home_river_section_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    home_basin_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_position_ts: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_ais_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # **A legutalsó pozíció a `vessel` táblán** (a `0036` migráció).
    #
    # **A `position` előzménytábla megszűnt** → a hajó maga hordozza a
    # legfrissebb állapotát → **egy sor hajónként**.
    #
    # **A `last_geom` (a PostGIS pont) és a `last_river_km` a
    # `check_models` miatt itt van** → a modellnek le kell fednie a
    # `vessel` tábla összes oszlopát (a betöltő a `last_geom`-ot
    # közvetlenül írja, a `vessel_last_position` nézet a `last_geom`-ból
    # adja a `geom`-ot). PostGIS nélküli DB-ben a `last_geom` `text`.
    last_lat_e7: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_lon_e7: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_sog_mps: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    last_cog_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    last_heading_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    last_nav_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_river_km: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    last_geom: Mapped[str | None] = mapped_column(Geometry, nullable=True)
    build_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    length_m: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    beam_m: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    draught_max_m: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    draught_reference: Mapped[str | None] = mapped_column(String, nullable=True)
    power_kw: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # **A MOTOR LEIRASA** (a pl. "2x1544 LE") -> **a szam a
    # `power_kw` marad** (a szuresre) -> **a szoveg a
    # megjelenitesre** (a "Teljesitmeny" sor).
    engine_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, default="active")
    verification_level: Mapped[str] = mapped_column(String, default="name_only")
    passenger_capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # **a kapcsolatok** (a `03` §5.4: a JOIN-ek a service/repo rétegen)
    type: Mapped[VesselType] = relationship(lazy="joined")
    operator: Mapped[Operator | None] = relationship(lazy="joined")
    names: Mapped[list[VesselI18n]] = relationship(lazy="selectin", back_populates="vessel")


class VesselPhoto(Base):
    """A hajó szerkesztő által feltöltött fényképei.

    **A `position` a hely** (1-3) → **az 1-es pozíció a FŐ KÉP** (a
    hero) → **a 2-es és a 3-as a galéria** → **a `(vessel_id,
    position)` egyedi** → **hajónként legfeljebb három kép**.
    """

    __tablename__ = "vessel_photo"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    vessel_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vessel.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    media_type: Mapped[str] = mapped_column(String)
    source: Mapped[str] = mapped_column(String)
    rights: Mapped[str] = mapped_column(String)
    uploaded_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VesselI18n(Base):
    """A hajó neve (a `02` §5.1).

    **A `name` a hivatalos latin név** (nem fordul, a §5.8.4) → **a
    `sort_name` a rendezéshez** (a `vessel`-en, denormalizálva).
    """

    __tablename__ = "vessel_i18n"

    vessel_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("vessel.id", ondelete="CASCADE"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(CHAR(2), ForeignKey("language.code"), primary_key=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String, nullable=True)

    vessel: Mapped[Vessel] = relationship(back_populates="names")


class DataSource(Base):
    """A adatforrás (a `02` §5.1) — a `vessel_data_origin.source_id`."""

    __tablename__ = "data_source"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String)
    provider: Mapped[str | None] = mapped_column(String, nullable=True)
    license_type: Mapped[str] = mapped_column(String, default="unknown")
    license_ref: Mapped[str | None] = mapped_column(String, nullable=True)
    coverage_desc: Mapped[str | None] = mapped_column(String, nullable=True)
    quality_tier: Mapped[str] = mapped_column(String, default="c")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class VesselDataOrigin(Base):
    """A mezőnkénti eredet (a `02` §5.1, a F-DET-15).

    **A `value_snapshot` az AKTUÁLIS érték ebben az eredetben** →
    **a konfliktus (két forrás, két érték) csak ezzel látható.**
    """

    __tablename__ = "vessel_data_origin"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    vessel_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vessel.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(String)
    origin: Mapped[str] = mapped_column(String)
    value_snapshot: Mapped[str | None] = mapped_column(String, nullable=True)
    source_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("data_source.id"), nullable=True
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)


class VesselOwnership(Base):
    """A tulajdonos periódus (a `02` §5.1, a F-DET-05).

    **A `valid_to IS NULL` az aktuális** → **a `PRIMARY KEY (vessel_id,
    valid_from)`** → **egy hajónak egy időpontban egy tulajdonosa van.**
    """

    __tablename__ = "vessel_ownership"

    vessel_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("vessel.id", ondelete="CASCADE"), primary_key=True
    )
    operator_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("operator.id"))
    valid_from: Mapped[date] = mapped_column(Date, primary_key=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("data_source.id"), nullable=True
    )


class VesselAlias(Base):
    """A történeti név (a `02` §5.1, a F-DET-05).

    **A `valid_to IS NOT NULL` a TÖRTÉNETI** (a `03` §3.1: az
    `/aliases` a lezártakat adja; a jelenlegi név a `vessel_i18n`-ből
    jön).
    """

    __tablename__ = "vessel_alias"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    vessel_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vessel.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String)
    name_type: Mapped[str] = mapped_column(String)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class Waterway(Base):
    """A vízway (a `02` §4.1) — a `port.waterway_id` hivatkozik rá."""

    __tablename__ = "waterway"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    waterway_type: Mapped[str] = mapped_column(String)
    length_km: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class VesselCert(Base):
    """A hajó engedélye (a `02` §4.9 — a F-DET-02).

    **A `/certificates` szűrés nélkül mindent ad** (a `03` §3.1:
    az aktív + a lezárt engedélyek egyaránt) → **nincs
    `valid_to IS NULL` szűrő.**
    """

    __tablename__ = "vessel_cert"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    vessel_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vessel.id", ondelete="CASCADE"))
    cert_type: Mapped[str] = mapped_column(String)
    authority: Mapped[str | None] = mapped_column(String, nullable=True)
    issued_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_ref: Mapped[str | None] = mapped_column(String, nullable=True)


class ContentKey(Base):
    """A tartalmi kulcs (a `02` §5.1 — a F-NF-01…15).

    **A `source_lang` a kulcs eredeti nyelve** → **a fallback-lánc
    a `source_lang`-től indul** (a `03` §6.3: "a kód / az eredeti
    érték").
    """

    __tablename__ = "content_key"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    domain: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    source_lang: Mapped[str] = mapped_column(CHAR(2))
    is_placeholder: Mapped[bool] = mapped_column(Boolean, default=False)


class ContentText(Base):
    """A tartalom fordítása (a `02` §5.1 — a F-NF-01…15).

    **A `status='published'` a KAPU** (a `03` §6.2a, a C-5 finding) →
    **a nem publikált fordítás nem látható** a publikus API-n.
    """

    __tablename__ = "content_text"

    content_key: Mapped[str] = mapped_column(
        String, ForeignKey("content_key.key", ondelete="CASCADE"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(CHAR(2), ForeignKey("language.code"), primary_key=True)
    text: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="draft")
    author_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("app_user.id"), nullable=True
    )
    reviewed_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("app_user.id"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AppUser(Base):
    """A szerkesztő (a `02` §9 — a `app_user`).

    **A `role` a szerkesztő NEM változtathatja** (a V-N-7 finding) →
    **a DB-szintű védelem a trigger** (a `guard_role_change`).

    **A `password_hash` a 'local' providerhez KÖTELEZŐ** (a P1-14
    finding) → **a `CHECK` constraint a DB-ben.**
    """

    __tablename__ = "app_user"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    email: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    locale: Mapped[str] = mapped_column(CHAR(2), default="hu")
    unit_system: Mapped[str] = mapped_column(String, default="metric")
    auth_provider: Mapped[str] = mapped_column(String, default="local")
    auth_subject: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str] = mapped_column(String, default="editor")
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    password_change_required: Mapped[bool] = mapped_column(Boolean, default=False)
    auth_revision: Mapped[int] = mapped_column(BigInteger, default=0)
    session_token_hash: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    session_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
