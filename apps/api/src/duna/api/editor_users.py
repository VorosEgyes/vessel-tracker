"""Administrator-only management of editor accounts."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.api.auth import EditorIdentity, require_editor_csrf
from duna.services.user_admin import disable_editor_account

router = APIRouter(prefix="/users", tags=["editor accounts"])
logger = logging.getLogger(__name__)


def get_user_admin_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """Return the restricted connection used for account administration."""
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "user_admin_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Account administration is not configured")
    return factory


@router.post(
    "/{user_id}/disable",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or missing administrator role"},
        404: {"description": "Account not found"},
        409: {"description": "The account cannot be disabled in its current state"},
        503: {"description": "Account administration unavailable"},
    },
)
async def disable_editor_account_endpoint(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_user_admin_factory)],
    identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    user_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Disable an editor account, revoke its session and audit the change."""
    if identity.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    try:
        result = await disable_editor_account(factory, actor_id=identity.id, user_id=user_id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Account administration unavailable")
        raise HTTPException(status_code=503, detail="Account administration unavailable") from None
    if result == "disabled":
        return Response(status_code=204)
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Account not found")
    details = {
        "already_disabled": "The account is already disabled",
        "self": "An administrator cannot disable their own account",
        "system_account": "A system account cannot be disabled here",
    }
    raise HTTPException(
        status_code=409, detail=details.get(result, "The account cannot be disabled")
    )
