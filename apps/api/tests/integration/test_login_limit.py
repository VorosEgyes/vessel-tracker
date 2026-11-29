"""The login limiter is shared, bounded and isolated from account data."""

import asyncio
import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from duna.services import login_limit

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.fixture
async def limiter() -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], sa.Engine, str]]:
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    schema = f"login_limit_test_{uuid4().hex}"
    with owner.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        conn.exec_driver_sql(
            f'CREATE TABLE "{schema}".login_attempt_limit '
            "(LIKE public.login_attempt_limit INCLUDING ALL)"
        )
        conn.exec_driver_sql(f'GRANT USAGE ON SCHEMA "{schema}" TO vt_login_limiter')
        conn.exec_driver_sql(
            f'GRANT SELECT, INSERT, UPDATE, DELETE ON "{schema}".login_attempt_limit '
            "TO vt_login_limiter"
        )
    engine = create_async_engine(
        url.set(drivername="postgresql+asyncpg"),
        execution_options={"schema_translate_map": {"public": schema}},
    )

    @event.listens_for(engine.sync_engine, "begin")
    def assume_limiter(conn: sa.Connection) -> None:
        conn.exec_driver_sql("SET LOCAL ROLE vt_login_limiter")

    try:
        yield async_sessionmaker(engine, expire_on_commit=False), owner, schema
    finally:
        await engine.dispose()
        try:
            with owner.begin() as conn:
                conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        finally:
            owner.dispose()


def test_migration_restricts_login_limit_table() -> None:
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    try:
        with owner.connect() as conn:
            for role in (
                "anon",
                "public_api",
                "admin_api",
                "app_user_role",
                "editor",
                "admin",
                "etl",
                "api_client",
            ):
                assert not conn.scalar(
                    sa.text("""
                        SELECT has_table_privilege(
                            :role, 'public.login_attempt_limit',
                            'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                        )
                    """),
                    {"role": role},
                )
                assert not conn.scalar(
                    sa.text("""
                        SELECT has_any_column_privilege(
                            :role, 'public.login_attempt_limit', 'SELECT, INSERT, UPDATE, REFERENCES'
                        )
                    """),
                    {"role": role},
                )
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert conn.scalar(
                    sa.text("""
                        SELECT has_table_privilege(
                            'vt_login_limiter', 'public.login_attempt_limit', :privilege
                        )
                    """),
                    {"privilege": privilege},
                )
    finally:
        owner.dispose()


async def test_attempts_are_shared_across_concurrent_transactions(limiter) -> None:
    factory, owner, schema = limiter
    secret = b"a test-only secret with 32 bytes"

    async def attempt(n: int) -> int | None:
        return await login_limit.reserve_login_attempt(
            factory, secret=secret, address=f"192.0.2.{n}", account="Admin@Example.org"
        )

    results = await asyncio.gather(*(attempt(n) for n in range(1, 16)))
    assert results.count(None) == login_limit.ACCOUNT_LIMIT
    assert all(value is None or 1 <= value <= 900 for value in results)
    with owner.connect() as conn:
        rows = conn.exec_driver_sql(
            f'SELECT scope, attempts FROM "{schema}".login_attempt_limit'
        ).all()
    assert sum(1 for scope, _ in rows if scope == "ip") == login_limit.ACCOUNT_LIMIT
    assert [(scope, attempts) for scope, attempts in rows if scope == "account"] == [
        ("account", login_limit.ACCOUNT_LIMIT)
    ]

    async with factory() as session:
        assert await session.scalar(sa.text("SELECT current_user")) == "vt_login_limiter"
        assert not await session.scalar(
            sa.text("SELECT has_table_privilege(current_user, 'public.app_user', 'SELECT')")
        )
        assert not await session.scalar(
            sa.text("SELECT has_any_column_privilege(current_user, 'public.app_user', 'SELECT')")
        )


async def test_ip_limit_capacity_and_expiry(limiter, monkeypatch: pytest.MonkeyPatch) -> None:
    factory, owner, schema = limiter
    secret = b"a test-only secret with 32 bytes"
    monkeypatch.setattr(login_limit, "IP_LIMIT", 2)

    async def attempt(account: str) -> int | None:
        return await login_limit.reserve_login_attempt(
            factory, secret=secret, address="192.0.2.1", account=account
        )

    assert await attempt("first@example.org") is None
    assert await attempt("second@example.org") is None
    assert await attempt("third@example.org") > 0

    with owner.begin() as conn:
        conn.exec_driver_sql(
            f"UPDATE \"{schema}\".login_attempt_limit SET expires_at = now() - interval '1 second'"
        )
    monkeypatch.setattr(login_limit, "MAX_BUCKETS", 2)
    assert await attempt("first@example.org") is None
    with pytest.raises(login_limit.LoginLimitCapacityError):
        await attempt("second@example.org")
    with owner.connect() as conn:
        assert (
            conn.exec_driver_sql(
                f'SELECT count(*) FROM "{schema}".login_attempt_limit'
            ).scalar_one()
            == 2
        )
