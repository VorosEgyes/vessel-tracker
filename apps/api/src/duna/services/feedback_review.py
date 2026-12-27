"""Atomic, session-bound feedback handling."""

import re
from typing import Literal, cast

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.role_guard import (
    relation_privilege_guard_sql,
    restricted_role_pair_sql,
    role_dependency_guard_sql,
)
from duna.db.session import require_private_parameters, require_restricted_system_functions

FeedbackDecision = Literal["accepted", "rejected"]
FeedbackReviewResult = Literal["handled", "unauthorized", "not_found", "already_handled"]
_SESSION_HASH = re.compile(r"[0-9a-f]{64}\Z")
_MAX_BIGINT = 9_223_372_036_854_775_807


async def review_feedback(
    factory: async_sessionmaker[AsyncSession],
    *,
    session_hash: str,
    feedback_id: int,
    decision: FeedbackDecision,
    require_restricted_login: bool = False,
) -> FeedbackReviewResult:
    """Review feedback through the restricted database function.

    The caller must derive the hash from a server-verified session token and
    protect the operation against CSRF. A successful result requires commit.
    """
    if not isinstance(session_hash, str) or not _SESSION_HASH.fullmatch(session_hash):
        raise ValueError("A valid session hash is required")
    if type(feedback_id) is not int or not 1 <= feedback_id <= _MAX_BIGINT:
        raise ValueError("A positive PostgreSQL bigint feedback ID is required")
    if decision not in ("accepted", "rejected"):
        raise ValueError("Invalid feedback decision")
    require_private_parameters(factory)

    async with factory() as session, session.begin():
        if require_restricted_login:
            restricted = await session.scalar(
                text(f"""
                    SELECT current_user = 'vt_feedback_review_caller'
                      AND {restricted_role_pair_sql()}
                      AND {relation_privilege_guard_sql()}
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_catalog.pg_proc p
                          JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
                          WHERE p.prosecdef AND left(n.nspname, 3) <> 'pg_'
                            AND n.nspname <> 'information_schema'
                            AND p.oid <> pg_catalog.to_regprocedure(
                                'vt_feedback_private.review_feedback(text,bigint,text)')
                            AND (
                              (pg_catalog.has_schema_privilege(login.oid, n.oid, 'USAGE')
                               AND pg_catalog.has_function_privilege(login.oid, p.oid, 'EXECUTE'))
                              OR (pg_catalog.has_schema_privilege(caller.oid, n.oid, 'USAGE')
                               AND pg_catalog.has_function_privilege(caller.oid, p.oid, 'EXECUTE'))
                            )
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_catalog.pg_proc p,
                            LATERAL pg_catalog.aclexplode(p.proacl) a
                          WHERE a.grantee IN (login.oid, caller.oid)
                            AND (
                              p.oid <> pg_catalog.to_regprocedure(
                                  'vt_feedback_private.review_feedback(text,bigint,text)')
                              OR a.grantee = login.oid OR a.privilege_type <> 'EXECUTE'
                              OR a.is_grantable
                            )
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_catalog.pg_proc p,
                            LATERAL pg_catalog.aclexplode(
                                COALESCE(p.proacl, pg_catalog.acldefault('f', p.proowner))) a
                          WHERE p.oid = pg_catalog.to_regprocedure(
                              'vt_feedback_private.review_feedback(text,bigint,text)')
                            AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'
                      )
                      AND {role_dependency_guard_sql()}
                    FROM pg_catalog.pg_roles login
                    JOIN pg_catalog.pg_roles caller ON caller.rolname = 'vt_feedback_review_caller'
                    WHERE login.rolname = session_user
                """)
            )
            if restricted is not True:
                raise ValueError("Feedback review login is not restricted")
            await require_restricted_system_functions(session)
        result = await session.scalar(
            text("""
                SELECT vt_feedback_private.review_feedback(
                    CAST(:session_hash AS pg_catalog.text), CAST(:feedback_id AS pg_catalog.int8),
                    CAST(:decision AS pg_catalog.text))
            """),
            {"session_hash": session_hash, "feedback_id": feedback_id, "decision": decision},
        )
        if result not in ("handled", "unauthorized", "not_found", "already_handled"):
            raise RuntimeError("Unexpected feedback review result")
    return cast(FeedbackReviewResult, result)
