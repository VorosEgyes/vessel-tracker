"""The opt-in password change of an already authenticated editor session.

The session and the CSRF token are verified before this flow runs. The current
password is checked against the stored hash and the replacement is committed
through the restricted `vt_password_change` role, which also revokes the
session that changed the password.
"""

from __future__ import annotations

import asyncio
import logging

from argon2 import extract_parameters
from argon2.exceptions import Argon2Error
from argon2.profiles import RFC_9106_LOW_MEMORY
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.services.argon2_slot import Argon2Slot
from duna.services.editor_login import require_login_connection
from duna.services.login_limit import (
    clear_password_change_attempts,
    reserve_password_change_attempt,
)
from duna.services.password_change import (
    change_verified_password,
    read_change_credential,
    record_password_change_failure,
)
from duna.services.passwords import hash_password, validate_password, verify_password

logger = logging.getLogger(__name__)


def _unavailable() -> HTTPException:
    return HTTPException(503, "Password change unavailable", headers={"Cache-Control": "no-store"})


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"Cache-Control": "no-store"})


def _verify_and_hash(current_password: str, password_hash: str, new_password: str) -> str | None:
    """Verify the current password and hash the new one in a single native task."""
    if not verify_password(current_password, password_hash):
        return None
    return hash_password(new_password)


class PasswordChangeFlow:
    """Replace a verified local password and revoke the session that changed it."""

    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        slot: Argon2Slot,
        limiter: async_sessionmaker[AsyncSession],
        limiter_secret: bytes,
    ) -> None:
        self.factory = factory
        self.slot = slot
        self.limiter = limiter
        self.limiter_secret = limiter_secret

    def _release_verification(self, _job: asyncio.Task[str | None]) -> None:
        if not _job.cancelled():
            _job.exception()
        self.slot.release()

    async def change(
        self,
        *,
        user_id: int,
        session_hash: str,
        current_password: str,
        new_password: str,
    ) -> None:
        """Replace the password of the authenticated account.

        The caller must have verified the session and the CSRF token already.
        """
        try:
            validate_password(new_password)
        except ValueError:
            raise HTTPException(
                422,
                "The new password must contain at least 12 characters and at most 1024 UTF-8 bytes",
                headers={"Cache-Control": "no-store"},
            ) from None
        try:
            await require_login_connection(self.limiter, "vt_login_limiter")
            retry = await reserve_password_change_attempt(
                self.limiter, secret=self.limiter_secret, user_id=user_id
            )
        except (ValueError, RuntimeError, SQLAlchemyError, OSError):
            logger.error("Password change limiter unavailable")
            raise _unavailable() from None
        if retry is not None:
            logger.warning("Password change attempt limit reached for user %d", user_id)
            raise HTTPException(
                429,
                "Too many password change attempts",
                headers={"Retry-After": str(retry), "Cache-Control": "no-store"},
            )
        try:
            credential = await read_change_credential(self.factory, user_id=user_id)
        except (SQLAlchemyError, OSError, RuntimeError):
            logger.error("Password change unavailable")
            raise _unavailable() from None
        if credential is None:
            raise _unauthorized("Invalid editor session")
        try:
            if extract_parameters(credential.password_hash) != RFC_9106_LOW_MEMORY:
                raise ValueError("Unsupported password profile")
        except (ValueError, Argon2Error):
            logger.error("Password change unavailable")
            raise _unavailable() from None
        if not self.slot.acquire():
            raise _unavailable()
        job: asyncio.Task[str | None] | None = None
        try:
            try:
                job = asyncio.create_task(
                    asyncio.to_thread(
                        _verify_and_hash,
                        current_password,
                        credential.password_hash,
                        new_password,
                    )
                )
                new_hash = await asyncio.shield(job)
            except (ValueError, Argon2Error):
                logger.error("Password change unavailable")
                raise _unavailable() from None
            if new_hash is None:
                try:
                    await record_password_change_failure(self.factory, user_id=user_id)
                except (SQLAlchemyError, OSError, RuntimeError, ValueError):
                    logger.error("Password change failure audit unavailable")
                    raise _unavailable() from None
                raise _unauthorized("Invalid credentials")
            try:
                changed = await change_verified_password(
                    self.factory,
                    user_id=user_id,
                    verified_password_hash=credential.password_hash,
                    verified_auth_revision=credential.auth_revision,
                    session_hash=session_hash,
                    new_password_hash=new_hash,
                )
            except (SQLAlchemyError, OSError, RuntimeError, ValueError):
                logger.error("Password change unavailable")
                raise _unavailable() from None
            if not changed:
                raise _unauthorized("Invalid editor session")
            try:
                await clear_password_change_attempts(
                    self.limiter, secret=self.limiter_secret, user_id=user_id
                )
            except (ValueError, RuntimeError, SQLAlchemyError, OSError):
                # The credential is already replaced and the session revoked.
                logger.error("Password change limiter cleanup failed")
        finally:
            # Native Argon2 cannot be cancelled; keep its slot until it really finishes.
            if job is not None and not job.done():
                job.add_done_callback(self._release_verification)
            else:
                self.slot.release()
