"""Authenticated operator maintenance for the editor interface."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.api.auth import EditorIdentity, get_current_editor, require_editor_csrf
from duna.schemas.common import Page, PageMeta
from duna.services.operator_editor import (
    InvalidOperatorError,
    create_operator,
    delete_operator,
    list_operators,
    read_operator,
    update_operator,
)

router = APIRouter(tags=["editor operators"])
logger = logging.getLogger(__name__)
MAX_BIGINT = 9_223_372_036_854_775_807


class OperatorSummary(BaseModel):
    """Az uzemelteto lista egy sora."""

    id: int
    legal_name: str
    country_code: str
    website: str | None
    founded: int | None
    display_name: str | None = None


class OperatorTranslation(BaseModel):
    """Az uzemelteto egy nyelvi szovege."""

    lang: str
    display_name: str | None = None
    description: str | None = None


class OperatorDetail(BaseModel):
    """Az uzemelteto szerkesztoi nezzete."""

    id: int
    legal_name: str
    country_code: str
    website: str | None
    founded: int | None
    translations: list[OperatorTranslation]


class OperatorTranslationUpdate(BaseModel):
    """Egy nyelv szovegenek mentese."""

    model_config = ConfigDict(extra="forbid")

    lang: str = Field(min_length=2, max_length=2)
    display_name: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=4000)


class OperatorUpdate(BaseModel):
    """Az uzemelteto szerkesztheto mezoi (az űrlap teljes tartalma)."""

    model_config = ConfigDict(extra="forbid")

    legal_name: str = Field(min_length=1, max_length=300)
    country_code: str = Field(min_length=2, max_length=2)
    website: str | None = Field(default=None, max_length=500)
    founded: int | None = Field(default=None, ge=1000, le=2100)
    translations: list[OperatorTranslationUpdate] | None = None


def get_operator_editor_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """Return the restricted connection used for operator maintenance."""
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "operator_editor_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Operator maintenance is not configured")
    return factory


@router.get(
    "/operators",
    response_model=Page[OperatorSummary],
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        422: {"description": "Invalid operator page request"},
        503: {"description": "Operator maintenance unavailable"},
    },
)
async def list_operators_endpoint(
    request: Request,
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    page: Annotated[int, Query(ge=1, le=MAX_BIGINT)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 50,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[OperatorSummary]:
    """List the operators ordered by legal name with an optional search term."""
    offset = (page - 1) * per_page
    if offset > MAX_BIGINT:
        raise HTTPException(status_code=422, detail="Operator page offset is too large")
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "operator_editor_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Operator maintenance is not configured")
    try:
        rows, total = await list_operators(factory, page=page, per_page=per_page, query=q)
    except InvalidOperatorError:
        raise HTTPException(status_code=422, detail="Invalid operator search") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Operator maintenance unavailable")
        raise HTTPException(status_code=503, detail="Operator maintenance unavailable") from None
    return Page[OperatorSummary](
        data=[OperatorSummary.model_validate(row) for row in rows],
        meta=PageMeta(
            total=total,
            page=page,
            per_page=per_page,
            has_more=page * per_page < total,
        ),
    )


@router.post(
    "/operators",
    status_code=201,
    response_model=OperatorDetail,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        422: {"description": "Invalid operator data"},
        503: {"description": "Operator maintenance unavailable"},
    },
)
async def create_operator_endpoint(
    payload: OperatorUpdate,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_operator_editor_factory)],
    identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
) -> OperatorDetail:
    """Create an operator with the submitted translation rows."""
    translations = (
        [item.model_dump() for item in payload.translations]
        if payload.translations is not None
        else None
    )
    try:
        operator_id = await create_operator(
            factory,
            legal_name=payload.legal_name,
            country_code=payload.country_code,
            website=payload.website,
            founded=payload.founded,
            translations=translations,
            actor_id=identity.id,
        )
        row = await read_operator(factory, operator_id=operator_id)
    except InvalidOperatorError:
        raise HTTPException(status_code=422, detail="Invalid operator data") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Operator maintenance unavailable")
        raise HTTPException(status_code=503, detail="Operator maintenance unavailable") from None
    if row is None:
        raise HTTPException(status_code=503, detail="Operator maintenance unavailable")
    return OperatorDetail.model_validate(row)


@router.get(
    "/operators/{operator_id}",
    response_model=OperatorDetail,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        404: {"description": "Operator not found"},
        503: {"description": "Operator maintenance unavailable"},
    },
)
async def read_operator_endpoint(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_operator_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    operator_id: Annotated[int, Path(ge=1, le=MAX_BIGINT)],
) -> OperatorDetail:
    """Read one operator with every configured language."""
    try:
        row = await read_operator(factory, operator_id=operator_id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Operator maintenance unavailable")
        raise HTTPException(status_code=503, detail="Operator maintenance unavailable") from None
    if row is None:
        raise HTTPException(status_code=404, detail="Operator not found")
    return OperatorDetail.model_validate(row)


@router.patch(
    "/operators/{operator_id}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Operator not found"},
        422: {"description": "Invalid operator data"},
        503: {"description": "Operator maintenance unavailable"},
    },
)
async def update_operator_endpoint(
    payload: OperatorUpdate,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_operator_editor_factory)],
    identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    operator_id: Annotated[int, Path(ge=1, le=MAX_BIGINT)],
) -> Response:
    """Update the operator fields and the submitted translation rows."""
    translations = (
        [item.model_dump() for item in payload.translations]
        if payload.translations is not None
        else None
    )
    try:
        result = await update_operator(
            factory,
            operator_id=operator_id,
            legal_name=payload.legal_name,
            country_code=payload.country_code,
            website=payload.website,
            founded=payload.founded,
            translations=translations,
            actor_id=identity.id,
        )
    except InvalidOperatorError:
        raise HTTPException(status_code=422, detail="Invalid operator data") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Operator maintenance unavailable")
        raise HTTPException(status_code=503, detail="Operator maintenance unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Operator not found")
    return Response(status_code=204)


@router.delete(
    "/operators/{operator_id}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Operator not found"},
        503: {"description": "Operator maintenance unavailable"},
    },
)
async def delete_operator_endpoint(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_operator_editor_factory)],
    identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    operator_id: Annotated[int, Path(ge=1, le=MAX_BIGINT)],
) -> Response:
    """Delete the operator and detach it from vessels and reference rows."""
    try:
        result = await delete_operator(factory, operator_id=operator_id, actor_id=identity.id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Operator maintenance unavailable")
        raise HTTPException(status_code=503, detail="Operator maintenance unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Operator not found")
    return Response(status_code=204)
