"""Shared sliding-window feedback attempt reservations."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import math
from datetime import datetime, timedelta

from sqlalchemy import Column, DateTime, MetaData, Table, Text, delete, func, select, text
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.role_guard import (
    relation_privilege_guard_sql,
    restricted_role_pair_sql,
    role_dependency_guard_sql,
)
from duna.db.session import require_private_parameters, require_restricted_system_functions

WINDOW = timedelta(hours=1)
MAX_ATTEMPTS = 5
MAX_CLIENTS = 10_000
_ADVISORY_LOCK_NAMESPACE = 1_448_375_629
_buckets = Table(
    "feedback_attempt_limit",
    MetaData(),
    Column("key_hash", Text),
    Column("attempts", ARRAY(DateTime(timezone=True))),
    Column("expires_at", DateTime(timezone=True)),
    schema="public",
)


class FeedbackLimitCapacityError(RuntimeError):
    """The shared limiter cannot safely track another client."""


def _client_key(secret: bytes, address: str) -> str:
    if len(secret) < 32:
        raise ValueError("The feedback rate-limit secret must be at least 32 bytes")
    if "%" in address:
        raise ValueError("Scoped IP addresses are not supported")
    client = ipaddress.ip_address(address)
    if isinstance(client, ipaddress.IPv6Address) and client.ipv4_mapped is not None:
        client = client.ipv4_mapped
    return hmac.new(secret, b"feedback-ip\0" + client.packed, hashlib.sha256).hexdigest()


async def reserve_feedback_attempt(
    factory: async_sessionmaker[AsyncSession],
    *,
    secret: bytes,
    address: str,
    require_restricted_login: bool = False,
) -> int | None:
    """Commit a reservation, or return the seconds until the oldest attempt expires."""
    key = _client_key(secret, address)
    require_private_parameters(factory)
    async with factory() as session, session.begin():
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
        await session.execute(text("SET LOCAL search_path = pg_catalog, public"))
        if require_restricted_login:
            restricted = await session.scalar(
                text(f"""
                    SELECT current_user = 'vt_feedback_limiter'
                      AND {restricted_role_pair_sql()}
                      AND {
                    relation_privilege_guard_sql(allowed_tables=("public.feedback_attempt_limit",))
                }
                      AND {role_dependency_guard_sql()}
                    FROM pg_catalog.pg_roles login
                    JOIN pg_catalog.pg_roles caller ON caller.rolname = 'vt_feedback_limiter'
                    WHERE login.rolname = session_user
                """)
            )
            if restricted is not True:
                raise ValueError("Shared feedback limiter login is not restricted")
            await require_restricted_system_functions(session)
        await session.execute(text("SET LOCAL lock_timeout = '2s'"))
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, 1)"),
            {"namespace": _ADVISORY_LOCK_NAMESPACE},
        )
        now = await session.scalar(text("SELECT clock_timestamp()"))
        if not isinstance(now, datetime):
            raise RuntimeError("The database clock is unavailable")
        await session.execute(delete(_buckets).where(_buckets.c.expires_at <= now))
        existing = await session.scalar(
            select(_buckets.c.attempts).where(_buckets.c.key_hash == key)
        )
        attempts: list[datetime] = sorted(
            attempt for attempt in (existing or []) if attempt > now - WINDOW
        )
        if len(attempts) >= MAX_ATTEMPTS:
            return max(1, math.ceil((attempts[0] + WINDOW - now).total_seconds()))
        if existing is None:
            count = await session.scalar(select(func.count()).select_from(_buckets))
            if count is None:
                raise RuntimeError("The feedback attempt count is unavailable")
            if count >= MAX_CLIENTS:
                raise FeedbackLimitCapacityError("The shared feedback attempt limiter is full")
        attempts.append(now)
        attempts.sort()
        expires_at = attempts[-1] + WINDOW
        await session.execute(
            insert(_buckets)
            .values(key_hash=key, attempts=attempts, expires_at=expires_at)
            .on_conflict_do_update(
                index_elements=[_buckets.c.key_hash],
                set_={"attempts": attempts, "expires_at": expires_at},
            )
        )
    return None
