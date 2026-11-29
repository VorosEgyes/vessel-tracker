"""Verify the standalone shared feedback limiter against PostgreSQL."""

import asyncio
import os
import sys
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from duna.db.session import create_feedback_limiter_engine
from duna.services import feedback_limit

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)

SECRET = b"a test-only secret with 32 bytes"


@pytest.fixture
async def limiter() -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], sa.Engine, str]]:
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    schema = f"feedback_limit_test_{uuid4().hex}"
    with owner.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        conn.exec_driver_sql(
            f'CREATE TABLE "{schema}".feedback_attempt_limit '
            "(LIKE public.feedback_attempt_limit INCLUDING ALL)"
        )
        conn.exec_driver_sql(f'GRANT USAGE ON SCHEMA "{schema}" TO vt_feedback_limiter')
        conn.exec_driver_sql(
            f'GRANT SELECT, INSERT, UPDATE, DELETE ON "{schema}".feedback_attempt_limit '
            "TO vt_feedback_limiter"
        )
    engine = create_async_engine(
        url.set(drivername="postgresql+asyncpg"),
        hide_parameters=True,
        isolation_level="REPEATABLE READ",
        execution_options={"schema_translate_map": {"public": schema}},
    )

    @event.listens_for(engine.sync_engine, "begin")
    def assume_limiter(conn: sa.Connection) -> None:
        conn.exec_driver_sql("SET LOCAL ROLE vt_feedback_limiter")

    try:
        yield async_sessionmaker(engine, expire_on_commit=False), owner, schema
    finally:
        await engine.dispose()
        try:
            with owner.begin() as conn:
                conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        finally:
            owner.dispose()


def test_feedback_limit_privileges() -> None:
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
                            :role, 'public.feedback_attempt_limit',
                            'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                        ) OR has_any_column_privilege(
                            :role, 'public.feedback_attempt_limit', 'SELECT, INSERT, UPDATE, REFERENCES'
                        )
                    """),
                    {"role": role},
                )
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege('vt_feedback_limiter', "
                        "'public.feedback_attempt_limit', :privilege)"
                    ),
                    {"privilege": privilege},
                )
            assert not conn.scalar(
                sa.text(
                    "SELECT has_table_privilege('vt_feedback_limiter', 'public.feedback', 'INSERT')"
                )
            )
    finally:
        owner.dispose()


async def test_concurrent_reservations_and_sliding_expiry(limiter) -> None:
    factory, owner, schema = limiter

    async def attempt() -> int | None:
        return await feedback_limit.reserve_feedback_attempt(
            factory, secret=SECRET, address="192.0.2.1"
        )

    results = await asyncio.gather(*(attempt() for _ in range(12)))
    assert results.count(None) == 5
    assert all(value is None or 1 <= value <= 3600 for value in results)
    with owner.begin() as conn:
        row = conn.exec_driver_sql(
            f'SELECT key_hash, cardinality(attempts) FROM "{schema}".feedback_attempt_limit'
        ).one()
        assert row == (feedback_limit._client_key(SECRET, "192.0.2.1"), 5)
        conn.exec_driver_sql(
            f'UPDATE "{schema}".feedback_attempt_limit '
            "SET attempts[1] = now() - interval '1 hour 1 second'"
        )
    assert await attempt() is None
    assert await attempt() is not None


async def test_capacity_expiry_and_restricted_role(limiter, monkeypatch) -> None:
    factory, owner, schema = limiter
    monkeypatch.setattr(feedback_limit, "MAX_CLIENTS", 1)
    assert (
        await feedback_limit.reserve_feedback_attempt(factory, secret=SECRET, address="192.0.2.1")
        is None
    )
    with pytest.raises(feedback_limit.FeedbackLimitCapacityError):
        await feedback_limit.reserve_feedback_attempt(factory, secret=SECRET, address="192.0.2.2")
    with owner.begin() as conn:
        conn.exec_driver_sql(
            f'UPDATE "{schema}".feedback_attempt_limit '
            "SET expires_at = now() - interval '1 second'"
        )
    assert (
        await feedback_limit.reserve_feedback_attempt(factory, secret=SECRET, address="192.0.2.2")
        is None
    )
    async with factory() as session:
        assert await session.scalar(sa.text("SELECT current_user")) == "vt_feedback_limiter"
        assert not await session.scalar(
            sa.text("SELECT has_any_column_privilege(current_user, 'public.app_user', 'SELECT')")
        )


async def test_concurrent_distinct_clients_cannot_exceed_capacity(limiter, monkeypatch) -> None:
    factory, owner, schema = limiter
    monkeypatch.setattr(feedback_limit, "MAX_CLIENTS", 1)

    async def attempt(n: int) -> bool:
        try:
            await feedback_limit.reserve_feedback_attempt(
                factory, secret=SECRET, address=f"192.0.2.{n}"
            )
        except feedback_limit.FeedbackLimitCapacityError:
            return False
        return True

    results = await asyncio.gather(*(attempt(n) for n in range(1, 9)))
    assert results.count(True) == 1
    with owner.connect() as conn:
        assert (
            conn.exec_driver_sql(
                f'SELECT count(*) FROM "{schema}".feedback_attempt_limit'
            ).scalar_one()
            == 1
        )


async def test_reservations_are_shared_between_processes(limiter) -> None:
    _, owner, schema = limiter
    script = """
import asyncio
import os
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from duna.services.feedback_limit import reserve_feedback_attempt

async def main():
    engine = create_async_engine(
        os.environ["DATABASE_URL"], hide_parameters=True,
        execution_options={"schema_translate_map": {"public": os.environ["VT_TEST_SCHEMA"]}},
    )
    @event.listens_for(engine.sync_engine, "begin")
    def role(conn):
        conn.exec_driver_sql("SET LOCAL ROLE vt_feedback_limiter")
    try:
        factory = async_sessionmaker(engine)
        accepted = 0
        for _ in range(3):
            result = await reserve_feedback_attempt(
                factory, secret=b"a test-only secret with 32 bytes", address="192.0.2.1"
            )
            accepted += result is None
        print(accepted)
    finally:
        await engine.dispose()
asyncio.run(main())
"""
    env = {**os.environ, "VT_TEST_SCHEMA": schema}
    processes = await asyncio.gather(
        *(
            asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                script,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            for _ in range(2)
        )
    )
    outputs = await asyncio.gather(*(process.communicate() for process in processes))
    for process, (_, stderr) in zip(processes, outputs, strict=True):
        assert process.returncode == 0, stderr.decode()
    assert sum(int(stdout) for stdout, _ in outputs) == 5
    with owner.connect() as conn:
        assert (
            conn.exec_driver_sql(
                f'SELECT cardinality(attempts) FROM "{schema}".feedback_attempt_limit'
            ).scalar_one()
            == 5
        )


async def test_production_factory_assumes_limiter_role() -> None:
    engine = create_feedback_limiter_engine(os.environ["DATABASE_URL"])
    try:
        async with async_sessionmaker(engine)() as session:
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_feedback_limiter"
            assert not await session.scalar(
                sa.text("SELECT has_table_privilege(current_user, 'public.feedback', 'INSERT')")
            )
    finally:
        await engine.dispose()


async def test_lock_timeout_fails_closed(limiter) -> None:
    factory, owner, schema = limiter
    async with factory() as holding_session, holding_session.begin():
        await holding_session.execute(
            sa.text("SELECT pg_advisory_xact_lock(:namespace, 1)"),
            {"namespace": feedback_limit._ADVISORY_LOCK_NAMESPACE},
        )
        with pytest.raises(sa.exc.DBAPIError):
            await feedback_limit.reserve_feedback_attempt(
                factory, secret=SECRET, address="192.0.2.1"
            )
    with owner.connect() as conn:
        assert (
            conn.exec_driver_sql(
                f'SELECT count(*) FROM "{schema}".feedback_attempt_limit'
            ).scalar_one()
            == 0
        )


async def test_logging_configuration_is_required() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"], hide_parameters=False)
    try:
        with pytest.raises(ValueError, match="hidden parameters"):
            await feedback_limit.reserve_feedback_attempt(
                async_sessionmaker(engine), secret=SECRET, address="192.0.2.1"
            )
    finally:
        await engine.dispose()
