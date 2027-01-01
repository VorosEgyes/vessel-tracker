"""FastAPI-belépési pont: nyilvános és külön szerkesztői routerek.

A böngésző egyes funkciói elérik a nyilvános API-t; a CORS- és proxybeállítás
a telepítéstől függ. A lifespan kezeli az aszinkron adatbázis-engine-eket.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import SecretStr
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.datastructures import Headers
from starlette.middleware.base import RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from duna.api.auth import router as editor_auth_router
from duna.api.editor_feedback import router as editor_feedback_router
from duna.api.editor_import import router as editor_import_router
from duna.api.editor_operators import router as editor_operators_router
from duna.api.editor_translations import router as editor_translations_router
from duna.api.editor_users import router as editor_users_router
from duna.api.editor_vessels import claim_router as editor_claims_router
from duna.api.editor_vessels import conflict_router as editor_conflicts_router
from duna.api.editor_vessels import router as editor_vessels_router
from duna.api.v1.articles import lookup_router as article_lookup_router
from duna.api.v1.articles import router as articles_router
from duna.api.v1.content import router as content_router
from duna.api.v1.feedback import FeedbackLimiterUnavailableError, feedback_retry_after
from duna.api.v1.feedback import router as feedback_router
from duna.api.v1.reference import router as reference_router
from duna.api.v1.search import router as search_router
from duna.api.v1.vessel import router as vessel_router
from duna.config import Settings, get_settings
from duna.db.session import (
    create_admin_engine,
    create_anon_engine,
    create_engine,
    create_feedback_limiter_engine,
    create_feedback_reader_engine,
    create_feedback_review_engine,
    create_login_limiter_engine,
    create_operator_editor_engine,
    create_password_change_engine,
    create_session_factory,
    create_translation_editor_engine,
    create_translation_reader_engine,
    create_user_admin_engine,
    create_vessel_editor_engine,
    create_vessel_import_engine,
    healthcheck,
)
from duna.schemas.common import HealthStatus
from duna.services.argon2_slot import Argon2Slot
from duna.services.editor_login import login_runtime
from duna.services.password_change_flow import PasswordChangeFlow

logger = logging.getLogger(__name__)

# **A nyilvános visszajelzés kérésének méretkorlátja** -> **a szöveges
# visszajelzés mellett legfeljebb 5 MB-os kép is csatolható** -> **a
# base64-kódolt kép (~6,67 MB) a szöveggel és a forrással JSON-escape-elve
# is belefér** -> **a nagy testet a JSON-értelmezés ELŐTT utasítjuk el
# 413-mal.**
FEEDBACK_MAX_BODY_BYTES = 6_700_000


def _is_article_path(path: str) -> bool:
    return path in {
        "/api/v1/articles",
        "/api/v1/article",
        "/api/v1/article-categories",
    } or path.startswith("/api/v1/articles/")


def _is_editor_path(path: str) -> bool:
    return path == "/api/admin/v1" or path.startswith("/api/admin/v1/")


def _cors_error_headers(settings: Settings, request: Request) -> dict[str, str]:
    """Mirror the CORS middleware headers for the outermost 500 handler.

    The generic exception handler runs in Starlette's `ServerErrorMiddleware`,
    outside `CORSMiddleware`, so an otherwise valid browser request would not
    see the allowed origin on a 500 response unless it is added here.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return {}
    headers: dict[str, str] = {"Vary": "Origin"}
    if "*" in settings.cors_origins or origin in settings.cors_origins:
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
    return headers


def _problem_response(
    request: Request,
    *,
    status_code: int,
    title: str,
    detail: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        media_type="application/problem+json",
        content={
            "type": "about:blank",
            "title": title,
            "status": status_code,
            "detail": detail,
            "instance": request.url.path,
        },
        headers=headers,
    )


class FeedbackBodyLimitMiddleware:
    """Reject oversized feedback bodies before the JSON parser reads them.

    A pure ASGI middleware: it buffers a bounded request body and replays it to
    the application, and answers 413 as problem+json as soon as the declared or
    streamed size exceeds the limit.
    """

    def __init__(self, app: ASGIApp, *, limit: int = FEEDBACK_MAX_BODY_BYTES) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or scope.get("path") != "/api/v1/feedback"
        ):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        declared = headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > self.limit:
                    await self._reject(scope, receive, send)
                    return
            except ValueError:
                pass
        chunks: list[bytes] = []
        total = 0
        while True:
            message: Message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            body = message.get("body", b"")
            total += len(body)
            if total > self.limit:
                await self._reject(scope, receive, send)
                return
            chunks.append(body)
            if not message.get("more_body", False):
                break
        buffered = b"".join(chunks)
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": buffered, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=413,
            media_type="application/problem+json",
            content={
                "type": "about:blank",
                "title": "Payload Too Large",
                "status": 413,
                "detail": "Feedback request too large",
                "instance": scope.get("path", "/api/v1/feedback"),
            },
        )
        await response(scope, receive, send)


@dataclass(frozen=True)
class _RoleEngineSpec:
    """Egy külön adatbázis-szerepkörű engine startup-lépése."""

    setting: str
    factory: Callable[[str], AsyncEngine]
    state_attr: str
    log_message: str
    invalid_message: str
    conflict_message: str
    conflicts: tuple[str, ...]


def _url_text(value: str | SecretStr | None) -> str | None:
    if value is None:
        return None
    return value.get_secret_value() if isinstance(value, SecretStr) else value


def _role_engine_specs() -> tuple[_RoleEngineSpec, ...]:
    """A külön szerepkörű engine-ek startup-táblázata (a factory-kat híváskor oldja fel)."""
    return (
        _RoleEngineSpec(
            setting="translation_reader_database_url",
            factory=create_translation_reader_engine,
            state_attr="translation_reader_session_factory",
            log_message="Invalid translation reader configuration",
            invalid_message="Invalid translation reader connection",
            conflict_message="Translation reader requires a separate login",
            conflicts=(
                "database_url",
                "anon_database_url",
                "admin_database_url",
                "feedback_reader_database_url",
                "feedback_review_database_url",
                "feedback_limiter_database_url",
            ),
        ),
        _RoleEngineSpec(
            setting="feedback_review_database_url",
            factory=create_feedback_review_engine,
            state_attr="feedback_review_session_factory",
            log_message="Invalid feedback review configuration",
            invalid_message="Invalid feedback review connection",
            conflict_message="Feedback review requires a separate login",
            conflicts=(
                "database_url",
                "anon_database_url",
                "admin_database_url",
                "feedback_reader_database_url",
                "feedback_limiter_database_url",
            ),
        ),
        _RoleEngineSpec(
            setting="user_admin_database_url",
            factory=create_user_admin_engine,
            state_attr="user_admin_session_factory",
            log_message="Invalid account administration configuration",
            invalid_message="Invalid account administration connection",
            conflict_message="Account administration requires a separate login",
            conflicts=(
                "database_url",
                "anon_database_url",
                "admin_database_url",
                "login_session_database_url",
                "password_change_database_url",
                "feedback_reader_database_url",
            ),
        ),
        _RoleEngineSpec(
            setting="vessel_editor_database_url",
            factory=create_vessel_editor_engine,
            state_attr="vessel_editor_session_factory",
            log_message="Invalid vessel editor configuration",
            invalid_message="Invalid vessel editor connection",
            conflict_message="Vessel editing requires a separate login",
            conflicts=(
                "database_url",
                "anon_database_url",
                "admin_database_url",
                "login_session_database_url",
                "user_admin_database_url",
                "feedback_reader_database_url",
            ),
        ),
        _RoleEngineSpec(
            setting="translation_editor_database_url",
            factory=create_translation_editor_engine,
            state_attr="translation_editor_session_factory",
            log_message="Invalid translation editor configuration",
            invalid_message="Invalid translation editor connection",
            conflict_message="Translation editing requires a separate login",
            conflicts=(
                "database_url",
                "anon_database_url",
                "admin_database_url",
                "translation_reader_database_url",
                "vessel_editor_database_url",
            ),
        ),
        _RoleEngineSpec(
            setting="vessel_import_database_url",
            factory=create_vessel_import_engine,
            state_attr="vessel_import_session_factory",
            log_message="Invalid vessel import configuration",
            invalid_message="Invalid vessel import connection",
            conflict_message="The vessel import requires a separate login",
            conflicts=(
                "database_url",
                "anon_database_url",
                "admin_database_url",
                "vessel_editor_database_url",
            ),
        ),
        _RoleEngineSpec(
            setting="operator_editor_database_url",
            factory=create_operator_editor_engine,
            state_attr="operator_editor_session_factory",
            log_message="Invalid operator editor configuration",
            invalid_message="Invalid operator editor connection",
            conflict_message="Operator editing requires a separate login",
            conflicts=(
                "database_url",
                "anon_database_url",
                "admin_database_url",
                "login_session_database_url",
                "user_admin_database_url",
                "vessel_editor_database_url",
                "translation_editor_database_url",
                "feedback_reader_database_url",
            ),
        ),
    )


def _setup_role_engine(
    app: FastAPI,
    settings: Settings,
    spec: _RoleEngineSpec,
    engines: list[AsyncEngine],
) -> None:
    raw_url = _url_text(getattr(settings, spec.setting))
    if raw_url is None:
        return
    try:
        url = make_url(raw_url)
        if url.drivername != "postgresql+asyncpg" or not url.username:
            raise ValueError(spec.invalid_message)
        for other_setting in spec.conflicts:
            other = _url_text(getattr(settings, other_setting))
            if other is not None and make_url(other).username == url.username:
                raise ValueError(spec.conflict_message)
        role_engine = spec.factory(raw_url)
        engines.append(role_engine)
        setattr(app.state, spec.state_attr, create_session_factory(role_engine))
    except (ValueError, ArgumentError):
        logger.error(spec.log_message)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """**Az app startup/shutdown** → **az engine és a session-gyár
    létrehozása és eldobása.**

    **A `shutdown`kor az `engine.dispose()`** → **a connectionök
    visszakerülnek a poolba → **a process tiszta kilép.**
    """
    engine = create_engine()
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    engines: list[AsyncEngine] = []
    app.state.argon2_slot = Argon2Slot()
    app.state.password_change = None
    app.state.anon_engine = None
    app.state.anon_session_factory = None
    app.state.admin_session_factory = None
    app.state.feedback_reader_session_factory = None
    app.state.translation_reader_session_factory = None
    app.state.feedback_review_session_factory = None
    app.state.user_admin_session_factory = None
    app.state.vessel_editor_session_factory = None
    app.state.translation_editor_session_factory = None
    app.state.operator_editor_session_factory = None
    app.state.vessel_import_session_factory = None
    try:
        settings = get_settings()
        try:
            anon_engine = create_anon_engine()
            app.state.anon_engine = anon_engine
            if anon_engine is not None:
                engines.append(anon_engine)
            app.state.anon_session_factory = (
                create_session_factory(anon_engine) if anon_engine is not None else None
            )
        except (ValueError, ArgumentError):
            logger.error("Invalid anonymous feedback configuration")
        try:
            admin_engine = create_admin_engine()
            if admin_engine is not None:
                engines.append(admin_engine)
            app.state.admin_session_factory = (
                create_session_factory(admin_engine) if admin_engine is not None else None
            )
        except (ValueError, ArgumentError):
            logger.error("Invalid editor authentication configuration")
        feedback_reader_engine = None
        try:
            reader_url = settings.feedback_reader_database_url
            feedback_reader_engine = (
                create_feedback_reader_engine(reader_url) if reader_url is not None else None
            )
            if feedback_reader_engine is not None:
                engines.append(feedback_reader_engine)
            app.state.feedback_reader_session_factory = (
                create_session_factory(feedback_reader_engine)
                if feedback_reader_engine is not None
                else None
            )
        except (ValueError, ArgumentError):
            logger.error("Invalid editor feedback reading configuration")
        app.state.feedback_attempts = {}
        app.state.feedback_rate_lock = asyncio.Lock()
        for spec in _role_engine_specs():
            _setup_role_engine(app, settings, spec, engines)
        change_url = settings.password_change_database_url
        if change_url is not None:
            try:
                url = make_url(change_url.get_secret_value())
                if url.drivername != "postgresql+asyncpg" or not url.username:
                    raise ValueError("Invalid password change connection")
                for other_setting in (
                    "database_url",
                    "anon_database_url",
                    "admin_database_url",
                    "login_session_database_url",
                    "login_limiter_database_url",
                    "feedback_reader_database_url",
                    "feedback_review_database_url",
                    "translation_reader_database_url",
                ):
                    other = _url_text(getattr(settings, other_setting))
                    if other is not None and make_url(other).username == url.username:
                        raise ValueError("Password change requires a separate login")
                if (
                    settings.login_limiter_database_url is None
                    or settings.login_limiter_secret is None
                ):
                    raise ValueError("Password change requires the login limiter")
                limiter_secret = settings.login_limiter_secret.get_secret_value().encode("utf-8")
                if len(limiter_secret) < 32:
                    raise ValueError("Invalid password change limiter secret")
                password_change_engine = create_password_change_engine(
                    change_url.get_secret_value()
                )
                engines.append(password_change_engine)
                password_change_limiter_engine = create_login_limiter_engine(
                    settings.login_limiter_database_url.get_secret_value()
                )
                engines.append(password_change_limiter_engine)
                app.state.password_change = PasswordChangeFlow(
                    create_session_factory(password_change_engine),
                    app.state.argon2_slot,
                    create_session_factory(password_change_limiter_engine),
                    limiter_secret,
                )
            except (ValueError, ArgumentError):
                logger.error("Invalid password change configuration")
        app.state.feedback_limiter_mode = settings.feedback_limiter_mode
        app.state.feedback_limiter_session_factory = None
        app.state.feedback_limiter_secret = None
        app.state.feedback_limiter_trusted_proxies = []
        try:
            configured = (
                settings.feedback_limiter_database_url is not None
                or settings.feedback_limiter_secret is not None
                or settings.feedback_limiter_trusted_proxy_cidrs is not None
            )
            if settings.feedback_limiter_mode == "local" and configured:
                raise ValueError("Shared limiter settings require explicit shared mode")
            if settings.feedback_limiter_mode not in ("local", "shared"):
                raise ValueError("Invalid feedback limiter mode")
            if settings.feedback_limiter_mode == "shared":
                if (
                    settings.feedback_limiter_database_url is None
                    or settings.feedback_limiter_secret is None
                    or settings.feedback_limiter_trusted_proxy_cidrs is None
                ):
                    raise ValueError("Incomplete shared limiter configuration")
                url = make_url(settings.feedback_limiter_database_url.get_secret_value())
                secret = settings.feedback_limiter_secret.get_secret_value().encode("utf-8")
                if url.drivername != "postgresql+asyncpg" or not url.username or len(secret) < 32:
                    raise ValueError("Invalid shared limiter configuration")
                for other_setting in (
                    "database_url",
                    "anon_database_url",
                    "admin_database_url",
                ):
                    other = _url_text(getattr(settings, other_setting))
                    if other is not None and make_url(other).username == url.username:
                        raise ValueError("Shared limiter requires a separate login")
                raw_proxies = settings.feedback_limiter_trusted_proxy_cidrs
                proxies = [] if raw_proxies == "" else raw_proxies.split(",")
                for proxy in proxies:
                    ipaddress.ip_network(proxy.strip(), strict=True)
                limiter_engine = create_feedback_limiter_engine(
                    settings.feedback_limiter_database_url.get_secret_value()
                )
                engines.append(limiter_engine)
                app.state.feedback_limiter_session_factory = create_session_factory(limiter_engine)
                app.state.feedback_limiter_secret = secret
                app.state.feedback_limiter_trusted_proxies = [proxy.strip() for proxy in proxies]
        except (ValueError, ArgumentError):
            app.state.feedback_limiter_mode = "invalid"
            logger.error("Invalid shared feedback limiter configuration")
        async with login_runtime(app, settings):
            yield
    finally:
        for extra_engine in reversed(engines):
            await extra_engine.dispose()
        await engine.dispose()


def create_app() -> FastAPI:
    """A FastAPI alkalmazás (a `03` §3 szerint)."""
    settings = get_settings()
    if (
        settings.admin_database_url is not None
        or settings.feedback_reader_database_url is not None
        or settings.translation_reader_database_url is not None
        or settings.password_change_database_url is not None
        or settings.user_admin_database_url is not None
        or settings.vessel_editor_database_url is not None
        or settings.translation_editor_database_url is not None
        or settings.operator_editor_database_url is not None
        or settings.vessel_import_database_url is not None
    ) and "*" in settings.cors_origins:
        raise RuntimeError("Editor authentication requires explicit CORS origins")

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=("A Duna és a Balaton hajókövető API-ja (a 03 – API-specifikáció)."),
        lifespan=lifespan,
    )

    @app.exception_handler(Exception)
    async def report_unexpected_error(request: Request, error: Exception) -> Response:
        if request.url.path == "/api/admin/v1/login":
            logger.error("Unhandled editor login error")
        else:
            logger.error("Unhandled API error", exc_info=error)
        headers: dict[str, str] = {}
        vary: list[str] = []
        if _is_editor_path(request.url.path):
            headers["Cache-Control"] = "no-store"
            vary.append("Cookie")
        elif _is_article_path(request.url.path):
            headers["Cache-Control"] = "no-store"
        cors = _cors_error_headers(settings, request)
        if "Vary" in cors:
            vary.append(cors.pop("Vary"))
        headers.update(cors)
        if vary:
            headers["Vary"] = ", ".join(vary)
        return _problem_response(
            request,
            status_code=500,
            title="Internal Server Error",
            detail="Internal Server Error",
            headers=headers,
        )

    @app.middleware("http")
    async def apply_request_policies(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.method == "POST" and request.url.path == "/api/v1/feedback":
            try:
                retry_after = await feedback_retry_after(request)
            except FeedbackLimiterUnavailableError:
                return JSONResponse(
                    status_code=503,
                    media_type="application/problem+json",
                    content={
                        "type": "about:blank",
                        "title": "Service Unavailable",
                        "status": 503,
                        "detail": "Feedback limiter unavailable",
                        "instance": request.url.path,
                    },
                )
            if retry_after is not None:
                return JSONResponse(
                    status_code=429,
                    media_type="application/problem+json",
                    content={
                        "type": "about:blank",
                        "title": "Too Many Requests",
                        "status": 429,
                        "detail": "Feedback limit exceeded",
                        "instance": request.url.path,
                    },
                    headers={"Retry-After": str(retry_after)},
                )
        response = await call_next(request)
        if _is_article_path(request.url.path):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Keep CORS outside request policies so browser clients can read rate-limit responses.
    app.add_middleware(FeedbackBodyLimitMiddleware, limit=FEEDBACK_MAX_BODY_BYTES)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def prevent_editor_caching(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        if _is_editor_path(request.url.path):
            response.headers["Cache-Control"] = "no-store"
            response.headers.add_vary_header("Cookie")
        return response

    @app.get(
        "/health",
        tags=["meta"],
        response_model=HealthStatus,
        responses={503: {"model": HealthStatus, "description": "Database unavailable"}},
    )
    def health() -> HealthStatus | JSONResponse:
        """A DB elérhetőségének ellenőrzése (a 09 §4.1 monitoring)."""
        result = healthcheck()
        if result["status"] != "ok":
            return JSONResponse(status_code=503, content=result)
        return HealthStatus(**result)

    # **a `/api/v1/` routerek** (a 03 §3.1, §3.2)
    app.include_router(vessel_router, prefix="/api/v1")
    app.include_router(search_router, prefix="/api/v1")
    app.include_router(content_router, prefix="/api/v1")
    app.include_router(articles_router, prefix="/api/v1")
    app.include_router(article_lookup_router, prefix="/api/v1")
    app.include_router(feedback_router, prefix="/api/v1")
    app.include_router(reference_router, prefix="/api/v1")
    app.include_router(editor_auth_router, prefix="/api/admin/v1")
    app.include_router(editor_feedback_router, prefix="/api/admin/v1")
    app.include_router(editor_translations_router, prefix="/api/admin/v1")
    app.include_router(editor_operators_router, prefix="/api/admin/v1")
    app.include_router(editor_users_router, prefix="/api/admin/v1")
    app.include_router(editor_vessels_router, prefix="/api/admin/v1")
    app.include_router(editor_conflicts_router, prefix="/api/admin/v1")
    app.include_router(editor_claims_router, prefix="/api/admin/v1")
    app.include_router(editor_import_router, prefix="/api/admin/v1")

    return app


app = create_app()
