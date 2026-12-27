"""Shared, bounded reservation of local login attempts."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import math
from datetime import timedelta

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    and_,
    delete,
    func,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

WINDOW = timedelta(minutes=15)
ACCOUNT_LIMIT = 10
IP_LIMIT = 60
PASSWORD_CHANGE_LIMIT = 5
PASSWORD_CHANGE_SCOPE = "password_change"
MAX_BUCKETS = 10_000
_ADVISORY_LOCK_NAMESPACE = 1_448_375_628
_buckets = Table(
    "login_attempt_limit",
    MetaData(),
    Column("scope", Text),
    Column("key_hash", Text),
    Column("attempts", Integer),
    Column("expires_at", DateTime(timezone=True)),
    schema="public",
)


class LoginLimitCapacityError(RuntimeError):
    """The shared limiter cannot safely track another client."""


def _attempt_keys(secret: bytes, address: str, account: str) -> tuple[str, str]:
    if len(secret) < 32:
        raise ValueError("The login rate-limit secret must be at least 32 bytes")
    client = ipaddress.ip_address(address)
    if isinstance(client, ipaddress.IPv6Address) and client.ipv4_mapped is not None:
        client = client.ipv4_mapped
    account_bytes = account.strip().lower().encode("utf-8")
    if len(account_bytes) > 1024:
        raise ValueError("The login account identifier is too long")
    ip_key = hmac.new(secret, b"ip\0" + client.packed, hashlib.sha256).hexdigest()
    account_key = hmac.new(secret, b"account\0" + account_bytes, hashlib.sha256).hexdigest()
    return ip_key, account_key


async def reserve_login_attempt(
    factory: async_sessionmaker[AsyncSession], *, secret: bytes, address: str, account: str
) -> int | None:
    """Commit a reservation before password verification, or return retry seconds."""
    ip_key, account_key = _attempt_keys(secret, address, account)
    async with factory() as session, session.begin():
        await session.execute(text("SET LOCAL search_path = pg_catalog, public"))
        await session.execute(text("SET LOCAL lock_timeout = '2s'"))
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, 1)"),
            {"namespace": _ADVISORY_LOCK_NAMESPACE},
        )
        now = await session.scalar(text("SELECT clock_timestamp()"))
        await session.execute(delete(_buckets).where(_buckets.c.expires_at <= now))
        rows = (
            (
                await session.execute(
                    select(_buckets.c.scope, _buckets.c.attempts, _buckets.c.expires_at).where(
                        or_(
                            and_(_buckets.c.scope == "ip", _buckets.c.key_hash == ip_key),
                            and_(_buckets.c.scope == "account", _buckets.c.key_hash == account_key),
                        )
                    )
                )
            )
            .mappings()
            .all()
        )
        retry = max(
            (
                math.ceil((row["expires_at"] - now).total_seconds())
                for row in rows
                if row["attempts"] >= (IP_LIMIT if row["scope"] == "ip" else ACCOUNT_LIMIT)
            ),
            default=0,
        )
        if retry:
            return retry

        count = await session.scalar(select(func.count()).select_from(_buckets))
        if count is None:
            raise RuntimeError("The login attempt count is unavailable")
        if count + 2 - len(rows) > MAX_BUCKETS:
            raise LoginLimitCapacityError("The shared login attempt limiter is full")

        for scope, key in (("ip", ip_key), ("account", account_key)):
            await session.execute(
                insert(_buckets)
                .values(scope=scope, key_hash=key, attempts=1, expires_at=now + WINDOW)
                .on_conflict_do_update(
                    index_elements=[_buckets.c.scope, _buckets.c.key_hash],
                    set_={"attempts": _buckets.c.attempts + 1},
                )
            )
    return None


def _password_change_key(secret: bytes, user_id: int) -> str:
    if len(secret) < 32:
        raise ValueError("The password change rate-limit secret must be at least 32 bytes")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("A user id is required for the password change limiter")
    return hmac.new(
        secret, b"password_change\0" + str(user_id).encode("ascii"), hashlib.sha256
    ).hexdigest()


async def reserve_password_change_attempt(
    factory: async_sessionmaker[AsyncSession], *, secret: bytes, user_id: int
) -> int | None:
    """Commit a password-change attempt for the account, or return retry seconds.

    The bucket is bound to the user id, independent of the login bucket of the
    same account, so a stolen session cannot lock the owner out of login and
    cannot try the current password without bound.
    """
    key = _password_change_key(secret, user_id)
    async with factory() as session, session.begin():
        await session.execute(text("SET LOCAL search_path = pg_catalog, public"))
        await session.execute(text("SET LOCAL lock_timeout = '2s'"))
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, 1)"),
            {"namespace": _ADVISORY_LOCK_NAMESPACE},
        )
        now = await session.scalar(text("SELECT clock_timestamp()"))
        await session.execute(delete(_buckets).where(_buckets.c.expires_at <= now))
        row = (
            await session.execute(
                select(_buckets.c.attempts, _buckets.c.expires_at).where(
                    and_(
                        _buckets.c.scope == PASSWORD_CHANGE_SCOPE,
                        _buckets.c.key_hash == key,
                    )
                )
            )
        ).first()
        if row is not None:
            attempts, expires_at = row
            if attempts >= PASSWORD_CHANGE_LIMIT:
                return max(1, math.ceil(float((expires_at - now).total_seconds())))
            await session.execute(
                update(_buckets)
                .where(
                    and_(
                        _buckets.c.scope == PASSWORD_CHANGE_SCOPE,
                        _buckets.c.key_hash == key,
                    )
                )
                .values(attempts=attempts + 1)
            )
            return None
        count = await session.scalar(select(func.count()).select_from(_buckets))
        if count is None:
            raise RuntimeError("The password change attempt count is unavailable")
        if count + 1 > MAX_BUCKETS:
            raise LoginLimitCapacityError("The shared login attempt limiter is full")
        await session.execute(
            insert(_buckets).values(
                scope=PASSWORD_CHANGE_SCOPE,
                key_hash=key,
                attempts=1,
                expires_at=now + WINDOW,
            )
        )
    return None


async def clear_password_change_attempts(
    factory: async_sessionmaker[AsyncSession], *, secret: bytes, user_id: int
) -> None:
    """Drop the account's password-change bucket after a successful change."""
    key = _password_change_key(secret, user_id)
    async with factory() as session, session.begin():
        await session.execute(text("SET LOCAL search_path = pg_catalog, public"))
        await session.execute(text("SET LOCAL lock_timeout = '2s'"))
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, 1)"),
            {"namespace": _ADVISORY_LOCK_NAMESPACE},
        )
        await session.execute(
            delete(_buckets).where(
                and_(
                    _buckets.c.scope == PASSWORD_CHANGE_SCOPE,
                    _buckets.c.key_hash == key,
                )
            )
        )
