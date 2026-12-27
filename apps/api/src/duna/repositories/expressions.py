"""Shared expressions for localized vessel data."""

from sqlalchemy import String, case, cast, exists, func, select
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql import ColumnElement

from duna.db.models import (
    OperatorI18n,
    PortI18n,
    Vessel,
    VesselCategoryI18n,
    VesselI18n,
    VesselIdentifier,
    VesselType,
    VesselTypeI18n,
)
from duna.domain.text import NAME_WHITESPACE


def language_order(lang: str, column: InstrumentedAttribute[str]) -> ColumnElement[int]:
    """The single fallback order of the localized vessel expressions.

    Requested language first, then English, then Hungarian, then any other
    available translation (alphabetically by language code). Every helper in
    this module uses this order without a separate language filter.
    """
    return case((column == lang, 0), (column == "en", 1), (column == "hu", 2), else_=3)


def active_identifier_match(raw: str) -> ColumnElement[bool]:
    return exists(
        select(VesselIdentifier.id)
        .where(
            VesselIdentifier.vessel_id == Vessel.id,
            VesselIdentifier.valid_to.is_(None),
            VesselIdentifier.value == raw,
        )
        .correlate(Vessel)
    )


def vessel_name(lang: str, *, return_language: bool = False) -> ColumnElement[str]:
    return (
        select(VesselI18n.lang if return_language else VesselI18n.name)
        .where(
            VesselI18n.vessel_id == Vessel.id,
            func.trim(VesselI18n.name, NAME_WHITESPACE) != "",
        )
        .order_by(language_order(lang, VesselI18n.lang), VesselI18n.lang)
        .limit(1)
        .correlate(Vessel)
        .scalar_subquery()
    )


def vessel_display_name(lang: str) -> ColumnElement[str]:
    return func.coalesce(
        vessel_name(lang),
        func.nullif(Vessel.sort_name, ""),
        "MMSI " + cast(Vessel.mmsi, String),
        "",
    )


def vessel_description(lang: str, *, return_language: bool = False) -> ColumnElement[str]:
    return (
        select(VesselI18n.lang if return_language else VesselI18n.description)
        .where(
            VesselI18n.vessel_id == Vessel.id,
            func.trim(VesselI18n.description, NAME_WHITESPACE) != "",
        )
        .order_by(language_order(lang, VesselI18n.lang), VesselI18n.lang)
        .limit(1)
        .correlate(Vessel)
        .scalar_subquery()
    )


def vessel_type_name(lang: str, *, return_language: bool = False) -> ColumnElement[str]:
    return (
        select(VesselTypeI18n.lang if return_language else VesselTypeI18n.name)
        .where(
            VesselTypeI18n.vessel_type_code == Vessel.vessel_type_code,
            func.trim(VesselTypeI18n.name, NAME_WHITESPACE) != "",
        )
        .order_by(language_order(lang, VesselTypeI18n.lang), VesselTypeI18n.lang)
        .limit(1)
        .correlate(Vessel)
        .scalar_subquery()
    )


def vessel_category_code() -> ColumnElement[str]:
    """A hajó megjelenítési kategóriájának kódja (a szerkesztői felülírás vagy a típusból)."""
    return func.coalesce(Vessel.category_code, VesselType.category_code)


def vessel_category_name(lang: str, *, return_language: bool = False) -> ColumnElement[str]:
    return (
        select(VesselCategoryI18n.lang if return_language else VesselCategoryI18n.name)
        .where(
            VesselCategoryI18n.category_code == vessel_category_code(),
            func.trim(VesselCategoryI18n.name, NAME_WHITESPACE) != "",
        )
        .order_by(language_order(lang, VesselCategoryI18n.lang), VesselCategoryI18n.lang)
        .limit(1)
        .correlate(Vessel, VesselType)
        .scalar_subquery()
    )


def operator_name(lang: str, *, return_language: bool = False) -> ColumnElement[str]:
    return (
        select(OperatorI18n.lang if return_language else OperatorI18n.display_name)
        .where(
            OperatorI18n.operator_id == Vessel.operator_id,
            OperatorI18n.display_name.is_not(None),
            func.trim(OperatorI18n.display_name, NAME_WHITESPACE) != "",
        )
        .order_by(language_order(lang, OperatorI18n.lang), OperatorI18n.lang)
        .limit(1)
        .correlate(Vessel)
        .scalar_subquery()
    )


def port_name(
    lang: str, port_id: InstrumentedAttribute[int | None], *, return_language: bool = False
) -> ColumnElement[str]:
    return (
        select(PortI18n.lang if return_language else PortI18n.name)
        .where(
            PortI18n.port_id == port_id,
            func.trim(PortI18n.name, NAME_WHITESPACE) != "",
        )
        .order_by(language_order(lang, PortI18n.lang), PortI18n.lang)
        .limit(1)
        .correlate(Vessel)
        .scalar_subquery()
    )


def display_identifier_id(area: str) -> ColumnElement[int]:
    preferred = "eni" if area == "duna" else "national_reg_no"
    return (
        select(VesselIdentifier.id)
        .where(VesselIdentifier.vessel_id == Vessel.id, VesselIdentifier.valid_to.is_(None))
        .order_by(
            (VesselIdentifier.identifier_type == preferred).desc(),
            VesselIdentifier.is_primary.desc(),
            VesselIdentifier.id,
        )
        .limit(1)
        .correlate(Vessel)
        .scalar_subquery()
    )
