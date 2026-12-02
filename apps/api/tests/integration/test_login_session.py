"""Verified credentials and session audit are committed atomically."""

import asyncio
import hashlib
import logging
import os
import secrets
from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from duna.db.session import create_login_session_engine, create_password_change_engine
from duna.services.credentials import read_local_credential
from duna.services.login_session import issue_verified_session
from duna.services.password_change import change_verified_password

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.fixture
async def account() -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], sa.Engine, int]]:
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    engine = create_async_engine(url.set(drivername="postgresql+asyncpg"), hide_parameters=True)
    with owner.begin() as conn:
        user_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user (email, auth_provider, role, password_hash, status)
                VALUES (:email, 'local', 'editor', 'verified-hash', 'active') RETURNING id
            """),
            {"email": f"login-test-{uuid4().hex}@example.test"},
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False), owner, user_id
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"),
                {"id": user_id},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": user_id})
        owner.dispose()


@pytest.fixture
async def password_change_factory(account):
    """**A jelszocsere a SAJAT korlatozott LOGIN szereppel** (a
    production beallitas: a `PASSWORD_CHANGE_DATABASE_URL` egy
    `vt_password_change` tagja) -> **a `require_restricted_system_functions`
    guard a HATEKONY szerepet ellenorzi** -> **a superuser kapcsolat
    (a `account` fixture) nem felel meg a productionnek**.
    """
    _, owner, _ = account
    login = f"vt_pwchange_test_{uuid4().hex}"
    password = secrets.token_hex(32)
    with owner.begin() as conn:
        conn.exec_driver_sql(f"CREATE ROLE \"{login}\" LOGIN NOINHERIT PASSWORD '{password}'")
        conn.exec_driver_sql(f'GRANT vt_password_change TO "{login}"')
    url = (
        sa.engine.make_url(os.environ["DATABASE_URL"])
        .set(drivername="postgresql+asyncpg", username=login, password=password)
        .render_as_string(hide_password=False)
    )
    engine = create_password_change_engine(url)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP ROLE IF EXISTS "{login}"')


async def test_issue_commits_session_and_secret_free_audit(account):
    factory, owner, user_id = account
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET session_token_hash = 'old-session' WHERE id = :id"),
            {"id": user_id},
        )
    token = await issue_verified_session(
        factory,
        user_id=user_id,
        verified_password_hash="verified-hash",
        verified_auth_revision=0,
        lifetime=timedelta(hours=1),
    )
    assert token is not None
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("""
                SELECT session_token_hash, session_expires_at > now(), last_login_at IS NOT NULL
                FROM app_user WHERE id = :id
            """),
            {"id": user_id},
        ).one()
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, after FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"
            ),
            {"id": user_id},
        ).one()
    assert row == (hashlib.sha256(token.encode("ascii")).hexdigest(), True, True)
    assert audit == (user_id, {"operation": "local_login"})


async def test_issue_uses_restricted_login_role_without_sequence_privileges(account):
    _, owner, user_id = account
    login = f"vt_session_test_{uuid4().hex}"
    password = secrets.token_hex(32)
    with owner.begin() as conn:
        conn.exec_driver_sql(f"CREATE ROLE \"{login}\" LOGIN NOINHERIT PASSWORD '{password}'")
        conn.exec_driver_sql(f'GRANT vt_login_session TO "{login}"')
    url = (
        sa.engine.make_url(os.environ["DATABASE_URL"])
        .set(drivername="postgresql+asyncpg", username=login, password=password)
        .render_as_string(hide_password=False)
    )
    engine = create_login_session_engine(url)

    try:
        factory = async_sessionmaker(engine)
        async with factory() as session:
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_login_session"
            assert not await session.scalar(
                sa.text(
                    "SELECT has_column_privilege(current_user, 'app_user', 'password_hash', 'UPDATE')"
                )
            )
            assert not await session.scalar(
                sa.text(
                    "SELECT has_column_privilege(current_user, 'app_user', 'auth_revision', 'UPDATE')"
                )
            )
            assert not await session.scalar(
                sa.text("SELECT has_any_column_privilege(current_user, 'audit_log', 'SELECT')")
            )
            assert not await session.scalar(
                sa.text("SELECT has_sequence_privilege(current_user, 'audit_log_id_seq', 'USAGE')")
            )
            await session.commit()
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_login_session"
            await session.rollback()
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_login_session"
        with owner.connect() as conn:
            email = conn.scalar(
                sa.text("SELECT email FROM app_user WHERE id = :id"), {"id": user_id}
            )
        credential = await read_local_credential(factory, f" {email.upper()} ")
        assert credential is not None
        assert credential.user_id == user_id
        assert credential.password_hash == "verified-hash"
        assert "verified-hash" not in repr(credential)
        assert await read_local_credential(factory, "missing@example.test") is None
        token = await issue_verified_session(
            factory,
            user_id=credential.user_id,
            verified_password_hash=credential.password_hash,
            verified_auth_revision=credential.auth_revision,
            lifetime=timedelta(hours=1),
        )
        assert token is not None
        with owner.connect() as conn:
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT count(*) FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"
                    ),
                    {"id": user_id},
                )
                == 1
            )
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP ROLE "{login}"')


async def test_local_credential_lookup_rejects_disabled_or_nonlocal_accounts(account):
    factory, owner, user_id = account
    with pytest.raises(ValueError, match="email"):
        await read_local_credential(factory, "not-an-email")
    with owner.begin() as conn:
        email = conn.scalar(sa.text("SELECT email FROM app_user WHERE id = :id"), {"id": user_id})
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
        )
    assert await read_local_credential(factory, email) is None
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET status = 'active', auth_provider = 'oidc' WHERE id = :id"),
            {"id": user_id},
        )
    assert await read_local_credential(factory, email) is None


async def test_credential_lookup_rejects_sql_debug_logging(account, caplog):
    factory, _, _ = account
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine.Engine")
    with pytest.raises(ValueError, match="SQL DEBUG logging"):
        await read_local_credential(factory, "example@example.test")
    assert "verified-hash" not in caplog.text


async def test_stale_credential_or_disabled_account_does_not_issue_session(account):
    factory, owner, user_id = account
    assert (
        await issue_verified_session(
            factory,
            user_id=user_id,
            verified_password_hash="stale-hash",
            verified_auth_revision=0,
            lifetime=timedelta(hours=1),
        )
        is None
    )
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
        )
    assert (
        await issue_verified_session(
            factory,
            user_id=user_id,
            verified_password_hash="verified-hash",
            verified_auth_revision=0,
            lifetime=timedelta(hours=1),
        )
        is None
    )
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET status = 'active', auth_provider = 'oidc' WHERE id = :id"),
            {"id": user_id},
        )
    assert (
        await issue_verified_session(
            factory,
            user_id=user_id,
            verified_password_hash="verified-hash",
            verified_auth_revision=0,
            lifetime=timedelta(hours=1),
        )
        is None
    )
    with owner.connect() as conn:
        assert (
            conn.scalar(
                sa.text("SELECT session_token_hash FROM app_user WHERE id = :id"), {"id": user_id}
            )
            is None
        )
        assert not conn.scalar(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM audit_log WHERE entity_id = :id AND entity_type = 'app_user')"
            ),
            {"id": user_id},
        )


async def test_disabling_revokes_session_even_after_reactivation(account):
    factory, owner, user_id = account
    token = await issue_verified_session(
        factory,
        user_id=user_id,
        verified_password_hash="verified-hash",
        verified_auth_revision=0,
        lifetime=timedelta(hours=1),
    )
    assert token
    with owner.connect() as conn:
        transaction = conn.begin()
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
        )
        assert conn.execute(
            sa.text("SELECT session_token_hash, session_expires_at FROM app_user WHERE id = :id"),
            {"id": user_id},
        ).one() == (None, None)
        transaction.rollback()
        assert (
            conn.scalar(
                sa.text("SELECT session_token_hash FROM app_user WHERE id = :id"), {"id": user_id}
            )
            == hashlib.sha256(token.encode("ascii")).hexdigest()
        )

    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
        )
        conn.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = 'injected',
                    session_expires_at = now() + interval '1 hour' WHERE id = :id
            """),
            {"id": user_id},
        )
        conn.execute(
            sa.text("UPDATE app_user SET status = 'active' WHERE id = :id"), {"id": user_id}
        )
        assert conn.execute(
            sa.text("SELECT session_token_hash, session_expires_at FROM app_user WHERE id = :id"),
            {"id": user_id},
        ).one() == (None, None)


async def test_disabling_after_session_issuance_revokes_it(account):
    factory, owner, user_id = account
    async with factory() as issuing:
        await issuing.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = 'concurrent-session',
                    session_expires_at = now() + interval '1 hour' WHERE id = :id
            """),
            {"id": user_id},
        )

        async def disable():
            async with factory() as session, session.begin():
                await session.execute(
                    sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"),
                    {"id": user_id},
                )

        task = asyncio.create_task(disable())
        try:
            await asyncio.sleep(0.1)
            assert not task.done()
            await issuing.commit()
            await asyncio.wait_for(task, timeout=5)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    with owner.connect() as conn:
        assert conn.execute(
            sa.text(
                "SELECT status, session_token_hash, session_expires_at FROM app_user WHERE id = :id"
            ),
            {"id": user_id},
        ).one() == ("disabled", None, None)


async def test_status_only_role_cannot_preserve_a_disabled_session(account):
    _, owner, user_id = account
    role = f"vt_status_test_{uuid4().hex}"
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = 'active-session',
                    session_expires_at = now() + interval '1 hour' WHERE id = :id
            """),
            {"id": user_id},
        )
        conn.exec_driver_sql(f'CREATE ROLE "{role}" NOLOGIN')
        conn.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO "{role}"')
        conn.exec_driver_sql(f'GRANT SELECT (id), UPDATE (status) ON app_user TO "{role}"')
        conn.exec_driver_sql(f'SET LOCAL ROLE "{role}"')
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
        )
        conn.exec_driver_sql("RESET ROLE")
        assert conn.execute(
            sa.text("SELECT session_token_hash, session_expires_at FROM app_user WHERE id = :id"),
            {"id": user_id},
        ).one() == (None, None)
        conn.exec_driver_sql(f'DROP OWNED BY "{role}"')
        conn.exec_driver_sql(f'DROP ROLE "{role}"')


async def test_invalid_session_lifetime_fails_before_writing(account):
    factory, _, user_id = account
    with pytest.raises(ValueError, match="positive session lifetime"):
        await issue_verified_session(
            factory,
            user_id=user_id,
            verified_password_hash="verified-hash",
            verified_auth_revision=0,
            lifetime=timedelta(0),
        )


@pytest.mark.parametrize(
    ("forward", "back"),
    [
        ("status = 'disabled'", "status = 'active'"),
        ("password_hash = 'other-hash'", "password_hash = 'verified-hash'"),
        ("auth_provider = 'oidc'", "auth_provider = 'local'"),
        ("auth_subject = 'changed'", "auth_subject = NULL"),
    ],
)
async def test_auth_changes_and_reversion_invalidate_old_revision(account, forward, back):
    factory, owner, user_id = account
    with owner.begin() as conn:
        conn.execute(sa.text(f"UPDATE app_user SET {forward} WHERE id = :id"), {"id": user_id})
        conn.execute(sa.text(f"UPDATE app_user SET {back} WHERE id = :id"), {"id": user_id})
        assert (
            conn.scalar(
                sa.text("SELECT auth_revision FROM app_user WHERE id = :id"), {"id": user_id}
            )
            == 2
        )
    assert (
        await issue_verified_session(
            factory,
            user_id=user_id,
            verified_password_hash="verified-hash",
            verified_auth_revision=0,
            lifetime=timedelta(hours=1),
        )
        is None
    )
    token = await issue_verified_session(
        factory,
        user_id=user_id,
        verified_password_hash="verified-hash",
        verified_auth_revision=2,
        lifetime=timedelta(hours=1),
    )
    assert token is not None


async def test_auth_revision_cannot_be_overwritten_by_unrelated_update(account):
    _, owner, user_id = account
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
        )
        conn.execute(
            sa.text(
                "UPDATE app_user SET display_name = 'unchanged auth', auth_revision = 0 WHERE id = :id"
            ),
            {"id": user_id},
        )
        assert (
            conn.scalar(
                sa.text("SELECT auth_revision FROM app_user WHERE id = :id"), {"id": user_id}
            )
            == 1
        )


@pytest.mark.parametrize(("hide_parameters", "echo"), [(False, False), (True, True)])
async def test_unsafe_database_logging_configuration_is_rejected(account, hide_parameters, echo):
    _, _, user_id = account
    url = sa.engine.make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql+asyncpg")
    engine = create_async_engine(url, hide_parameters=hide_parameters, echo=echo)
    try:
        with pytest.raises(ValueError, match="hidden parameters and no echo"):
            await issue_verified_session(
                async_sessionmaker(engine),
                user_id=user_id,
                verified_password_hash="verified-hash",
                verified_auth_revision=0,
                lifetime=timedelta(hours=1),
            )
    finally:
        await engine.dispose()


@pytest.mark.parametrize("change", ["password_hash = 'new-hash'", "status = 'disabled'"])
async def test_concurrent_account_change_invalidates_verified_hash(account, change):
    factory, owner, user_id = account
    async with factory() as changing:
        await changing.execute(
            sa.text(f"UPDATE app_user SET {change} WHERE id = :id"),
            {"id": user_id},
        )
        issuing = asyncio.create_task(
            issue_verified_session(
                factory,
                user_id=user_id,
                verified_password_hash="verified-hash",
                verified_auth_revision=0,
                lifetime=timedelta(hours=1),
            )
        )
        try:
            await asyncio.sleep(0.1)
            assert not issuing.done()
            await changing.commit()
            assert await asyncio.wait_for(issuing, timeout=5) is None
        finally:
            if not issuing.done():
                issuing.cancel()
                await asyncio.gather(issuing, return_exceptions=True)
    with owner.connect() as conn:
        assert (
            conn.scalar(
                sa.text("SELECT session_token_hash FROM app_user WHERE id = :id"), {"id": user_id}
            )
            is None
        )


async def test_audit_failure_rolls_back_session(account):
    _, owner, user_id = account
    role = f"vt_login_test_{uuid4().hex}"
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET session_token_hash = 'old-session' WHERE id = :id"),
            {"id": user_id},
        )
        conn.exec_driver_sql(f'CREATE ROLE "{role}" NOLOGIN')
        conn.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO "{role}"')
        conn.exec_driver_sql(
            "GRANT SELECT (id, auth_provider, status, role, password_hash, auth_revision), "
            "UPDATE (session_token_hash, session_expires_at, last_login_at) "
            f'ON public.app_user TO "{role}"'
        )
    url = sa.engine.make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql+asyncpg")
    engine = create_async_engine(url, hide_parameters=True)

    @event.listens_for(engine.sync_engine, "begin")
    def assume_role(conn: sa.Connection) -> None:
        conn.exec_driver_sql(f'SET LOCAL ROLE "{role}"')

    try:
        with pytest.raises(sa.exc.DBAPIError) as denied:
            await issue_verified_session(
                async_sessionmaker(engine),
                user_id=user_id,
                verified_password_hash="verified-hash",
                verified_auth_revision=0,
                lifetime=timedelta(hours=1),
            )
        assert denied.value.orig.sqlstate == "42501"
        assert "audit_log" in str(denied.value.orig)
        with owner.connect() as conn:
            assert conn.execute(
                sa.text(
                    "SELECT session_token_hash, session_expires_at, last_login_at FROM app_user WHERE id = :id"
                ),
                {"id": user_id},
            ).one() == ("old-session", None, None)
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP OWNED BY "{role}"')
            conn.exec_driver_sql(f'DROP ROLE "{role}"')


async def test_password_change_revokes_session_and_records_audit(account, password_change_factory):
    factory, owner, user_id = account
    session_hash = "a" * 64
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user
                SET password_change_required = true, session_token_hash = :hash,
                    session_expires_at = now() + interval '1 hour'
                WHERE id = :id
            """),
            {"id": user_id, "hash": session_hash},
        )
    assert await change_verified_password(
        password_change_factory,
        user_id=user_id,
        verified_password_hash="verified-hash",
        verified_auth_revision=1,
        session_hash=session_hash,
        new_password_hash="new-trusted-hash",
    )
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("""
                SELECT password_hash, password_change_required, session_token_hash,
                       session_expires_at, auth_revision FROM app_user WHERE id = :id
            """),
            {"id": user_id},
        ).one()
        audit = conn.scalar(
            sa.text(
                "SELECT after FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"
            ),
            {"id": user_id},
        )
    assert row == ("new-trusted-hash", False, None, None, 2)
    assert audit == {"operation": "password_change"}
    assert (
        await issue_verified_session(
            factory,
            user_id=user_id,
            verified_password_hash="verified-hash",
            verified_auth_revision=1,
            lifetime=timedelta(hours=1),
        )
        is None
    )


async def test_password_change_uses_its_own_restricted_role(account):
    _, owner, user_id = account
    session_hash = "a" * 64
    login = f"vt_password_test_{uuid4().hex}"
    password = secrets.token_hex(32)
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = :hash,
                    session_expires_at = now() + interval '1 hour' WHERE id = :id
            """),
            {"id": user_id, "hash": session_hash},
        )
        conn.exec_driver_sql(f"CREATE ROLE \"{login}\" LOGIN NOINHERIT PASSWORD '{password}'")
        conn.exec_driver_sql(f'GRANT vt_password_change TO "{login}"')
    url = (
        sa.engine.make_url(os.environ["DATABASE_URL"])
        .set(drivername="postgresql+asyncpg", username=login, password=password)
        .render_as_string(hide_password=False)
    )
    engine = create_password_change_engine(url)
    try:
        factory = async_sessionmaker(engine)
        async with factory() as session:
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_password_change"
            for column in ("role", "auth_revision", "last_login_at"):
                assert not await session.scalar(
                    sa.text(
                        "SELECT has_column_privilege(current_user, 'app_user', :column, 'UPDATE')"
                    ),
                    {"column": column},
                )
            assert not await session.scalar(
                sa.text("SELECT has_any_column_privilege(current_user, 'audit_log', 'SELECT')")
            )
            assert not await session.scalar(
                sa.text("SELECT has_sequence_privilege(current_user, 'audit_log_id_seq', 'USAGE')")
            )
            await session.commit()
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_password_change"
            await session.rollback()
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_password_change"
        assert await change_verified_password(
            factory,
            user_id=user_id,
            verified_password_hash="verified-hash",
            verified_auth_revision=0,
            session_hash=session_hash,
            new_password_hash="new-trusted-hash",
        )
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP ROLE "{login}"')


async def test_login_replacement_prevents_change_with_old_session(account, password_change_factory):
    factory, owner, user_id = account
    session_hash = "a" * 64
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = :hash,
                    session_expires_at = now() + interval '1 hour' WHERE id = :id
            """),
            {"id": user_id, "hash": session_hash},
        )
    assert await issue_verified_session(
        factory,
        user_id=user_id,
        verified_password_hash="verified-hash",
        verified_auth_revision=0,
        lifetime=timedelta(hours=1),
    )
    assert not await change_verified_password(
        password_change_factory,
        user_id=user_id,
        verified_password_hash="verified-hash",
        verified_auth_revision=0,
        session_hash=session_hash,
        new_password_hash="new-trusted-hash",
    )


@pytest.mark.parametrize("invalid", ["expired", "replaced", "revision", "password"])
async def test_password_change_rejects_stale_session_or_credential(
    account, invalid, password_change_factory
):
    _factory, owner, user_id = account
    session_hash = "a" * 64
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = :hash,
                    session_expires_at = now() + CAST(:lifetime AS interval)
                WHERE id = :id
            """),
            {
                "id": user_id,
                "hash": session_hash,
                "lifetime": "-1 hour" if invalid == "expired" else "1 hour",
            },
        )
    assert not await change_verified_password(
        password_change_factory,
        user_id=user_id,
        verified_password_hash="stale" if invalid == "password" else "verified-hash",
        verified_auth_revision=1 if invalid == "revision" else 0,
        session_hash="b" * 64 if invalid == "replaced" else session_hash,
        new_password_hash="new-trusted-hash",
    )
    with owner.connect() as conn:
        assert (
            conn.scalar(
                sa.text("SELECT password_hash FROM app_user WHERE id = :id"), {"id": user_id}
            )
            == "verified-hash"
        )
        assert not conn.scalar(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id)"
            ),
            {"id": user_id},
        )


async def test_password_change_checks_expiry_after_waiting_for_row_lock(
    account, password_change_factory
):
    factory, owner, user_id = account
    session_hash = "a" * 64
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = :hash,
                    session_expires_at = clock_timestamp() + interval '1 second'
                WHERE id = :id
            """),
            {"id": user_id, "hash": session_hash},
        )
    async with factory() as holding:
        await holding.execute(
            sa.text("SELECT id FROM app_user WHERE id = :id FOR UPDATE"), {"id": user_id}
        )
        changing = asyncio.create_task(
            change_verified_password(
                password_change_factory,
                user_id=user_id,
                verified_password_hash="verified-hash",
                verified_auth_revision=0,
                session_hash=session_hash,
                new_password_hash="new-trusted-hash",
            )
        )
        try:
            await asyncio.sleep(1.2)
            assert not changing.done()
            await holding.commit()
            assert not await asyncio.wait_for(changing, timeout=5)
        finally:
            if not changing.done():
                changing.cancel()
                await asyncio.gather(changing, return_exceptions=True)


async def test_password_change_audit_failure_rolls_back_every_field(account):
    _, owner, user_id = account
    session_hash = "a" * 64
    role = f"vt_password_test_{uuid4().hex}"
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user SET session_token_hash = :hash,
                    session_expires_at = now() + interval '1 hour', password_change_required = true
                WHERE id = :id
            """),
            {"id": user_id, "hash": session_hash},
        )
        # **A LOGIN SZEREP** (nem NOLOGIN) -> **a production mintaja**
        # (a `PASSWORD_CHANGE_DATABASE_URL` egy korlatozott LOGIN
        # szerep) -> **a `require_restricted_system_functions` guard a
        # hatékony szerepet ellenorzi** -> **a superuser kapcsolat
        # (a `account` fixture) nem felel meg a productionnek**.
        role_password = secrets.token_hex(32)
        conn.exec_driver_sql(f"CREATE ROLE \"{role}\" LOGIN NOINHERIT PASSWORD '{role_password}'")
        conn.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO "{role}"')
        conn.exec_driver_sql(
            "GRANT SELECT (id, auth_provider, status, role, password_hash, auth_revision, "
            "session_token_hash, session_expires_at), "
            "UPDATE (password_hash, password_change_required, session_token_hash, session_expires_at) "
            f'ON public.app_user TO "{role}"'
        )
    url = (
        sa.engine.make_url(os.environ["DATABASE_URL"])
        .set(drivername="postgresql+asyncpg", username=role, password=role_password)
        .render_as_string(hide_password=False)
    )
    engine = create_async_engine(url, hide_parameters=True)

    try:
        with pytest.raises(sa.exc.DBAPIError) as denied:
            await change_verified_password(
                async_sessionmaker(engine),
                user_id=user_id,
                verified_password_hash="verified-hash",
                verified_auth_revision=1,
                session_hash=session_hash,
                new_password_hash="new-trusted-hash",
            )
        assert denied.value.orig.sqlstate == "42501"
        assert "audit_log" in str(denied.value.orig)
        with owner.connect() as conn:
            assert conn.execute(
                sa.text("""
                    SELECT password_hash, password_change_required, session_token_hash,
                           session_expires_at > now(), auth_revision
                    FROM app_user WHERE id = :id
                """),
                {"id": user_id},
            ).one() == ("verified-hash", True, session_hash, True, 1)
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP OWNED BY "{role}"')
            conn.exec_driver_sql(f'DROP ROLE "{role}"')
