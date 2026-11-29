"""Editor writes for the vessel fields with the per-field origin rows.

Only the fields listed here can be corrected by an editor. Every change is
written together with an `editorial` origin row, so the AIS value stays
visible next to the corrected one (the F-ADM-03).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import require_private_parameters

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
TEXT_FIELDS = ("destination", "draught_reference_text")
REFERENCE_FIELDS = ("draught_reference", "destination_eta")
EDITABLE_FIELDS = NUMERIC_FIELDS + INTEGER_FIELDS + BOOLEAN_FIELDS + TEXT_FIELDS + REFERENCE_FIELDS

# **A `draught_reference` értékei** (a `02` §5.1 szerint).
DRAUGHT_REFERENCES = ("RNW", "lake_operator", "unknown")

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
            return Decimal(str(value))
        except InvalidOperation:
            raise InvalidFieldValueError(f"{name} must be a number") from None
    if name in INTEGER_FIELDS:
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidFieldValueError(f"{name} must be an integer")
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
                    VALUES (:vessel_id, :field_name, 'editorial', :value_snapshot, now(),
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


def _fields_json(values: dict[str, object]) -> str:
    import json

    return json.dumps({name: _snapshot(value) for name, value in values.items()}, sort_keys=True)
