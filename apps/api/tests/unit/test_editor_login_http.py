"""Admission and fail-closed configuration without external database connections."""

import asyncio
import json
import threading
from unittest.mock import AsyncMock, Mock

import pytest
from argon2.exceptions import HashingError, VerificationError
from asyncpg import InterfaceError, PostgresError
from fastapi import FastAPI, HTTPException
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import ClientDisconnect, Request

from duna.config import Settings
from duna.services import editor_login
from duna.services.credentials import LocalCredential
from duna.services.login_limit import LoginLimitCapacityError
from duna.services.passwords import hash_password


def request(payload=None, *, headers=None, peer="192.0.2.1", body=None):
    raw = body if body is not None else json.dumps(payload).encode()

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/admin/v1/login",
            "headers": headers or [(b"content-type", b"application/json")],
            "client": (peer, 1234),
        },
        receive,
    )


@pytest.fixture
def flow(monkeypatch):
    factory = AsyncMock()
    monkeypatch.setattr(editor_login, "require_login_connection", AsyncMock())
    monkeypatch.setattr(editor_login, "reserve_login_attempt", AsyncMock(return_value=None))
    monkeypatch.setattr(editor_login, "read_local_credential", AsyncMock(return_value=None))
    return editor_login.LoginFlow(
        factory, factory, b"x" * 32, [], hash_password("a dummy password 123"), factory
    )


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        b'{"email":"e@example.test","email":"other@example.test","password":"secret"}',
        b'{"email":"e@example.test","password":"secret","extra":true}',
        b'{"email":"e@example.test","password":"\\ud800"}',
        b'{"email":"e@example.test","password":5}',
        b'{"email":"invalid","password":"secret"}',
    ],
)
async def test_payload_errors_are_reserved_but_never_read_credentials(flow, body):
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request(body=body))
    assert caught.value.status_code == 422
    editor_login.reserve_login_attempt.assert_awaited_once()
    editor_login.read_local_credential.assert_not_awaited()


async def test_oversize_body_is_rejected_without_password_work(flow):
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request(body=b"x" * (editor_login.MAX_LOGIN_BODY_BYTES + 1)))
    assert caught.value.status_code == 413
    editor_login.read_local_credential.assert_not_awaited()


async def test_oversize_password_is_not_silently_truncated(flow):
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request({"email": "e@example.test", "password": "x" * 1025}))
    assert caught.value.status_code == 422
    editor_login.reserve_login_attempt.assert_awaited_once()
    editor_login.read_local_credential.assert_not_awaited()


async def test_trusted_proxy_ambiguity_fails_before_reservation(flow):
    flow.proxies = ["192.0.2.0/24"]
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request({"email": "e@example.test", "password": "secret"}))
    assert caught.value.status_code == 503
    editor_login.reserve_login_attempt.assert_not_awaited()


async def test_trusted_proxy_chain_and_untrusted_forged_header(flow):
    payload = {"email": "e@example.test", "password": "secret"}
    headers = [
        (b"content-type", b"application/json"),
        (b"x-forwarded-for", b"203.0.113.5"),
    ]
    flow.proxies = ["192.0.2.0/24"]
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request(payload, peer="192.0.2.1", headers=headers))
    assert caught.value.status_code == 401
    assert editor_login.reserve_login_attempt.call_args.kwargs["address"] == "203.0.113.5"
    editor_login.reserve_login_attempt.reset_mock()
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request(payload, peer="198.51.100.1", headers=headers))
    assert caught.value.status_code == 503
    editor_login.reserve_login_attempt.assert_not_awaited()


async def test_reservation_failure_never_reads_or_verifies(flow, monkeypatch):
    editor_login.reserve_login_attempt.side_effect = RuntimeError("secret DB details")
    verifier = AsyncMock()
    monkeypatch.setattr(editor_login, "verify_password", verifier)
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request({"email": "e@example.test", "password": "secret"}))
    assert caught.value.status_code == 503 and "secret" not in caught.value.detail
    editor_login.read_local_credential.assert_not_awaited()
    verifier.assert_not_called()


@pytest.mark.parametrize(
    ("operation", "error_type"),
    [
        ("reserve_login_attempt", SQLAlchemyError),
        ("reserve_login_attempt", PostgresError),
        ("reserve_login_attempt", InterfaceError),
        ("reserve_login_attempt", OSError),
        ("reserve_login_attempt", TimeoutError),
        ("reserve_login_attempt", LoginLimitCapacityError),
        ("read_local_credential", RuntimeError),
        ("verify_password", VerificationError),
    ],
)
async def test_expected_login_errors_are_private_no_store_503(
    flow, monkeypatch, caplog, operation, error_type
):
    secret = "private password/hash/DB detail"
    mock_type = Mock if operation == "verify_password" else AsyncMock
    monkeypatch.setattr(editor_login, operation, mock_type(side_effect=error_type(secret)))
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request({"email": "e@example.test", "password": secret}))
    assert caught.value.status_code == 503
    assert caught.value.headers["Cache-Control"] == "no-store"
    assert secret not in caught.value.detail and secret not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)
    assert not flow.busy


@pytest.mark.parametrize("error_type", [OSError, ClientDisconnect])
async def test_request_io_errors_fail_closed_before_reservation(flow, error_type, caplog):
    secret = "private request detail"

    async def receive():
        raise error_type(secret)

    incoming = request({"email": "e@example.test", "password": secret})
    incoming = Request(incoming.scope, receive)
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(incoming)
    assert caught.value.status_code == 503
    assert secret not in caplog.text
    editor_login.reserve_login_attempt.assert_not_awaited()


async def test_unexpected_verifier_bug_is_not_masked_as_expected_503(flow, monkeypatch, caplog):
    bug = RuntimeError("unexpected verifier bug")
    monkeypatch.setattr(editor_login, "verify_password", Mock(side_effect=bug))
    with pytest.raises(RuntimeError) as caught:
        await flow.authenticate(request({"email": "e@example.test", "password": "secret"}))
    assert caught.value is bug
    assert not flow.busy and not caplog.records


async def test_native_argon_slot_survives_request_cancellation(flow, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    payload = {"email": "e@example.test", "password": "secret"}

    def verify(*_):
        started.set()
        assert release.wait(5)
        return False

    monkeypatch.setattr(editor_login, "verify_password", verify)
    first = asyncio.create_task(flow.authenticate(request(payload)))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert flow.busy
        with pytest.raises(HTTPException) as caught:
            await flow.authenticate(request(payload))
        assert caught.value.status_code == 503
        assert editor_login.reserve_login_attempt.await_count == 2
        assert editor_login.read_local_credential.await_count == 1
    finally:
        release.set()
        for _ in range(100):
            if not flow.busy:
                break
            await asyncio.sleep(0.01)
    assert not flow.busy


async def test_unsupported_stored_hash_is_fail_closed(flow):
    editor_login.read_local_credential.return_value = LocalCredential(1, "not-argon2", 0)
    with pytest.raises(HTTPException) as caught:
        await flow.authenticate(request({"email": "e@example.test", "password": "secret"}))
    assert caught.value.status_code == 503
    assert not flow.busy


@pytest.mark.parametrize(
    "overrides",
    [
        {"login_enabled": False},
        {"login_limiter_secret": None},
        {"login_limiter_secret": SecretStr("too-short")},
        {"login_trusted_proxy_cidrs": None},
        {"login_trusted_proxy_cidrs": "192.0.2.1/24"},
        {"login_session_database_url": SecretStr("not-a-db-url")},
        {"login_limiter_database_url": SecretStr("postgresql+asyncpg://issuer@localhost/test")},
        {"login_limiter_database_url": SecretStr("postgresql+asyncpg://limiter@localhost/other")},
        {"admin_database_url": None},
        {"login_origins": []},
        {"login_origins": ["http://editor.example.test"]},
        {"cors_origins": ["*"]},
    ],
)
async def test_partial_or_unsafe_configuration_never_creates_login_engines(monkeypatch, overrides):
    values = {
        "database_url": "postgresql+asyncpg://public@localhost/test",
        "admin_database_url": "postgresql+asyncpg://reader@localhost/test",
        "login_enabled": True,
        "login_session_database_url": SecretStr("postgresql+asyncpg://issuer@localhost/test"),
        "login_limiter_database_url": SecretStr("postgresql+asyncpg://limiter@localhost/test"),
        "login_limiter_secret": SecretStr("x" * 32),
        "login_trusted_proxy_cidrs": "",
        "login_origins": ["https://editor.example.test"],
    }
    values.update(overrides)
    settings = Settings(_env_file=None, **values)
    app = FastAPI()
    app.state.admin_session_factory = AsyncMock()
    constructor = AsyncMock(side_effect=AssertionError("Unsafe configuration created an engine"))
    monkeypatch.setattr(editor_login, "create_login_session_engine", constructor)
    async with editor_login.login_runtime(app, settings):
        assert app.state.editor_login is None
    constructor.assert_not_called()


@pytest.mark.parametrize("error_type", [ValueError, SQLAlchemyError, OSError, HashingError])
async def test_expected_startup_failures_disable_login_without_logging_secrets(
    monkeypatch, caplog, error_type
):
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://public@localhost/test",
        admin_database_url="postgresql+asyncpg://reader@localhost/test",
        login_enabled=True,
        login_session_database_url=SecretStr("postgresql+asyncpg://issuer@localhost/test"),
        login_limiter_database_url=SecretStr("postgresql+asyncpg://limiter@localhost/test"),
        login_limiter_secret=SecretStr("x" * 32),
        login_trusted_proxy_cidrs="",
        login_origins=["https://editor.example.test"],
    )
    app = FastAPI()
    app.state.admin_session_factory = AsyncMock()
    secret = "private startup configuration"
    engines = [AsyncMock(), AsyncMock()]
    if error_type is HashingError:
        monkeypatch.setattr(
            editor_login, "create_login_session_engine", Mock(return_value=engines[0])
        )
        monkeypatch.setattr(
            editor_login, "create_login_limiter_engine", Mock(return_value=engines[1])
        )
        monkeypatch.setattr(editor_login, "create_session_factory", Mock(return_value=AsyncMock()))
        monkeypatch.setattr(editor_login, "hash_password", Mock(side_effect=error_type(secret)))
    else:
        monkeypatch.setattr(
            editor_login, "create_login_session_engine", Mock(side_effect=error_type(secret))
        )
    async with editor_login.login_runtime(app, settings):
        assert app.state.editor_login is None
    if error_type is HashingError:
        for engine in engines:
            engine.dispose.assert_awaited_once()
    assert secret not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)
