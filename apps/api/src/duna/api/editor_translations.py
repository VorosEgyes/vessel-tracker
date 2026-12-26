"""Authenticated, text-free translation gap metadata."""

import logging
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.api.auth import EditorIdentity, get_current_editor, require_editor_csrf
from duna.db.session import require_private_parameters, require_restricted_system_functions
from duna.schemas.common import Page, PageMeta
from duna.services.translation_editor import (
    InvalidTranslationError,
    publish_translation,
    read_translation,
    update_translation,
)

router = APIRouter(tags=["editor translations"])
logger = logging.getLogger(__name__)
MAX_BIGINT = 9_223_372_036_854_775_807


class TranslationGap(BaseModel):
    key: str
    domain: str
    source_lang: str
    is_placeholder: bool
    lang: str
    status: Literal["missing", "draft", "review", "published"]
    has_reviewer: bool
    is_empty: bool | None
    source_newer: bool | None


@router.get(
    "/translation-gaps",
    response_model=Page[TranslationGap],
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        503: {"description": "Translation gap reading unavailable"},
    },
)
async def list_translation_gaps(
    request: Request,
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    page: Annotated[int, Query(ge=1, le=MAX_BIGINT)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[TranslationGap]:
    offset = (page - 1) * per_page
    if offset > MAX_BIGINT:
        raise HTTPException(status_code=422, detail="Translation gap page offset is too large")
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "translation_reader_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Translation gap reading is not configured")
    try:
        require_private_parameters(factory)
        async with factory() as session, session.begin():
            restricted = await session.scalar(
                text("""
                SELECT current_user = 'vt_translation_gap_reader'
                  AND login.rolcanlogin AND NOT (
                    login.rolsuper OR login.rolcreatedb OR login.rolcreaterole
                    OR login.rolreplication OR login.rolbypassrls OR login.rolinherit
                  )
                  AND NOT (
                    reader.rolcanlogin OR reader.rolsuper OR reader.rolcreatedb
                    OR reader.rolcreaterole OR reader.rolreplication
                    OR reader.rolbypassrls OR reader.rolinherit
                  )
                  AND EXISTS (
                    SELECT 1 FROM pg_catalog.pg_auth_members m
                    WHERE m.member = login.oid AND m.roleid = reader.oid
                      AND NOT m.admin_option AND m.set_option
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_auth_members m
                    WHERE (m.member = login.oid AND m.roleid <> reader.oid)
                       OR m.member = reader.oid
                  )
                  AND NOT pg_catalog.has_database_privilege(login.oid, current_database(), 'CREATE')
                  AND NOT pg_catalog.has_database_privilege(reader.oid, current_database(), 'CREATE')
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_namespace n
                    WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                      AND (pg_catalog.has_schema_privilege(login.oid, n.oid, 'CREATE')
                        OR pg_catalog.has_schema_privilege(reader.oid, n.oid, 'CREATE'))
                  )
                  AND EXISTS (
                    SELECT 1 FROM pg_catalog.pg_class v
                    JOIN pg_catalog.pg_roles owner_role ON owner_role.oid = v.relowner
                    WHERE v.oid = pg_catalog.to_regclass('vt_translation_private.gaps')
                      AND v.relkind = 'v' AND owner_role.rolname = 'vt_translation_gap_owner'
                      AND 'security_barrier=true' = ANY(v.reloptions)
                      AND pg_catalog.has_schema_privilege(reader.oid, v.relnamespace, 'USAGE')
                      AND pg_catalog.has_table_privilege(reader.oid, v.oid, 'SELECT')
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                    WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                      AND (
                        (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                          pg_catalog.has_table_privilege(login.oid, c.oid,
                            'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                          OR pg_catalog.has_any_column_privilege(login.oid, c.oid,
                            'SELECT, INSERT, UPDATE, REFERENCES')
                          OR pg_catalog.has_table_privilege(reader.oid, c.oid,
                            'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                          OR pg_catalog.has_any_column_privilege(reader.oid, c.oid,
                            'INSERT, UPDATE, REFERENCES')
                          OR (c.oid <> pg_catalog.to_regclass('vt_translation_private.gaps')
                            AND (pg_catalog.has_table_privilege(reader.oid, c.oid, 'SELECT')
                              OR pg_catalog.has_any_column_privilege(reader.oid, c.oid, 'SELECT')))
                        ))
                        OR (c.relkind = 'S' AND (
                          pg_catalog.has_sequence_privilege(login.oid, c.oid, 'USAGE, SELECT, UPDATE')
                          OR pg_catalog.has_sequence_privilege(reader.oid, c.oid, 'USAGE, SELECT, UPDATE')
                        ))
                      )
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_proc p
                    JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
                    WHERE p.prosecdef AND left(n.nspname, 3) <> 'pg_'
                      AND n.nspname <> 'information_schema'
                      AND (
                        (pg_catalog.has_schema_privilege(login.oid, n.oid, 'USAGE')
                          AND pg_catalog.has_function_privilege(login.oid, p.oid, 'EXECUTE'))
                        OR (pg_catalog.has_schema_privilege(reader.oid, n.oid, 'USAGE')
                          AND pg_catalog.has_function_privilege(reader.oid, p.oid, 'EXECUTE'))
                      )
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_shdepend d
                    WHERE d.refclassid = 'pg_catalog.pg_authid'::pg_catalog.regclass
                      AND d.refobjid IN (login.oid, reader.oid)
                      AND d.deptype IN ('a', 'o')
                      AND d.dbid IN (
                        0, (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
                      )
                      AND d.classid NOT IN (
                        'pg_catalog.pg_database'::pg_catalog.regclass,
                        'pg_catalog.pg_class'::pg_catalog.regclass,
                        'pg_catalog.pg_namespace'::pg_catalog.regclass
                      )
                  )
                FROM pg_catalog.pg_roles login
                JOIN pg_catalog.pg_roles reader ON reader.rolname = 'vt_translation_gap_reader'
                WHERE login.rolname = session_user
            """)
            )
            if restricted is not True:
                raise ValueError("Translation reader login is not restricted")
            await require_restricted_system_functions(session)
            rows = (
                (
                    await session.execute(
                        text("""
                            SELECT key, domain, source_lang, is_placeholder, lang, status,
                                   has_reviewer, is_empty, source_newer
                            FROM vt_translation_private.gaps
                            ORDER BY key, lang LIMIT :limit OFFSET :offset
                        """),
                        {"limit": per_page + 1, "offset": offset},
                    )
                )
                .mappings()
                .all()
            )
            total = await session.scalar(text("SELECT count(*) FROM vt_translation_private.gaps"))
            data = [TranslationGap.model_validate(row) for row in rows[:per_page]]
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Translation gap reading unavailable")
        raise HTTPException(status_code=503, detail="Translation gap reading unavailable") from None
    return Page(
        data=data,
        meta=PageMeta(
            total=int(total or 0),
            page=page,
            per_page=per_page,
            has_more=len(rows) > per_page,
        ),
    )


class TranslationText(BaseModel):
    """A forditas szovege es a kovetkezo stausza."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    status: Literal["draft", "review"] = "draft"
    demote: bool = Field(
        default=False,
        description="a publikált fordítás szándékos visszaminősítése piszkozatra",
    )


class TranslationView(BaseModel):
    """Egy forditas a szerkesztoi felulethez."""

    content_key: str
    lang: str
    text: str | None = None
    status: str
    author_id: int | None = None
    reviewed_by: int | None = None
    updated_at: datetime | None = None


def get_translation_editor_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """Return the restricted connection used for the translation writes."""
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "translation_editor_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Translation editing is not configured")
    return factory


@router.get(
    "/translations/{key}/{lang}",
    response_model=TranslationView,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        404: {"description": "Unknown content key"},
        503: {"description": "Translation editing unavailable"},
    },
)
async def read_translation_text(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_translation_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    key: Annotated[str, Path(min_length=1, max_length=200)],
    lang: Annotated[str, Path(min_length=2, max_length=2)],
) -> TranslationView:
    """Read one translation with its publication status."""
    try:
        row = await read_translation(factory, key=key, lang=lang)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Translation editing unavailable")
        raise HTTPException(status_code=503, detail="Translation editing unavailable") from None
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown content key")
    return TranslationView.model_validate(row)


@router.patch(
    "/translations/{key}/{lang}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Unknown content key"},
        409: {"description": "Published translation requires explicit demotion"},
        422: {"description": "Invalid text or status"},
        503: {"description": "Translation editing unavailable"},
    },
)
async def write_translation_text(
    payload: TranslationText,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_translation_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    key: Annotated[str, Path(min_length=1, max_length=200)],
    lang: Annotated[str, Path(min_length=2, max_length=2)],
) -> Response:
    """Write the text of one translation and move it to the given status."""
    try:
        result = await update_translation(
            factory,
            key=key,
            lang=lang,
            value=payload.text,
            status=payload.status,
            actor_id=_identity.id,
            demote=payload.demote,
        )
    except InvalidTranslationError:
        raise HTTPException(status_code=422, detail="Invalid translation text or status") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Translation editing unavailable")
        raise HTTPException(status_code=503, detail="Translation editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Unknown content key")
    if result == "unknown_language":
        raise HTTPException(status_code=422, detail="Unknown language")
    if result == "published_locked":
        raise HTTPException(
            status_code=409, detail="Published translation requires explicit demotion"
        )
    return Response(status_code=204)


@router.post(
    "/translations/{key}/{lang}/review",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Unknown translation"},
        409: {"description": "Only a translation in review can be published"},
        503: {"description": "Translation editing unavailable"},
    },
)
async def publish_translation_text(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_translation_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    key: Annotated[str, Path(min_length=1, max_length=200)],
    lang: Annotated[str, Path(min_length=2, max_length=2)],
) -> Response:
    """Publish one translation and record the reviewer."""
    try:
        result = await publish_translation(factory, key=key, lang=lang, actor_id=_identity.id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Translation editing unavailable")
        raise HTTPException(status_code=503, detail="Translation editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Unknown translation")
    if result == "not_reviewable":
        raise HTTPException(status_code=409, detail="Only a translation in review can be published")
    return Response(status_code=204)
