"""Feedback review is atomic, audited and bound to an active editor session."""

import asyncio
import os
import secrets
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from duna.db.session import create_feedback_review_engine
from duna.services.feedback_review import review_feedback

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.fixture
async def review_case() -> AsyncIterator[
    tuple[
        async_sessionmaker[AsyncSession],
        sa.Engine,
        int,
        int,
        str,
        async_sessionmaker[AsyncSession],
    ]
]:
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    engine = create_async_engine(url.set(drivername="postgresql+asyncpg"), hide_parameters=True)
    session_hash = secrets.token_hex(32)
    login = f"vt_review_test_{uuid4().hex}"
    password = secrets.token_hex(32)
    with owner.begin() as conn:
        conn.exec_driver_sql(f"CREATE ROLE \"{login}\" LOGIN NOINHERIT PASSWORD '{password}'")
        conn.exec_driver_sql(f'GRANT vt_feedback_review_caller TO "{login}"')
        user_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user
                    (email, auth_provider, role, status, session_token_hash, session_expires_at)
                VALUES (:email, 'oidc', 'editor', 'active', :hash, now() + interval '1 hour')
                RETURNING id
            """),
            {"email": f"feedback-review-{uuid4().hex}@example.test", "hash": session_hash},
        )
        feedback_id = conn.scalar(
            sa.text("INSERT INTO feedback (body) VALUES (:body) RETURNING id"),
            {"body": "Private review text"},
        )
    review_url = url.set(
        drivername="postgresql+asyncpg", username=login, password=password
    ).render_as_string(hide_password=False)
    review_engine = create_feedback_review_engine(review_url)
    try:
        yield (
            async_sessionmaker(engine),
            owner,
            user_id,
            feedback_id,
            session_hash,
            async_sessionmaker(review_engine),
        )
    finally:
        await review_engine.dispose()
        await engine.dispose()
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'feedback' AND entity_id = :id"),
                {"id": feedback_id},
            )
            conn.execute(sa.text("DELETE FROM feedback WHERE id = :id"), {"id": feedback_id})
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": user_id})
            conn.exec_driver_sql(f'REVOKE vt_feedback_review_caller FROM "{login}"')
            conn.exec_driver_sql(f'DROP ROLE "{login}"')
        owner.dispose()


@pytest.mark.parametrize("decision", ["accepted", "rejected"])
async def test_review_commits_once_with_minimal_audit(review_case, decision):
    _factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    assert (
        await review_feedback(
            review_factory, session_hash=session_hash, feedback_id=feedback_id, decision=decision
        )
        == "handled"
    )
    assert (
        await review_feedback(
            review_factory, session_hash=session_hash, feedback_id=feedback_id, decision=decision
        )
        == "already_handled"
    )
    with owner.connect() as conn:
        assert conn.execute(
            sa.text(
                "SELECT status, handled_by, handled_at IS NOT NULL FROM feedback WHERE id = :id"
            ),
            {"id": feedback_id},
        ).one() == (decision, user_id, True)
        audits = conn.execute(
            sa.text("""
                SELECT actor_id, action, before, after FROM audit_log
                WHERE entity_type = 'feedback' AND entity_id = :id
            """),
            {"id": feedback_id},
        ).all()
    assert audits == [(user_id, "UPDATE", {"status": "new"}, {"status": decision})]


@pytest.mark.parametrize("invalid", ["expired", "disabled", "pending", "replaced"])
async def test_review_rejects_invalid_session(review_case, invalid):
    _factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE app_user
                SET status = :status, password_change_required = :pending,
                    session_expires_at = now() + CAST(:lifetime AS interval)
                WHERE id = :id
            """),
            {
                "id": user_id,
                "status": "disabled" if invalid == "disabled" else "active",
                "pending": invalid == "pending",
                "lifetime": "-1 hour" if invalid == "expired" else "1 hour",
            },
        )
    assert (
        await review_feedback(
            review_factory,
            session_hash=secrets.token_hex(32) if invalid == "replaced" else session_hash,
            feedback_id=feedback_id,
            decision="accepted",
        )
        == "unauthorized"
    )
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id})
            == "new"
        )
        assert not conn.scalar(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM audit_log WHERE entity_type = 'feedback' AND entity_id = :id)"
            ),
            {"id": feedback_id},
        )


async def test_review_reports_missing_feedback(review_case):
    _factory, _, _, _, session_hash, review_factory = review_case
    assert (
        await review_feedback(
            review_factory,
            session_hash=session_hash,
            feedback_id=9_223_372_036_854_775_807,
            decision="accepted",
        )
        == "not_found"
    )


async def test_concurrent_review_does_not_overwrite_first_decision(review_case):
    _factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    other_hash = secrets.token_hex(32)
    with owner.begin() as conn:
        other_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user
                    (email, auth_provider, role, status, session_token_hash, session_expires_at)
                VALUES (:email, 'oidc', 'admin', 'active', :hash, now() + interval '1 hour')
                RETURNING id
            """),
            {"email": f"feedback-review-{uuid4().hex}@example.test", "hash": other_hash},
        )
    try:
        results = await asyncio.gather(
            review_feedback(
                review_factory,
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            ),
            review_feedback(
                review_factory,
                session_hash=other_hash,
                feedback_id=feedback_id,
                decision="rejected",
            ),
        )
        assert sorted(results) == ["already_handled", "handled"]
        with owner.connect() as conn:
            status, handler = conn.execute(
                sa.text("SELECT status, handled_by FROM feedback WHERE id = :id"),
                {"id": feedback_id},
            ).one()
            audit = conn.execute(
                sa.text("""
                    SELECT actor_id, after FROM audit_log
                    WHERE entity_type = 'feedback' AND entity_id = :id
                """),
                {"id": feedback_id},
            ).all()
        assert (status, handler) in (("accepted", user_id), ("rejected", other_id))
        assert audit == [(handler, {"status": status})]
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text("UPDATE feedback SET handled_by = NULL WHERE handled_by = :id"),
                {"id": other_id},
            )
            conn.execute(
                sa.text("UPDATE audit_log SET actor_id = NULL WHERE actor_id = :id"),
                {"id": other_id},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": other_id})


async def test_expiry_while_waiting_for_feedback_lock_prevents_review(review_case):
    factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    with owner.begin() as conn:
        conn.execute(
            sa.text(
                "UPDATE app_user SET session_expires_at = clock_timestamp() + interval '1 second' WHERE id = :id"
            ),
            {"id": user_id},
        )
    async with factory() as holding:
        await holding.execute(
            sa.text("SELECT id FROM feedback WHERE id = :id FOR UPDATE"), {"id": feedback_id}
        )
        task = asyncio.create_task(
            review_feedback(
                review_factory,
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            )
        )
        try:
            await asyncio.sleep(1.2)
            assert not task.done()
            await holding.commit()
            assert await asyncio.wait_for(task, timeout=5) == "unauthorized"
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id})
            == "new"
        )


async def test_expiry_while_waiting_for_user_lock_prevents_review(review_case):
    factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    with owner.begin() as conn:
        conn.execute(
            sa.text(
                "UPDATE app_user SET session_expires_at = clock_timestamp() + interval '1 second' WHERE id = :id"
            ),
            {"id": user_id},
        )
    async with factory() as holding:
        await holding.execute(
            sa.text("SELECT id FROM app_user WHERE id = :id FOR UPDATE"), {"id": user_id}
        )
        task = asyncio.create_task(
            review_feedback(
                review_factory,
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            )
        )
        try:
            await asyncio.sleep(1.2)
            assert not task.done()
            await holding.commit()
            assert await asyncio.wait_for(task, timeout=5) == "unauthorized"
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id})
            == "new"
        )


@pytest.mark.parametrize("change", ["disabled", "replaced"])
async def test_session_change_wins_when_it_locks_the_user_first(review_case, change):
    factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    async with factory() as holding:
        await holding.execute(
            sa.text("""
                UPDATE app_user SET status = :status, session_token_hash = :hash
                WHERE id = :id
            """),
            {
                "id": user_id,
                "status": "disabled" if change == "disabled" else "active",
                "hash": secrets.token_hex(32) if change == "replaced" else session_hash,
            },
        )
        task = asyncio.create_task(
            review_feedback(
                review_factory,
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            )
        )
        try:
            await asyncio.sleep(0.2)
            assert not task.done()
            await holding.commit()
            assert await asyncio.wait_for(task, timeout=5) == "unauthorized"
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id})
            == "new"
        )


async def wait_for_review_blocked(factory, blocker_pid):
    async with factory() as observer:

        async def blocked():
            while True:
                await observer.execute(sa.text("SELECT pg_stat_clear_snapshot()"))
                pid = await observer.scalar(
                    sa.text("""
                        SELECT pid FROM pg_stat_activity
                        WHERE :blocker = ANY(pg_blocking_pids(pid))
                          AND query LIKE '%vt_feedback_private.review_feedback%'
                    """),
                    {"blocker": blocker_pid},
                )
                if pid is not None:
                    return pid
                await asyncio.sleep(0.01)

        return await asyncio.wait_for(blocked(), timeout=5)


async def test_review_holds_user_lock_until_its_decision_commits(review_case):
    factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    update_pid = asyncio.get_running_loop().create_future()

    async def disable_user():
        async with factory() as session, session.begin():
            update_pid.set_result(await session.scalar(sa.text("SELECT pg_backend_pid()")))
            await session.execute(
                sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
            )

    async with factory() as holding:
        holding_pid = await holding.scalar(sa.text("SELECT pg_backend_pid()"))
        await holding.execute(
            sa.text("SELECT id FROM feedback WHERE id = :id FOR UPDATE"), {"id": feedback_id}
        )
        review = asyncio.create_task(
            review_feedback(
                review_factory,
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            )
        )
        disable = None
        try:
            review_pid = await wait_for_review_blocked(factory, holding_pid)
            disable = asyncio.create_task(disable_user())
            pid = await asyncio.wait_for(update_pid, timeout=5)
            async with factory() as observer:

                async def blocked():
                    while not await observer.scalar(
                        sa.text("SELECT :review_pid = ANY(pg_blocking_pids(:pid))"),
                        {"pid": pid, "review_pid": review_pid},
                    ):
                        await asyncio.sleep(0.01)

                await asyncio.wait_for(blocked(), timeout=5)
            assert not review.done()
            assert not disable.done()
            await holding.commit()
            assert await asyncio.wait_for(review, timeout=5) == "handled"
            await asyncio.wait_for(disable, timeout=5)
        finally:
            for task in (review, disable):
                if task is not None and not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
    with owner.connect() as conn:
        assert conn.execute(
            sa.text("SELECT status, handled_by FROM feedback WHERE id = :id"), {"id": feedback_id}
        ).one() == ("accepted", user_id)
        assert (
            conn.scalar(sa.text("SELECT status FROM app_user WHERE id = :id"), {"id": user_id})
            == "disabled"
        )


async def test_cancelled_review_releases_user_lock_without_audit(review_case):
    factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    async with factory() as holding:
        holding_pid = await holding.scalar(sa.text("SELECT pg_backend_pid()"))
        await holding.execute(
            sa.text("SELECT id FROM feedback WHERE id = :id FOR UPDATE"), {"id": feedback_id}
        )
        task = asyncio.create_task(
            review_feedback(
                review_factory,
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            )
        )
        try:
            await wait_for_review_blocked(factory, holding_pid)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            async with factory() as session, session.begin():
                await asyncio.wait_for(
                    session.execute(
                        sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"),
                        {"id": user_id},
                    ),
                    timeout=5,
                )
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id})
            == "new"
        )
        assert not conn.scalar(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM audit_log WHERE entity_type = 'feedback' AND entity_id = :id)"
            ),
            {"id": feedback_id},
        )


@pytest.mark.parametrize("already_handled", [False, True])
async def test_expired_session_is_rejected_before_feedback_status(review_case, already_handled):
    _factory, owner, user_id, feedback_id, session_hash, review_factory = review_case
    with owner.begin() as conn:
        if already_handled:
            conn.execute(
                sa.text(
                    "UPDATE feedback SET status = 'rejected', handled_at = now() WHERE id = :id"
                ),
                {"id": feedback_id},
            )
        conn.execute(
            sa.text(
                "UPDATE app_user SET session_expires_at = now() - interval '1 second' WHERE id = :id"
            ),
            {"id": user_id},
        )
    assert (
        await review_feedback(
            review_factory,
            session_hash=session_hash,
            feedback_id=feedback_id if already_handled else 9_223_372_036_854_775_807,
            decision="accepted",
        )
        == "unauthorized"
    )


@pytest.mark.parametrize(
    ("session_hash", "feedback_id", "decision"),
    [
        ("bad", 1, "accepted"),
        ("a" * 64, 0, "accepted"),
        ("a" * 64, 9_223_372_036_854_775_808, "accepted"),
        ("a" * 64, True, "accepted"),
        ("a" * 64, 1, "new"),
    ],
)
async def test_invalid_review_inputs_are_rejected(review_case, session_hash, feedback_id, decision):
    _factory, _, _, _, _, review_factory = review_case
    with pytest.raises(ValueError):
        await review_feedback(
            review_factory, session_hash=session_hash, feedback_id=feedback_id, decision=decision
        )


async def test_audit_failure_rolls_back_feedback(review_case):
    _, owner, _, feedback_id, session_hash, _review_factory = review_case
    url = sa.engine.make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql+asyncpg")
    engine = create_async_engine(url, hide_parameters=True)

    @event.listens_for(engine.sync_engine, "begin")
    def assume_role(conn: sa.Connection) -> None:
        conn.exec_driver_sql(
            "REVOKE INSERT (actor_id, action, entity_type, entity_id, before, after) "
            "ON public.audit_log FROM vt_feedback_review_owner"
        )
        conn.exec_driver_sql("SET LOCAL ROLE vt_feedback_review_caller")

    try:
        with pytest.raises(sa.exc.DBAPIError) as denied:
            await review_feedback(
                async_sessionmaker(engine),
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            )
        assert denied.value.orig.sqlstate == "42501"
        assert "audit_log" in str(denied.value.orig)
        with owner.connect() as conn:
            assert conn.execute(
                sa.text("SELECT status, handled_by, handled_at FROM feedback WHERE id = :id"),
                {"id": feedback_id},
            ).one() == ("new", None, None)
            assert not conn.scalar(
                sa.text("""
                    SELECT EXISTS (SELECT 1 FROM audit_log
                                   WHERE entity_type = 'feedback' AND entity_id = :id)
                """),
                {"id": feedback_id},
            )
    finally:
        await engine.dispose()


async def test_restricted_login_can_only_review_through_function(review_case):
    _, owner, user_id, feedback_id, session_hash, _review_factory = review_case
    login = f"vt_review_test_{uuid4().hex}"
    password = secrets.token_hex(32)
    with owner.begin() as conn:
        conn.exec_driver_sql(f"CREATE ROLE \"{login}\" LOGIN NOINHERIT PASSWORD '{password}'")
        conn.exec_driver_sql(f'GRANT vt_feedback_review_caller TO "{login}"')
    url = (
        sa.engine.make_url(os.environ["DATABASE_URL"])
        .set(drivername="postgresql+asyncpg", username=login, password=password)
        .render_as_string(hide_password=False)
    )
    engine = create_feedback_review_engine(url)
    factory = async_sessionmaker(engine)
    try:
        async with factory() as session:
            assert (
                await session.scalar(sa.text("SELECT current_user")) == "vt_feedback_review_caller"
            )
            for statement in (
                "SELECT session_token_hash FROM public.app_user",
                "UPDATE public.app_user SET session_expires_at = NULL",
                "UPDATE public.feedback SET status = 'accepted'",
                "INSERT INTO public.audit_log (action, entity_type) VALUES ('UPDATE', 'feedback')",
                "SELECT * FROM public.audit_log",
                "SET ROLE vt_feedback_review_owner",
                "CREATE FUNCTION vt_feedback_private.review_feedback(text) RETURNS text "
                "LANGUAGE sql AS 'SELECT $1'",
            ):
                with pytest.raises(sa.exc.DBAPIError):
                    await session.execute(sa.text(statement))
                await session.rollback()
            await session.execute(sa.text("CREATE TEMP TABLE feedback (id bigint, status text)"))
            await session.execute(
                sa.text("INSERT INTO feedback VALUES (:id, 'rejected')"), {"id": feedback_id}
            )
            await session.execute(
                sa.text("""
                    CREATE FUNCTION pg_temp.clock_timestamp() RETURNS timestamptz
                    LANGUAGE sql AS 'SELECT ''1900-01-01''::timestamptz'
                """)
            )
            await session.execute(sa.text("SET search_path = pg_temp, public"))
            await session.commit()
        assert (
            await review_feedback(
                factory, session_hash=session_hash, feedback_id=feedback_id, decision="accepted"
            )
            == "handled"
        )
        with owner.connect() as conn:
            assert conn.execute(
                sa.text("SELECT status, handled_by FROM public.feedback WHERE id = :id"),
                {"id": feedback_id},
            ).one() == ("accepted", user_id)
            assert not conn.scalar(
                sa.text("""
                    SELECT has_function_privilege(
                        'public_api', 'vt_feedback_private.review_feedback(text,bigint,text)', 'EXECUTE')
                """)
            )
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.exec_driver_sql(f'REVOKE vt_feedback_review_caller FROM "{login}"')
            conn.exec_driver_sql(f'DROP ROLE "{login}"')


async def test_caller_cannot_commit_a_partial_function_call(review_case):
    _, owner, _, feedback_id, session_hash, review_factory = review_case
    async with review_factory() as session:
        result = await session.scalar(
            sa.text("""
                    SELECT vt_feedback_private.review_feedback(
                        CAST(:hash AS text), CAST(:id AS bigint), CAST(:decision AS text))
                """),
            {"hash": session_hash, "id": feedback_id, "decision": "accepted"},
        )
        assert result == "handled"
        await session.rollback()
    with owner.connect() as conn:
        assert conn.execute(
            sa.text("SELECT status, handled_by, handled_at FROM public.feedback WHERE id = :id"),
            {"id": feedback_id},
        ).one() == ("new", None, None)
        assert not conn.scalar(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM public.audit_log WHERE entity_type = 'feedback' AND entity_id = :id)"
            ),
            {"id": feedback_id},
        )


@pytest.mark.parametrize(
    ("session_hash", "feedback_id", "decision"),
    [
        (None, 1, "accepted"),
        ("a" * 64, None, "accepted"),
        ("a" * 64, 1, None),
        ("a" * 64 + "\n", 1, "accepted"),
        ("a" * 64, -1, "accepted"),
        ("a" * 64, 1, "new"),
    ],
)
async def test_database_function_rejects_invalid_arguments(
    review_case, session_hash, feedback_id, decision
):
    _, _, _, _, _, review_factory = review_case
    async with review_factory() as session:
        with pytest.raises(sa.exc.DBAPIError) as error:
            await session.execute(
                sa.text("""
                    SELECT vt_feedback_private.review_feedback(
                        CAST(:hash AS text), CAST(:id AS bigint), CAST(:decision AS text))
                """),
                {"hash": session_hash, "id": feedback_id, "decision": decision},
            )
        assert error.value.orig.sqlstate == "22023"


async def test_commit_failure_is_not_reported_as_handled(review_case):
    _factory, owner, _, feedback_id, session_hash, review_factory = review_case
    suffix = uuid4().hex
    function = f"vt_review_fail_{suffix}"
    trigger = f"vt_review_fail_{suffix}"
    with owner.begin() as conn:
        conn.exec_driver_sql(
            f"""
            CREATE FUNCTION public."{function}"() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.entity_type = 'feedback' AND NEW.entity_id = {feedback_id} THEN
                    RAISE EXCEPTION 'test deferred audit failure';
                END IF;
                RETURN NEW;
            END
            $$
            """
        )
        conn.exec_driver_sql(
            f'CREATE CONSTRAINT TRIGGER "{trigger}" AFTER INSERT ON public.audit_log '
            f'DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public."{function}"()'
        )
    try:
        with pytest.raises(sa.exc.DBAPIError, match="test deferred audit failure"):
            await review_feedback(
                review_factory,
                session_hash=session_hash,
                feedback_id=feedback_id,
                decision="accepted",
            )
        with owner.connect() as conn:
            assert conn.execute(
                sa.text(
                    "SELECT status, handled_by, handled_at FROM public.feedback WHERE id = :id"
                ),
                {"id": feedback_id},
            ).one() == ("new", None, None)
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(f'DROP TRIGGER "{trigger}" ON public.audit_log')
            conn.exec_driver_sql(f'DROP FUNCTION public."{function}"()')
