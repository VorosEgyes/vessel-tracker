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
                text("""
                    SELECT r.rolcanlogin AND NOT (
                        r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication
                        OR r.rolbypassrls OR r.rolinherit
                    )
                    AND EXISTS (
                        SELECT 1 FROM pg_auth_members m
                        JOIN pg_roles granted ON granted.oid = m.roleid
                        WHERE m.member = r.oid AND granted.rolname = 'vt_feedback_limiter'
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_auth_members m
                        JOIN pg_roles granted ON granted.oid = m.roleid
                        WHERE m.member = r.oid AND granted.rolname <> 'vt_feedback_limiter'
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_namespace n
                        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                          AND (has_schema_privilege(r.oid, n.oid, 'CREATE')
                               OR has_schema_privilege(current_user, n.oid, 'CREATE'))
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                          AND c.oid <> 'public.feedback_attempt_limit'::regclass
                          AND (
                            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                                has_table_privilege(r.oid, c.oid,
                                    'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                                OR has_any_column_privilege(r.oid, c.oid,
                                    'SELECT, INSERT, UPDATE, REFERENCES')
                                OR has_table_privilege(current_user, c.oid,
                                    'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                                OR has_any_column_privilege(current_user, c.oid,
                                    'SELECT, INSERT, UPDATE, REFERENCES')
                            ))
                            OR (c.relkind = 'S' AND has_sequence_privilege(
                                r.oid, c.oid, 'USAGE, SELECT, UPDATE'))
                            OR (c.relkind = 'S' AND has_sequence_privilege(
                                current_user, c.oid, 'USAGE, SELECT, UPDATE'))
                          )
                    )
                    FROM pg_roles r WHERE r.rolname = session_user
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
