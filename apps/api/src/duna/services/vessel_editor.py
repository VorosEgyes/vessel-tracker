"""Editor writes for the vessel fields with the per-field origin rows.

Only the fields listed here can be corrected by an editor. Every change is
written together with an `editorial` origin row, so the AIS value stays
visible next to the corrected one (the F-ADM-03).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)
from duna.domain.text import normalize_search_text
from duna.schemas.vessel import (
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
    "gross_tonnage",
    "deadweight_t",
)
INTEGER_FIELDS = ("power_kw", "teu", "passenger_capacity", "build_year")
BOOLEAN_FIELDS = (
    "has_enclosed_deck",
    "has_toilet",
    "has_restaurant",
    "has_reported_accessibility",
    "is_passenger_certified",
)
TEXT_FIELDS = ("destination", "draught_reference_text", "engine_description")
REFERENCE_FIELDS = ("draught_reference", "destination_eta")
# **A kapcsolatok** (az operator es a kikotok) -> **a F-ADM-01 a
# "uzemelteto" javitasat is kozvetlen ulvonja** -> **ezek is
# szerkeszthetok.**
RELATION_FIELDS = ("operator_id", "home_port_id", "destination_port_id")
# **A fordulhato mezok** (a `vessel_i18n` oszlopai) -> **a neve nem
# torolhato** (a `NOT NULL` miatt), a leirasa igen.
TRANSLATABLE_FIELDS = ("name", "description")
EDITABLE_FIELDS = (
    NUMERIC_FIELDS
    + INTEGER_FIELDS
    + BOOLEAN_FIELDS
    + TEXT_FIELDS
    + REFERENCE_FIELDS
    + RELATION_FIELDS
)

# **A MEZOK TARTOMANYAI** (a `02` §5.1 oszloptipusai szerint) ->
# **a CSV-validator (`domain/csv_vessels.py`) ugyanezeket ellenorzi**
# -> **a ket iras ut egyezik** -> **a hiba 422, nem 503**.
NUMERIC_MAXIMA = {
    "length_m": Decimal("9999.99"),
    "beam_m": Decimal("999.99"),
    "draught_max_m": Decimal("99.99"),
    "gross_tonnage": Decimal("99999999.99"),
    "deadweight_t": Decimal("99999999.99"),
}
INTEGER_MAXIMA = {
    "build_year": 9999,
    "teu": 100000,
    "power_kw": 100000,
    "passenger_capacity": 100000,
}

# **A `draught_reference` értékei** (a `02` §5.1 szerint).
DRAUGHT_REFERENCES = ("RNW", "lake_operator", "unknown")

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
    **dict.fromkeys(BOOLEAN_FIELDS, "boolean"),
    **dict.fromkeys(TEXT_FIELDS, "text"),
    "draught_reference": "text",
    "destination_eta": "timestamptz",
    **dict.fromkeys(RELATION_FIELDS, "bigint"),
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
        if name not in EDITABLE_FIELDS:
            raise InvalidFieldValueError(f"Unknown editable field: {name}")
        normalized[name] = _normalize(name, value)
    return normalized


def _normalize(name: str, value: object) -> object:
    if value is None:
        return None
    if name in NUMERIC_FIELDS:
        if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
            raise InvalidFieldValueError(f"{name} must be a number")
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            raise InvalidFieldValueError(f"{name} must be a number") from None
        # **A TARTOMANY** (a `02` §5.1 oszloptipusai) -> **a CSV-validator
        # ugyanezeket ellenorzi** (`domain/csv_vessels.py`) -> **a ket
        # iras ut egyezik** -> **a hiba 422, nem 503**.
        maximum = NUMERIC_MAXIMA.get(name)
        if maximum is not None and number > maximum:
            raise InvalidFieldValueError(f"{name} is out of range")
        return number
    if name in INTEGER_FIELDS or name in RELATION_FIELDS:
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidFieldValueError(f"{name} must be an integer")
        if value < 0:
            raise InvalidFieldValueError(f"{name} must not be negative")
        integer_maximum = INTEGER_MAXIMA.get(name)
        if integer_maximum is not None and value > integer_maximum:
            raise InvalidFieldValueError(f"{name} is out of range")
        return value
    if name in BOOLEAN_FIELDS:
        if not isinstance(value, bool):
            raise InvalidFieldValueError(f"{name} must be a boolean")
        return value
    if name == "draught_reference":
        if value not in DRAUGHT_REFERENCES:
            raise InvalidFieldValueError("draught_reference is not a known reference")
        return value
    if name == "destination_eta":
        return value
    if not isinstance(value, str):
        raise InvalidFieldValueError(f"{name} must be text")
    if len(value) > 500:
        raise InvalidFieldValueError(f"{name} is too long")
    return value


async def patch_vessel_fields(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    values: dict[str, object],
    actor_id: int,
) -> str:
    """Write the given vessel fields and record the editorial origins.

    The outcome is "updated" or "not_found". The origin rows and the audit
    entry are written in the same transaction as the vessel row.
    """
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    if not values:
        raise ValueError("At least one field is required")
    normalized = normalize_field_values(values)
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        assignments = ", ".join(f"{name} = :{name}" for name in normalized)
        parameters: dict[str, object] = {"vessel_id": vessel_id, **normalized}
        updated = await session.scalar(
            text(f"UPDATE public.vessel SET {assignments} WHERE id = :vessel_id RETURNING id"),
            parameters,
        )
        if updated is None:
            return "not_found"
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
        if value is not None and len(value) > 500:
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
        existing = (
            await session.execute(
                text(
                    "SELECT name FROM public.vessel_i18n "
                    "WHERE vessel_id = :vessel_id AND lang = :lang"
                ),
                {"vessel_id": vessel_id, "lang": lang},
            )
        ).scalar_one_or_none()
        name = values.get("name")
        if existing is None and name is None:
            return "name_required"
        final_name = name if name is not None else existing
        if final_name is None:
            return "name_required"
        description = values.get("description")
        if "description" not in values:
            description = None
            if existing is not None:
                description = await session.scalar(
                    text(
                        "SELECT description FROM public.vessel_i18n "
                        "WHERE vessel_id = :vessel_id AND lang = :lang"
                    ),
                    {"vessel_id": vessel_id, "lang": lang},
                )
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
        if lang == "hu" and name is not None and name != existing:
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
                        SELECT id, slug, status, mmsi, eni, imo,
                               length_m, beam_m, draught_max_m, gross_tonnage, deadweight_t,
                               power_kw, engine_description, teu, passenger_capacity, build_year,
                               has_enclosed_deck, has_toilet, has_restaurant,
                               has_reported_accessibility, is_passenger_certified,
                               destination, destination_eta,
                               draught_reference, draught_reference_text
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
    fields = {name: _snapshot(vessel[name]) for name in EDITABLE_FIELDS if name in vessel}
    return VesselEditingView(
        id=vessel["id"],
        slug=vessel["slug"],
        status=vessel["status"],
        mmsi=vessel["mmsi"],
        eni=vessel["eni"],
        imo=vessel["imo"],
        fields=fields,
        translations={
            row["lang"]: {"name": row["name"], "description": row["description"]}
            for row in translations
        },
        origins=[FieldOrigin.model_validate(row) for row in origins],
        certificates=[VesselCertDetail.model_validate(row) for row in certificates],
        photos=[VesselPhotoInfo.model_validate(row) for row in photos],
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
        await session.execute(
            text("""
                INSERT INTO public.vessel_cert
                    (vessel_id, cert_type, authority, issued_at, expires_at, document_ref)
                VALUES (:vessel_id, :cert_type, CAST(:authority AS text),
                        CAST(:issued_at AS date), CAST(:expires_at AS date),
                        CAST(:document_ref AS text))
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
                "entity_id": vessel_id,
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


async def decide_conflict(
    factory: async_sessionmaker[AsyncSession],
    *,
    vessel_id: int,
    field_name: str,
    decision: str,
    actor_id: int,
) -> str:
    """Resolve a conflicting field; the outcome is "decided" or "not_found"."""
    if vessel_id <= 0 or actor_id <= 0:
        raise ValueError("A vessel and an actor are required")
    if field_name not in EDITABLE_FIELDS:
        raise InvalidFieldValueError("The field is not editable")
    if decision not in ("ais", "operator_claimed", "both"):
        raise InvalidFieldValueError("The decision is not known")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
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
            return "decided"
        winner = "ais" if decision == "ais" else "operator_claimed"
        await session.execute(
            text("""
                UPDATE public.vessel_data_origin SET is_current = false
                WHERE vessel_id = :vessel_id AND field_name = :field_name
                  AND is_current AND origin <> :winner
            """),
            {
                "vessel_id": vessel_id,
                "field_name": field_name,
                "winner": winner,
            },
        )
        if decision == "operator_claimed":
            value = next(
                (row["value_snapshot"] for row in rows if row["origin"] == "operator_claimed"),
                None,
            )
            if value is not None:
                # **A KETTOS CAST** -> **a parameter eleve TEXT**
                # (a `value_snapshot` egy string) -> **a `CAST(:value AS
                # boolean)` OSSZEKeveredNE a tipust** -> **az asyncpg
                # egy stringet nem tud boolkent kuldeni** ->
                # **a `CAST(CAST(:value AS text) AS <tipus>)` a
                # PostgreSQL oldali konverzio**.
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
