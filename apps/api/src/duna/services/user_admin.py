"""Atomic disabling of a local editor account with an audit trail.

The database trigger revokes the session of the disabled account and the
authentication revision is invalidated, so the disabled account cannot keep
using a session it already holds.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import (
    require_private_parameters,
    require_restricted_system_functions,
    set_audit_actor,
)


async def disable_editor_account(
    factory: async_sessionmaker[AsyncSession], *, actor_id: int, user_id: int
) -> str:
    """Disable an account, audit the change and report the outcome.

    The caller must be an authenticated administrator. The outcome is one of
    "disabled", "not_found", "already_disabled", "self" or "system_account".
    """
    if actor_id <= 0 or user_id <= 0:
        raise ValueError("An actor and a user are required")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        # **A PRIVAT UTON EVERYEN** (a `02` §9: a szuk szerep
        # szinten nem erhet el a rendszerfuggvenyeket) -> **a
        # ellenorzes a tranzakcio elejen** -> **a szuk UTAN IS
        # hiba eseten megall**.
        await require_restricted_system_functions(session)
        await set_audit_actor(session, actor_id=actor_id)
        locked = await session.scalar(
            text("SELECT id FROM public.app_user WHERE id = :user_id FOR UPDATE"),
            {"user_id": user_id},
        )
        if locked is None:
            return "not_found"
        row = (
            (
                await session.execute(
                    text("""
                        SELECT auth_provider, status, role FROM public.app_user
                        WHERE id = :user_id
                    """),
                    {"user_id": user_id},
                )
            )
            .mappings()
            .one()
        )
        if row["status"] != "active":
            return "already_disabled"
        if user_id == actor_id:
            return "self"
        if row["auth_provider"] == "system":
            return "system_account"
        changed = await session.scalar(
            text("""
                UPDATE public.app_user SET status = 'disabled'
                WHERE id = :user_id AND status = 'active' RETURNING id
            """),
            {"user_id": user_id},
        )
        if changed is None:
            return "already_disabled"
        await session.execute(
            text("""
                INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, after)
                VALUES (:actor_id, 'UPDATE', 'app_user', :user_id,
                        jsonb_build_object('operation', 'disable_account', 'status', 'disabled'))
            """),
            {"actor_id": actor_id, "user_id": user_id},
        )
    return "disabled"
