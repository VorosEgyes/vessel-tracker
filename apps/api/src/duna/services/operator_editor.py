"""Editor maintenance of the operators and their per-language texts.

The service runs on the dedicated `vt_operator_editor` role. The `operator`
row changes are audited by the `trg_operator_audit` trigger; the
`operator_i18n` rows have no trigger, so every translation change writes an
explicit `audit_log` row in the same transaction.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)

MAX_LEGAL_NAME_LENGTH = 300
MAX_WEBSITE_LENGTH = 500
MAX_DISPLAY_NAME_LENGTH = 300
MAX_DESCRIPTION_LENGTH = 4000
MAX_SEARCH_LENGTH = 100
FOUNDED_MIN = 1000
FOUNDED_MAX = 2100
COUNTRY_CODE = re.compile(r"[A-Z]{2}\Z")
LANGUAGE_CODE = re.compile(r"[a-z]{2}\Z")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_LINE_BREAK = re.compile(r"[\n\r\t]")
_WHITESPACE = re.compile(r"\s")


class InvalidOperatorError(ValueError):
    """The submitted operator data failed validation."""


def _optional_text(value: object, *, limit: int, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidOperatorError(f"{field} must be text")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > limit:
        raise InvalidOperatorError(f"{field} is too long")
    if _CONTROL.search(cleaned) or (field != "description" and _LINE_BREAK.search(cleaned)):
        raise InvalidOperatorError(f"{field} contains control characters")
    return cleaned


def _required_text(value: object, *, limit: int, field: str) -> str:
    cleaned = _optional_text(value, limit=limit, field=field)
    if cleaned is None:
        raise InvalidOperatorError(f"{field} is required")
    return cleaned


def _normalize_website(value: object) -> str | None:
    cleaned = _optional_text(value, limit=MAX_WEBSITE_LENGTH, field="website")
    if cleaned is None:
        return None
    if _WHITESPACE.search(cleaned) or _CONTROL.search(cleaned):
        raise InvalidOperatorError("website must be a single URL")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InvalidOperatorError("website must start with http:// or https://")
    if parsed.username is not None or parsed.password is not None:
        raise InvalidOperatorError("website must not contain credentials")
    return cleaned


def _normalize_country_code(value: object) -> str:
    if not isinstance(value, str):
        raise InvalidOperatorError("country_code is required")
    cleaned = value.strip().upper()
    if not COUNTRY_CODE.fullmatch(cleaned):
        raise InvalidOperatorError("country_code must be two letters")
    return cleaned


def _normalize_founded(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidOperatorError("founded must be a year")
    if not FOUNDED_MIN <= value <= FOUNDED_MAX:
        raise InvalidOperatorError("founded is outside the allowed range")
    return value


def _normalize_translations(value: object) -> list[dict[str, object]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise InvalidOperatorError("translations must be a list")
    result: list[dict[str, object]] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            raise InvalidOperatorError("translations must be objects")
        lang = item.get("lang")
        if not isinstance(lang, str) or not LANGUAGE_CODE.fullmatch(lang):
            raise InvalidOperatorError("lang must be a two-letter code")
        if lang in seen:
            raise InvalidOperatorError("duplicate translation language")
        seen.add(lang)
        result.append(
            {
                "lang": lang,
                "display_name": _optional_text(
                    item.get("display_name"),
                    limit=MAX_DISPLAY_NAME_LENGTH,
                    field="display_name",
                ),
                "description": _optional_text(
                    item.get("description"),
                    limit=MAX_DESCRIPTION_LENGTH,
                    field="description",
                ),
            }
        )
    return result


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_operators(
    factory: async_sessionmaker[AsyncSession],
    *,
    page: int,
    per_page: int,
    query: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """List the operators ordered by legal name, with an optional search term."""
    if page < 1 or not 1 <= per_page <= 100:
        raise ValueError("Invalid operator page request")
    search = (query or "").strip()
    if len(search) > MAX_SEARCH_LENGTH:
        raise InvalidOperatorError("The search term is too long")
    pattern = f"%{_escape_like(search)}%"
    offset = (page - 1) * per_page
    require_private_parameters(factory)
    async with factory() as session:
        rows = (
            (
                await session.execute(
                    text("""
                        SELECT o.id, o.legal_name, o.country_code, o.website, o.founded,
                               (
                                   SELECT i.display_name
                                   FROM public.operator_i18n i
                                   WHERE i.operator_id = o.id AND i.lang = 'hu'
                               ) AS display_name
                        FROM public.operator o
                        WHERE o.legal_name ILIKE :pattern ESCAPE '\\'
                           OR EXISTS (
                               SELECT 1 FROM public.operator_i18n t
                               WHERE t.operator_id = o.id
                                 AND t.display_name ILIKE :pattern ESCAPE '\\'
                           )
                        ORDER BY lower(o.legal_name), o.id
                        LIMIT :limit OFFSET :offset
                    """),
                    {"pattern": pattern, "limit": per_page, "offset": offset},
                )
            )
            .mappings()
            .all()
        )
        total = await session.scalar(
            text("""
                SELECT count(*) FROM public.operator o
                WHERE o.legal_name ILIKE :pattern ESCAPE '\\'
                   OR EXISTS (
                       SELECT 1 FROM public.operator_i18n t
                       WHERE t.operator_id = o.id
                         AND t.display_name ILIKE :pattern ESCAPE '\\'
                   )
            """),
            {"pattern": pattern},
        )
    return [dict(row) for row in rows], int(total or 0)


async def read_operator(
    factory: async_sessionmaker[AsyncSession], *, operator_id: int
) -> dict[str, Any] | None:
    """Read one operator with every configured language for editing."""
    require_private_parameters(factory)
    async with factory() as session:
        row = (
            (
                await session.execute(
                    text("""
                        SELECT id, legal_name, country_code, website, founded
                        FROM public.operator
                        WHERE id = :operator_id
                    """),
                    {"operator_id": operator_id},
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        languages = (
            (await session.execute(text("SELECT code FROM public.language ORDER BY code")))
            .scalars()
            .all()
        )
        translation_rows = (
            (
                await session.execute(
                    text("""
                        SELECT lang, display_name, description
                        FROM public.operator_i18n
                        WHERE operator_id = :operator_id
                    """),
                    {"operator_id": operator_id},
                )
            )
            .mappings()
            .all()
        )
    by_lang = {str(item["lang"]): item for item in translation_rows}
    translations = []
    for raw_lang in languages:
        lang = str(raw_lang)
        item = by_lang.get(lang)
        translations.append(
            {
                "lang": lang,
                "display_name": item["display_name"] if item else None,
                "description": item["description"] if item else None,
            }
        )
    result = dict(row)
    result["translations"] = translations
    return result


async def update_operator(
    factory: async_sessionmaker[AsyncSession],
    *,
    operator_id: int,
    legal_name: object,
    country_code: object,
    website: object,
    founded: object,
    translations: object,
    actor_id: int,
) -> str:
    """Update one operator and the given translation rows.

    The outcome is "updated" or "not_found". Invalid data raises
    `InvalidOperatorError` before any write is committed.
    """
    if actor_id <= 0:
        raise ValueError("An actor is required")
    normalized_name = _required_text(legal_name, limit=MAX_LEGAL_NAME_LENGTH, field="legal_name")
    normalized_country = _normalize_country_code(country_code)
    normalized_website = _normalize_website(website)
    normalized_founded = _normalize_founded(founded)
    normalized_translations = _normalize_translations(translations)
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        exists = await session.scalar(
            text("SELECT id FROM public.operator WHERE id = :operator_id"),
            {"operator_id": operator_id},
        )
        if exists is None:
            return "not_found"
        country = await session.scalar(
            text("SELECT code FROM public.country WHERE code = :code"),
            {"code": normalized_country},
        )
        if country is None:
            raise InvalidOperatorError("Unknown country code")
        known_languages = {
            str(code)
            for code in (
                (await session.execute(text("SELECT code FROM public.language"))).scalars().all()
            )
        }
        if any(str(item["lang"]) not in known_languages for item in normalized_translations):
            raise InvalidOperatorError("Unknown language")
        await session.execute(
            text("""
                UPDATE public.operator
                SET legal_name = :legal_name, country_code = :country_code,
                    website = :website, founded = :founded
                WHERE id = :operator_id
            """),
            {
                "operator_id": operator_id,
                "legal_name": normalized_name,
                "country_code": normalized_country,
                "website": normalized_website,
                "founded": normalized_founded,
            },
        )
        for item in normalized_translations:
            lang = str(item["lang"])
            current = (
                (
                    await session.execute(
                        text("""
                            SELECT display_name, description
                            FROM public.operator_i18n
                            WHERE operator_id = :operator_id AND lang = :lang
                        """),
                        {"operator_id": operator_id, "lang": lang},
                    )
                )
                .mappings()
                .one_or_none()
            )
            old_display = current["display_name"] if current else None
            old_description = current["description"] if current else None
            if old_display == item["display_name"] and old_description == item["description"]:
                continue
            await session.execute(
                text("""
                    INSERT INTO public.operator_i18n
                        (operator_id, lang, display_name, description)
                    VALUES (:operator_id, :lang, :display_name, :description)
                    ON CONFLICT (operator_id, lang) DO UPDATE
                    SET display_name = EXCLUDED.display_name,
                        description = EXCLUDED.description
                """),
                {
                    "operator_id": operator_id,
                    "lang": lang,
                    "display_name": item["display_name"],
                    "description": item["description"],
                },
            )
            await session.execute(
                text("""
                    INSERT INTO public.audit_log
                        (actor_id, action, entity_type, entity_id, before, after)
                    VALUES (:actor_id, 'UPDATE', 'operator_i18n', :operator_id,
                            CAST(:before AS jsonb), CAST(:after AS jsonb))
                """),
                {
                    "actor_id": actor_id,
                    "operator_id": operator_id,
                    "before": json.dumps(
                        {
                            "operation": "operator_translation_update",
                            "lang": lang,
                            "display_name": old_display,
                            "description": old_description,
                        },
                        ensure_ascii=False,
                    ),
                    "after": json.dumps(
                        {
                            "operation": "operator_translation_update",
                            "lang": lang,
                            "display_name": item["display_name"],
                            "description": item["description"],
                        },
                        ensure_ascii=False,
                    ),
                },
            )
    return "updated"


async def create_operator(
    factory: async_sessionmaker[AsyncSession],
    *,
    legal_name: object,
    country_code: object,
    website: object,
    founded: object,
    translations: object,
    actor_id: int,
) -> int:
    """Create one operator with the given translation rows.

    Returns the new operator id. Invalid data raises `InvalidOperatorError`
    before any write is committed.
    """
    if actor_id <= 0:
        raise ValueError("An actor is required")
    normalized_name = _required_text(legal_name, limit=MAX_LEGAL_NAME_LENGTH, field="legal_name")
    normalized_country = _normalize_country_code(country_code)
    normalized_website = _normalize_website(website)
    normalized_founded = _normalize_founded(founded)
    normalized_translations = _normalize_translations(translations)
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        country = await session.scalar(
            text("SELECT code FROM public.country WHERE code = :code"),
            {"code": normalized_country},
        )
        if country is None:
            raise InvalidOperatorError("Unknown country code")
        known_languages = {
            str(code)
            for code in (
                (await session.execute(text("SELECT code FROM public.language"))).scalars().all()
            )
        }
        if any(str(item["lang"]) not in known_languages for item in normalized_translations):
            raise InvalidOperatorError("Unknown language")
        operator_id = await session.scalar(
            text("""
                INSERT INTO public.operator (legal_name, country_code, website, founded)
                VALUES (:legal_name, :country_code, :website, :founded)
                RETURNING id
            """),
            {
                "legal_name": normalized_name,
                "country_code": normalized_country,
                "website": normalized_website,
                "founded": normalized_founded,
            },
        )
        if operator_id is None:
            raise ValueError("The operator was not created")
        for item in normalized_translations:
            if item["display_name"] is None and item["description"] is None:
                continue
            await session.execute(
                text("""
                    INSERT INTO public.operator_i18n
                        (operator_id, lang, display_name, description)
                    VALUES (:operator_id, :lang, :display_name, :description)
                """),
                {
                    "operator_id": operator_id,
                    "lang": item["lang"],
                    "display_name": item["display_name"],
                    "description": item["description"],
                },
            )
            await session.execute(
                text("""
                    INSERT INTO public.audit_log
                        (actor_id, action, entity_type, entity_id, after)
                    VALUES (:actor_id, 'INSERT', 'operator_i18n', :operator_id,
                            CAST(:after AS jsonb))
                """),
                {
                    "actor_id": actor_id,
                    "operator_id": operator_id,
                    "after": json.dumps(
                        {
                            "operation": "operator_translation_create",
                            "lang": item["lang"],
                            "display_name": item["display_name"],
                            "description": item["description"],
                        },
                        ensure_ascii=False,
                    ),
                },
            )
    return int(operator_id)


async def delete_operator(
    factory: async_sessionmaker[AsyncSession], *, operator_id: int, actor_id: int
) -> str:
    """Delete one operator and detach it from vessels and references.

    The vessels stay; only their `operator_id` is cleared and an editorial
    origin row records the cleared link. The ownership rows, terminals,
    locks and marinas lose the operator reference. The outcome is
    "deleted" or "not_found".
    """
    if operator_id <= 0 or actor_id <= 0:
        raise ValueError("An operator and an actor are required")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        exists = await session.scalar(
            text("SELECT id FROM public.operator WHERE id = :operator_id"),
            {"operator_id": operator_id},
        )
        if exists is None:
            return "not_found"
        translations = (
            (
                await session.execute(
                    text("""
                        SELECT lang, display_name, description
                        FROM public.operator_i18n
                        WHERE operator_id = :operator_id
                        ORDER BY lang
                    """),
                    {"operator_id": operator_id},
                )
            )
            .mappings()
            .all()
        )
        ownership = (
            (
                await session.execute(
                    text("""
                        SELECT vessel_id, operator_id, valid_from, valid_to, source_id
                        FROM public.vessel_ownership
                        WHERE operator_id = :operator_id
                        ORDER BY vessel_id, valid_from
                    """),
                    {"operator_id": operator_id},
                )
            )
            .mappings()
            .all()
        )
        lock_ids = (
            (
                await session.execute(
                    text("SELECT id FROM public.lock WHERE operator_id = :operator_id ORDER BY id"),
                    {"operator_id": operator_id},
                )
            )
            .scalars()
            .all()
        )
        # **A HAJOK MEGMARADNAK** -> csak az operator kapcsolat lesz NULL,
        # es a szerkesztoi eredet ugyanugy rogzul, mint a PATCH-nal.
        await session.execute(
            text("""
                INSERT INTO public.vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, observed_at,
                     confidence, is_current)
                SELECT id, 'operator_id', 'editorial', NULL, now(), 1.00, true
                FROM public.vessel
                WHERE operator_id = :operator_id
                ON CONFLICT (vessel_id, field_name, origin) WHERE is_current
                DO UPDATE SET value_snapshot = EXCLUDED.value_snapshot,
                              observed_at = EXCLUDED.observed_at,
                              confidence = EXCLUDED.confidence
            """),
            {"operator_id": operator_id},
        )
        await session.execute(
            text("UPDATE public.vessel SET operator_id = NULL WHERE operator_id = :operator_id"),
            {"operator_id": operator_id},
        )
        for table in ("terminal", "lock", "marina"):
            await session.execute(
                text(
                    f"UPDATE public.{table} SET operator_id = NULL WHERE operator_id = :operator_id"
                ),
                {"operator_id": operator_id},
            )
        for lock_id in lock_ids:
            await session.execute(
                text("""
                    INSERT INTO public.audit_log
                        (actor_id, action, entity_type, entity_id, before, after)
                    VALUES (:actor_id, 'UPDATE', 'lock', :lock_id,
                            CAST(:before AS jsonb), CAST(:after AS jsonb))
                """),
                {
                    "actor_id": actor_id,
                    "lock_id": lock_id,
                    "before": json.dumps({"operator_id": operator_id}),
                    "after": json.dumps({"operator_id": None}),
                },
            )
        await session.execute(
            text("DELETE FROM public.vessel_ownership WHERE operator_id = :operator_id"),
            {"operator_id": operator_id},
        )
        for row in ownership:
            await session.execute(
                text("""
                    INSERT INTO public.audit_log
                        (actor_id, action, entity_type, entity_id, before)
                    VALUES (:actor_id, 'DELETE', 'vessel_ownership', :vessel_id,
                            CAST(:before AS jsonb))
                """),
                {
                    "actor_id": actor_id,
                    "vessel_id": row["vessel_id"],
                    "before": json.dumps(dict(row), ensure_ascii=False, default=str),
                },
            )
        await session.execute(
            text("DELETE FROM public.operator WHERE id = :operator_id"),
            {"operator_id": operator_id},
        )
        for row in translations:
            await session.execute(
                text("""
                    INSERT INTO public.audit_log
                        (actor_id, action, entity_type, entity_id, before)
                    VALUES (:actor_id, 'DELETE', 'operator_i18n', :operator_id,
                            CAST(:before AS jsonb))
                """),
                {
                    "actor_id": actor_id,
                    "operator_id": operator_id,
                    "before": json.dumps(
                        {"operation": "operator_translation_delete", **dict(row)},
                        ensure_ascii=False,
                    ),
                },
            )
    return "deleted"
