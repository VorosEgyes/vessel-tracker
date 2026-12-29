"""Editor writes for the vessel fields with the per-field origin rows.

Only the fields listed here can be corrected by an editor. Every change is
written together with an `editorial` origin row, so the AIS value stays
visible next to the corrected one (the F-ADM-03).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import cast

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)
from duna.domain.text import normalize_search_text
from duna.schemas.vessel import (
    VESSEL_DESCRIPTION_MAX_LENGTH,
    FieldOrigin,
    VesselCertDetail,
    VesselEditingView,
    VesselPhotoInfo,
)

# **A szerkeszthető mezők** (a `vessel_data_origin` mezőneveivel együtt) ->
# **a `just vessel-quality-report` ugyanezeket a csoportokat vizsgálja.**
NUMERIC_FIELDS = (
    "length_m",
    "beam_m",
    "draught_max_m",
)
INTEGER_FIELDS = ("power_kw", "passenger_capacity", "build_year")
TEXT_FIELDS = ("engine_description",)
REFERENCE_FIELDS = ("draught_reference", "category_code")
# **A kapcsolatok** (az operator es a kikotok) -> **a F-ADM-01 a
# "uzemelteto" javitasat is kozvetlen ulvonja** -> **ezek is
# szerkeszthetok.**
RELATION_FIELDS = ("operator_id", "home_port_id")
# **A BESOROLAS MEZOI** (a szerkesztői adatlap minden mezője) ->
# **a statusz, a hajotipus, a vizterulet es a zaszloorszag** ->
# **a `0044` migracio adja a `vt_vessel_editor` jogait**.
VESSEL_STATUSES = ("active", "excluded", "inactive", "scrapped")
OPERATING_AREAS = ("duna", "balaton")
CLASSIFICATION_FIELDS = ("status", "vessel_type_code", "operating_area", "flag_country_code")
# **A KOTELEZO (NOT NULL) MEZOK** -> **a null ertek nem mentheto**.
REQUIRED_FIELDS = ("status", "vessel_type_code", "operating_area")
# **AZ AZONOSITOK** -> **a `vessel_identifier` a kanonikus tabla**
# (a **`vessel` lapos oszlopait a triggerek szinkronizaljak**) ->
# **a PATCH ugyanezen a neven fogadja oket** -> **a null lezarja az
# aktiv sort**.
IDENTIFIER_FIELDS = ("mmsi", "eni", "imo", "callsign")
# **Az azonositok formatuma** -> **a lapos oszlopok (`mmsi integer`,
# `eni char(8)`, `imo char(7)`) miatt** -> **a trigger `::int` castja
# is csak szamjegyet fogad**.
IDENTIFIER_DIGITS = {"mmsi": 9, "eni": 8, "imo": 7}
# **A hivojel nem primer** (a `0037` migracio: a hivojel a nem zart
# sorok kozul a legutolso).
IDENTIFIER_PRIMARY = {"mmsi": True, "eni": True, "imo": True, "callsign": False}
IDENTIFIER_MAX_LENGTH = {"callsign": 32}
# **A fordulhato mezok** (a `vessel_i18n` oszlopai) -> **a neve nem
# torolhato** (a `NOT NULL` miatt), a leirasa igen.
TRANSLATABLE_FIELDS = ("name", "description")
EDITABLE_FIELDS = (
    NUMERIC_FIELDS
    + INTEGER_FIELDS
    + TEXT_FIELDS
    + REFERENCE_FIELDS
    + RELATION_FIELDS
    + CLASSIFICATION_FIELDS
)
# **A PATCH altal fogadott mezok** -> **a szerkesztheto oszlopok es az
# azonositok egyutt** -> **a `record_vessel_origin` tovabbra is csak az
# oszlopmezoket latja** -> **a `decide_conflict` az oszlopmezok, az
# azonositok es a fordithato mezok (`name.<lang>`, `description.<lang>`)
# kozul old**.
PATCHABLE_FIELDS = EDITABLE_FIELDS + IDENTIFIER_FIELDS
# **A konfliktus dontesei** -> **barmelyik jelen levo eredet nyerhet**
# **vagy a `both`** (ilyenkor mindketto aktualis marad).
CONFLICT_DECISIONS = ("ais", "operator_claimed", "official", "editorial", "both")

# **A MEZOK TARTOMANYAI** (a `02` §5.1 oszloptipusai szerint) ->
# **a CSV-validator (`domain/csv_vessels.py`) ugyanezeket ellenorzi**
# -> **a ket iras ut egyezik** -> **a hiba 422, nem 503**.
NUMERIC_MAXIMA = {
    "length_m": Decimal("9999.99"),
    "beam_m": Decimal("999.99"),
    "draught_max_m": Decimal("99.99"),
}
INTEGER_MAXIMA = {
    "build_year": 9999,
    "power_kw": 100000,
    "passenger_capacity": 100000,
}

# **A `draught_reference` értékei** (a `02` §5.1 szerint).
DRAUGHT_REFERENCES = ("RNW", "lake_operator", "unknown")

# **A megjelenítési hajókategóriák** (a `0043` migráció seedje) ->
# **a szerkesztői hajófajta csak ezek közül választható** -> **NULL =
# a típusból számított kategória**.
VESSEL_CATEGORIES = (
    "cruise_ship",
    "passenger_ship",
    "ferry",
    "cargo_ship",
    "tanker",
    "tug",
    "pusher",
    "barge",
    "service_ship",
    "fishing_ship",
    "pleasure_craft",
    "floating_object",
    "unknown",
)

# **A MEZOK OSZLOPTIPUSAI** (a `02` §5.1 szerint) -> **a konfliktusoldas
# a `value_snapshot`-et (egy TEXT oszlopbol) ezzel a tipussal castolja** ->
# **a stringet a PostgreSQL konvertalja** (a `boolean`/`timestamptz` eseten
# az asyncpg nem tud -> a cast a DB oldalara kerul).
# **A `build_year` `smallint`** (nem `integer`) -> **a 40000-es ertek
# overflowelne** -> **a `_normalize` tartomany-ellenorzese elkapja elotte**.
FIELD_CASTS: dict[str, str] = {
    **dict.fromkeys(NUMERIC_FIELDS, "numeric"),
    **{name: "integer" for name in INTEGER_FIELDS if name != "build_year"},
    "build_year": "smallint",
    **dict.fromkeys(TEXT_FIELDS, "text"),
    "draught_reference": "text",
    "category_code": "text",
    **dict.fromkeys(RELATION_FIELDS, "bigint"),
    **dict.fromkeys(CLASSIFICATION_FIELDS, "text"),
}

# **A szerkesztoi eredet bizalma** -> **a `vessel_data_origin_current`
# nézet a legmagasabb bizalmú sort tekinti aktuálisnak** -> **a
# szerkesztoi javítás az AIS érték elé kerül**, de az AIS sor megmarad.
EDITORIAL_CONFIDENCE = Decimal("1.00")


class InvalidFieldValueError(ValueError):
    """A mező értéke nem felel meg a szerkeszthető mező szabályainak."""


def normalize_field_values(values: dict[str, object]) -> dict[str, object]:
    """Validate the given fields and return them in their stored types."""
    normalized: dict[str, object] = {}
    for name, value in values.items():
        if name not in PATCHABLE_FIELDS:
            raise InvalidFieldValueError(f"Unknown editable field: {name}")
        normalized[name] = _normalize(name, value)
    return normalized


def _normalize(name: str, value: object) -> object:
    if value is None:
        if name in REQUIRED_FIELDS:
            raise InvalidFieldValueError(f"{name} must not be empty")
        return None
    if name == "status":
        if value not in VESSEL_STATUSES:
            raise InvalidFieldValueError("status is not a known vessel status")
        return value
    if name == "operating_area":
        if value not in OPERATING_AREAS:
            raise InvalidFieldValueError("operating_area is not a known area")
        return value
    if name == "flag_country_code":
        if not isinstance(value, str):
            raise InvalidFieldValueError("flag_country_code must be text")
        code = value.strip().upper()
        if len(code) != 2 or not code.isascii() or not code.isalpha():
            raise InvalidFieldValueError("flag_country_code must be a two-letter code")
        return code
    if name == "vessel_type_code":
        if not isinstance(value, str):
            raise InvalidFieldValueError("vessel_type_code must be text")
        code = value.strip()
        if not code or len(code) > 64:
            raise InvalidFieldValueError("vessel_type_code is missing or too long")
        return code
    if name in IDENTIFIER_FIELDS:
        return _normalize_identifier(name, value)
    if name in NUMERIC_FIELDS:
        return _normalize_numeric(name, value)
    if name in INTEGER_FIELDS or name in RELATION_FIELDS:
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidFieldValueError(f"{name} must be an integer")
        if value < 0:
            raise InvalidFieldValueError(f"{name} must not be negative")
        integer_maximum = INTEGER_MAXIMA.get(name)
        if integer_maximum is not None and value > integer_maximum:
            raise InvalidFieldValueError(f"{name} is out of range")
        return value
    if name == "draught_reference":
        if value not in DRAUGHT_REFERENCES:
            raise InvalidFieldValueError("draught_reference is not a known reference")
        return value
    if name == "category_code":
        if value not in VESSEL_CATEGORIES:
            raise InvalidFieldValueError("category_code is not a known vessel category")
        return value
    if not isinstance(value, str):
        raise InvalidFieldValueError(f"{name} must be text")
    if len(value) > 500:
        raise InvalidFieldValueError(f"{name} is too long")
    return value


def _normalize_numeric(name: str, value: object) -> Decimal:
    """Validate one numeric field the same way as the CSV prevalidator.

    The stored columns are `numeric(p,2)` with a non-negative range, so the
    accepted form is digits with at most two decimals: no sign, no exponent
    notation and no non-finite value.
    """
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise InvalidFieldValueError(f"{name} must be a number")
    text_value = value.strip() if isinstance(value, str) else str(value)
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text_value) is None:
        raise InvalidFieldValueError(f"{name} must be a decimal number")
    if "." in text_value and len(text_value.rsplit(".", 1)[1]) > 2:
        raise InvalidFieldValueError(f"{name} must have at most two decimals")
    try:
        number = Decimal(text_value)
    except InvalidOperation:
        raise InvalidFieldValueError(f"{name} must be a number") from None
    if not number.is_finite():
        raise InvalidFieldValueError(f"{name} must be a number")
    # **A TARTOMANY** (a `02` §5.1 oszloptipusai) -> **a CSV-validator
    # ugyanezeket ellenorzi** (`domain/csv_vessels.py`) -> **a ket
    # iras ut egyezik** -> **a hiba 422, nem 503**.
    maximum = NUMERIC_MAXIMA.get(name)
    if maximum is not None and number > maximum:
        raise InvalidFieldValueError(f"{name} is out of range")
    return number


async def validate_relation_references(session: AsyncSession, values: Mapping[str, object]) -> None:
    """Reject a missing operator or port before the foreign key would fail."""
    if values.get("operator_id") is not None:
        known = await session.scalar(
            text("SELECT 1 FROM public.operator WHERE id = :id"),
            {"id": values["operator_id"]},
        )
        if known is None:
            raise InvalidFieldValueError("operator_id is not a known operator")
    if values.get("home_port_id") is not None:
        known = await session.scalar(
            text("SELECT 1 FROM public.port WHERE id = :id"),
            {"id": values["home_port_id"]},
        )
        if known is None:
            raise InvalidFieldValueError("home_port_id is not a known port")


def _normalize_identifier(name: str, value: object) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        text_value = str(value)
    elif isinstance(value, str):
        text_value = value.strip()
    else:
        raise InvalidFieldValueError(f"{name} must be text")
    digits = IDENTIFIER_DIGITS.get(name)
    if digits is not None:
        if len(text_value) != digits or not text_value.isascii() or not text_value.isdigit():
            raise InvalidFieldValueError(f"{name} must be {digits} digits")
        if set(text_value) == {"0"}:
            raise InvalidFieldValueError(f"{name} is not a real identifier")
        return text_value
    if not text_value or len(text_value) > IDENTIFIER_MAX_LENGTH[name]:
        raise InvalidFieldValueError("callsign is missing or too long")
    if any(ord(char) < 32 or ord(char) == 127 for char in text_value):
        raise InvalidFieldValueError("callsign contains a control character")
    return text_value


async def patch_vessel_fields(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    values: dict[str, object],
    actor_id: int,
    expected_updated_at: datetime | None = None,
) -> str:
    """Write the given vessel fields and record the editorial origins.

    The outcome is "updated", "not_found" or "conflict". When
    `expected_updated_at` is given and the vessel has been modified since,
    nothing is written and "conflict" is returned. The origin rows and the
    audit entry are written in the same transaction as the vessel row.
    """
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    if not values:
        raise ValueError("At least one field is required")
    normalized = normalize_field_values(values)
    vessel_updates = {
        name: value for name, value in normalized.items() if name not in IDENTIFIER_FIELDS
    }
    identifier_updates = {
        name: value for name, value in normalized.items() if name in IDENTIFIER_FIELDS
    }
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        locked = (
            (
                await session.execute(
                    text("SELECT updated_at FROM public.vessel WHERE id = :vessel_id FOR UPDATE"),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .one_or_none()
        )
        if locked is None:
            return "not_found"
        if expected_updated_at is not None and locked["updated_at"] != expected_updated_at:
            return "conflict"
        if "vessel_type_code" in vessel_updates:
            known = await session.scalar(
                text("SELECT 1 FROM public.vessel_type WHERE code = :code"),
                {"code": vessel_updates["vessel_type_code"]},
            )
            if known is None:
                raise InvalidFieldValueError("vessel_type_code is not a known vessel type")
        if vessel_updates.get("flag_country_code") is not None:
            known = await session.scalar(
                text("SELECT 1 FROM public.country WHERE code = :code"),
                {"code": vessel_updates["flag_country_code"]},
            )
            if known is None:
                raise InvalidFieldValueError("flag_country_code is not a known country")
        await validate_relation_references(session, vessel_updates)
        if vessel_updates:
            assignments = ", ".join(f"{name} = :{name}" for name in vessel_updates)
            parameters: dict[str, object] = {"vessel_id": vessel_id, **vessel_updates}
            updated = await session.scalar(
                text(f"UPDATE public.vessel SET {assignments} WHERE id = :vessel_id RETURNING id"),
                parameters,
            )
        else:
            updated = vessel_id
        if updated is None:
            return "not_found"
        for name, value in identifier_updates.items():
            await _write_identifier(
                session,
                vessel_id=vessel_id,
                identifier_type=name,
                value=cast(str | None, value),
            )
        for name, value in normalized.items():
            await session.execute(
                text("""
                    INSERT INTO public.vessel_data_origin
                        (vessel_id, field_name, origin, value_snapshot, observed_at,
                         confidence, is_current)
                    VALUES (:vessel_id, :field_name, 'editorial', CAST(:value_snapshot AS text), now(),
                            :confidence, true)
                    ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                    DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                                  observed_at = EXCLUDED.observed_at,
                                  confidence = EXCLUDED.confidence
                """),
                {
                    "vessel_id": vessel_id,
                    "field_name": name,
                    "value_snapshot": _snapshot(value),
                    "confidence": EDITORIAL_CONFIDENCE,
                },
            )
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'vessel', :vessel_id,
                        jsonb_build_object('operation', 'editorial_field_update',
                                           'fields', CAST(:fields AS jsonb)))
            """),
            {
                "actor_id": actor_id,
                "vessel_id": vessel_id,
                "fields": _fields_json(normalized),
            },
        )
    return "updated"


async def _write_identifier(
    session: AsyncSession,
    *,
    vessel_id: int,
    identifier_type: str,
    value: str | None,
    origin: str = "editorial",
) -> None:
    """Replace the active value of one identifier type, keeping the history.

    The active row is closed with `valid_to` and a new row is inserted with
    the given `origin` (a missing value closes the active row without a new
    one). The flat `vessel` columns are synchronised by the table triggers.
    """
    active = (
        (
            await session.execute(
                text("""
                    SELECT id, value, is_primary
                    FROM public.vessel_identifier
                    WHERE vessel_id = :vessel_id
                      AND identifier_type = :identifier_type
                      AND valid_to IS NULL
                    ORDER BY id DESC
                """),
                {"vessel_id": vessel_id, "identifier_type": identifier_type},
            )
        )
        .mappings()
        .all()
    )
    if identifier_type == "callsign":
        # **A hivojel a nem zart sorok kozul a legutolso** (a trigger
        # `ORDER BY id DESC`) -> **az aktiv[0] az aktualis ertek**.
        current = active[0]["value"] if active else None
    else:
        # **A mmsi/eni/imo a primer sorok max erteke** (a trigger).
        current = max(
            (row["value"] for row in active if row["is_primary"]),
            default=None,
        )
    if current == value:
        return
    if active:
        await session.execute(
            text("""
                UPDATE public.vessel_identifier SET valid_to = CURRENT_DATE
                WHERE vessel_id = :vessel_id
                  AND identifier_type = :identifier_type
                  AND valid_to IS NULL
            """),
            {"vessel_id": vessel_id, "identifier_type": identifier_type},
        )
    if value is None:
        return
    try:
        await session.execute(
            text("""
                INSERT INTO public.vessel_identifier
                    (vessel_id, identifier_type, value, is_primary, origin,
                     valid_from, valid_to)
                VALUES (:vessel_id, :identifier_type, :value, :is_primary,
                        :origin, CURRENT_DATE, NULL)
            """),
            {
                "vessel_id": vessel_id,
                "identifier_type": identifier_type,
                "value": value,
                "is_primary": IDENTIFIER_PRIMARY[identifier_type],
                "origin": origin,
            },
        )
    except IntegrityError:
        # **Az `vessel_identifier_active_uniq` unikus index** -> **az
        # aktiv ertek mar masik hajohoz tartozik** -> **422, nem 503**.
        raise InvalidFieldValueError(
            f"{identifier_type} is already used by another vessel"
        ) from None


def _snapshot(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _fields_json(values: Mapping[str, object]) -> str:
    import json

    return json.dumps({name: _snapshot(value) for name, value in values.items()}, sort_keys=True)


async def patch_vessel_translations(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    lang: str,
    values: dict[str, str | None],
    actor_id: int,
) -> str:
    """Write the translatable fields of one language and record the origins.

    Only the given fields change. The `name` cannot be cleared, because the
    column is mandatory; the `description` can. The Hungarian name also
    refreshes the catalogue sort key (the `02` §8.1a). The outcome is
    "updated", "not_found", "name_required" or "unknown_language".
    """
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    if not values:
        raise ValueError("At least one field is required")
    for field, value in values.items():
        if field not in TRANSLATABLE_FIELDS:
            raise InvalidFieldValueError(f"Unknown translatable field: {field}")
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise InvalidFieldValueError(f"{field} must be a non-empty text")
        limit = VESSEL_DESCRIPTION_MAX_LENGTH if field == "description" else 500
        if value is not None and len(value) > limit:
            raise InvalidFieldValueError(f"{field} is too long")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        vessel = await session.scalar(
            text("SELECT id FROM public.vessel WHERE id = :vessel_id"),
            {"vessel_id": vessel_id},
        )
        if vessel is None:
            return "not_found"
        language = await session.scalar(
            text("SELECT code FROM public.language WHERE code = :lang"),
            {"lang": lang},
        )
        if language is None:
            return "unknown_language"
        existing_row = (
            (
                await session.execute(
                    text(
                        "SELECT name, description FROM public.vessel_i18n "
                        "WHERE vessel_id = :vessel_id AND lang = :lang"
                    ),
                    {"vessel_id": vessel_id, "lang": lang},
                )
            )
            .mappings()
            .one_or_none()
        )
        existing_name = existing_row["name"] if existing_row is not None else None
        existing_description = existing_row["description"] if existing_row is not None else None
        if "name" in values and values["name"] is None:
            raise InvalidFieldValueError("name must not be empty")
        name = values.get("name")
        if existing_row is None and name is None:
            return "name_required"
        final_name = name if name is not None else existing_name
        if final_name is None:
            return "name_required"
        description = values.get("description", existing_description)
        await session.execute(
            text("""
                INSERT INTO public.vessel_i18n (vessel_id, lang, name, description)
                VALUES (:vessel_id, :lang, :name, CAST(:description AS text))
                ON CONFLICT (vessel_id, lang) DO UPDATE
                SET name = EXCLUDED.name, description = EXCLUDED.description
            """),
            {
                "vessel_id": vessel_id,
                "lang": lang,
                "name": final_name,
                "description": description,
            },
        )
        if lang == "hu" and name is not None and name != existing_name:
            await session.execute(
                text("UPDATE public.vessel SET sort_name = :sort_name WHERE id = :vessel_id"),
                {
                    "sort_name": normalize_search_text(name),
                    "vessel_id": vessel_id,
                },
            )
        for field, value in values.items():
            await session.execute(
                text("""
                    INSERT INTO public.vessel_data_origin
                        (vessel_id, field_name, origin, value_snapshot, observed_at,
                         confidence, is_current)
                    VALUES (:vessel_id, :field_name, 'editorial', CAST(:value_snapshot AS text), now(),
                            :confidence, true)
                    ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                    DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                                  observed_at = EXCLUDED.observed_at,
                                  confidence = EXCLUDED.confidence
                """),
                {
                    "vessel_id": vessel_id,
                    "field_name": f"{field}.{lang}",
                    "value_snapshot": _snapshot(value),
                    "confidence": EDITORIAL_CONFIDENCE,
                },
            )
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'vessel', :vessel_id,
                        jsonb_build_object('operation', 'editorial_translation_update',
                                           'lang', CAST(:lang AS text),
                                           'fields', CAST(:fields AS jsonb)))
            """),
            {
                "actor_id": actor_id,
                "vessel_id": vessel_id,
                "lang": lang,
                "fields": _fields_json(values),
            },
        )
    return "updated"


async def read_vessel_editing_view(
    factory: async_sessionmaker[AsyncSession], *, vessel_id: int
) -> VesselEditingView | None:
    """Read the editable fields, every translation and the field origins."""
    require_private_parameters(factory)
    async with factory() as session:
        vessel = (
            (
                await session.execute(
                    text("""
                        SELECT id, slug, status, mmsi, eni, imo, callsign,
                               vessel_type_code, operating_area, flag_country_code,
                               operator_id, home_port_id,
                               length_m, beam_m, draught_max_m,
                               power_kw, engine_description, passenger_capacity, build_year,
                               draught_reference, category_code, updated_at
                        FROM public.vessel WHERE id = :vessel_id
                    """),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .one_or_none()
        )
        if vessel is None:
            return None
        translations = (
            (
                await session.execute(
                    text("""
                        SELECT lang, name, description FROM public.vessel_i18n
                        WHERE vessel_id = :vessel_id ORDER BY lang
                    """),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .all()
        )
        origins = (
            (
                await session.execute(
                    text("""
                        SELECT field_name, origin, value_snapshot, observed_at, confidence
                        FROM public.vessel_data_origin
                        WHERE vessel_id = :vessel_id
                          AND is_current
                        ORDER BY field_name, origin
                    """),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .all()
        )
        certificates = (
            (
                await session.execute(
                    text("""
                        SELECT id, cert_type, authority, issued_at, expires_at, document_ref
                        FROM public.vessel_cert
                        WHERE vessel_id = :vessel_id ORDER BY id
                    """),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .all()
        )
        # **A KEPEK** (a `0039` bovites) -> **a szerkeszto latsija, hogy
        # melyik helyek vannak betolltve** (a fo kep es a ket galeria
        # helye) -> **a tartalom nem kell** (az nagy).
        photos = (
            (
                await session.execute(
                    text("""
                        SELECT id, position, source, rights, updated_at
                        FROM public.vessel_photo
                        WHERE vessel_id = :vessel_id ORDER BY position
                    """),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .all()
        )
    fields = {name: _snapshot(vessel[name]) for name in PATCHABLE_FIELDS if name in vessel}
    return VesselEditingView(
        id=vessel["id"],
        slug=vessel["slug"],
        status=vessel["status"],
        mmsi=vessel["mmsi"],
        eni=vessel["eni"],
        imo=vessel["imo"],
        callsign=vessel["callsign"],
        fields=fields,
        translations={
            row["lang"]: {"name": row["name"], "description": row["description"]}
            for row in translations
        },
        origins=[FieldOrigin.model_validate(row) for row in origins],
        certificates=[VesselCertDetail.model_validate(row) for row in certificates],
        photos=[VesselPhotoInfo.model_validate(row) for row in photos],
        updated_at=vessel["updated_at"],
    )


async def add_vessel_certificate(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    cert_type: str,
    authority: str | None,
    issued_at: date | None,
    expires_at: date | None,
    document_ref: str | None,
    actor_id: int,
) -> str:
    """Add a certificate to a vessel; the outcome is "created" or "not_found"."""
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    if not cert_type.strip():
        raise InvalidFieldValueError("The certificate type is required")
    if len(cert_type) > 100:
        raise InvalidFieldValueError("The certificate type is too long")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        vessel = await session.scalar(
            text("SELECT id FROM public.vessel WHERE id = :vessel_id"),
            {"vessel_id": vessel_id},
        )
        if vessel is None:
            return "not_found"
        cert_id = await session.scalar(
            text("""
                INSERT INTO public.vessel_cert
                    (vessel_id, cert_type, authority, issued_at, expires_at, document_ref)
                VALUES (:vessel_id, :cert_type, CAST(:authority AS text),
                        CAST(:issued_at AS date), CAST(:expires_at AS date),
                        CAST(:document_ref AS text))
                RETURNING id
            """),
            {
                "vessel_id": vessel_id,
                "cert_type": cert_type,
                "authority": authority,
                "issued_at": issued_at,
                "expires_at": expires_at,
                "document_ref": document_ref,
            },
        )
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'INSERT', 'vessel_cert', :entity_id,
                        jsonb_build_object('operation', 'certificate_add',
                                           'vessel_id', CAST(:vessel_id AS bigint),
                                           'cert_type', CAST(:cert_type AS text)))
            """),
            {
                "actor_id": actor_id,
                "entity_id": cert_id,
                "vessel_id": vessel_id,
                "cert_type": cert_type,
            },
        )
    return "created"


async def remove_vessel_certificate(
    factory: async_sessionmaker[AsyncSession], *, vessel_id: int, cert_id: int, actor_id: int
) -> str:
    """Delete one certificate of a vessel; the outcome is "removed" or "not_found"."""
    if vessel_id <= 0 or cert_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel, a certificate and an actor are required")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        deleted = await session.scalar(
            text("""
                DELETE FROM public.vessel_cert
                WHERE id = :cert_id AND vessel_id = :vessel_id RETURNING id
            """),
            {"cert_id": cert_id, "vessel_id": vessel_id},
        )
        if deleted is None:
            return "not_found"
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'DELETE', 'vessel_cert', :entity_id,
                        jsonb_build_object('operation', 'certificate_remove',
                                           'vessel_id', CAST(:vessel_id AS bigint),
                                           'cert_id', CAST(:cert_id AS bigint)))
            """),
            {
                "actor_id": actor_id,
                "entity_id": cert_id,
                "vessel_id": vessel_id,
                "cert_id": cert_id,
            },
        )
    return "removed"


async def list_conflicts(
    factory: async_sessionmaker[AsyncSession], *, limit: int, offset: int
) -> tuple[list[dict[str, object]], int]:
    """List the fields with more than one current origin and their values."""
    require_private_parameters(factory)
    async with factory() as session:
        total = await session.scalar(
            text("SELECT count(*) FROM public.vessel_data_origin_conflicts")
        )
        rows = (
            (
                await session.execute(
                    text("""
                        WITH page AS (
                            SELECT vessel_id, field_name
                            FROM public.vessel_data_origin_conflicts
                            ORDER BY vessel_id, field_name
                            LIMIT :limit OFFSET :offset
                        )
                        SELECT page.vessel_id, page.field_name, origin.origin,
                               origin.value_snapshot, origin.observed_at,
                               origin.confidence
                        FROM page
                        JOIN public.vessel_data_origin origin
                          ON origin.vessel_id = page.vessel_id
                         AND origin.field_name = page.field_name
                         AND origin.is_current
                        ORDER BY page.vessel_id, page.field_name, origin.origin
                    """),
                    {"limit": limit, "offset": offset},
                )
            )
            .mappings()
            .all()
        )
    grouped: dict[tuple[int, str], list[dict[str, object]]] = {}
    for row in rows:
        key = (row["vessel_id"], row["field_name"])
        grouped.setdefault(key, []).append(dict(row))
    conflicts = [
        {"vessel_id": vessel_id, "field_name": field_name, "origins": origins}
        for (vessel_id, field_name), origins in grouped.items()
    ]
    return conflicts, int(total or 0)


def _translation_field(field_name: str) -> tuple[str, str] | None:
    """Return the field and language of a `name.<lang>` style origin name."""
    field, dot, lang = field_name.partition(".")
    if not dot or field not in TRANSLATABLE_FIELDS:
        return None
    if len(lang) != 2 or not lang.isascii() or not lang.isalpha():
        return None
    return field, lang


async def decide_conflict(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    field_name: str,
    decision: str,
    actor_id: int,
) -> str:
    """Resolve a conflicting field; the outcome is "decided" or "not_found".

    A scalar field, an identifier and a translation (`name.<lang>`,
    `description.<lang>`) conflict is decided by archiving the losing origins
    and writing the winner value into the field's own storage.
    """
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    translation = _translation_field(field_name)
    if (
        field_name not in EDITABLE_FIELDS
        and field_name not in IDENTIFIER_FIELDS
        and translation is None
    ):
        raise InvalidFieldValueError("The field is not editable")
    if decision not in CONFLICT_DECISIONS:
        raise InvalidFieldValueError("The decision is not known")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        if translation is not None:
            language = await session.scalar(
                text("SELECT code FROM public.language WHERE code = :lang"),
                {"lang": translation[1]},
            )
            if language is None:
                raise InvalidFieldValueError("The field is not editable")
        rows = (
            (
                await session.execute(
                    text("""
                        SELECT origin, value_snapshot FROM public.vessel_data_origin
                        WHERE vessel_id = :vessel_id AND field_name = :field_name
                          AND is_current
                    """),
                    {"vessel_id": vessel_id, "field_name": field_name},
                )
            )
            .mappings()
            .all()
        )
        if len(rows) < 2:
            return "not_found"
        if decision == "both":
            # **A "mindketto" dontes a konfliktus feloldasa** -> **a ket
            # aktualis eredet megmarad** -> **a feloldas a
            # `vessel_conflict_resolution` tablaba kerul** -> **a
            # konfliktuslista nem mutatja tobbet** (amig ujabb eredet
            # nem keletkezik).
            await session.execute(
                text("""
                    INSERT INTO public.vessel_conflict_resolution
                        (vessel_id, field_name, decision, resolved_by, resolved_at)
                    VALUES (:vessel_id, :field_name, 'both', :actor_id, now())
                    ON CONFLICT (vessel_id, field_name) DO UPDATE
                    SET decision = EXCLUDED.decision,
                        resolved_by = EXCLUDED.resolved_by,
                        resolved_at = EXCLUDED.resolved_at
                """),
                {"vessel_id": vessel_id, "field_name": field_name, "actor_id": actor_id},
            )
            await session.execute(
                text("""
                    INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                    VALUES (:actor_id, 'UPDATE', 'vessel', :vessel_id,
                            jsonb_build_object('operation', 'conflict_decision',
                                               'field_name', CAST(:field_name AS text),
                                               'decision', 'both'))
                """),
                {
                    "actor_id": actor_id,
                    "vessel_id": vessel_id,
                    "field_name": field_name,
                },
            )
            return "decided"
        winner = next((row for row in rows if row["origin"] == decision), None)
        if winner is None:
            raise InvalidFieldValueError("The decision is not a present origin")
        value = winner["value_snapshot"]
        # **A celmezo ELORE ELLENORZESE** -> **a hiba meg a tranzakcio
        # modositasa elott derul ki** -> **nem marad felig archivalt
        # eredet**.
        translation_existing = None
        identifier_value = None
        if translation is not None:
            field, lang = translation
            if value is None:
                if field == "name":
                    raise InvalidFieldValueError("name must not be empty")
            elif not isinstance(value, str) or not value.strip():
                raise InvalidFieldValueError(f"{field} must be a non-empty text")
            elif len(value) > (VESSEL_DESCRIPTION_MAX_LENGTH if field == "description" else 500):
                raise InvalidFieldValueError(f"{field} is too long")
            translation_existing = (
                (
                    await session.execute(
                        text("""
                            SELECT name, description FROM public.vessel_i18n
                            WHERE vessel_id = :vessel_id AND lang = :lang
                        """),
                        {"vessel_id": vessel_id, "lang": lang},
                    )
                )
                .mappings()
                .one_or_none()
            )
            if field == "description" and translation_existing is None:
                return "not_found"
        elif field_name in IDENTIFIER_FIELDS:
            identifier_value = None if value is None else _normalize_identifier(field_name, value)
        await session.execute(
            text("""
                UPDATE public.vessel_data_origin SET is_current = false
                WHERE vessel_id = :vessel_id AND field_name = :field_name
                  AND is_current AND origin <> :winner
            """),
            {
                "vessel_id": vessel_id,
                "field_name": field_name,
                "winner": decision,
            },
        )
        await session.execute(
            text("""
                DELETE FROM public.vessel_conflict_resolution
                WHERE vessel_id = :vessel_id AND field_name = :field_name
            """),
            {"vessel_id": vessel_id, "field_name": field_name},
        )
        if translation is not None:
            field, lang = translation
            if field == "name":
                await session.execute(
                    text("""
                        INSERT INTO public.vessel_i18n (vessel_id, lang, name, description)
                        VALUES (:vessel_id, :lang, :value, NULL)
                        ON CONFLICT (vessel_id, lang) DO UPDATE
                        SET name = EXCLUDED.name
                    """),
                    {"vessel_id": vessel_id, "lang": lang, "value": value},
                )
                if lang == "hu" and value != (
                    translation_existing["name"] if translation_existing else None
                ):
                    await session.execute(
                        text(
                            "UPDATE public.vessel SET sort_name = :sort_name WHERE id = :vessel_id"
                        ),
                        {
                            "sort_name": normalize_search_text(cast(str, value)),
                            "vessel_id": vessel_id,
                        },
                    )
            else:
                await session.execute(
                    text("""
                        UPDATE public.vessel_i18n
                        SET description = CAST(:value AS text)
                        WHERE vessel_id = :vessel_id AND lang = :lang
                    """),
                    {"vessel_id": vessel_id, "lang": lang, "value": value},
                )
        elif field_name in IDENTIFIER_FIELDS:
            await _write_identifier(
                session,
                vessel_id=vessel_id,
                identifier_type=field_name,
                value=identifier_value,
                origin=decision,
            )
        else:
            # Bind the snapshot as text; PostgreSQL converts it to the field type.
            await session.execute(
                text(
                    f"UPDATE public.vessel SET {field_name} = "
                    f"CAST(CAST(:value AS text) AS {FIELD_CASTS[field_name]}) "
                    "WHERE id = :vessel_id"
                ),
                {"value": value, "vessel_id": vessel_id},
            )
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'vessel', :vessel_id,
                        jsonb_build_object('operation', 'conflict_decision',
                                           'field_name', CAST(:field_name AS text),
                                           'decision', CAST(:decision AS text)))
            """),
            {
                "actor_id": actor_id,
                "vessel_id": vessel_id,
                "field_name": field_name,
                "decision": decision,
            },
        )
    return "decided"


async def read_vessel_origins(
    factory: async_sessionmaker[AsyncSession], *, vessel_id: int
) -> dict[str, object] | None:
    """Read the field origins of a vessel and the conflicts between them."""
    if vessel_id <= 0:
        raise ValueError("A vessel is required")
    require_private_parameters(factory)
    async with factory() as session:
        vessel = await session.scalar(
            text("SELECT id FROM public.vessel WHERE id = :vessel_id"),
            {"vessel_id": vessel_id},
        )
        if vessel is None:
            return None
        origins = (
            (
                await session.execute(
                    text("""
                        SELECT field_name, origin, value_snapshot, observed_at,
                               confidence, is_current
                        FROM public.vessel_data_origin
                        WHERE vessel_id = :vessel_id
                        ORDER BY field_name, origin
                    """),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .all()
        )
        conflicts = (
            (
                await session.execute(
                    text("""
                        SELECT field_name, origin_count, origins
                        FROM public.vessel_data_origin_conflicts
                        WHERE vessel_id = :vessel_id
                        ORDER BY field_name
                    """),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .all()
        )
        sources = (
            (
                await session.execute(
                    text("""
                        SELECT id, code, name FROM public.data_source
                        WHERE active ORDER BY is_primary DESC, name
                    """)
                )
            )
            .mappings()
            .all()
        )
    return {
        "vessel_id": vessel_id,
        "origins": [dict(row) for row in origins],
        "conflicts": [dict(row) for row in conflicts],
        "sources": [dict(row) for row in sources],
    }


async def record_vessel_origin(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    field_name: str,
    origin: str,
    source_code: str | None,
    confidence: float | None,
    actor_id: int,
) -> str:
    """Record the origin of a manually entered value; "recorded" or "not_found".

    The stored snapshot is the value the vessel currently holds for the field,
    so the origin always refers to the value in effect.
    """
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    if field_name not in EDITABLE_FIELDS:
        raise InvalidFieldValueError("The field is not editable")
    if origin not in ("ais", "operator_claimed", "official", "editorial"):
        raise InvalidFieldValueError("The origin is not known")
    if confidence is not None and not 0 <= confidence <= 1:
        raise InvalidFieldValueError("The confidence must be between 0 and 1")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        source_id = None
        if source_code is not None:
            # **A forras a kodjarol jon** (nem az azonositojarol) ->
            # **a szerkeszto a nevet latja, nem a szamot.**
            source_id = await session.scalar(
                text("SELECT id FROM public.data_source WHERE code = :code AND active"),
                {"code": source_code},
            )
            if source_id is None:
                raise InvalidFieldValueError("The source code is not known")
        row = (
            (
                await session.execute(
                    text(f"SELECT {field_name} FROM public.vessel WHERE id = :vessel_id"),
                    {"vessel_id": vessel_id},
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return "not_found"
        snapshot = _snapshot(row[field_name])
        await session.execute(
            text("""
                INSERT INTO public.vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, source_id,
                     observed_at, confidence, is_current)
                VALUES (:vessel_id, :field_name, :origin, :value_snapshot,
                        CAST(:source_id AS bigint), now(), :confidence, true)
                ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                              source_id = EXCLUDED.source_id,
                              observed_at = EXCLUDED.observed_at,
                              confidence = EXCLUDED.confidence
            """),
            {
                "vessel_id": vessel_id,
                "field_name": field_name,
                "origin": origin,
                "value_snapshot": snapshot,
                "source_id": source_id,
                "confidence": confidence,
            },
        )
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'vessel', :entity_id,
                        jsonb_build_object('operation', 'origin_recorded',
                                           'field_name', CAST(:field_name AS text),
                                           'origin', CAST(:origin AS text),
                                           'source_id', CAST(:source_id AS bigint)))
            """),
            {
                "actor_id": actor_id,
                "entity_id": vessel_id,
                "field_name": field_name,
                "origin": origin,
                "source_id": source_id,
            },
        )
    return "recorded"


async def delete_vessel(
    factory: async_sessionmaker[AsyncSession], *, vessel_id: int, actor_id: int
) -> str:
    """Delete one vessel and clear the references that block the cascade.

    Convoys led by the vessel are deleted (their members cascade), other
    convoy memberships are removed and events keep existing with a NULL
    vessel_id. The outcome is "deleted" or "not_found".
    """
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        exists = await session.scalar(
            text("SELECT id FROM public.vessel WHERE id = :vessel_id FOR UPDATE"),
            {"vessel_id": vessel_id},
        )
        if exists is None:
            return "not_found"
        await session.execute(
            text("UPDATE public.event SET vessel_id = NULL WHERE vessel_id = :vessel_id"),
            {"vessel_id": vessel_id},
        )
        await session.execute(
            text("DELETE FROM public.convoy_member WHERE vessel_id = :vessel_id"),
            {"vessel_id": vessel_id},
        )
        await session.execute(
            text("DELETE FROM public.convoy WHERE lead_vessel_id = :vessel_id"),
            {"vessel_id": vessel_id},
        )
        await session.execute(
            text("DELETE FROM public.vessel WHERE id = :vessel_id"),
            {"vessel_id": vessel_id},
        )
    return "deleted"
