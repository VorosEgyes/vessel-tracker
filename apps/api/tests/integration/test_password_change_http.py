"""Real HTTP password change against an exclusively test-owned migrated PostgreSQL."""

import os
import secrets
from http.cookies import SimpleCookie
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
from duna.services.passwords import hash_password, verify_password

CURRENT_PASSWORD = "a test-only password 123"
NEW_PASSWORD = "a new test-only password 456"
ORIGIN = "https://editor.example.test"
ROLES = (
    "vt_login_session",
    "vt_login_limiter",
    "vt_session_reader",
    "vt_password_change",
    "vt_feedback_reader",
)


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".password-change-db-{uuid4().hex[:8]}"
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
            for role in ROLES:
                login = f"password_change_{role}"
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


def settings_for(urls, owner_url, **overrides):
    values = {
        "database_url": owner_url,
        "admin_database_url": urls["vt_session_reader"],
        "anon_database_url": None,
        "feedback_reader_database_url": urls["vt_feedback_reader"],
        "feedback_review_database_url": None,
        "feedback_limiter_mode": "local",
        "feedback_limiter_database_url": None,
        "feedback_limiter_secret": None,
        "feedback_limiter_trusted_proxy_cidrs": None,
        "translation_reader_database_url": None,
        "password_change_database_url": SecretStr(urls["vt_password_change"]),
        "login_enabled": True,
        "login_session_database_url": SecretStr(urls["vt_login_session"]),
        "login_limiter_database_url": SecretStr(urls["vt_login_limiter"]),
        "login_limiter_secret": SecretStr(secrets.token_hex(32)),
        "login_trusted_proxy_cidrs": "",
        "login_origins": [ORIGIN],
        "cors_origins": [ORIGIN],
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def account(database, monkeypatch):
    owner, urls, owner_url = database
    settings = settings_for(urls, owner_url)
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    email = f"password-change-{uuid4().hex}@example.test"
    with owner.begin() as conn:
        user_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user
                    (email, password_hash, role, status, password_change_required)
                VALUES (:email, :hash, 'admin', 'active', true) RETURNING id
            """),
            {"email": email, "hash": hash_password(CURRENT_PASSWORD)},
        )
        conn.execute(sa.text("DELETE FROM login_attempt_limit"))
    try:
        with TestClient(create_app(), base_url=ORIGIN, client=("192.0.2.1", 1234)) as client:
            yield client, owner, user_id, email, settings
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"),
                {"id": user_id},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": user_id})


def login(client, email, password):
    return client.post(
        "/api/admin/v1/login",
        json={"email": email, "password": password},
        headers={"Origin": ORIGIN},
    )


def csrf_token(client):
    response = client.get("/api/admin/v1/csrf")
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def change_password(client, current_password, new_password, token=None):
    headers = {} if token is None else {"X-CSRF-Token": token}
    return client.post(
        "/api/admin/v1/password-change",
        json={"current_password": current_password, "new_password": new_password},
        headers=headers,
    )


def credential_row(owner, user_id):
    with owner.connect() as conn:
        return conn.execute(
            sa.text("""
                SELECT password_hash, password_change_required, session_token_hash,
                       session_expires_at FROM app_user WHERE id = :id
            """),
            {"id": user_id},
        ).one()


def test_the_password_change_replaces_the_credential_and_revokes_the_session(account):
    client, owner, user_id, email, _ = account
    assert login(client, email, CURRENT_PASSWORD).status_code == 204
    token = csrf_token(client)
    assert client.get("/api/admin/v1/feedback").status_code == 403

    response = change_password(client, CURRENT_PASSWORD, NEW_PASSWORD, token)
    assert response.status_code == 204, response.text
    assert response.headers["cache-control"] == "no-store"
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    assert cookie["vt_session"].value == ""
    assert cookie["vt_session"]["max-age"] == "0"

    row = credential_row(owner, user_id)
    assert row[1] is False and row[2] is None and row[3] is None
    assert verify_password(NEW_PASSWORD, row[0])
    assert not verify_password(CURRENT_PASSWORD, row[0])
    with owner.connect() as conn:
        audit = conn.execute(
            sa.text(
                "SELECT action, after FROM audit_log "
                "WHERE entity_type = 'app_user' AND entity_id = :id ORDER BY id"
            ),
            {"id": user_id},
        ).all()
    assert ("UPDATE", {"operation": "password_change"}) in audit

    assert client.get("/api/admin/v1/csrf").status_code == 401
    client.cookies.clear()
    assert login(client, email, NEW_PASSWORD).status_code == 204
    assert client.get("/api/admin/v1/feedback").status_code == 200


def test_a_wrong_current_password_keeps_the_credential(account):
    client, owner, user_id, email, _ = account
    assert login(client, email, CURRENT_PASSWORD).status_code == 204
    token = csrf_token(client)
    response = change_password(client, "a wrong password 123", NEW_PASSWORD, token)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    row = credential_row(owner, user_id)
    assert verify_password(CURRENT_PASSWORD, row[0])
    assert row[1] is True
    assert client.get("/api/admin/v1/csrf").status_code == 200


def test_too_many_wrong_current_passwords_are_limited(account):
    client, owner, user_id, email, _ = account
    assert login(client, email, CURRENT_PASSWORD).status_code == 204
    token = csrf_token(client)
    for _ in range(5):
        response = change_password(client, "a wrong password 123", NEW_PASSWORD, token)
        assert response.status_code == 401, response.text
    blocked = change_password(client, CURRENT_PASSWORD, NEW_PASSWORD, token)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert blocked.headers["cache-control"] == "no-store"
    assert verify_password(CURRENT_PASSWORD, credential_row(owner, user_id)[0])
    with owner.connect() as conn:
        failures = conn.scalar(
            sa.text(
                "SELECT count(*) FROM audit_log "
                "WHERE entity_type = 'app_user' AND entity_id = :id "
                "AND after->>'operation' = 'password_change_failed'"
            ),
            {"id": user_id},
        )
        buckets = conn.execute(
            sa.text(
                "SELECT attempts, key_hash FROM login_attempt_limit WHERE scope = 'password_change'"
            )
        ).all()
    assert failures == 5
    assert len(buckets) == 1
    assert buckets[0][0] == 5
    assert len(buckets[0][1]) == 64
    assert email.lower() not in buckets[0][1]


def test_a_successful_change_clears_the_failure_bucket(account):
    client, owner, _, email, _ = account
    assert login(client, email, CURRENT_PASSWORD).status_code == 204
    token = csrf_token(client)
    for _ in range(2):
        assert (
            change_password(client, "a wrong password 123", NEW_PASSWORD, token).status_code == 401
        )
    assert change_password(client, CURRENT_PASSWORD, NEW_PASSWORD, token).status_code == 204
    with owner.connect() as conn:
        left = conn.scalar(
            sa.text("SELECT count(*) FROM login_attempt_limit WHERE scope = 'password_change'")
        )
    assert left == 0


def test_a_weak_new_password_is_rejected_before_the_credential_changes(account):
    client, owner, user_id, email, _ = account
    assert login(client, email, CURRENT_PASSWORD).status_code == 204
    token = csrf_token(client)
    response = change_password(client, CURRENT_PASSWORD, "short", token)
    assert response.status_code == 422
    row = credential_row(owner, user_id)
    assert verify_password(CURRENT_PASSWORD, row[0])
    assert row[1] is True


def test_the_csrf_token_is_required(account):
    client, owner, user_id, email, _ = account
    assert login(client, email, CURRENT_PASSWORD).status_code == 204
    assert change_password(client, CURRENT_PASSWORD, NEW_PASSWORD).status_code == 403
    assert change_password(client, CURRENT_PASSWORD, NEW_PASSWORD, "a" * 43).status_code == 403
    assert verify_password(CURRENT_PASSWORD, credential_row(owner, user_id)[0])


def test_a_session_is_required(account):
    client, _, _, _, _ = account
    response = change_password(client, CURRENT_PASSWORD, NEW_PASSWORD, "a" * 43)
    assert response.status_code == 401


def test_the_endpoint_is_unavailable_without_a_configured_connection(database, monkeypatch):
    owner, urls, owner_url = database
    settings = settings_for(urls, owner_url, password_change_database_url=None)
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    email = f"password-change-disabled-{uuid4().hex}@example.test"
    with owner.begin() as conn:
        user_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user (email, password_hash, role, status)
                VALUES (:email, :hash, 'admin', 'active') RETURNING id
            """),
            {"email": email, "hash": hash_password(CURRENT_PASSWORD)},
        )
        conn.execute(sa.text("DELETE FROM login_attempt_limit"))
    try:
        with TestClient(create_app(), base_url=ORIGIN, client=("192.0.2.1", 1234)) as client:
            assert login(client, email, CURRENT_PASSWORD).status_code == 204
            token = csrf_token(client)
            response = change_password(client, CURRENT_PASSWORD, NEW_PASSWORD, token)
            assert response.status_code == 503
            assert response.headers["cache-control"] == "no-store"
            assert verify_password(CURRENT_PASSWORD, credential_row(owner, user_id)[0])
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id"),
                {"id": user_id},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": user_id})
