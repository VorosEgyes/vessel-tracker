"""Transactional session issuance after a local credential has been verified."""

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import require_private_parameters


async def issue_verified_session(
    factory: async_sessionmaker[AsyncSession],
    *,
    user_id: int,
    verified_password_hash: str,
    verified_auth_revision: int,
    lifetime: timedelta,
) -> str | None:
    """Issue a session only while the previously verified credential remains current.

    The caller must verify the password against a hash and revision read together.
    A password change or account disable operation must also revoke existing sessions.
    """
    if (
        user_id <= 0
        or verified_auth_revision < 0
        or not verified_password_hash
        or lifetime <= timedelta(0)
    ):
        raise ValueError("A user, verified credential and positive session lifetime are required")
    require_private_parameters(factory)

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    async with factory() as session, session.begin():
        result = await session.execute(
            text("""
                UPDATE public.app_user
                SET session_token_hash = :token_hash,
                    session_expires_at = now() + :lifetime,
                    last_login_at = now()
                WHERE id = :user_id AND auth_provider = 'local'
                  AND status = 'active' AND role IN ('editor', 'admin')
                  AND password_hash = :verified_password_hash
                  AND auth_revision = :verified_auth_revision
                RETURNING id
            """),
            {
                "user_id": user_id,
                "verified_password_hash": verified_password_hash,
                "verified_auth_revision": verified_auth_revision,
                "token_hash": token_hash,
                "lifetime": lifetime,
            },
        )
        if result.scalar_one_or_none() is None:
            return None
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:user_id, 'UPDATE', 'app_user', :user_id,
                        jsonb_build_object('operation', 'local_login'))
            """),
            {"user_id": user_id},
        )
    return token
