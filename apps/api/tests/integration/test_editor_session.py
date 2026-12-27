"""Editor sessions are checked using the restricted PostgreSQL role."""

import hashlib
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Annotated
from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from duna.api.auth import (
    EditorIdentity,
    get_current_editor,
    require_authenticated_csrf,
    require_editor_csrf,
)
from duna.api.auth import router as auth_router
from duna.config import Settings
from duna.db.session import (
    create_admin_engine,
    create_feedback_reader_engine,
    create_session_factory,
    get_admin_session,
)
from duna.main import create_app

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.fixture
def editor_sessions():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    tokens = {
        name: secrets.token_urlsafe(32)
        for name in ("editor", "admin", "expired", "disabled", "pending")
    }
    ids = []
    try:
        with engine.begin() as conn:
            for name, token in tokens.items():
                ids.append(
                    conn.scalar(
                        sa.text("""
                            INSERT INTO app_user
                                (auth_provider, role, status, session_token_hash, session_expires_at,
                                 password_change_required)
                            VALUES ('oidc', :role, :status, :token_hash, :expires, :pending)
                            RETURNING id
                        """),
                        {
                            "role": "admin" if name == "admin" else "editor",
                            "status": "disabled" if name == "disabled" else "active",
                            "token_hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
                            "pending": name == "pending",
                            "expires": datetime.now(UTC)
                            + timedelta(hours=-1 if name == "expired" else 1),
                        },
                    )
                )
        yield tokens
    finally:
        with engine.begin() as conn:
            for user_id in ids:
                conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": user_id})
        engine.dispose()


@pytest.fixture
def restricted_login():
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    engine = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    role = f"vt_editor_{uuid4().hex}"
    password = secrets.token_hex(32)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE ROLE \"{role}\" LOGIN NOINHERIT PASSWORD '{password}'")
            conn.exec_driver_sql(f'GRANT vt_session_reader TO "{role}"')
        yield url.set(username=role, password=password).render_as_string(hide_password=False)
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP ROLE IF EXISTS "{role}"')
        engine.dispose()


@pytest.fixture
def feedback_reader_login():
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    engine = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    role = f"vt_feedback_{uuid4().hex}"
    password = secrets.token_hex(32)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE ROLE \"{role}\" LOGIN NOINHERIT PASSWORD '{password}'")
            conn.exec_driver_sql(f'GRANT vt_feedback_reader TO "{role}"')
        yield url.set(username=role, password=password).render_as_string(hide_password=False)
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP ROLE IF EXISTS "{role}"')
        engine.dispose()


def test_editor_feedback_reading(
    editor_sessions, restricted_login, feedback_reader_login, monkeypatch
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"],
        admin_database_url=restricted_login,
        feedback_reader_database_url=feedback_reader_login,
        cors_origins=["https://editor.example"],
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    ids = []
    try:
        with owner.begin() as conn:
            vessel_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'duna',
                            (SELECT code FROM country LIMIT 1))
                    RETURNING id
                """),
                {"slug": f"feedback-reader-{uuid4().hex}"},
            )
            for index in range(3):
                ids.append(
                    conn.scalar(
                        sa.text("""
                            INSERT INTO feedback
                                (vessel_id, subject, category, body, status, handled_at)
                            VALUES (:vessel, 'data_correction', 'data_correction', :body,
                                    :status, CASE WHEN :status = 'new' THEN NULL ELSE now() END)
                            RETURNING id
                        """),
                        {
                            "vessel": vessel_id if index == 0 else None,
                            "body": f"<script>feedback {index}</script>",
                            "status": "accepted" if index == 2 else "new",
                        },
                    )
                )
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})

        with TestClient(create_app()) as client:
            for name in ("editor", "admin"):
                cookie = {"cookie": f"vt_session={editor_sessions[name]}"}
                response = client.get(
                    "/api/admin/v1/feedback?status=new&per_page=1", headers=cookie
                )
                assert response.status_code == 200
                assert response.headers["cache-control"] == "no-store"
                assert "Cookie" in response.headers["vary"]
                assert response.json()["data"][0]["id"] == ids[1]
                assert response.json()["data"][0]["id_text"] == str(ids[1])
                assert response.json()["meta"]["has_more"] is True
                assert response.json()["meta"]["total"] == 2
                response = client.get(
                    "/api/admin/v1/feedback?status=new&per_page=1&page=2", headers=cookie
                )
                assert response.json()["data"][0]["id"] == ids[0]
                assert response.json()["meta"]["total"] == 2
                accepted = client.get("/api/admin/v1/feedback?status=accepted", headers=cookie)
                assert accepted.status_code == 200
                assert accepted.json()["data"][0]["id"] == ids[2]
                assert accepted.json()["meta"]["total"] == 1
                detail = client.get(f"/api/admin/v1/feedback/{ids[0]}", headers=cookie)
                assert detail.status_code == 200
                assert (
                    client.get(f"/api/admin/v1/feedback/{ids[0]:020d}", headers=cookie).status_code
                    == 200
                )
                assert detail.json()["data"]["vessel_id"] is None
                assert detail.json()["data"]["vessel_id_text"] is None
                assert detail.json()["data"]["body"] == "<script>feedback 0</script>"
                for path, code in (
                    ("/api/admin/v1/feedback?status=other", 422),
                    ("/api/admin/v1/feedback?page=9223372036854775807&per_page=100", 422),
                    ("/api/admin/v1/feedback/0", 422),
                    ("/api/admin/v1/feedback/9223372036854775808", 422),
                    ("/api/admin/v1/feedback/9223372036854775807", 404),
                ):
                    response = client.get(path, headers=cookie)
                    assert response.status_code == code
                    assert response.headers["cache-control"] == "no-store"
            for name, code in (("expired", 401), ("disabled", 401), ("pending", 403)):
                response = client.get(
                    "/api/admin/v1/feedback",
                    headers={"cookie": f"vt_session={editor_sessions[name]}"},
                )
                assert response.status_code == code
                assert response.headers["cache-control"] == "no-store"
            assert client.get("/api/admin/v1/feedback").status_code == 401
            for origin in ("https://editor.example", "https://untrusted.example"):
                response = client.options(
                    "/api/admin/v1/feedback",
                    headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
                )
                assert response.status_code == (200 if origin == "https://editor.example" else 400)
                assert response.headers["cache-control"] == "no-store"
                assert "Cookie" in response.headers["vary"]
    finally:
        with owner.begin() as conn:
            conn.execute(sa.text("DELETE FROM feedback WHERE id = ANY(:ids)"), {"ids": ids})
        owner.dispose()


def test_editor_feedback_preserves_bigint_identifiers(
    editor_sessions, restricted_login, feedback_reader_login, monkeypatch
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"],
        admin_database_url=restricted_login,
        feedback_reader_database_url=feedback_reader_login,
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    identifier = 9_223_372_036_854_775_807
    created = False
    try:
        with owner.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO vessel (id, slug, vessel_type_code, operating_area, flag_country_code)
                    OVERRIDING SYSTEM VALUE
                    VALUES (:id, :slug, (SELECT code FROM vessel_type LIMIT 1), 'duna',
                            (SELECT code FROM country LIMIT 1))
                """),
                {"id": identifier, "slug": f"feedback-bigint-{uuid4().hex}"},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO feedback (id, vessel_id, body) OVERRIDING SYSTEM VALUE
                    VALUES (:id, :id, 'bigint feedback')
                """),
                {"id": identifier},
            )
        created = True
        with TestClient(create_app()) as client:
            cookie = {"cookie": f"vt_session={editor_sessions['editor']}"}
            response = client.get("/api/admin/v1/feedback?per_page=1", headers=cookie)
            assert response.status_code == 200
            assert response.json()["data"][0]["id_text"] == str(identifier)
            assert response.json()["data"][0]["vessel_id_text"] == str(identifier)
            detail = client.get(f"/api/admin/v1/feedback/{identifier}", headers=cookie)
            assert detail.status_code == 200
            assert detail.json()["data"]["id"] == identifier
            assert detail.json()["data"]["id_text"] == str(identifier)
            assert detail.json()["data"]["vessel_id_text"] == str(identifier)
    finally:
        if created:
            with owner.begin() as conn:
                conn.execute(sa.text("DELETE FROM feedback WHERE id = :id"), {"id": identifier})
                conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": identifier})
        owner.dispose()


async def test_feedback_reader_role_is_limited(feedback_reader_login):
    engine = create_feedback_reader_engine(feedback_reader_login)
    try:
        async with create_session_factory(engine)() as session:
            assert await session.scalar(sa.text("SELECT current_user")) == "vt_feedback_reader"
            for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert not await session.scalar(
                    sa.text("SELECT has_table_privilege(current_user, 'public.feedback', :priv)"),
                    {"priv": privilege},
                )
            for column in ("user_id", "handled_by"):
                assert not await session.scalar(
                    sa.text("""
                        SELECT has_column_privilege(current_user, 'public.feedback', :col, 'SELECT')
                    """),
                    {"col": column},
                )
            assert not await session.scalar(
                sa.text(
                    "SELECT has_any_column_privilege(current_user, 'public.app_user', 'SELECT')"
                )
            )
            with pytest.raises(sa.exc.DBAPIError) as denied:
                await session.execute(sa.text("UPDATE feedback SET body = body WHERE false"))
            assert denied.value.orig.sqlstate == "42501"
    finally:
        await engine.dispose()


def test_unconfigured_editor_feedback_returns_no_store(
    editor_sessions, restricted_login, monkeypatch
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"],
        admin_database_url=restricted_login,
        feedback_reader_database_url=None,
        cors_origins=["https://editor.example"],
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    with TestClient(create_app()) as client:
        response = client.get(
            "/api/admin/v1/feedback",
            headers={"cookie": f"vt_session={editor_sessions['editor']}"},
        )
        assert response.status_code == 503
        assert response.headers["cache-control"] == "no-store"
        assert "Cookie" in response.headers["vary"]


def test_feedback_reader_refuses_sql_debug_logging(
    editor_sessions, restricted_login, feedback_reader_login, monkeypatch, caplog
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"],
        admin_database_url=restricted_login,
        feedback_reader_database_url=feedback_reader_login,
        cors_origins=["https://editor.example"],
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    monkeypatch.setattr(logging.getLogger("duna.main"), "disabled", False)
    monkeypatch.setattr(logging.getLogger("sqlalchemy.engine.Engine"), "disabled", False)
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine.Engine")
    app = create_app()
    app.dependency_overrides[get_current_editor] = lambda: EditorIdentity(1, "editor", "hu")
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(
            "/api/admin/v1/feedback",
            headers={"cookie": f"vt_session={editor_sessions['editor']}"},
        )
    # **A KONFIGURACIOS HIBA 503** (a `get_admin_session` mintaja) ->
    # **nem 500** -> **a keszoleget egy konfiguracio hiba, nem a
    # felhasznalo hibaja**.
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert "Unsafe editor feedback logging configuration" in caplog.text
    assert "SELECT id, vessel_id, subject" not in caplog.text


def test_feedback_pagination_goes_beyond_ten_thousand_pages(
    editor_sessions, restricted_login, feedback_reader_login, monkeypatch
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"],
        admin_database_url=restricted_login,
        feedback_reader_database_url=feedback_reader_login,
        cors_origins=["https://editor.example"],
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    marker = f"feedback-pagination-{uuid4().hex}"
    try:
        with owner.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO feedback (body, status)
                    SELECT :body, 'new' FROM generate_series(1, 10001)
                """).bindparams(body=marker)
            )
        with TestClient(create_app()) as client:
            headers = {"cookie": f"vt_session={editor_sessions['editor']}"}
            page = client.get(
                "/api/admin/v1/feedback?status=new&per_page=1&page=10000", headers=headers
            )
            assert page.status_code == 200
            assert page.json()["meta"]["has_more"] is True
            next_page = client.get(
                "/api/admin/v1/feedback?status=new&per_page=1&page=10001", headers=headers
            )
            assert next_page.status_code == 200
            assert next_page.json()["data"][0]["body"] == marker
    finally:
        with owner.begin() as conn:
            conn.execute(sa.text("DELETE FROM feedback WHERE body = :body"), {"body": marker})
        owner.dispose()


def test_editor_authentication_and_database_role(editor_sessions, restricted_login, monkeypatch):
    monkeypatch.setattr(
        "duna.db.session.get_settings",
        lambda: SimpleNamespace(admin_database_url=restricted_login),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_admin_engine()
        assert engine is not None
        app.state.admin_session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(lifespan=lifespan)

    @app.get("/editor")
    async def editor(
        identity: Annotated[EditorIdentity, Depends(get_current_editor)],
        session: Annotated[AsyncSession, Depends(get_admin_session)],
    ):
        role = await session.scalar(sa.text("SELECT current_user"))
        password_access = await session.scalar(
            sa.text("SELECT has_column_privilege('app_user', 'password_hash', 'SELECT')")
        )
        session_write_access = await session.scalar(
            sa.text("SELECT has_any_column_privilege('app_user', 'UPDATE')")
        )
        with pytest.raises(sa.exc.DBAPIError) as denied:
            await session.execute(
                sa.text("UPDATE app_user SET session_expires_at = session_expires_at WHERE false")
            )
        assert denied.value.orig.sqlstate == "42501"
        await session.rollback()
        await session.commit()
        role_after_commit = await session.scalar(sa.text("SELECT current_user"))
        await session.rollback()
        role_after_rollback = await session.scalar(sa.text("SELECT current_user"))
        return {
            "role": identity.role,
            "database_role": role,
            "role_after_commit": role_after_commit,
            "role_after_rollback": role_after_rollback,
            "password_access": password_access,
            "session_write_access": session_write_access,
        }

    with TestClient(app) as client:
        for role in ("editor", "admin"):
            response = client.get(
                "/editor", headers={"cookie": f"vt_session={editor_sessions[role]}"}
            )
            assert response.status_code == 200
            assert response.json() == {
                "role": role,
                "database_role": "vt_session_reader",
                "role_after_commit": "vt_session_reader",
                "role_after_rollback": "vt_session_reader",
                "password_access": False,
                "session_write_access": False,
            }
        for token in (
            "",
            "invalid",
            secrets.token_urlsafe(32),
            editor_sessions["expired"],
            editor_sessions["disabled"],
        ):
            response = client.get("/editor", headers={"cookie": f"vt_session={token}"})
            assert response.status_code == 401


def test_editor_authentication_hides_session_hash_from_sql_logs(
    editor_sessions, restricted_login, monkeypatch, caplog
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"], admin_database_url=restricted_login
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    token = editor_sessions["editor"]
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    monkeypatch.setattr(logging.getLogger("sqlalchemy.engine.Engine"), "disabled", False)
    caplog.set_level(logging.INFO, logger="sqlalchemy.engine.Engine")
    with TestClient(create_app()) as client:
        response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200
    assert "WHERE session_token_hash" in caplog.text
    assert "SQL parameters hidden due to hide_parameters=True" in caplog.text
    assert token_hash not in caplog.text
    assert token not in caplog.text


@pytest.mark.parametrize("unsafe", ["parameters", "echo", "debug"])
def test_editor_authentication_rejects_unsafe_sql_logging(
    editor_sessions, restricted_login, monkeypatch, caplog, unsafe
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"], admin_database_url=restricted_login
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    token = editor_sessions["editor"]
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    monkeypatch.setattr(logging.getLogger("duna.db.session"), "disabled", False)
    monkeypatch.setattr(logging.getLogger("sqlalchemy.engine.Engine"), "disabled", False)
    statements = []
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        engine = client.app.state.admin_session_factory.kw["bind"]

        @sa.event.listens_for(engine.sync_engine, "before_cursor_execute")
        def capture_statement(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        if unsafe == "parameters":
            engine.sync_engine.hide_parameters = False
        elif unsafe == "echo":
            engine.echo = True
        else:
            caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine.Engine")
        response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert statements == []
    assert "Unsafe editor authentication logging configuration" in caplog.text
    assert token_hash not in caplog.text
    assert token not in caplog.text
    assert token_hash not in response.text


def test_editor_authentication_sql_exception_hides_session_hash(
    editor_sessions, restricted_login, monkeypatch, caplog
):
    settings = Settings(
        database_url=os.environ["DATABASE_URL"], admin_database_url=restricted_login
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
    monkeypatch.setattr(
        "duna.api.auth.text",
        lambda _sql: sa.text("SELECT CAST(:token_hash AS text) FROM nonexistent_editor_auth_test"),
    )
    token = editor_sessions["editor"]
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    monkeypatch.setattr(logging.getLogger("duna.api.auth"), "disabled", False)
    monkeypatch.setattr(logging.getLogger("sqlalchemy.engine.Engine"), "disabled", False)
    caplog.set_level(logging.INFO, logger="sqlalchemy.engine.Engine")
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert "Editor authentication database unavailable" in caplog.text
    assert "nonexistent_editor_auth_test" not in caplog.text or (
        "SQL parameters hidden due to hide_parameters=True" in caplog.text
    )
    assert "SQL parameters hidden due to hide_parameters=True" in caplog.text
    assert token_hash not in caplog.text
    assert token not in caplog.text
    assert token_hash not in response.text


def test_csrf_reports_a_pending_password_change(editor_sessions, restricted_login, monkeypatch):
    monkeypatch.setattr(
        "duna.db.session.get_settings",
        lambda: SimpleNamespace(admin_database_url=restricted_login),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_admin_engine()
        assert engine is not None
        app.state.admin_session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.include_router(auth_router, prefix="/api/admin/v1")

    with TestClient(app) as client:
        pending = client.get(
            "/api/admin/v1/csrf",
            headers={"cookie": f"vt_session={editor_sessions['pending']}"},
        )
        assert pending.status_code == 200
        assert pending.json()["password_change_required"] is True
        assert pending.json()["email"] is None
        assert pending.json()["role"] == "editor"
        editor = client.get(
            "/api/admin/v1/csrf",
            headers={"cookie": f"vt_session={editor_sessions['editor']}"},
        )
        assert editor.status_code == 200
        assert editor.json()["password_change_required"] is False


def test_csrf_reports_the_signed_in_email_and_role(restricted_login, monkeypatch):
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    token = secrets.token_urlsafe(32)
    email = f"identity-{uuid4().hex[:8]}@editor.example.test"
    user_id = None
    try:
        with owner.begin() as conn:
            user_id = conn.scalar(
                sa.text("""
                    INSERT INTO app_user
                        (email, auth_provider, role, status, session_token_hash,
                         session_expires_at)
                    VALUES (:email, 'oidc', 'admin', 'active', :token_hash,
                            now() + interval '1 hour')
                    RETURNING id
                """),
                {
                    "email": email,
                    "token_hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
                },
            )
        monkeypatch.setattr(
            "duna.db.session.get_settings",
            lambda: SimpleNamespace(admin_database_url=restricted_login),
        )

        @asynccontextmanager
        async def lifespan(app: FastAPI):
            engine = create_admin_engine()
            assert engine is not None
            app.state.admin_session_factory = create_session_factory(engine)
            try:
                yield
            finally:
                await engine.dispose()

        app = FastAPI(lifespan=lifespan)
        app.include_router(auth_router, prefix="/api/admin/v1")

        with TestClient(app) as client:
            response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
        assert response.status_code == 200
        assert response.json()["email"] == email
        assert response.json()["role"] == "admin"
    finally:
        if user_id is not None:
            with owner.begin() as conn:
                conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": user_id})
        owner.dispose()


def test_csrf_is_bound_to_an_active_session(editor_sessions, restricted_login, monkeypatch):
    monkeypatch.setattr(
        "duna.db.session.get_settings",
        lambda: SimpleNamespace(admin_database_url=restricted_login),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_admin_engine()
        assert engine is not None
        app.state.admin_session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.include_router(auth_router, prefix="/api/admin/v1")

    @app.post("/write")
    async def write(identity: Annotated[EditorIdentity, Depends(require_editor_csrf)]):
        return {"role": identity.role}

    def cookie(token):
        return {"cookie": f"vt_session={token}"}

    with TestClient(app) as client:
        editor_cookie = cookie(editor_sessions["editor"])
        admin_cookie = cookie(editor_sessions["admin"])
        issued = client.get("/api/admin/v1/csrf", headers=editor_cookie)
        assert issued.status_code == 200
        assert issued.headers["cache-control"] == "no-store"
        assert issued.headers["vary"] == "Cookie"
        csrf = issued.json()["csrf_token"]
        other = client.get("/api/admin/v1/csrf", headers=admin_cookie).json()["csrf_token"]
        assert csrf != other
        assert (
            client.post("/write", headers={**editor_cookie, "X-CSRF-Token": csrf}).status_code
            == 200
        )
        for invalid in ("", "invalid", other, secrets.token_urlsafe(32)):
            response = client.post("/write", headers={**editor_cookie, "X-CSRF-Token": invalid})
            assert response.status_code == 403
        response = client.post(
            "/write",
            headers=[
                (b"cookie", f"vt_session={editor_sessions['editor']}".encode("ascii")),
                (b"x-csrf-token", "é".encode()),
            ],
        )
        assert response.status_code == 403
        assert client.post("/write", headers=editor_cookie).status_code == 403
        for invalid_session in ("", editor_sessions["expired"], editor_sessions["disabled"]):
            assert (
                client.get("/api/admin/v1/csrf", headers=cookie(invalid_session)).status_code == 401
            )
            response = client.post(
                "/write", headers={**cookie(invalid_session), "X-CSRF-Token": csrf}
            )
            assert response.status_code == 401

        replacement = secrets.token_urlsafe(32)
        url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
        engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
        try:
            with engine.begin() as conn:
                conn.execute(
                    sa.text("""
                        UPDATE app_user SET session_token_hash = :replacement
                        WHERE session_token_hash = :old
                    """),
                    {
                        "replacement": hashlib.sha256(replacement.encode("ascii")).hexdigest(),
                        "old": hashlib.sha256(
                            editor_sessions["editor"].encode("ascii")
                        ).hexdigest(),
                    },
                )
        finally:
            engine.dispose()
        assert (
            client.post("/write", headers={**editor_cookie, "X-CSRF-Token": csrf}).status_code
            == 401
        )
        assert (
            client.post("/write", headers={**cookie(replacement), "X-CSRF-Token": csrf}).status_code
            == 403
        )
        new_csrf = client.get("/api/admin/v1/csrf", headers=cookie(replacement)).json()[
            "csrf_token"
        ]
        assert new_csrf != csrf
        assert (
            client.post(
                "/write", headers={**cookie(replacement), "X-CSRF-Token": new_csrf}
            ).status_code
            == 200
        )


def test_required_password_change_blocks_editor_operations(
    editor_sessions, restricted_login, monkeypatch
):
    monkeypatch.setattr(
        "duna.db.session.get_settings",
        lambda: SimpleNamespace(admin_database_url=restricted_login),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_admin_engine()
        assert engine is not None
        app.state.admin_session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.include_router(auth_router, prefix="/api/admin/v1")

    @app.get("/editor")
    async def editor(identity: Annotated[EditorIdentity, Depends(get_current_editor)]):
        return {"role": identity.role}

    @app.post("/write")
    async def write(identity: Annotated[EditorIdentity, Depends(require_editor_csrf)]):
        return {"role": identity.role}

    @app.post("/password-change-guard")
    async def password_change_guard(
        identity: Annotated[EditorIdentity, Depends(require_authenticated_csrf)],
    ):
        return {"role": identity.role}

    with TestClient(app) as client:
        token = editor_sessions["pending"]
        headers = {"cookie": f"vt_session={token}"}
        csrf = client.get("/api/admin/v1/csrf", headers=headers)
        assert csrf.status_code == 200
        assert client.post("/password-change-guard", headers=headers).status_code == 403
        assert (
            client.post(
                "/password-change-guard",
                headers={**headers, "X-CSRF-Token": secrets.token_urlsafe(32)},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/password-change-guard",
                headers={**headers, "X-CSRF-Token": csrf.json()["csrf_token"]},
            ).status_code
            == 200
        )
        for invalid_session in ("expired", "disabled"):
            assert (
                client.post(
                    "/password-change-guard",
                    headers={
                        "cookie": f"vt_session={editor_sessions[invalid_session]}",
                        "X-CSRF-Token": csrf.json()["csrf_token"],
                    },
                ).status_code
                == 401
            )
        assert client.get("/editor", headers=headers).status_code == 403
        response = client.post(
            "/write", headers={**headers, "X-CSRF-Token": csrf.json()["csrf_token"]}
        )
        assert response.status_code == 403
        assert response.json()["detail"] == "Password change required"
        url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
        engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
        try:
            with engine.begin() as conn:
                conn.execute(
                    sa.text("""
                        UPDATE app_user SET password_change_required = false
                        WHERE session_token_hash = :token_hash
                    """),
                    {"token_hash": hashlib.sha256(token.encode("ascii")).hexdigest()},
                )
        finally:
            engine.dispose()
        assert client.get("/editor", headers=headers).status_code == 200
        assert (
            client.post(
                "/write", headers={**headers, "X-CSRF-Token": csrf.json()["csrf_token"]}
            ).status_code
            == 200
        )
