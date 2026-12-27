"""Authentication for editor endpoints, using a separate database role."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
from dataclasses import dataclass
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, Security
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from duna.config import get_settings
from duna.db.session import get_admin_session
from duna.services.editor_login import LoginFlow
from duna.services.password_change_flow import PasswordChangeFlow

_SESSION_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
_SESSION_COOKIE = "vt_session"
# **A munkamenet-süti biztonsági sémája** -> **az OpenAPI `apiKey` (cookie)
# séma** -> **a `Cookie(...)` paraméter helyett ez jelöli a védett végpontokat**.
editor_session_cookie = APIKeyCookie(
    name=_SESSION_COOKIE,
    scheme_name="EditorSession",
    auto_error=False,
    description="A szerkesztői munkamenet HttpOnly, Secure sütije.",
)
router = APIRouter(tags=["editor authentication"])
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EditorIdentity:
    id: int
    role: Literal["editor", "admin"]
    locale: str
    email: str | None = None
    password_change_required: bool = False


class EditorCsrfToken(BaseModel):
    csrf_token: str
    password_change_required: bool = False
    email: str | None
    role: Literal["editor", "admin"]


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


def set_editor_session_cookie(response: Response, token: str) -> None:
    """Set a host-only session cookie after session issuance has committed."""
    if not _SESSION_TOKEN.fullmatch(token):
        raise ValueError("Invalid editor session token")
    response.set_cookie(
        _SESSION_COOKIE,
        token,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"


def _is_login_origin(origin: str) -> bool:
    if not origin.isascii() or any(ord(char) <= 32 or ord(char) == 127 for char in origin):
        return False
    try:
        parsed = urlsplit(origin)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme in ("http", "https")
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
        and "*" not in parsed.netloc
        and "\\" not in parsed.netloc
        and origin == f"{parsed.scheme}://{parsed.netloc}"
        and (port is None or 1 <= port <= 65535)
    )


async def require_login_origin(request: Request) -> None:
    """Reject sessionless login requests unless their explicit origin is trusted."""
    allowed = get_settings().login_origins
    if not allowed or any(not _is_login_origin(origin) for origin in allowed):
        raise HTTPException(status_code=503, detail="Login origins are not configured")
    origins = request.headers.getlist("origin")
    if len(origins) != 1 or origins[0] not in allowed:
        raise HTTPException(status_code=403, detail="Invalid login origin")


@router.post(
    "/login",
    status_code=204,
    responses={
        401: {"description": "Invalid login credentials"},
        403: {"description": "Invalid login origin"},
        413: {"description": "Login request too large"},
        422: {"description": "Invalid login request"},
        429: {"description": "Login limit exceeded"},
        503: {"description": "Editor login unavailable"},
    },
)
async def editor_login(
    request: Request,
    response: Response,
    _origin: Annotated[None, Depends(require_login_origin)],
) -> None:
    """Issue a secure cookie only after the shared reservation and audited commit."""
    flow: LoginFlow | None = getattr(request.app.state, "editor_login", None)
    if flow is None:
        raise HTTPException(status_code=503, detail="Editor login unavailable")
    token = await flow.authenticate(request)
    set_editor_session_cookie(response, token)


async def get_authenticated_editor(
    session: Annotated[AsyncSession, Depends(get_admin_session)],
    token: Annotated[str | None, Security(editor_session_cookie)] = None,
) -> EditorIdentity:
    """Authenticate an active, unexpired 32-byte editor session."""
    if token is None or not _SESSION_TOKEN.fullmatch(token):
        raise HTTPException(status_code=401, detail="Invalid editor session")
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    try:
        row = (
            (
                await session.execute(
                    text("""
                SELECT id, role, locale, email, password_change_required
                FROM app_user
                WHERE session_token_hash = :token_hash
                  AND session_expires_at > now()
                  AND status = 'active'
                  AND role IN ('editor', 'admin')
            """),
                    {"token_hash": token_hash},
                )
            )
            .mappings()
            .one_or_none()
        )
    except (SQLAlchemyError, OSError):
        logger.error("Editor authentication database unavailable")
        raise HTTPException(status_code=503, detail="Editor authentication unavailable") from None
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid editor session")
    return EditorIdentity(
        id=row["id"],
        role=row["role"],
        locale=row["locale"],
        email=row["email"],
        password_change_required=row["password_change_required"],
    )


async def get_current_editor(
    identity: Annotated[EditorIdentity, Depends(get_authenticated_editor)],
) -> EditorIdentity:
    """Block editor operations until a required initial password change."""
    if identity.password_change_required:
        raise HTTPException(status_code=403, detail="Password change required")
    return identity


def _csrf_token(session_token: str) -> str:
    digest = hmac.new(
        session_token.encode("ascii"), b"vessel-tracker:editor-csrf:v1", hashlib.sha256
    ).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@router.get(
    "/csrf",
    responses={
        401: {"description": "Invalid or expired editor session"},
        503: {"description": "Editor authentication unavailable"},
    },
)
async def editor_csrf_token(
    response: Response,
    identity: Annotated[EditorIdentity, Depends(get_authenticated_editor)],
    token: Annotated[str | None, Security(editor_session_cookie)] = None,
) -> EditorCsrfToken:
    """Issue a session-bound token and the signed-in editor's identity."""
    if token is None or not _SESSION_TOKEN.fullmatch(token):
        raise HTTPException(status_code=401, detail="Invalid editor session")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Vary"] = "Cookie"
    return EditorCsrfToken(
        csrf_token=_csrf_token(token),
        password_change_required=identity.password_change_required,
        email=identity.email,
        role=identity.role,
    )


async def require_authenticated_csrf(
    identity: Annotated[EditorIdentity, Depends(get_authenticated_editor)],
    token: Annotated[str | None, Security(editor_session_cookie)] = None,
    csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> EditorIdentity:
    """Verify CSRF for an authenticated session, including pending password changes."""
    if (
        token is None
        or not _SESSION_TOKEN.fullmatch(token)
        or csrf_token is None
        or not _SESSION_TOKEN.fullmatch(csrf_token)
        or not hmac.compare_digest(_csrf_token(token), csrf_token)
    ):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return identity


async def require_editor_csrf(
    identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    _csrf: Annotated[EditorIdentity, Depends(require_authenticated_csrf)],
) -> EditorIdentity:
    """Require both unrestricted editor access and the session-bound CSRF token."""
    return identity


def get_password_change_flow(request: Request) -> PasswordChangeFlow:
    """Return the configured password change flow."""
    flow: PasswordChangeFlow | None = getattr(request.app.state, "password_change", None)
    if flow is None:
        raise HTTPException(status_code=503, detail="Password change is not configured")
    return flow


@router.post(
    "/password-change",
    status_code=204,
    responses={
        401: {"description": "Invalid editor session or current password"},
        403: {"description": "Invalid CSRF token"},
        422: {"description": "The new password does not meet the policy"},
        429: {"description": "Too many password change attempts"},
        503: {"description": "Password change unavailable"},
    },
)
async def change_editor_password(
    payload: PasswordChangeRequest,
    response: Response,
    _identity: Annotated[EditorIdentity, Depends(require_authenticated_csrf)],
    flow: Annotated[PasswordChangeFlow, Depends(get_password_change_flow)],
    token: Annotated[str | None, Security(editor_session_cookie)] = None,
) -> None:
    """Replace the current password and revoke the session that changed it.

    The session and the CSRF token are verified first, so an account that still
    owes an initial password change may use this endpoint.
    """
    if token is None or not _SESSION_TOKEN.fullmatch(token):
        raise HTTPException(status_code=401, detail="Invalid editor session")
    session_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    await flow.change(
        user_id=_identity.id,
        session_hash=session_hash,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    response.delete_cookie(_SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
