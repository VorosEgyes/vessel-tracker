"""Editor writes for the content translations.

The gap reader role deliberately cannot read the text, so the writes use a
separate role. Every change is audited and the publication status follows the
draft → review → published workflow (the `06` §3.2).
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)

MAX_TEXT_LENGTH = 4000
EDITABLE_STATUSES = ("draft", "review")


class InvalidTranslationError(ValueError):
    """A forditas szovege vagy stausza nem valos."""


def validate_translation_text(value: str) -> str:
    """Check the text before it reaches the database."""
    if not isinstance(value, str) or not value.strip():
        raise InvalidTranslationError("The translation text must not be empty")
    if len(value) > MAX_TEXT_LENGTH:
        raise InvalidTranslationError("The translation text is too long")
    return value


async def read_translation(
    factory: async_sessionmaker[AsyncSession], *, key: str, lang: str
) -> dict[str, object] | None:
    """Read one translation with its status; None when the key is unknown."""
    require_private_parameters(factory)
    async with factory() as session:
        known = await session.scalar(
            text("SELECT key FROM public.content_key WHERE key = :key"), {"key": key}
        )
        if known is None:
            return None
        row = (
            (
                await session.execute(
                    text("""
                        SELECT content_key, lang, text, status, author_id, reviewed_by,
                               updated_at
                        FROM public.content_text
                        WHERE content_key = :key AND lang = :lang
                    """),
                    {"key": key, "lang": lang},
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        return {"content_key": key, "lang": lang, "text": None, "status": "missing"}
    return dict(row)


async def update_translation(
    factory: async_sessionmaker[AsyncSession],
    *,
    key: str,
    lang: str,
    value: str,
    status: str,
    actor_id: int,
    demote: bool = False,
) -> str:
    """Write the text and the status of one translation.

    A published translation is never silently demoted: writing its text
    returns "published_locked" unless `demote` is set. Every write clears the
    reviewer, because the new text has not been reviewed yet. The outcome is
    "updated", "not_found", "unknown_language" or "published_locked".
    """
    if actor_id <= 0:
        raise ValueError("An actor is required")
    validate_translation_text(value)
    if status not in EDITABLE_STATUSES:
        raise InvalidTranslationError("The status must be draft or review")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        known = await session.scalar(
            text("SELECT key FROM public.content_key WHERE key = :key"), {"key": key}
        )
        if known is None:
            return "not_found"
        language = await session.scalar(
            text("SELECT code FROM public.language WHERE code = :lang"), {"lang": lang}
        )
        if language is None:
            return "unknown_language"
        existing_status = await session.scalar(
            text("""
                SELECT status FROM public.content_text
                WHERE content_key = :key AND lang = :lang
            """),
            {"key": key, "lang": lang},
        )
        if existing_status == "published" and not demote:
            return "published_locked"
        await session.execute(
            text("""
                INSERT INTO public.content_text
                    (content_key, lang, text, status, author_id, updated_at)
                VALUES (:key, :lang, :value, :status, :actor_id, now())
                ON CONFLICT (content_key, lang) DO UPDATE
                SET text = EXCLUDED.text, status = EXCLUDED.status,
                    author_id = EXCLUDED.author_id, reviewed_by = NULL,
                    updated_at = EXCLUDED.updated_at
            """),
            {
                "key": key,
                "lang": lang,
                "value": value,
                "status": status,
                "actor_id": actor_id,
            },
        )
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'content_text', CAST(:entity_id AS bigint),
                        jsonb_build_object('operation', 'translation_update',
                                           'content_key', CAST(:key AS text),
                                           'lang', CAST(:lang AS text),
                                           'status', CAST(:status AS text)))
            """),
            {
                "actor_id": actor_id,
                "entity_id": None,
                "key": key,
                "lang": lang,
                "status": status,
            },
        )
    return "updated"


async def publish_translation(
    factory: async_sessionmaker[AsyncSession], *, key: str, lang: str, actor_id: int
) -> str:
    """Publish one translation that is in review.

    The outcome is "published", "not_found" or "not_reviewable" (the
    translation exists but is not in the `review` status).
    """
    if actor_id <= 0:
        raise ValueError("An actor is required")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        changed = await session.scalar(
            text("""
                UPDATE public.content_text
                SET status = 'published', reviewed_by = :actor_id, updated_at = now()
                WHERE content_key = :key AND lang = :lang AND status = 'review'
                RETURNING content_key
            """),
            {"key": key, "lang": lang, "actor_id": actor_id},
        )
        if changed is None:
            existing = await session.scalar(
                text("""
                    SELECT 1 FROM public.content_text
                    WHERE content_key = :key AND lang = :lang
                """),
                {"key": key, "lang": lang},
            )
            if existing is not None:
                return "not_reviewable"
            return "not_found"
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'content_text', CAST(:entity_id AS bigint),
                        jsonb_build_object('operation', 'translation_publish',
                                           'content_key', CAST(:key AS text),
                                           'lang', CAST(:lang AS text),
                                           'status', 'published'))
            """),
            {"actor_id": actor_id, "entity_id": None, "key": key, "lang": lang},
        )
    return "published"
