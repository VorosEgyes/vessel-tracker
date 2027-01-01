"""Editor handling of the operator claims.

A claim is a `data_correction` feedback row that is still open (the
`feedback_claims_idx` index covers it). The approval writes the claimed
values to the vessel and records the `operator_claimed` origin, so the AIS
value stays visible next to it.
"""

from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)
from duna.schemas.vessel import CLAIM_VALUE_FIELDS
from duna.services.vessel_editor import (
    EDITABLE_FIELDS,
    EDITORIAL_CONFIDENCE,
    InvalidFieldValueError,
    normalize_field_values,
    validate_relation_references,
)
from duna.services.vessel_photo import PHOTO_POSITIONS

CLAIM_CATEGORY = "data_correction"
MAX_REASON_LENGTH = 1000


def validate_reason(reason: str) -> str:
    """Check the justification of an approval or a rejection."""
    if not reason.strip():
        raise InvalidFieldValueError("The reason is required")
    if len(reason) > MAX_REASON_LENGTH:
        raise InvalidFieldValueError("The reason is too long")
    return reason.strip()


async def list_claims(
    factory: async_sessionmaker[AsyncSession], *, limit: int, offset: int
) -> tuple[list[dict[str, object]], int]:
    """List the open claims with the vessel they refer to."""
    require_private_parameters(factory)
    async with factory() as session:
        total = await session.scalar(
            text("""
                SELECT count(*) FROM public.feedback
                WHERE category = :category AND status = 'new' AND vessel_id IS NOT NULL
            """),
            {"category": CLAIM_CATEGORY},
        )
        rows = (
            (
                await session.execute(
                    text("""
                        SELECT feedback.id, feedback.vessel_id, feedback.subject,
                               feedback.body, feedback.created_at,
                               vessel.sort_name, vessel.slug,
                               (feedback.photo_content IS NOT NULL) AS has_photo
                        FROM public.feedback
                        JOIN public.vessel ON vessel.id = feedback.vessel_id
                        WHERE feedback.category = :category AND feedback.status = 'new'
                          AND feedback.vessel_id IS NOT NULL
                        ORDER BY feedback.created_at DESC, feedback.id DESC
                        LIMIT :limit OFFSET :offset
                    """),
                    {"category": CLAIM_CATEGORY, "limit": limit, "offset": offset},
                )
            )
            .mappings()
            .all()
        )
    return [dict(row) for row in rows], int(total or 0)


async def read_claim(
    factory: async_sessionmaker[AsyncSession], *, claim_id: int
) -> dict[str, object] | None:
    """Read one claim with the current values and the origins of the vessel."""
    if claim_id <= 0:
        raise ValueError("A claim is required")
    require_private_parameters(factory)
    async with factory() as session:
        claim = (
            (
                await session.execute(
                    text("""
                        SELECT id, vessel_id, subject, body, created_at, claimed_values,
                               photo_source, photo_rights, photo_media_type,
                               (photo_content IS NOT NULL) AS has_photo
                        FROM public.feedback
                        WHERE id = :id AND category = :category AND status = 'new'
                          AND vessel_id IS NOT NULL
                    """),
                    {"id": claim_id, "category": CLAIM_CATEGORY},
                )
            )
            .mappings()
            .one_or_none()
        )
        if claim is None:
            return None
        vessel = (
            (
                await session.execute(
                    text("""
                        SELECT id, slug, length_m, beam_m, draught_max_m,
                               power_kw, passenger_capacity, build_year,
                               operator_id, home_port_id
                        FROM public.vessel WHERE id = :vessel_id
                    """),
                    {"vessel_id": claim["vessel_id"]},
                )
            )
            .mappings()
            .one()
        )
        origins = (
            (
                await session.execute(
                    text("""
                        SELECT field_name, origin, value_snapshot, observed_at, confidence
                        FROM public.vessel_data_origin
                        WHERE vessel_id = :vessel_id AND is_current
                        ORDER BY field_name, origin
                    """),
                    {"vessel_id": claim["vessel_id"]},
                )
            )
            .mappings()
            .all()
        )
        occupied = (
            (
                await session.execute(
                    text("""
                        SELECT position FROM public.vessel_photo
                        WHERE vessel_id = :vessel_id ORDER BY position
                    """),
                    {"vessel_id": claim["vessel_id"]},
                )
            )
            .scalars()
            .all()
        )
    record = dict(claim)
    record["claimed_values"] = _decode_claimed(record.get("claimed_values"))
    return {
        "claim": record,
        "vessel": dict(vessel),
        "origins": [dict(row) for row in origins],
        "photo_positions": [int(position) for position in occupied],
    }


async def read_claim_photo(
    factory: async_sessionmaker[AsyncSession], *, claim_id: int
) -> tuple[bytes, str] | None:
    """Read the pending photo of an open claim for the editor preview."""
    if claim_id <= 0:
        raise ValueError("A claim is required")
    require_private_parameters(factory)
    async with factory() as session:
        row = (
            (
                await session.execute(
                    text("""
                        SELECT photo_content, photo_media_type
                        FROM public.feedback
                        WHERE id = :id AND category = :category AND status = 'new'
                          AND vessel_id IS NOT NULL AND photo_content IS NOT NULL
                    """),
                    {"id": claim_id, "category": CLAIM_CATEGORY},
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        return None
    content = row["photo_content"]
    if isinstance(content, memoryview):
        content = content.tobytes()
    media_type = row["photo_media_type"]
    if not isinstance(content, (bytes, bytearray)) or not content:
        return None
    if media_type not in ("image/jpeg", "image/png", "image/webp"):
        return None
    return bytes(content), media_type


async def approve_claim(
    factory: async_sessionmaker[AsyncSession],
    *,
    claim_id: int,
    values: dict[str, object],
    reason: str,
    actor_id: int,
    photo_position: int | None = None,
) -> str:
    """Apply the claimed values and the pending photo, then close the claim.

    A photo claim can be approved without field values: the pending photo is
    written into `vessel_photo` at `photo_position` (or the first free slot)
    and only then becomes public. The outcome is "approved", "not_found" or
    "already_handled".
    """
    if claim_id <= 0 or actor_id <= 0:
        raise ValueError("A claim and an actor are required")
    validate_reason(reason)
    if photo_position is not None and photo_position not in PHOTO_POSITIONS:
        raise InvalidFieldValueError("Invalid photo position")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        claim = (
            (
                await session.execute(
                    text("""
                        SELECT id, vessel_id, status, claimed_values,
                               photo_content, photo_media_type, photo_source, photo_rights
                        FROM public.feedback
                        WHERE id = :id AND category = :category
                          AND vessel_id IS NOT NULL
                        FOR UPDATE
                    """),
                    {"id": claim_id, "category": CLAIM_CATEGORY},
                )
            )
            .mappings()
            .one_or_none()
        )
        if claim is None:
            return "not_found"
        if claim["status"] != "new":
            return "already_handled"
        vessel_id = claim["vessel_id"]
        has_photo = claim["photo_content"] is not None
        if photo_position is not None and not has_photo:
            raise InvalidFieldValueError("The claim has no photo")
        # **A kérelem maga is tartalmazhatja az értékeket** -> **ha a
        # kérés nem ad meg másikat, a kérelem értékei a jóváhagyandók.**
        # **Képnél a mezőértékek elmaradhatnak.**
        claimed = _decode_claimed(claim["claimed_values"])
        requested = values or claimed or {}
        if not isinstance(requested, dict):
            raise InvalidFieldValueError("At least one value is required")
        if not requested and not has_photo:
            raise InvalidFieldValueError("At least one value is required")
        normalized = normalize_field_values(requested) if requested else {}
        unknown = set(normalized) - set(EDITABLE_FIELDS)
        if unknown:
            raise InvalidFieldValueError("The field is not editable")
        if normalized:
            await validate_relation_references(session, normalized)
            assignments = ", ".join(f"{name} = :{name}" for name in normalized)
            await session.execute(
                text(f"UPDATE public.vessel SET {assignments} WHERE id = :vessel_id"),
                {"vessel_id": vessel_id, **normalized},
            )
            for name, value in normalized.items():
                await session.execute(
                    text("""
                        INSERT INTO public.vessel_data_origin
                            (vessel_id, field_name, origin, value_snapshot, observed_at,
                             confidence, is_current)
                        VALUES (:vessel_id, :field_name, 'operator_claimed',
                                CAST(:value_snapshot AS text), now(), :confidence, true)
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
        saved_position: int | None = None
        if has_photo:
            occupied = set(
                (
                    await session.execute(
                        text("""
                            SELECT position FROM public.vessel_photo
                            WHERE vessel_id = :vessel_id
                        """),
                        {"vessel_id": vessel_id},
                    )
                )
                .scalars()
                .all()
            )
            if photo_position is None:
                free = [position for position in PHOTO_POSITIONS if position not in occupied]
                if not free:
                    raise InvalidFieldValueError("All photo positions are occupied")
                saved_position = free[0]
            else:
                saved_position = photo_position
            content = claim["photo_content"]
            if isinstance(content, memoryview):
                content = content.tobytes()
            media_type = claim["photo_media_type"]
            source = claim["photo_source"]
            rights = claim["photo_rights"]
            if (
                not isinstance(content, (bytes, bytearray))
                or not content
                or media_type not in ("image/jpeg", "image/png", "image/webp")
                or not isinstance(source, str)
                or not source.strip()
                or not isinstance(rights, str)
                or not rights.strip()
            ):
                raise InvalidFieldValueError("Invalid claim photo")
            await session.execute(
                text("""
                    INSERT INTO public.vessel_photo
                        (vessel_id, position, content, media_type, source, rights, uploaded_by)
                    VALUES (:vessel_id, :position, :content, :media_type, :source, :rights,
                            :actor_id)
                    ON CONFLICT (vessel_id, position) DO UPDATE SET
                        content = EXCLUDED.content, media_type = EXCLUDED.media_type,
                        source = EXCLUDED.source, rights = EXCLUDED.rights,
                        uploaded_by = EXCLUDED.uploaded_by, updated_at = now()
                """),
                {
                    "vessel_id": vessel_id,
                    "position": saved_position,
                    "actor_id": actor_id,
                    "content": content,
                    "media_type": media_type,
                    "source": source,
                    "rights": rights,
                },
            )
            await session.execute(
                text("""
                    INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                    VALUES (:actor_id, 'UPDATE', 'vessel', :vessel_id,
                        jsonb_build_object('operation', 'photo_upload',
                            'source', CAST(:source AS text),
                            'rights', CAST(:rights AS text),
                            'media_type', CAST(:media_type AS text),
                            'position', CAST(:position AS integer),
                            'size', CAST(:size AS integer)))
                """),
                {
                    "actor_id": actor_id,
                    "vessel_id": vessel_id,
                    "source": source,
                    "rights": rights,
                    "media_type": media_type,
                    "position": saved_position,
                    "size": len(content),
                },
            )
        handled = await session.scalar(
            text("""
                UPDATE public.feedback
                SET status = 'accepted', handled_at = now(), handled_by = :actor_id,
                    photo_content = NULL, photo_media_type = NULL,
                    photo_source = NULL, photo_rights = NULL
                WHERE id = :id AND status = 'new' RETURNING id
            """),
            {"id": claim_id, "actor_id": actor_id},
        )
        if handled is None:
            return "already_handled"
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'feedback', :entity_id,
                        jsonb_strip_nulls(jsonb_build_object(
                            'operation', 'claim_approval',
                            'vessel_id', CAST(:vessel_id AS bigint),
                            'fields', CAST(:fields AS jsonb),
                            'reason', CAST(:reason AS text),
                            'photo_position', CAST(:photo_position AS integer))))
            """),
            {
                "actor_id": actor_id,
                "entity_id": claim_id,
                "vessel_id": vessel_id,
                "fields": _fields_json(normalized),
                "reason": reason,
                "photo_position": saved_position,
            },
        )
    return "approved"


async def reject_claim(
    factory: async_sessionmaker[AsyncSession],
    *,
    claim_id: int,
    reason: str,
    actor_id: int,
) -> str:
    """Reject a claim with a justification; the outcome is "rejected" or "not_found"."""
    if claim_id <= 0 or actor_id <= 0:
        raise ValueError("A claim and an actor are required")
    validate_reason(reason)
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        rejected = await session.scalar(
            text("""
                UPDATE public.feedback
                SET status = 'rejected', handled_at = now(), handled_by = :actor_id,
                    photo_content = NULL, photo_media_type = NULL,
                    photo_source = NULL, photo_rights = NULL
                WHERE id = :id AND category = :category AND status = 'new'
                  AND vessel_id IS NOT NULL
                RETURNING id
            """),
            {"id": claim_id, "category": CLAIM_CATEGORY, "actor_id": actor_id},
        )
        if rejected is None:
            existing = await session.scalar(
                text("""
                    SELECT 1 FROM public.feedback
                    WHERE id = :id AND category = :category AND vessel_id IS NOT NULL
                """),
                {"id": claim_id, "category": CLAIM_CATEGORY},
            )
            if existing is not None:
                return "already_handled"
            return "not_found"
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'feedback', :entity_id,
                        jsonb_build_object('operation', 'claim_rejection',
                                           'reason', CAST(:reason AS text)))
            """),
            {"actor_id": actor_id, "entity_id": claim_id, "reason": reason},
        )
    return "rejected"


def _decode_claimed(value: object) -> dict[str, object]:
    """A `claimed_values` jsonb dekódolása (az asyncpg szövegként adja).

    **Csak az ismert mezők maradnak** -> **a régi sorokban lévő ismeretlen
    kulcs nem kerül a felületre** (a CSS-szelektorba / az űrlapba).
    """
    if value is None:
        return {}
    if isinstance(value, str):
        if not value:
            return {}
        decoded = json.loads(value)
    else:
        decoded = value
    if not isinstance(decoded, dict):
        return {}
    return {name: item for name, item in decoded.items() if name in CLAIM_VALUE_FIELDS}


def _snapshot(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _fields_json(values: dict[str, object]) -> str:
    import json

    return json.dumps({name: _snapshot(value) for name, value in values.items()}, sort_keys=True)
