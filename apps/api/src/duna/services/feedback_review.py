"""Atomic, session-bound feedback handling."""

import re
from typing import Literal, cast

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
                text("""
                    SELECT current_user = 'vt_feedback_review_caller'
                      AND login.rolcanlogin AND NOT (
                          login.rolsuper OR login.rolcreatedb OR login.rolcreaterole
                          OR login.rolreplication OR login.rolbypassrls OR login.rolinherit
                      )
                      AND NOT (
                          caller.rolcanlogin OR caller.rolsuper OR caller.rolcreatedb
                          OR caller.rolcreaterole OR caller.rolreplication
                          OR caller.rolbypassrls OR caller.rolinherit
                      )
                      AND EXISTS (
                          SELECT 1 FROM pg_catalog.pg_auth_members m
                          WHERE m.member = login.oid AND m.roleid = caller.oid
                            AND NOT m.admin_option AND m.set_option
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_catalog.pg_auth_members m
                          WHERE (m.member = login.oid AND m.roleid <> caller.oid)
                             OR m.member = caller.oid
                      )
                      AND NOT pg_catalog.has_database_privilege(login.oid, current_database(), 'CREATE')
                      AND NOT pg_catalog.has_database_privilege(caller.oid, current_database(), 'CREATE')
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_catalog.pg_namespace n
                          WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                            AND (pg_catalog.has_schema_privilege(login.oid, n.oid, 'CREATE')
                              OR pg_catalog.has_schema_privilege(caller.oid, n.oid, 'CREATE'))
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_catalog.pg_class c
                          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                          WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                            AND (
                              (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                                pg_catalog.has_table_privilege(login.oid, c.oid,
                                    'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                                OR pg_catalog.has_any_column_privilege(login.oid, c.oid,
                                    'SELECT, INSERT, UPDATE, REFERENCES')
                                OR pg_catalog.has_table_privilege(caller.oid, c.oid,
                                    'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                                OR pg_catalog.has_any_column_privilege(caller.oid, c.oid,
                                    'SELECT, INSERT, UPDATE, REFERENCES')
                              ))
                              OR (c.relkind = 'S' AND (
                                pg_catalog.has_sequence_privilege(login.oid, c.oid, 'USAGE, SELECT, UPDATE')
                                OR pg_catalog.has_sequence_privilege(caller.oid, c.oid, 'USAGE, SELECT, UPDATE')
                              ))
                            )
                      )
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
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_catalog.pg_shdepend d
                          WHERE d.refclassid = 'pg_catalog.pg_authid'::pg_catalog.regclass
                            AND d.refobjid IN (login.oid, caller.oid)
                            AND d.deptype IN ('a', 'o')
                            AND d.dbid IN (
                                0, (SELECT oid FROM pg_catalog.pg_database
                                    WHERE datname = current_database())
                            )
                            AND d.classid NOT IN (
                                'pg_catalog.pg_database'::pg_catalog.regclass,
                                'pg_catalog.pg_class'::pg_catalog.regclass,
                                'pg_catalog.pg_namespace'::pg_catalog.regclass,
                                'pg_catalog.pg_proc'::pg_catalog.regclass
                            )
                      )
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
