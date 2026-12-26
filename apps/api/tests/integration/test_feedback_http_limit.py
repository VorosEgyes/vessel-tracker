"""HTTP feedback limits use the separately privileged shared store."""

import logging
import os
import secrets
from contextlib import AsyncExitStack
from uuid import uuid4

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from duna.config import Settings
from duna.main import create_app
from duna.services import feedback_limit

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.fixture
def shared_settings(monkeypatch):
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    limiter = f"vt_http_limit_{uuid4().hex}"
    anon = f"vt_http_anon_{uuid4().hex}"
    password = secrets.token_hex(32)
    secret = secrets.token_hex(32)
    try:
        with owner.begin() as conn:
            for name in (limiter, anon):
                conn.exec_driver_sql(
                    f"CREATE ROLE \"{name}\" LOGIN NOINHERIT PASSWORD '{password}'"
                )
            conn.exec_driver_sql(f'GRANT vt_feedback_limiter TO "{limiter}"')
            conn.exec_driver_sql(f'GRANT anon TO "{anon}"')
        settings = Settings(
            database_url=os.environ["DATABASE_URL"],
            anon_database_url=url.set(username=anon, password=password).render_as_string(
                hide_password=False
            ),
            feedback_limiter_mode="shared",
            feedback_limiter_database_url=url.set(
                username=limiter, password=password
            ).render_as_string(hide_password=False),
            feedback_limiter_secret=secret,
            feedback_limiter_trusted_proxy_cidrs="10.0.0.0/8",
        )
        monkeypatch.setattr("duna.main.get_settings", lambda: settings)
        monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
        yield settings, owner, secret
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP ROLE IF EXISTS "{limiter}"')
            conn.exec_driver_sql(f'DROP ROLE IF EXISTS "{anon}"')
        owner.dispose()


async def test_two_instances_share_reservations_before_validation(shared_settings):
    _, owner, secret = shared_settings
    apps = [create_app(), create_app()]
    body = {"vessel_id": None, "body": "shared limiter integration"}
    async with AsyncExitStack() as stack:
        clients = []
        for app in apps:
            await stack.enter_async_context(app.router.lifespan_context(app))
            clients.append(
                await stack.enter_async_context(
                    AsyncClient(
                        transport=ASGITransport(app=app, client=("10.0.0.1", 1234)),
                        base_url="http://test",
                    )
                )
            )
        headers = {"X-Forwarded-For": "192.0.2.10"}
        invalid = await clients[0].post("/api/v1/feedback", json={"body": ""}, headers=headers)
        assert invalid.status_code == 422
        for index in range(4):
            response = await clients[index % 2].post("/api/v1/feedback", json=body, headers=headers)
            assert response.status_code == 201
        limited = await clients[1].post("/api/v1/feedback", json=body, headers=headers)
        assert limited.status_code == 429
        assert 1 <= int(limited.headers["Retry-After"]) <= 3600
        other = await clients[0].post(
            "/api/v1/feedback", json=body, headers={"X-Forwarded-For": "192.0.2.11"}
        )
        assert other.status_code == 201
        for headers in (
            {},
            {"X-Forwarded-For": "invalid"},
            [("X-Forwarded-For", "192.0.2.12"), ("X-Forwarded-For", "192.0.2.13")],
        ):
            assert (
                await clients[0].post("/api/v1/feedback", json=body, headers=headers)
            ).status_code == 503
    with owner.connect() as conn:
        key = feedback_limit._client_key(secret.encode(), "192.0.2.10")
        assert (
            conn.scalar(
                sa.text(
                    "SELECT cardinality(attempts) FROM feedback_attempt_limit WHERE key_hash = :key"
                ),
                {"key": key},
            )
            == 5
        )


async def test_untrusted_peer_ignores_spoofed_headers_and_missing_peer_fails(shared_settings):
    app = create_app()
    async with app.router.lifespan_context(app):
        body = {"vessel_id": None, "body": "spoof check"}
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("198.51.100.10", 1234)),
            base_url="http://test",
        ) as client:
            for index in range(5):
                response = await client.post(
                    "/api/v1/feedback", json=body, headers={"X-Forwarded-For": f"192.0.2.{index}"}
                )
                assert response.status_code == 201
            assert (await client.post("/api/v1/feedback", json=body)).status_code == 429
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("invalid", 1234)), base_url="http://test"
        ) as client:
            assert (await client.post("/api/v1/feedback", json=body)).status_code == 503
        async with AsyncClient(
            transport=ASGITransport(app=app, client=None), base_url="http://test"
        ) as client:
            assert (await client.post("/api/v1/feedback", json=body)).status_code == 503


async def test_database_and_capacity_failures_never_fall_back(shared_settings, monkeypatch, caplog):
    settings, _, secret = shared_settings
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, client=("192.0.2.20", 1234)),
            base_url="http://test",
        ) as client,
    ):
        monkeypatch.setattr(feedback_limit, "MAX_CLIENTS", 0)
        response = await client.post("/api/v1/feedback", json={"vessel_id": None, "body": "x"})
        assert response.status_code == 503
        monkeypatch.setattr(feedback_limit, "MAX_CLIENTS", 10_000)

        async def fail(*args, **kwargs):
            raise OperationalError("private sql", {"secret": secret}, Exception("private"))

        monkeypatch.setattr("duna.api.v1.feedback.reserve_feedback_attempt", fail)
        response = await client.post("/api/v1/feedback", json={"vessel_id": None, "body": "x"})
        assert response.status_code == 503
        assert app.state.feedback_attempts == {}
    assert secret not in caplog.text
    assert "private sql" not in caplog.text
    assert settings.feedback_limiter_database_url.get_secret_value() not in caplog.text


async def test_real_lock_timeout_returns_503_and_does_not_consume_attempt(shared_settings):
    _, owner, _ = shared_settings
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, client=("192.0.2.33", 1234)), base_url="http://test"
        ) as client,
    ):
        body = {"vessel_id": None, "body": "lock timeout"}
        with owner.connect() as conn:
            conn.execute(
                sa.text("SELECT pg_advisory_lock(:namespace, 1)"),
                {"namespace": feedback_limit._ADVISORY_LOCK_NAMESPACE},
            )
            try:
                assert (await client.post("/api/v1/feedback", json=body)).status_code == 503
            finally:
                conn.execute(
                    sa.text("SELECT pg_advisory_unlock(:namespace, 1)"),
                    {"namespace": feedback_limit._ADVISORY_LOCK_NAMESPACE},
                )
        assert (await client.post("/api/v1/feedback", json=body)).status_code == 201


async def test_real_database_failure_returns_503(shared_settings, monkeypatch):
    settings, _, _ = shared_settings
    broken = (
        sa.engine.make_url(settings.feedback_limiter_database_url.get_secret_value())
        .set(database="nonexistent_feedback_limiter_database")
        .render_as_string(hide_password=False)
    )
    settings = settings.model_copy(update={"feedback_limiter_database_url": SecretStr(broken)})
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, client=("192.0.2.34", 1234)), base_url="http://test"
        ) as client,
    ):
        assert (await client.post("/api/v1/feedback", json={})).status_code == 503
        assert app.state.feedback_attempts == {}


@pytest.mark.parametrize(
    ("privilege", "target", "shared_role"),
    [
        ("SELECT", "TABLE public.vessel", False),
        ("CREATE", "SCHEMA public", False),
        ("SELECT", "TABLE public.vessel", True),
        ("CREATE", "SCHEMA public", True),
    ],
)
async def test_excess_privileges_fail_closed(shared_settings, privilege, target, shared_role):
    settings, owner, _ = shared_settings
    username = sa.engine.make_url(
        settings.feedback_limiter_database_url.get_secret_value()
    ).username
    assert username is not None
    role = "vt_feedback_limiter" if shared_role else username
    with owner.begin() as conn:
        conn.exec_driver_sql(f'GRANT {privilege} ON {target} TO "{role}"')
    try:
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app, client=("192.0.2.35", 1234)),
                base_url="http://test",
            ) as client,
        ):
            assert (await client.post("/api/v1/feedback", json={})).status_code == 503
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(f'REVOKE {privilege} ON {target} FROM "{role}"')


async def test_public_restricted_system_function_fails_closed(shared_settings):
    _, owner, _ = shared_settings
    with owner.begin() as conn:
        conn.exec_driver_sql("GRANT EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) TO PUBLIC")
    try:
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app, client=("192.0.2.35", 1234)),
                base_url="http://test",
            ) as client,
        ):
            assert (await client.post("/api/v1/feedback", json={})).status_code == 503
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(
                "REVOKE EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) FROM PUBLIC"
            )


async def test_sql_logging_fails_closed(shared_settings, caplog):
    _, _, secret = shared_settings
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, client=("192.0.2.36", 1234)), base_url="http://test"
        ) as client,
    ):
        caplog.set_level(logging.INFO, logger="sqlalchemy.engine.Engine")
        assert (await client.post("/api/v1/feedback", json={})).status_code == 503
        assert app.state.feedback_attempts == {}
    assert secret not in caplog.text


@pytest.mark.parametrize(
    "values",
    [
        {"feedback_limiter_mode": "shared"},
        {"feedback_limiter_secret": "x" * 32},
        {"feedback_limiter_mode": "unexpected"},
        {"feedback_limiter_mode": "shared", "feedback_limiter_secret": "short"},
        {
            "feedback_limiter_mode": "shared",
            "feedback_limiter_database_url": "postgresql+asyncpg://limiter:pw@localhost/test",
            "feedback_limiter_secret": "short",
            "feedback_limiter_trusted_proxy_cidrs": "",
        },
        {
            "feedback_limiter_mode": "shared",
            "feedback_limiter_database_url": "postgresql+asyncpg://limiter:pw@localhost/test",
            "feedback_limiter_secret": "x" * 32,
            "feedback_limiter_trusted_proxy_cidrs": "10.1.1.1/8",
        },
    ],
)
async def test_incomplete_configuration_fails_closed(monkeypatch, values):
    settings = Settings(database_url=os.environ["DATABASE_URL"], **values)
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, client=("192.0.2.1", 1234)), base_url="http://test"
        ) as client,
    ):
        assert (await client.post("/api/v1/feedback", json={})).status_code == 503
        assert app.state.feedback_attempts == {}


async def test_privileged_login_is_rejected(shared_settings, monkeypatch):
    settings, owner, _ = shared_settings
    role = f"vt_http_super_{uuid4().hex}"
    with owner.begin() as conn:
        conn.exec_driver_sql(f'CREATE ROLE "{role}" LOGIN SUPERUSER')
    try:
        privileged_url = (
            sa.engine.make_url(os.environ["DATABASE_URL"])
            .set(username=role)
            .render_as_string(hide_password=False)
        )
        settings = settings.model_copy(
            update={"feedback_limiter_database_url": SecretStr(privileged_url)}
        )
        monkeypatch.setattr("duna.main.get_settings", lambda: settings)
        monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app, client=("192.0.2.1", 1234)), base_url="http://test"
            ) as client,
        ):
            assert (await client.post("/api/v1/feedback", json={})).status_code == 503
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP ROLE "{role}"')


async def test_feedback_vessel_must_be_in_the_published_area(shared_settings):
    _, owner, _ = shared_settings
    suffix = uuid4().hex
    with owner.begin() as conn:
        vessel_ids = {
            area: conn.scalar(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), :area,
                            (SELECT code FROM country LIMIT 1))
                    RETURNING id
                """),
                {"slug": f"feedback-area-{area}-{suffix}", "area": area},
            )
            for area in ("duna", "balaton")
        }
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, client=("192.0.2.40", 1234)), base_url="http://test"
        ) as client,
    ):
        hidden = await client.post(
            "/api/v1/feedback", json={"vessel_id": vessel_ids["balaton"], "body": "hidden"}
        )
        assert hidden.status_code == 404
        visible = await client.post(
            "/api/v1/feedback", json={"vessel_id": vessel_ids["duna"], "body": "visible"}
        )
        assert visible.status_code == 201
