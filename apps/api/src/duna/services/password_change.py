"""Atomic password replacement for an already authenticated local account."""

import re

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)
from duna.services.credentials import LocalCredential

_SESSION_HASH = re.compile(r"[0-9a-f]{64}\Z")


async def read_change_credential(
    factory: async_sessionmaker[AsyncSession], *, user_id: int
) -> LocalCredential | None:
    """Read the hash and revision of the authenticated account for verification.

    The restricted role cannot read the email, so the account is addressed by
    its id. The hash and the revision are read together; this does not verify a
    password.
    """
    if user_id <= 0:
        raise ValueError("A user id is required")
    require_private_parameters(factory)
    async with factory() as session:
        row = (
            await session.execute(
                text("""
                    SELECT id, password_hash, auth_revision
                    FROM public.app_user
                    WHERE id = :user_id AND auth_provider = 'local'
                      AND status = 'active' AND role IN ('editor', 'admin')
                """),
                {"user_id": user_id},
            )
        ).one_or_none()
    if row is None:
        return None
    if row.password_hash is None or row.auth_revision < 0:
        raise RuntimeError("The local credential record is invalid")
    return LocalCredential(
        user_id=row.id,
        password_hash=row.password_hash,
        auth_revision=row.auth_revision,
    )


async def change_verified_password(
    factory: async_sessionmaker[AsyncSession],
    *,
    user_id: int,
    verified_password_hash: str,
    verified_auth_revision: int,
    session_hash: str,
    new_password_hash: str,
) -> bool:
    """Replace a verified credential and revoke the current session atomically.

    The caller must verify the old password against a hash and revision read together,
    and must generate the new hash from a validated password using the server policy.
    """
    if (
        user_id <= 0
        or verified_auth_revision < 0
        or not verified_password_hash
        or not new_password_hash
        or new_password_hash == verified_password_hash
        or not _SESSION_HASH.fullmatch(session_hash)
    ):
        raise ValueError("Valid verified credentials, a session hash and a new hash are required")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        # **A trigger szintu audit aktora** (a `app_user` tabla
        # triggeres auditja) -> **a jelszocsere sajat magat invalidalja**
        # -> **a felhasznalo az aktor**.
        await set_audit_actor(session, actor_id=user_id)
        locked = await session.scalar(
            text("SELECT id FROM public.app_user WHERE id = :user_id FOR UPDATE"),
            {"user_id": user_id},
        )
        if locked is None:
            return False
        changed = await session.scalar(
            text("""
                UPDATE public.app_user
                SET password_hash = :new_password_hash, password_change_required = false,
                    session_token_hash = NULL, session_expires_at = NULL
                WHERE id = :user_id AND auth_provider = 'local' AND status = 'active'
                  AND role IN ('editor', 'admin')
                  AND password_hash = :verified_password_hash
                  AND auth_revision = :verified_auth_revision
                  AND session_token_hash = :session_hash
                  AND session_expires_at > clock_timestamp()
                RETURNING id
            """),
            {
                "user_id": user_id,
                "verified_password_hash": verified_password_hash,
                "verified_auth_revision": verified_auth_revision,
                "session_hash": session_hash,
                "new_password_hash": new_password_hash,
            },
        )
        if changed is None:
            return False
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:user_id, 'UPDATE', 'app_user', :user_id,
                        jsonb_build_object('operation', 'password_change'))
            """),
            {"user_id": user_id},
        )
    return True


async def record_password_change_failure(
    factory: async_sessionmaker[AsyncSession], *, user_id: int
) -> None:
    """Record a failed current-password verification in the audit log.

    The failed attempt is written with the authenticated account as both the
    actor and the entity, so the rate-limited guesses stay auditable after the
    session is revoked or the bucket expires.
    """
    if user_id <= 0:
        raise ValueError("A user id is required")
    require_private_parameters(factory)
    async with factory() as session, session.begin():
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=user_id)
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:user_id, 'UPDATE', 'app_user', :user_id,
                        jsonb_build_object('operation', 'password_change_failed'))
            """),
            {"user_id": user_id},
        )
