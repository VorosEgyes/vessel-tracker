"""HTTP feedback review against a dedicated disposable PostgreSQL cluster."""

import asyncio
import hashlib
import logging
import secrets
from pathlib import Path
from uuid import uuid4

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from duna.config import Settings
from duna.main import create_app


@pytest.fixture(scope="module")
def isolated_database(tmp_path_factory):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tmp_path_factory.mktemp("review-http") / "pg", cleanup_mode="delete"
    )
    patch = pytest.MonkeyPatch()
    try:
        url = server.get_uri().replace("postgresql://", "postgresql+asyncpg://", 1)
        patch.setenv("DATABASE_URL", url)
        patch.chdir(root)
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        config.config_file_name = None
        command.upgrade(config, "head")
        yield url
    finally:
        patch.undo()
        server.cleanup()


@pytest.fixture
def review_http(isolated_database, monkeypatch):
    url = sa.engine.make_url(isolated_database)
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    admin = f"vt_http_auth_{suffix}"
    review = f"vt_http_review_{suffix}"
    password = secrets.token_hex(32)
    tokens = [secrets.token_urlsafe(32), secrets.token_urlsafe(32)]
    with owner.begin() as conn:
        for role, grant in ((admin, "vt_session_reader"), (review, "vt_feedback_review_caller")):
            conn.exec_driver_sql(f"CREATE ROLE \"{role}\" LOGIN NOINHERIT PASSWORD '{password}'")
            conn.exec_driver_sql(f'GRANT "{grant}" TO "{role}"')
        user_ids = [
            conn.scalar(
                sa.text("""
                    INSERT INTO app_user (auth_provider, role, status, session_token_hash,
                                          session_expires_at)
                    VALUES ('oidc', :role, 'active', :hash, now() + interval '1 hour')
                    RETURNING id
                """),
                {
                    "role": role,
                    "hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
                },
            )
            for role, token in zip(("editor", "admin"), tokens, strict=True)
        ]
        feedback_id = conn.scalar(
            sa.text("INSERT INTO feedback (body) VALUES ('review HTTP test') RETURNING id")
        )
    settings = Settings(
        _env_file=None,
        database_url=isolated_database,
        admin_database_url=url.set(username=admin, password=password).render_as_string(
            hide_password=False
        ),
        feedback_review_database_url=url.set(username=review, password=password).render_as_string(
            hide_password=False
        ),
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    try:
        yield settings, owner, review, tokens, user_ids, feedback_id
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'feedback' AND entity_id = :id"),
                {"id": feedback_id},
            )
            conn.execute(sa.text("DELETE FROM feedback WHERE id = :id"), {"id": feedback_id})
            conn.execute(sa.text("DELETE FROM app_user WHERE id = ANY(:ids)"), {"ids": user_ids})
            for role in (admin, review):
                conn.exec_driver_sql(f'DROP ROLE "{role}"')
        owner.dispose()


async def headers(client, token):
    cookie = {"cookie": f"vt_session={token}"}
    response = await client.get("/api/admin/v1/csrf", headers=cookie)
    assert response.status_code == 200
    return {**cookie, "X-CSRF-Token": response.json()["csrf_token"]}


async def test_review_http_concurrent_decisions_are_atomic_and_audited(review_http):
    _, owner, _, tokens, user_ids, feedback_id = review_http
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        first, second = [await headers(client, token) for token in tokens]
        responses = await asyncio.gather(
            client.patch(
                f"/api/admin/v1/feedback/{feedback_id}",
                headers=first,
                json={"decision": "accepted"},
            ),
            client.patch(
                f"/api/admin/v1/feedback/{feedback_id}",
                headers=second,
                json={"decision": "rejected"},
            ),
        )
        assert sorted(response.status_code for response in responses) == [204, 409]
        assert all(response.headers["cache-control"] == "no-store" for response in responses)
        assert (
            await client.patch(
                "/api/admin/v1/feedback/9223372036854775807",
                headers=first,
                json={"decision": "accepted"},
            )
        ).status_code == 404
    with owner.connect() as conn:
        status, handler, timestamp = conn.execute(
            sa.text("SELECT status, handled_by, handled_at FROM feedback WHERE id = :id"),
            {"id": feedback_id},
        ).one()
        audit = conn.execute(
            sa.text("""
                SELECT actor_id, action, before, after FROM audit_log
                WHERE entity_type = 'feedback' AND entity_id = :id
            """),
            {"id": feedback_id},
        ).all()
    assert (status, handler) in (("accepted", user_ids[0]), ("rejected", user_ids[1]))
    assert timestamp is not None
    assert audit == [(handler, "UPDATE", {"status": "new"}, {"status": status})]


async def test_review_http_rejects_bad_session_csrf_and_input(review_http):
    _, owner, _, tokens, _, feedback_id = review_http
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        valid = await headers(client, tokens[0])
        path = f"/api/admin/v1/feedback/{feedback_id}"
        assert (await client.patch(path, json={"decision": "accepted"})).status_code == 401
        assert (
            await client.patch(
                path, headers={"cookie": f"vt_session={tokens[0]}"}, json={"decision": "accepted"}
            )
        ).status_code == 403
        assert (
            await client.patch(
                path, headers={**valid, "X-CSRF-Token": "invalid"}, json={"decision": "accepted"}
            )
        ).status_code == 403
        for invalid_path, body in (
            (path, {"decision": "new"}),
            (path, {"decision": "accepted", "session_hash": "forbidden"}),
            ("/api/admin/v1/feedback/9223372036854775808", {"decision": "accepted"}),
            ("/api/admin/v1/feedback/0", {"decision": "accepted"}),
        ):
            assert (await client.patch(invalid_path, headers=valid, json=body)).status_code == 422
        with owner.begin() as conn:
            conn.execute(
                sa.text("UPDATE app_user SET password_change_required = true WHERE id = :id"),
                {"id": review_http[4][0]},
            )
        assert (
            await client.patch(
                f"/api/admin/v1/feedback/{feedback_id}",
                headers=valid,
                json={"decision": "accepted"},
            )
        ).status_code == 403
        with owner.begin() as conn:
            conn.execute(
                sa.text("UPDATE app_user SET password_change_required = false WHERE id = :id"),
                {"id": review_http[4][0]},
            )
            conn.execute(
                sa.text(
                    "UPDATE app_user SET session_expires_at = now() - interval '1 second' "
                    "WHERE session_token_hash = :hash"
                ),
                {"hash": hashlib.sha256(tokens[0].encode("ascii")).hexdigest()},
            )
        assert (
            await client.patch(
                f"/api/admin/v1/feedback/{feedback_id}",
                headers=valid,
                json={"decision": "accepted"},
            )
        ).status_code == 401
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id})
            == "new"
        )


async def test_review_rechecks_session_inside_transaction(review_http, monkeypatch):
    _, owner, _, tokens, user_ids, feedback_id = review_http
    from duna.api import editor_feedback

    original = editor_feedback.review_feedback

    async def expire_before_review(*args, **kwargs):
        with owner.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE app_user SET session_expires_at = now() - interval '1 second' "
                    "WHERE id = :id"
                ),
                {"id": user_ids[0]},
            )
        return await original(*args, **kwargs)

    monkeypatch.setattr(editor_feedback, "review_feedback", expire_before_review)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        valid = await headers(client, tokens[0])
        response = await client.patch(
            f"/api/admin/v1/feedback/{feedback_id}", headers=valid, json={"decision": "accepted"}
        )
        assert response.status_code == 401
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


@pytest.mark.parametrize(
    "unsafe",
    [
        "table",
        "column",
        "schema",
        "membership",
        "inherit",
        "admin",
        "super",
        "caller",
        "builtin",
        "builtin_public",
        "builtin_public_dir",
        "no_membership",
        "no_execute",
        "direct_execute",
        "public_execute",
    ],
)
async def test_review_rejects_overprivileged_login(review_http, unsafe):
    _, owner, role, tokens, _, feedback_id = review_http
    changes = {
        "table": (
            f'GRANT SELECT ON public.feedback TO "{role}"',
            f'REVOKE SELECT ON public.feedback FROM "{role}"',
        ),
        "column": (
            f'GRANT SELECT (session_token_hash) ON public.app_user TO "{role}"',
            f'REVOKE SELECT (session_token_hash) ON public.app_user FROM "{role}"',
        ),
        "schema": (
            f'GRANT CREATE ON SCHEMA public TO "{role}"',
            f'REVOKE CREATE ON SCHEMA public FROM "{role}"',
        ),
        "membership": (
            f'GRANT vt_session_reader TO "{role}"',
            f'REVOKE vt_session_reader FROM "{role}"',
        ),
        "inherit": (f'ALTER ROLE "{role}" INHERIT', f'ALTER ROLE "{role}" NOINHERIT'),
        "admin": (
            f'GRANT vt_feedback_review_caller TO "{role}" WITH ADMIN OPTION',
            f'REVOKE ADMIN OPTION FOR vt_feedback_review_caller FROM "{role}"',
        ),
        "super": (f'ALTER ROLE "{role}" SUPERUSER', f'ALTER ROLE "{role}" NOSUPERUSER'),
        "caller": (
            "GRANT SELECT ON public.feedback TO vt_feedback_review_caller",
            "REVOKE SELECT ON public.feedback FROM vt_feedback_review_caller",
        ),
        "builtin": (
            f'GRANT EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) TO "{role}"',
            f'REVOKE EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) FROM "{role}"',
        ),
        "builtin_public": (
            "GRANT EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) FROM PUBLIC",
        ),
        "builtin_public_dir": (
            "GRANT EXECUTE ON FUNCTION pg_catalog.pg_ls_dir(text) TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION pg_catalog.pg_ls_dir(text) FROM PUBLIC",
        ),
        "no_membership": (
            f'REVOKE vt_feedback_review_caller FROM "{role}"',
            f'GRANT vt_feedback_review_caller TO "{role}"',
        ),
        "no_execute": (
            "REVOKE EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
            "FROM vt_feedback_review_caller",
            "GRANT EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
            "TO vt_feedback_review_caller",
        ),
        "direct_execute": (
            "GRANT EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
            f'TO "{role}"',
            "REVOKE EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
            f'FROM "{role}"',
        ),
        "public_execute": (
            "GRANT EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
            "TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
            "FROM PUBLIC",
        ),
    }
    grant, revoke = changes[unsafe]
    with owner.begin() as conn:
        conn.exec_driver_sql(grant)
        if unsafe.startswith("builtin_public"):
            function = grant.split("FUNCTION ", 1)[1].split(" TO ", 1)[0]
            for principal in (role, "vt_feedback_review_caller"):
                assert conn.scalar(
                    sa.text("SELECT pg_catalog.has_function_privilege(:role, :func, 'EXECUTE')"),
                    {"role": principal, "func": function},
                )
    try:
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
        ):
            valid = await headers(client, tokens[0])
            assert (
                await client.patch(
                    f"/api/admin/v1/feedback/{feedback_id}",
                    headers=valid,
                    json={"decision": "accepted"},
                )
            ).status_code == 503
        with owner.connect() as conn:
            assert (
                conn.scalar(
                    sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id}
                )
                == "new"
            )
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(revoke)


async def test_review_rejects_other_accessible_security_definer(review_http):
    _, owner, _, tokens, _, feedback_id = review_http
    with owner.begin() as conn:
        conn.exec_driver_sql(
            "CREATE FUNCTION public.review_http_extra() RETURNS integer "
            "LANGUAGE sql SECURITY DEFINER AS 'SELECT 1'"
        )
    try:
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
        ):
            valid = await headers(client, tokens[0])
            assert (
                await client.patch(
                    f"/api/admin/v1/feedback/{feedback_id}",
                    headers=valid,
                    json={"decision": "accepted"},
                )
            ).status_code == 503
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql("DROP FUNCTION public.review_http_extra()")


@pytest.mark.parametrize("unsafe", ["parameters", "echo"])
async def test_review_rejects_unsafe_engine_logging(review_http, unsafe, caplog):
    _, _, _, tokens, _, feedback_id = review_http
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        valid = await headers(client, tokens[0])
        engine = app.state.feedback_review_session_factory.kw["bind"]
        statements = []

        @sa.event.listens_for(engine.sync_engine, "before_cursor_execute")
        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        if unsafe == "parameters":
            engine.sync_engine.hide_parameters = False
        else:
            engine.echo = True
        response = await client.patch(
            f"/api/admin/v1/feedback/{feedback_id}", headers=valid, json={"decision": "accepted"}
        )
        assert response.status_code == 503
        assert statements == []
    assert hashlib.sha256(tokens[0].encode("ascii")).hexdigest() not in caplog.text


@pytest.mark.parametrize("setting", ["missing", "bad_url", "same_login", "connection_failure"])
async def test_review_unavailable_configuration_fails_closed(review_http, monkeypatch, setting):
    settings, _, _, tokens, _, feedback_id = review_http
    if setting == "missing":
        value = None
    elif setting == "bad_url":
        value = SecretStr("invalid")
    elif setting == "same_login":
        value = SecretStr(settings.admin_database_url)
    else:
        url = sa.engine.make_url(settings.feedback_review_database_url.get_secret_value())
        value = SecretStr(
            url.set(database="nonexistent_review_database").render_as_string(hide_password=False)
        )
    settings = settings.model_copy(update={"feedback_review_database_url": value})
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        valid = await headers(client, tokens[0])
        response = await client.patch(
            f"/api/admin/v1/feedback/{feedback_id}", headers=valid, json={"decision": "accepted"}
        )
        assert response.status_code == 503


async def test_review_failure_never_logs_hash(review_http, monkeypatch, caplog):
    _, _, _, tokens, _, feedback_id = review_http
    from duna.api import editor_feedback

    async def fail(*args, **kwargs):
        raise sa.exc.OperationalError(
            "private sql", {"hash": kwargs["session_hash"]}, Exception("private")
        )

    monkeypatch.setattr(editor_feedback, "review_feedback", fail)
    monkeypatch.setattr(editor_feedback.logger, "disabled", False)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        valid = await headers(client, tokens[0])
        caplog.set_level(logging.INFO)
        response = await client.patch(
            f"/api/admin/v1/feedback/{feedback_id}", headers=valid, json={"decision": "accepted"}
        )
        assert response.status_code == 503
    assert "Feedback review unavailable" in caplog.text
    assert "private sql" not in caplog.text
    assert hashlib.sha256(tokens[0].encode("ascii")).hexdigest() not in caplog.text
    assert tokens[0] not in caplog.text


async def test_review_audit_failure_rolls_back_and_hides_hash(review_http, caplog, monkeypatch):
    _, owner, _, tokens, _, feedback_id = review_http
    monkeypatch.setattr(logging.getLogger("sqlalchemy.engine.Engine"), "disabled", False)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        valid = await headers(client, tokens[0])
        caplog.set_level(logging.INFO, logger="sqlalchemy.engine.Engine")
        with owner.begin() as conn:
            conn.execute(
                sa.text("""
                    REVOKE INSERT (actor_id, action, entity_type, entity_id, before, after)
                    ON public.audit_log FROM vt_feedback_review_owner
                """)
            )
        try:
            response = await client.patch(
                f"/api/admin/v1/feedback/{feedback_id}",
                headers=valid,
                json={"decision": "accepted"},
            )
            assert response.status_code == 503
        finally:
            with owner.begin() as conn:
                conn.execute(
                    sa.text("""
                        GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
                        ON public.audit_log TO vt_feedback_review_owner
                    """)
                )
    with owner.connect() as conn:
        assert conn.execute(
            sa.text("SELECT status, handled_by, handled_at FROM feedback WHERE id = :id"),
            {"id": feedback_id},
        ).one() == ("new", None, None)
        assert not conn.scalar(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM audit_log WHERE entity_type = 'feedback' AND entity_id = :id)"
            ),
            {"id": feedback_id},
        )
    assert "review_feedback(" in caplog.text
    assert "SQL parameters hidden due to hide_parameters=True" in caplog.text
    assert hashlib.sha256(tokens[0].encode("ascii")).hexdigest() not in caplog.text
    assert tokens[0] not in caplog.text
