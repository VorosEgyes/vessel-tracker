"""Opt-in local login; no public database connection or local quota fallback.

The ASGI client must be the socket peer (uvicorn --no-proxy-headers).
Proxy/driver logging and the worker count still require deployment review.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from argon2 import extract_parameters
from argon2.exceptions import Argon2Error
from argon2.profiles import RFC_9106_LOW_MEMORY
from asyncpg import InterfaceError, PostgresError  # type: ignore[import-untyped]
from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.requests import ClientDisconnect

from duna.config import Settings
from duna.db.session import (
    create_login_limiter_engine,
    create_login_session_engine,
    create_session_factory,
    require_private_parameters,
    require_restricted_system_functions,
)
from duna.services.argon2_slot import Argon2Slot
from duna.services.client_ip import login_client_ip
from duna.services.credentials import normalize_local_email, read_local_credential
from duna.services.login_limit import reserve_login_attempt
from duna.services.login_session import issue_verified_session
from duna.services.passwords import hash_password, verify_password

logger = logging.getLogger(__name__)
SESSION_LIFETIME = timedelta(hours=8)
MAX_LOGIN_BODY_BYTES = 8192


class _LoginDataError(RuntimeError):
    """The existing credential/limiter service rejected its database state."""


def _unavailable() -> HTTPException:
    return HTTPException(503, "Editor login unavailable", headers={"Cache-Control": "no-store"})


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate login fields")
        result[key] = value
    return result


async def require_login_connection(factory: async_sessionmaker[AsyncSession], role: str) -> None:
    """Check the actual LOGIN and NOLOGIN roles, not just URL spelling."""
    require_private_parameters(factory)
    if factory.kw["bind"].sync_engine.logger.isEnabledFor(logging.INFO):
        raise ValueError("Login SQL logging is enabled")
    async with factory() as session:
        restricted = await session.scalar(
            text("""
                SELECT current_user = :role
                  AND login.rolcanlogin AND NOT (
                    login.rolsuper OR login.rolcreatedb OR login.rolcreaterole
                    OR login.rolreplication OR login.rolbypassrls OR login.rolinherit)
                  AND NOT (
                    target.rolcanlogin OR target.rolsuper OR target.rolcreatedb
                    OR target.rolcreaterole OR target.rolreplication
                    OR target.rolbypassrls OR target.rolinherit)
                  AND EXISTS (
                    SELECT 1 FROM pg_catalog.pg_auth_members m
                    WHERE m.member = login.oid AND m.roleid = target.oid
                      AND NOT m.admin_option AND m.set_option)
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_auth_members m
                    WHERE (m.member = login.oid AND m.roleid <> target.oid)
                       OR m.member = target.oid)
                  AND NOT pg_catalog.has_database_privilege(
                    login.oid, current_database(), 'CREATE')
                  AND NOT pg_catalog.has_database_privilege(
                    target.oid, current_database(), 'CREATE')
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_namespace n
                    WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                      AND (pg_catalog.has_schema_privilege(login.oid, n.oid, 'CREATE')
                        OR pg_catalog.has_schema_privilege(target.oid, n.oid, 'CREATE')))
                  AND NOT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_proc p
                    JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
                    WHERE p.prosecdef AND left(n.nspname, 3) <> 'pg_'
                      AND n.nspname <> 'information_schema'
                      AND ((pg_catalog.has_schema_privilege(login.oid, n.oid, 'USAGE')
                        AND pg_catalog.has_function_privilege(login.oid, p.oid, 'EXECUTE'))
                        OR (pg_catalog.has_schema_privilege(target.oid, n.oid, 'USAGE')
                        AND pg_catalog.has_function_privilege(target.oid, p.oid, 'EXECUTE'))))
                FROM pg_catalog.pg_roles login
                JOIN pg_catalog.pg_roles target ON target.rolname = :role
                WHERE login.rolname = session_user
            """),
            {"role": role},
        )
        if restricted is not True:
            raise ValueError("Login database identity is not restricted")
        excessive = await session.scalar(
            text("""
                WITH identities AS (
                    SELECT oid, rolname = :role AS target FROM pg_catalog.pg_roles
                    WHERE rolname IN (session_user, :role)
                ), relations AS (
                    SELECT c.oid, c.relkind, n.nspname, c.relname
                    FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                    WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                )
                SELECT EXISTS (
                    SELECT 1 FROM identities i, relations c,
                      unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE',
                                   'REFERENCES','TRIGGER']) privilege
                    WHERE c.relkind IN ('r','p','v','m','f')
                      AND pg_catalog.has_table_privilege(i.oid, c.oid, privilege)
                      AND NOT (i.target AND :role = 'vt_login_limiter'
                        AND c.nspname = 'public' AND c.relname = 'login_attempt_limit'
                        AND privilege IN ('SELECT','INSERT','UPDATE','DELETE'))
                ) OR EXISTS (
                    SELECT 1 FROM identities i, relations c,
                      pg_catalog.pg_attribute a,
                      unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) privilege
                    WHERE c.relkind IN ('r','p','v','m','f')
                      AND a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                      AND pg_catalog.has_column_privilege(i.oid, c.oid, a.attnum, privilege)
                      AND NOT (i.target AND c.nspname = 'public' AND (
                        (:role = 'vt_login_limiter' AND c.relname = 'login_attempt_limit'
                          AND privilege IN ('SELECT','INSERT','UPDATE'))
                        OR (:role = 'vt_session_reader' AND c.relname = 'app_user'
                          AND privilege = 'SELECT'
                          AND a.attname IN ('id','role','locale','status','session_token_hash',
                                            'session_expires_at','password_change_required'))
                        OR (:role = 'vt_login_session' AND (
                          (c.relname = 'app_user' AND privilege = 'SELECT'
                            AND a.attname IN ('id','email','auth_provider','status','role',
                                              'password_hash','auth_revision'))
                          OR (c.relname = 'app_user' AND privilege = 'UPDATE'
                            AND a.attname IN ('session_token_hash','session_expires_at',
                                              'last_login_at'))
                          OR (c.relname = 'audit_log' AND privilege = 'INSERT'
                            AND a.attname IN ('actor_id','action','entity_type','entity_id',
                                              'after'))))))
                ) OR EXISTS (
                    SELECT 1 FROM identities i, relations c
                    WHERE c.relkind = 'S'
                      AND pg_catalog.has_sequence_privilege(i.oid, c.oid, 'USAGE,SELECT,UPDATE')
                ) OR EXISTS (
                    SELECT 1 FROM identities i, pg_catalog.pg_shdepend d
                    WHERE d.refclassid = 'pg_catalog.pg_authid'::pg_catalog.regclass
                      AND d.refobjid = i.oid AND d.deptype IN ('a','o')
                      AND (d.deptype = 'o' OR d.classid NOT IN (
                        'pg_catalog.pg_database'::pg_catalog.regclass,
                        'pg_catalog.pg_class'::pg_catalog.regclass,
                        'pg_catalog.pg_namespace'::pg_catalog.regclass,
                        'pg_catalog.pg_proc'::pg_catalog.regclass))
                ) OR EXISTS (
                    SELECT 1 FROM identities i, pg_catalog.pg_default_acl d,
                      LATERAL pg_catalog.aclexplode(d.defaclacl) a
                    WHERE a.grantee IN (0, i.oid)
                      AND (d.defaclobjtype IN ('r','S')
                        OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
                ) OR EXISTS (
                    SELECT 1 FROM identities i, pg_catalog.pg_class c,
                      LATERAL pg_catalog.aclexplode(c.relacl) a
                    WHERE a.grantee = i.oid AND a.is_grantable
                ) OR EXISTS (
                    SELECT 1 FROM identities i, pg_catalog.pg_attribute c,
                      LATERAL pg_catalog.aclexplode(c.attacl) a
                    WHERE a.grantee = i.oid AND a.is_grantable
                ) OR EXISTS (
                    SELECT 1 FROM identities i, pg_catalog.pg_namespace n,
                      LATERAL pg_catalog.aclexplode(n.nspacl) a
                    WHERE a.grantee = i.oid AND a.is_grantable
                ) OR EXISTS (
                    SELECT 1 FROM identities i, pg_catalog.pg_proc p,
                      LATERAL pg_catalog.aclexplode(p.proacl) a
                    WHERE a.grantee = i.oid
                )
            """),
            {"role": role},
        )
        if excessive is not False:
            raise ValueError("Excessive login database privileges")
        await require_restricted_system_functions(session)
        # Bind logging and server error DETAIL can disclose credential/session values.
        safe_logging = await session.scalar(
            text("""
                SELECT current_setting('log_statement') = 'none'
                  AND current_setting('log_duration') = 'off'
                  AND current_setting('log_min_duration_statement') = '-1'
                  AND current_setting('log_min_duration_sample') = '-1'
                  AND current_setting('log_parameter_max_length_on_error') = '0'
                  AND current_setting('log_error_verbosity') = 'terse'
            """)
        )
        if safe_logging is not True:
            raise ValueError("Unsafe PostgreSQL login logging")


@asynccontextmanager
async def login_runtime(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Keep partial/invalid configuration disabled; dispose all private pools."""
    state = app.state
    state.editor_login = None
    slot = getattr(state, "argon2_slot", None)
    if not isinstance(slot, Argon2Slot):
        slot = Argon2Slot()
        state.argon2_slot = slot
    engines: list[AsyncEngine] = []
    try:
        if settings.login_enabled:
            if (
                settings.login_session_database_url is None
                or settings.login_limiter_database_url is None
                or settings.login_limiter_secret is None
                or settings.login_trusted_proxy_cidrs is None
                or not settings.login_origins
                or "*" in settings.cors_origins
                or any(not origin.startswith("https://") for origin in settings.login_origins)
                or settings.admin_database_url is None
                or getattr(state, "admin_session_factory", None) is None
            ):
                raise ValueError("Incomplete login configuration")
            urls = [
                make_url(settings.login_session_database_url.get_secret_value()),
                make_url(settings.login_limiter_database_url.get_secret_value()),
            ]
            if any(url.drivername != "postgresql+asyncpg" or not url.username for url in urls):
                raise ValueError("Invalid login connections")
            if urls[0].username == urls[1].username:
                raise ValueError("Login requires separate database identities")
            for other in (
                settings.database_url,
                settings.anon_database_url,
                settings.admin_database_url,
                settings.feedback_reader_database_url,
                settings.feedback_review_database_url,
                settings.translation_reader_database_url,
                settings.feedback_limiter_database_url,
            ):
                if other is not None:
                    raw = other if isinstance(other, str) else other.get_secret_value()
                    if make_url(raw).username in {url.username for url in urls}:
                        raise ValueError("Login connections must be dedicated")
            if (urls[0].host, urls[0].port, urls[0].database, urls[0].query) != (
                urls[1].host,
                urls[1].port,
                urls[1].database,
                urls[1].query,
            ):
                raise ValueError("Login connections must address the same database")
            reader_url = make_url(settings.admin_database_url)
            if reader_url.drivername != "postgresql+asyncpg" or (
                reader_url.host,
                reader_url.port,
                reader_url.database,
                reader_url.query,
            ) != (urls[0].host, urls[0].port, urls[0].database, urls[0].query):
                raise ValueError("Login and session verification require the same database")
            secret = settings.login_limiter_secret.get_secret_value().encode("utf-8")
            if len(secret) < 32:
                raise ValueError("Invalid login limiter secret")
            proxies = (
                []
                if settings.login_trusted_proxy_cidrs == ""
                else [value.strip() for value in settings.login_trusted_proxy_cidrs.split(",")]
            )
            for proxy in proxies:
                ipaddress.ip_network(proxy, strict=True)
            engines.append(
                create_login_session_engine(settings.login_session_database_url.get_secret_value())
            )
            engines.append(
                create_login_limiter_engine(settings.login_limiter_database_url.get_secret_value())
            )
            state.editor_login = LoginFlow(
                create_session_factory(engines[0]),
                create_session_factory(engines[1]),
                secret,
                proxies,
                await asyncio.to_thread(hash_password, secrets.token_urlsafe(32)),
                state.admin_session_factory,
                slot,
            )
    except (ValueError, Argon2Error, SQLAlchemyError, OSError):
        logger.error("Invalid editor login configuration")
        state.editor_login = None
    try:
        yield
    finally:
        state.editor_login = None
        for engine in engines:
            await engine.dispose()


class LoginFlow:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        limiter: async_sessionmaker[AsyncSession],
        secret: bytes,
        proxies: list[str],
        dummy_hash: str,
        reader: async_sessionmaker[AsyncSession],
        slot: Argon2Slot | None = None,
    ) -> None:
        self.sessions = sessions
        self.limiter = limiter
        self.secret = secret
        self.proxies = proxies
        self.dummy_hash = dummy_hash
        self.reader = reader
        self.slot = slot if slot is not None else Argon2Slot()

    @property
    def busy(self) -> bool:
        """The shared per-worker Argon2 slot is taken."""
        return self.slot.busy

    def _release_verification(self, _job: asyncio.Task[bool]) -> None:
        if not _job.cancelled():
            _job.exception()
        self.slot.release()

    async def authenticate(self, request: Request) -> str:
        """Reserve before lookup, then run at most one bounded Argon2 job per worker.

        Known operational failures return 503; programming errors reach the
        application's existing secret-safe ASGI 500 handler.
        """
        try:
            if request.client is None:
                raise ValueError("Missing socket peer")
            forwarded = request.headers.getlist("x-forwarded-for")
            address = login_client_ip(request.client.host, forwarded, self.proxies)
            if forwarded and address == login_client_ip(request.client.host, [], []):
                raise ValueError("Forwarded addresses require a trusted socket peer")
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_LOGIN_BODY_BYTES:
                    raise HTTPException(413, "Login request too large")
                body.extend(chunk)
            payload = None
            try:
                if request.headers.get("content-type", "").split(";")[0] != "application/json":
                    raise ValueError("Unsupported login media type")
                payload = json.loads(body, object_pairs_hook=_unique_object)
                if (
                    not isinstance(payload, dict)
                    or set(payload) != {"email", "password"}
                    or not isinstance(payload["email"], str)
                    or not isinstance(payload["password"], str)
                    or len(payload["password"].encode("utf-8")) > 1024
                ):
                    raise ValueError("Invalid login payload")
                email = normalize_local_email(payload["email"])
            except (ValueError, TypeError, RecursionError):
                email = "invalid-login-payload"
                payload = None
            await require_login_connection(self.limiter, "vt_login_limiter")
            try:
                retry = await reserve_login_attempt(
                    self.limiter, secret=self.secret, address=address, account=email
                )
            except RuntimeError:
                # The limiter reports capacity or an unavailable bucket count this way.
                raise _LoginDataError from None
            if retry is not None:
                raise HTTPException(
                    429, "Login limit exceeded", headers={"Retry-After": str(retry)}
                )
            if payload is None:
                raise HTTPException(422, "Invalid login request")
            await require_login_connection(self.reader, "vt_session_reader")
            await require_login_connection(self.sessions, "vt_login_session")
            if not self.slot.acquire():
                raise _unavailable()
            job: asyncio.Task[bool] | None = None
            try:
                try:
                    credential = await read_local_credential(self.sessions, email)
                except RuntimeError:
                    # The credential reader reports invalid stored hash/revision state.
                    raise _LoginDataError from None
                password_hash = credential.password_hash if credential else self.dummy_hash
                if extract_parameters(password_hash) != RFC_9106_LOW_MEMORY:
                    raise ValueError("Unsupported login password profile")
                job = asyncio.create_task(
                    asyncio.to_thread(verify_password, payload["password"], password_hash)
                )
                verified = await asyncio.shield(job)
                if credential is None or not verified:
                    raise HTTPException(401, "Invalid login credentials")
                token = await issue_verified_session(
                    self.sessions,
                    user_id=credential.user_id,
                    verified_password_hash=credential.password_hash,
                    verified_auth_revision=credential.auth_revision,
                    lifetime=SESSION_LIFETIME,
                )
                if token is None:
                    raise HTTPException(401, "Invalid login credentials")
                return token
            finally:
                # Native Argon2 cannot be cancelled; keep its slot until it really finishes.
                if job is not None and not job.done():
                    job.add_done_callback(self._release_verification)
                else:
                    self.slot.release()
        except HTTPException:
            raise
        except (
            ValueError,
            Argon2Error,
            SQLAlchemyError,
            PostgresError,
            InterfaceError,
            OSError,
            ClientDisconnect,
            _LoginDataError,
        ):
            logger.warning("Editor login unavailable")
            raise _unavailable() from None
