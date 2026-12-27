"""Az async DB-session (a SQLAlchemy 2.0 async, a 01 §3.2).

**Az engine a `duna.config`-ból jön** (a `DATABASE_URL`) → **a
`pgserver`/a CI service és a production ugyanaz a kód.**

**AZ ENGINE A FASTAPI LIFESPAN-BAN LÉTEZIK** (a `app.state`-ben) →
**nem globális `lru_cache`-ben.** **A `pool` az event loophoz kötődik**
→ **a `TestClient` saját loopot futtat** → **a globális engine a
teszt végén a LEZÁRT looptól felszabadítja a connectionöket** →
**a `RuntimeError: Event loop is closed`.**

**A `lifespan` a helyes megoldás:** az engine a szerver indításakor
jön létre (az első loopon) → **a `shutdown`kor eldobódik** (a
saját loopon) → **nincs leak, nincs cross-loop hiba.**
"""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncGenerator
from typing import Literal

import sqlalchemy as sa
from fastapi import Request
from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from duna.config import get_settings


def create_engine() -> AsyncEngine:
    """Egy új async engine (a `DATABASE_URL`-ből).

    **A `pool_pre_ping`:** a `pg_cron`/a deploy után a kapcsolat
    lehet megszakadt → **a ping minden kérés előtt ellenőrzi.**
    """
    settings = get_settings()
    return create_async_engine(
        settings.database_url,
        echo=False,
        pool_pre_ping=True,
    )


def create_anon_engine() -> AsyncEngine | None:
    """Create the narrowly privileged connection used for public feedback writes."""
    database_url = get_settings().anon_database_url
    if database_url is None:
        return None
    return create_async_engine(database_url, echo=False, pool_pre_ping=True)


def create_admin_engine() -> AsyncEngine | None:
    """Create the separately configured connection for editor sessions."""
    database_url = get_settings().admin_database_url
    if database_url is None:
        return None
    return _create_private_role_engine(database_url, "vt_session_reader")


def create_login_session_engine(database_url: str) -> AsyncEngine:
    """Create a separate, restricted connection for verified-session issuance."""
    return _create_private_role_engine(database_url, "vt_login_session")


def create_login_limiter_engine(database_url: str) -> AsyncEngine:
    """Create the separate connection for mandatory shared login reservations."""
    return _create_private_role_engine(database_url, "vt_login_limiter")


def create_password_change_engine(database_url: str) -> AsyncEngine:
    """Create a separate, restricted connection for local password changes."""
    return _create_private_role_engine(database_url, "vt_password_change")


def create_user_admin_engine(database_url: str) -> AsyncEngine:
    """Create a separate, restricted connection for account administration."""
    return _create_private_role_engine(database_url, "vt_user_admin")


def create_vessel_editor_engine(database_url: str) -> AsyncEngine:
    """Create a separate, restricted connection for the editor vessel writes."""
    return _create_private_role_engine(database_url, "vt_vessel_editor")


def create_translation_editor_engine(database_url: str) -> AsyncEngine:
    """Create a separate, restricted connection for the translation writes."""
    return _create_private_role_engine(database_url, "vt_translation_editor")


def create_operator_editor_engine(database_url: str) -> AsyncEngine:
    """Create a separate, restricted connection for the operator maintenance."""
    return _create_private_role_engine(database_url, "vt_operator_editor")


def create_vessel_import_engine(database_url: str) -> AsyncEngine:
    """Create a separate, restricted connection for the vessel CSV import."""
    return _create_private_role_engine(database_url, "vt_vessel_import")


def create_feedback_limiter_engine(database_url: str) -> AsyncEngine:
    """Create a restricted connection for shared feedback attempt reservations."""
    return _create_private_role_engine(database_url, "vt_feedback_limiter")


def create_feedback_reader_engine(database_url: str) -> AsyncEngine:
    """Create a restricted connection for editor feedback reads."""
    return _create_private_role_engine(database_url, "vt_feedback_reader")


def create_feedback_review_engine(database_url: str) -> AsyncEngine:
    """Create a restricted connection for atomic feedback decisions."""
    return _create_private_role_engine(database_url, "vt_feedback_review_caller")


def create_translation_reader_engine(database_url: str) -> AsyncEngine:
    """Create a restricted connection for translation gap metadata."""
    return _create_private_role_engine(database_url, "vt_translation_gap_reader")


def _create_private_role_engine(
    database_url: str,
    role: Literal[
        "vt_login_session",
        "vt_login_limiter",
        "vt_password_change",
        "vt_user_admin",
        "vt_vessel_editor",
        "vt_translation_editor",
        "vt_operator_editor",
        "vt_vessel_import",
        "vt_feedback_limiter",
        "vt_feedback_reader",
        "vt_feedback_review_caller",
        "vt_session_reader",
        "vt_translation_gap_reader",
    ],
) -> AsyncEngine:
    role_statement = {
        "vt_login_session": "SET LOCAL ROLE vt_login_session",
        "vt_login_limiter": "SET LOCAL ROLE vt_login_limiter",
        "vt_password_change": "SET LOCAL ROLE vt_password_change",
        "vt_user_admin": "SET LOCAL ROLE vt_user_admin",
        "vt_vessel_editor": "SET LOCAL ROLE vt_vessel_editor",
        "vt_translation_editor": "SET LOCAL ROLE vt_translation_editor",
        "vt_operator_editor": "SET LOCAL ROLE vt_operator_editor",
        "vt_vessel_import": "SET LOCAL ROLE vt_vessel_import",
        "vt_feedback_limiter": "SET LOCAL ROLE vt_feedback_limiter",
        "vt_feedback_reader": "SET LOCAL ROLE vt_feedback_reader",
        "vt_feedback_review_caller": "SET LOCAL ROLE vt_feedback_review_caller",
        "vt_session_reader": "SET LOCAL ROLE vt_session_reader",
        "vt_translation_gap_reader": "SET LOCAL ROLE vt_translation_gap_reader",
    }[role]
    if role in ("vt_login_session", "vt_login_limiter"):
        engine = create_async_engine(
            database_url,
            echo=False,
            hide_parameters=True,
            pool_pre_ping=True,
            pool_size=2,
            max_overflow=0,
            pool_timeout=2,
            connect_args={"timeout": 5, "command_timeout": 5},
        )
    else:
        engine = create_async_engine(
            database_url, echo=False, hide_parameters=True, pool_pre_ping=True
        )

    @event.listens_for(engine.sync_engine, "begin")
    def set_private_role(conn: Connection) -> None:
        conn.exec_driver_sql(role_statement)
        if role in ("vt_login_session", "vt_login_limiter"):
            conn.exec_driver_sql("SET LOCAL lock_timeout = '2s'")
            conn.exec_driver_sql("SET LOCAL statement_timeout = '5s'")

    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """A session-gyár (a `AsyncSession`-höz)."""
    return async_sessionmaker(engine, expire_on_commit=False)


def require_private_parameters(factory: async_sessionmaker[AsyncSession]) -> None:
    """Reject engines that could expose sensitive parameters through SQL logs."""
    engine = factory.kw.get("bind")
    if (
        not isinstance(engine, AsyncEngine)
        or not engine.sync_engine.hide_parameters
        or engine.echo
        or engine.sync_engine.logger.isEnabledFor(logging.DEBUG)
    ):
        raise ValueError(
            "Private operations require hidden parameters and no echo or SQL DEBUG logging"
        )


async def set_audit_actor(session: AsyncSession, *, actor_id: int) -> None:
    """A trigger szintu audit aktora (a `app.user_id` beallitasa).

    **A `audit_row_change` trigger** (a `02` §5.6) a
    `current_setting('app.user_id', true)` erteket olvassa ->
    **a tranzakcio elejen be kell allitani a valos felhasznalo
    id-jet** -> **kulonben a `system` aktorhoz esik a nyom** (a
    trigger a biztonsagi halot erre esik vissza).

    **A `set_config(..., true)` a tranzakciohoz kotes** -> **a
    tranzakcio vegevel elvanosz** -> **a masik tranzakcio nem orokli
    es hamis aktort** (a `02` §5.6: "a NULL nem fordulhat elo").
    """
    if actor_id <= 0:
        raise ValueError("An actor is required")
    await session.execute(
        text("SELECT pg_catalog.set_config('app.user_id', :actor_id, true)"),
        {"actor_id": str(actor_id)},
    )


async def require_restricted_system_functions(session: AsyncSession) -> None:
    """Reject access to system functions whose initial ACL excluded PUBLIC."""
    unsafe = await session.scalar(
        text("""
            SELECT EXISTS (
                SELECT 1
                FROM pg_catalog.pg_proc p
                JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
                JOIN pg_catalog.pg_init_privs i
                  ON i.classoid = 'pg_catalog.pg_proc'::pg_catalog.regclass
                 AND i.objoid = p.oid AND i.objsubid = 0 AND i.privtype = 'i'
                WHERE n.nspname = 'pg_catalog'
                  AND NOT EXISTS (
                      SELECT 1 FROM pg_catalog.aclexplode(i.initprivs) a
                      WHERE a.grantee = 0 AND a.privilege_type = 'EXECUTE'
                  )
                  AND (pg_catalog.has_function_privilege(session_user, p.oid, 'EXECUTE')
                    OR pg_catalog.has_function_privilege(current_user, p.oid, 'EXECUTE'))
            )
        """)
    )
    if unsafe is not False:
        raise ValueError("Access to restricted system functions is not permitted")


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """**A FastAPI függőség** → egy session per kérés.

    **A session-gyár az `app.state`-ben van** (a lifespan hozza létre)
    → **a `finally` lezárja** → **a connection visszaadja a poolnak.**
    """
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with factory() as session:
        yield session


async def get_anon_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield the separate anonymous-role session, or report disabled feedback explicitly."""
    from fastapi import HTTPException

    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "anon_session_factory", None
    )
    if factory is None:
        raise HTTPException(
            status_code=503,
            detail="Feedback submissions are not configured",
        )
    async with factory() as session:
        await session.execute(text("SET LOCAL ROLE anon"))
        yield session


async def get_admin_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield a session restricted to the read-only session verification role."""
    from fastapi import HTTPException

    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "admin_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Editor authentication is not configured")
    try:
        require_private_parameters(factory)
    except ValueError:
        logging.getLogger(__name__).error("Unsafe editor authentication logging configuration")
        raise HTTPException(status_code=503, detail="Editor authentication unavailable") from None
    async with factory() as session:
        yield session


async def get_feedback_reader_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield a separate feedback-only read session."""
    from fastapi import HTTPException

    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "feedback_reader_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Editor feedback reading is not configured")
    try:
        require_private_parameters(factory)
    except ValueError:
        # **A KONFIGURACIOS HIBA NEM 500** -> **a `get_admin_session`
        # mintaja** -> **503 "not configured"** (a keszoleget egy
        # konfiguracio hiba nem szolgaltatas hiba).
        logging.getLogger(__name__).error("Unsafe editor feedback logging configuration")
        raise HTTPException(status_code=503, detail="Editor feedback reading unavailable") from None
    async with factory() as session:
        yield session


HEALTH_TIMEOUT_SECONDS = 2
_health_engine: sa.Engine | None = None
_health_engine_url: str | None = None
_health_engine_lock = threading.Lock()


def _health_engine_for(url: str) -> sa.Engine:
    """Return the single health-check engine for the current database URL.

    A `NullPool` keeps no idle connections; each ping opens one with a bounded
    connect timeout and statement timeout, so a hanging database cannot hold
    the health endpoint open indefinitely.
    """
    global _health_engine, _health_engine_url
    with _health_engine_lock:
        if _health_engine is None or _health_engine_url != url:
            if _health_engine is not None:
                _health_engine.dispose()
            _health_engine = sa.create_engine(
                url,
                poolclass=sa.pool.NullPool,
                connect_args={
                    "connect_timeout": HEALTH_TIMEOUT_SECONDS,
                    "options": f"-c statement_timeout={HEALTH_TIMEOUT_SECONDS * 1000}",
                },
            )
            _health_engine_url = url
        return _health_engine


def healthcheck() -> dict[str, str]:
    """A DB elérhetőségének ellenőrzése (a `/health` végpont).

    **SZINKRON** (a `psycopg`-vel) → **a `pgserver`/a CI service és a
    production ugyanaz** → **nem kell async-et használni egy egysoros
    pinghez.** A hiba nem 500: `unavailable` állapotot ad, amit a végpont
    503-cal és JSON-törzzsel fordít le.
    """
    try:
        engine = _health_engine_for(get_settings().sync_database_url)
        with engine.connect() as conn:
            conn.execute(sa.text("SELECT 1"))
    except Exception:
        logging.getLogger(__name__).warning("Database health check failed")
        return {"status": "unavailable", "database": "unavailable"}
    return {"status": "ok", "database": "ok"}
