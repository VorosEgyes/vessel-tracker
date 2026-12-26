"""The password change flow without an external database connection."""

from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from duna.services import password_change_flow
from duna.services.argon2_slot import Argon2Slot
from duna.services.credentials import LocalCredential
from duna.services.password_change_flow import PasswordChangeFlow
from duna.services.passwords import hash_password, verify_password

CURRENT_PASSWORD = "a test-only password 123"
NEW_PASSWORD = "a new test-only password 456"
LIMITER_SECRET = b"s" * 32


@pytest.fixture
def credential() -> LocalCredential:
    return LocalCredential(
        user_id=7,
        password_hash=hash_password(CURRENT_PASSWORD),
        auth_revision=3,
    )


@pytest.fixture
def flow(monkeypatch, credential):
    reader = AsyncMock(return_value=credential)
    monkeypatch.setattr(password_change_flow, "read_change_credential", reader)
    changed = AsyncMock(return_value=True)
    monkeypatch.setattr(password_change_flow, "change_verified_password", changed)
    checked = AsyncMock(return_value=None)
    monkeypatch.setattr(password_change_flow, "require_login_connection", checked)
    reserved = AsyncMock(return_value=None)
    monkeypatch.setattr(password_change_flow, "reserve_password_change_attempt", reserved)
    cleared = AsyncMock(return_value=None)
    monkeypatch.setattr(password_change_flow, "clear_password_change_attempts", cleared)
    audited = AsyncMock(return_value=None)
    monkeypatch.setattr(password_change_flow, "record_password_change_failure", audited)
    instance = PasswordChangeFlow(AsyncMock(), Argon2Slot(), AsyncMock(), LIMITER_SECRET)
    return instance, {
        "reader": reader,
        "changed": changed,
        "checked": checked,
        "reserved": reserved,
        "cleared": cleared,
        "audited": audited,
        "credential": credential,
    }


async def change(instance, **overrides):
    arguments = {
        "user_id": 7,
        "session_hash": "a" * 64,
        "current_password": CURRENT_PASSWORD,
        "new_password": NEW_PASSWORD,
    }
    arguments.update(overrides)
    await instance.change(**arguments)


async def test_verified_password_is_replaced_with_the_new_hash(flow):
    instance, mocks = flow
    await change(instance)
    changed = mocks["changed"]
    assert changed.await_count == 1
    arguments = changed.await_args.kwargs
    assert arguments["user_id"] == 7
    assert arguments["verified_password_hash"] == mocks["credential"].password_hash
    assert arguments["verified_auth_revision"] == 3
    assert arguments["session_hash"] == "a" * 64
    assert arguments["new_password_hash"] != arguments["verified_password_hash"]
    assert verify_password(NEW_PASSWORD, arguments["new_password_hash"])
    mocks["checked"].assert_awaited_once_with(instance.limiter, "vt_login_limiter")
    mocks["reserved"].assert_awaited_once_with(instance.limiter, secret=LIMITER_SECRET, user_id=7)
    mocks["cleared"].assert_awaited_once_with(instance.limiter, secret=LIMITER_SECRET, user_id=7)


async def test_wrong_current_password_is_rejected_without_a_write(flow):
    instance, mocks = flow
    with pytest.raises(HTTPException) as caught:
        await change(instance, current_password="a wrong password 123")
    assert caught.value.status_code == 401
    mocks["changed"].assert_not_awaited()
    mocks["audited"].assert_awaited_once_with(instance.factory, user_id=7)
    mocks["cleared"].assert_not_awaited()


async def test_short_new_password_is_rejected_before_any_password_work(flow):
    instance, mocks = flow
    with pytest.raises(HTTPException) as caught:
        await change(instance, new_password="short")
    assert caught.value.status_code == 422
    mocks["reader"].assert_not_awaited()
    mocks["changed"].assert_not_awaited()
    mocks["reserved"].assert_not_awaited()


async def test_a_reached_limit_rejects_before_reading_the_credential(flow):
    instance, mocks = flow
    mocks["reserved"].return_value = 420
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 429
    assert caught.value.headers["Retry-After"] == "420"
    assert caught.value.headers["Cache-Control"] == "no-store"
    mocks["reader"].assert_not_awaited()
    mocks["changed"].assert_not_awaited()


async def test_the_limiter_failure_fails_closed(flow):
    instance, mocks = flow
    mocks["reserved"].side_effect = SQLAlchemyError("connection lost")
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 503
    mocks["reader"].assert_not_awaited()


async def test_the_limiter_connection_check_failure_fails_closed(flow):
    instance, mocks = flow
    mocks["checked"].side_effect = ValueError("Login database identity is not restricted")
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 503
    mocks["reserved"].assert_not_awaited()


async def test_a_failed_failure_audit_fails_closed(flow):
    instance, mocks = flow
    mocks["audited"].side_effect = SQLAlchemyError("audit unavailable")
    with pytest.raises(HTTPException) as caught:
        await change(instance, current_password="a wrong password 123")
    assert caught.value.status_code == 503


async def test_a_limiter_cleanup_failure_does_not_mask_a_completed_change(flow):
    instance, mocks = flow
    mocks["cleared"].side_effect = SQLAlchemyError("limiter unavailable")
    await change(instance)
    mocks["changed"].assert_awaited_once()


async def test_the_shared_slot_blocks_a_second_verification(flow):
    instance, mocks = flow
    instance.slot.busy = True
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 503
    mocks["changed"].assert_not_awaited()


async def test_a_revoked_session_is_reported_as_unauthorized(flow):
    instance, mocks = flow
    mocks["changed"].return_value = False
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 401


async def test_a_missing_account_is_reported_as_unauthorized(flow):
    instance, mocks = flow
    mocks["reader"].return_value = None
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 401
    mocks["changed"].assert_not_awaited()
    mocks["audited"].assert_not_awaited()


async def test_database_errors_fail_closed(flow):
    instance, mocks = flow
    mocks["changed"].side_effect = SQLAlchemyError("connection lost")
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 503


async def test_the_slot_is_released_after_a_failed_verification(flow):
    instance, _ = flow
    with pytest.raises(HTTPException):
        await change(instance, current_password="a wrong password 123")
    assert not instance.slot.busy
