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
    instance = PasswordChangeFlow(AsyncMock(), Argon2Slot())
    return instance, reader, changed, credential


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
    instance, _, changed, credential = flow
    await change(instance)
    assert changed.await_count == 1
    arguments = changed.await_args.kwargs
    assert arguments["user_id"] == 7
    assert arguments["verified_password_hash"] == credential.password_hash
    assert arguments["verified_auth_revision"] == 3
    assert arguments["session_hash"] == "a" * 64
    assert arguments["new_password_hash"] != arguments["verified_password_hash"]
    assert verify_password(NEW_PASSWORD, arguments["new_password_hash"])


async def test_wrong_current_password_is_rejected_without_a_write(flow):
    instance, _, changed, _ = flow
    with pytest.raises(HTTPException) as caught:
        await change(instance, current_password="a wrong password 123")
    assert caught.value.status_code == 401
    changed.assert_not_awaited()


async def test_short_new_password_is_rejected_before_any_password_work(flow):
    instance, reader, changed, _ = flow
    with pytest.raises(HTTPException) as caught:
        await change(instance, new_password="short")
    assert caught.value.status_code == 422
    reader.assert_not_awaited()
    changed.assert_not_awaited()


async def test_the_shared_slot_blocks_a_second_verification(flow):
    instance, _, changed, _ = flow
    instance.slot.busy = True
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 503
    changed.assert_not_awaited()


async def test_a_revoked_session_is_reported_as_unauthorized(flow):
    instance, _, changed, _ = flow
    changed.return_value = False
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 401


async def test_a_missing_account_is_reported_as_unauthorized(flow):
    instance, reader, changed, _ = flow
    reader.return_value = None
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 401
    changed.assert_not_awaited()


async def test_database_errors_fail_closed(flow):
    instance, _, changed, _ = flow
    changed.side_effect = SQLAlchemyError("connection lost")
    with pytest.raises(HTTPException) as caught:
        await change(instance)
    assert caught.value.status_code == 503


async def test_the_slot_is_released_after_a_failed_verification(flow):
    instance, _, _, _ = flow
    with pytest.raises(HTTPException):
        await change(instance, current_password="a wrong password 123")
    assert not instance.slot.busy
