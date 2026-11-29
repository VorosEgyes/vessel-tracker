"""Real HTTP login against exclusively test-owned migrated PostgreSQL and logins."""

import hashlib
import logging
import os
import secrets
from pathlib import Path
from uuid import uuid4

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr

from duna.api import auth
from duna.config import Settings
from duna.db import session as db_session
from duna.main import create_app
from duna.services import editor_login
from duna.services.passwords import hash_password


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".login-http-db-{uuid4().hex[:8]}"
    server = pgserver.get_server(directory, cleanup_mode="delete")
    url = sa.engine.make_url(server.get_uri()).set(drivername="postgresql+psycopg")
    owner = sa.create_engine(url, poolclass=sa.pool.NullPool)
    previous_url = os.environ.get("DATABASE_URL")
    try:
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        command.upgrade(config, "head")
        urls = {}
        with owner.begin() as conn:
            for role in ("vt_login_session", "vt_login_limiter", "vt_session_reader"):
                login = f"login_http_{role}"
                password = secrets.token_hex(32)
                conn.exec_driver_sql(
                    f"CREATE ROLE \"{login}\" LOGIN NOINHERIT PASSWORD '{password}'"
                )
                conn.exec_driver_sql(f'GRANT "{role}" TO "{login}"')
                conn.exec_driver_sql(f'ALTER ROLE "{login}" SET log_error_verbosity = terse')
                urls[role] = url.set(
                    drivername="postgresql+asyncpg", username=login, password=password
                ).render_as_string(hide_password=False)
        yield (
            owner,
            urls,
            url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False),
        )
    finally:
        if previous_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous_url
        owner.dispose()
        server.cleanup()


@pytest.fixture
def login_client(database, monkeypatch):
    owner, urls, owner_url = database
    settings = Settings(
        _env_file=None,
        database_url=owner_url,
        admin_database_url=urls["vt_session_reader"],
        anon_database_url=None,
        feedback_reader_database_url=None,
        feedback_review_database_url=None,
        feedback_limiter_mode="local",
        feedback_limiter_database_url=None,
        feedback_limiter_secret=None,
        feedback_limiter_trusted_proxy_cidrs=None,
        translation_reader_database_url=None,
        login_enabled=True,
        login_session_database_url=SecretStr(urls["vt_login_session"]),
        login_limiter_database_url=SecretStr(urls["vt_login_limiter"]),
        login_limiter_secret=SecretStr(secrets.token_hex(32)),
        login_trusted_proxy_cidrs="",
        login_origins=["https://editor.example.test"],
        cors_origins=["https://editor.example.test"],
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    password = "a test-only password 123"
    email = f"login-http-{uuid4().hex}@example.test"
    with owner.begin() as conn:
        user_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user (email, password_hash, role, status)
                VALUES (:email, :hash, 'editor', 'active') RETURNING id
            """),
            {"email": email, "hash": hash_password(password)},
        )
        conn.execute(sa.text("DELETE FROM login_attempt_limit"))
    try:
        with TestClient(
            create_app(), base_url="https://editor.example.test", client=("192.0.2.1", 1234)
        ) as client:
            yield client, owner, user_id, email, password, settings
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"),
                {"id": user_id},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": user_id})


def post(client, email, password, **kwargs):
    return client.post(
        "/api/admin/v1/login",
        json={"email": email, "password": password},
        headers={"Origin": "https://editor.example.test"},
        **kwargs,
    )


def test_login_commits_private_audit_cookie_and_authenticates(login_client):
    client, owner, user_id, email, password, _ = login_client
    response = post(client, f" {email.upper()} ", password)
    assert response.status_code == 204, response.text
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Domain=" not in cookie and "Path=/" in cookie
    token = client.cookies["vt_session"]
    with owner.connect() as conn:
        assert conn.execute(
            sa.text("""
                SELECT session_token_hash, session_expires_at > now(),
                  last_login_at IS NOT NULL FROM app_user WHERE id = :id
            """),
            {"id": user_id},
        ).one() == (hashlib.sha256(token.encode("ascii")).hexdigest(), True, True)
        assert conn.execute(
            sa.text(
                "SELECT actor_id, after FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"
            ),
            {"id": user_id},
        ).one() == (user_id, {"operation": "local_login"})
        assert conn.scalar(sa.text("SELECT count(*) FROM login_attempt_limit")) == 2
    csrf = client.get("/api/admin/v1/csrf")
    assert csrf.status_code == 200
    assert token not in csrf.text


def test_invalid_and_disabled_accounts_run_same_verification(login_client, monkeypatch):
    client, owner, user_id, email, password, _ = login_client
    calls = []
    original = editor_login.verify_password

    def verify(value, encoded):
        calls.append((value, encoded))
        return original(value, encoded)

    monkeypatch.setattr(editor_login, "verify_password", verify)
    responses = [
        post(client, email, "wrong password"),
        post(client, "missing@example.test", password),
    ]
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"), {"id": user_id}
        )
    responses.append(post(client, email, password))
    assert [response.status_code for response in responses] == [401, 401, 401]
    assert len(calls) == 3 and calls[1][1] == calls[2][1]
    assert responses[0].json() == responses[1].json() == responses[2].json()
    assert all(response.headers["cache-control"] == "no-store" for response in responses)
    assert all("set-cookie" not in response.headers for response in responses)


def test_shared_reservation_rejects_before_lookup_and_argon(login_client, monkeypatch):
    client, owner, _, email, _, _ = login_client
    with TestClient(
        create_app(), base_url="https://editor.example.test", client=("192.0.2.2", 1234)
    ) as other_worker:
        for n in range(10):
            worker = client if n % 2 else other_worker
            assert post(worker, email, "wrong").status_code == 401
    monkeypatch.setattr(
        editor_login,
        "read_local_credential",
        lambda *_: pytest.fail("Rate-limited attempts must not read credentials"),
    )
    response = post(client, email, "wrong")
    assert response.status_code == 429 and 1 <= int(response.headers["retry-after"]) <= 900
    assert response.headers["cache-control"] == "no-store"
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT attempts FROM login_attempt_limit WHERE scope = 'account'")
            ).scalar_one()
            == 10
        )


def test_origin_and_invalid_payload_errors_do_not_echo_secrets(login_client):
    client, owner, _, email, password, _ = login_client
    for headers in (
        {},
        {"Origin": "https://evil.example"},
        [("Origin", "https://editor.example.test"), ("Origin", "https://evil.example")],
    ):
        response = client.post(
            "/api/admin/v1/login", json={"email": email, "password": password}, headers=headers
        )
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
        assert password not in response.text
    with owner.connect() as conn:
        assert conn.scalar(sa.text("SELECT count(*) FROM login_attempt_limit")) == 0
    response = client.post(
        "/api/admin/v1/login",
        json={"email": email, "password": {"secret": password}},
        headers={"Origin": "https://editor.example.test"},
    )
    assert response.status_code == 422 and password not in response.text


@pytest.mark.parametrize(
    ("grant", "revoke"),
    [
        (
            "GRANT SELECT (password_hash) ON app_user TO login_http_vt_login_limiter",
            "REVOKE SELECT (password_hash) ON app_user FROM login_http_vt_login_limiter",
        ),
        (
            "GRANT UPDATE (password_hash) ON app_user TO vt_login_session",
            "REVOKE UPDATE (password_hash) ON app_user FROM vt_login_session",
        ),
        (
            "GRANT SELECT (body) ON feedback TO PUBLIC",
            "REVOKE SELECT (body) ON feedback FROM PUBLIC",
        ),
        (
            "ALTER ROLE login_http_vt_login_limiter INHERIT",
            "ALTER ROLE login_http_vt_login_limiter NOINHERIT",
        ),
        (
            "GRANT vt_password_change TO login_http_vt_login_session",
            "REVOKE vt_password_change FROM login_http_vt_login_session",
        ),
        (
            "GRANT CREATE ON SCHEMA public TO vt_login_session",
            "REVOKE CREATE ON SCHEMA public FROM vt_login_session",
        ),
        (
            "GRANT EXECUTE ON FUNCTION pg_catalog.pg_reload_conf() TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION pg_catalog.pg_reload_conf() FROM PUBLIC",
        ),
        (
            "CREATE FUNCTION public.login_http_definer() RETURNS integer LANGUAGE sql SECURITY DEFINER AS 'SELECT 1'",
            "DROP FUNCTION public.login_http_definer()",
        ),
    ],
)
def test_real_privilege_drift_fails_closed(login_client, grant, revoke):
    client, owner, _, email, password, _ = login_client
    with owner.begin() as conn:
        conn.exec_driver_sql(grant)
    try:
        response = post(client, email, password)
        assert response.status_code == 503, response.text
        assert response.headers["cache-control"] == "no-store"
        assert "set-cookie" not in response.headers
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(revoke)


def test_revision_race_and_audit_failure_never_issue_cookie(login_client, monkeypatch):
    client, owner, user_id, email, password, _ = login_client
    original = editor_login.verify_password
    changes = []

    def changed(value, encoded):
        verified = original(value, encoded)
        with owner.begin() as conn:
            conn.execute(
                sa.text("UPDATE app_user SET password_change_required = true WHERE id = :id"),
                {"id": user_id},
            )
        changes.append("changed")
        return verified

    monkeypatch.setattr(editor_login, "verify_password", changed)
    response = post(client, email, password)
    assert changes == ["changed"]
    assert response.status_code == 401 and "set-cookie" not in response.headers
    monkeypatch.setattr(editor_login, "verify_password", original)
    with owner.begin() as conn:
        conn.exec_driver_sql("REVOKE INSERT (after) ON audit_log FROM vt_login_session")
    try:
        response = post(client, email, password)
        assert response.status_code == 503 and "set-cookie" not in response.headers
        with owner.connect() as conn:
            assert (
                conn.scalar(
                    sa.text("SELECT session_token_hash FROM app_user WHERE id = :id"),
                    {"id": user_id},
                )
                is None
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT count(*) FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"
                    ),
                    {"id": user_id},
                )
                == 0
            )
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql("GRANT INSERT (after) ON audit_log TO vt_login_session")


def test_audit_failure_preserves_previous_session_and_consumes_reservation(login_client):
    client, owner, user_id, email, password, _ = login_client
    assert post(client, email, password).status_code == 204
    token = client.cookies["vt_session"]
    with owner.begin() as conn:
        conn.exec_driver_sql("REVOKE INSERT (after) ON audit_log FROM vt_login_session")
    try:
        response = post(client, email, password)
        assert response.status_code == 503 and "set-cookie" not in response.headers
        assert client.cookies["vt_session"] == token
        with owner.connect() as conn:
            assert (
                conn.scalar(
                    sa.text("SELECT session_token_hash FROM app_user WHERE id = :id"),
                    {"id": user_id},
                )
                == hashlib.sha256(token.encode("ascii")).hexdigest()
            )
            assert (
                conn.scalar(
                    sa.text("SELECT attempts FROM login_attempt_limit WHERE scope = 'account'")
                )
                == 2
            )
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql("GRANT INSERT (after) ON audit_log TO vt_login_session")


def test_sql_logging_configuration_blocks_before_secret_queries(login_client, caplog):
    client, _, _, email, password, _ = login_client
    caplog.set_level(logging.INFO, logger="sqlalchemy.engine.Engine")
    response = post(client, email, password)
    assert response.status_code == 503
    assert (
        password not in response.text and password not in caplog.text and email not in caplog.text
    )


def test_postgres_error_detail_logging_fails_closed(login_client):
    client, owner, _, email, password, _ = login_client
    with owner.begin() as conn:
        conn.exec_driver_sql(
            "ALTER ROLE login_http_vt_login_limiter SET log_error_verbosity = default"
        )
    try:
        response = post(client, email, password)
        assert response.status_code == 503 and "set-cookie" not in response.headers
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql(
                "ALTER ROLE login_http_vt_login_limiter SET log_error_verbosity = terse"
            )


def test_missing_limiter_privilege_never_verifies_or_issues(login_client, monkeypatch):
    client, owner, _, email, password, _ = login_client
    monkeypatch.setattr(
        editor_login,
        "read_local_credential",
        lambda *_: pytest.fail("Failed reservation must not read credentials"),
    )
    with owner.begin() as conn:
        conn.exec_driver_sql("REVOKE INSERT ON login_attempt_limit FROM vt_login_limiter")
    try:
        response = post(client, email, password)
        assert response.status_code == 503 and "set-cookie" not in response.headers
    finally:
        with owner.begin() as conn:
            conn.exec_driver_sql("GRANT INSERT ON login_attempt_limit TO vt_login_limiter")


def test_required_initial_password_change_stays_blocked(login_client):
    client, owner, user_id, email, password, _ = login_client
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET password_change_required = true WHERE id = :id"),
            {"id": user_id},
        )
    assert post(client, email, password).status_code == 204
    assert client.get("/api/admin/v1/csrf").status_code == 200
    response = client.get("/api/admin/v1/feedback")
    assert response.status_code == 403 and response.json()["detail"] == "Password change required"


def test_unexpected_login_bug_reaches_sanitized_asgi_boundary(login_client, monkeypatch, caplog):
    _, _, _, email, password, _ = login_client
    secret = "private unexpected verifier detail"

    def broken_verifier(*_):
        raise RuntimeError(secret)

    monkeypatch.setattr(editor_login, "verify_password", broken_verifier)
    with TestClient(
        create_app(),
        base_url="https://editor.example.test",
        client=("192.0.2.1", 1234),
        raise_server_exceptions=False,
    ) as client:
        response = post(client, email, password)
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    assert secret not in response.text and secret not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)
