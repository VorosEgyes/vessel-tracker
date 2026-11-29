"""Real HTTP account disabling against an exclusively test-owned migrated PostgreSQL."""

import hashlib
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
from duna.services.passwords import hash_password

ORIGIN = "https://editor.example.test"
ROLES = ("vt_session_reader", "vt_user_admin")


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".user-admin-db-{uuid4().hex[:8]}"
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
                login = f"user_admin_{role}"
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
        "feedback_reader_database_url": None,
        "feedback_review_database_url": None,
        "feedback_limiter_mode": "local",
        "feedback_limiter_database_url": None,
        "feedback_limiter_secret": None,
        "feedback_limiter_trusted_proxy_cidrs": None,
        "translation_reader_database_url": None,
        "password_change_database_url": None,
        "user_admin_database_url": SecretStr(urls["vt_user_admin"]),
        "login_enabled": False,
        "login_session_database_url": None,
        "login_limiter_database_url": None,
        "login_limiter_secret": None,
        "login_trusted_proxy_cidrs": None,
        "login_origins": [],
        "cors_origins": [ORIGIN],
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def accounts(database, monkeypatch):
    owner, urls, owner_url = database
    settings = settings_for(urls, owner_url)
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    tokens = {"admin": secrets.token_urlsafe(32), "editor": secrets.token_urlsafe(32)}
    ids: dict[str, int] = {}
    with owner.begin() as conn:
        for name, role in (("admin", "admin"), ("editor", "editor")):
            ids[name] = conn.scalar(
                sa.text("""
                    INSERT INTO app_user
                        (email, auth_provider, role, status, password_hash,
                         session_token_hash, session_expires_at)
                    VALUES (:email, 'local', :role, 'active', :password,
                            :hash, now() + interval '1 hour')
                    RETURNING id
                """),
                {
                    "email": f"user-admin-{name}-{uuid4().hex}@example.test",
                    "role": role,
                    "hash": hashlib.sha256(tokens[name].encode("ascii")).hexdigest(),
                    "password": hash_password("a test-only password 123"),
                },
            )
        ids["system"] = conn.scalar(
            sa.text("""
                INSERT INTO app_user (email, auth_provider, role, status)
                VALUES (:email, 'system', 'editor', 'active') RETURNING id
            """),
            {"email": f"user-admin-system-{uuid4().hex}@example.test"},
        )
    try:
        with TestClient(create_app(), base_url=ORIGIN) as client:
            yield client, owner, ids, tokens
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text(
                    "DELETE FROM audit_log WHERE entity_type = 'app_user' "
                    "AND (entity_id = ANY(:ids) OR actor_id = ANY(:ids))"
                ),
                {"ids": list(ids.values())},
            )
            conn.execute(
                sa.text("DELETE FROM app_user WHERE id = ANY(:ids)"),
                {"ids": list(ids.values())},
            )


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def test_an_administrator_disables_an_account_and_audits_the_change(accounts):
    client, owner, ids, tokens = accounts
    csrf = csrf_token(client, tokens["admin"])
    response = client.post(
        f"/api/admin/v1/users/{ids['editor']}/disable",
        headers={"cookie": f"vt_session={tokens['admin']}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    assert response.headers["cache-control"] == "no-store"
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("""
                SELECT status, session_token_hash, session_expires_at, auth_revision
                FROM app_user WHERE id = :id
            """),
            {"id": ids["editor"]},
        ).one()
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, action, after FROM audit_log "
                "WHERE entity_type = 'app_user' AND entity_id = :id"
            ),
            {"id": ids["editor"]},
        ).all()
    assert row[0] == "disabled"
    assert row[1] is None and row[2] is None
    assert row[3] == 1
    assert audit == [
        (ids["admin"], "UPDATE", {"operation": "disable_account", "status": "disabled"})
    ]
    # The revoked session cannot authenticate anymore.
    response = client.get(
        "/api/admin/v1/csrf", headers={"cookie": f"vt_session={tokens['editor']}"}
    )
    assert response.status_code == 401


def test_an_editor_cannot_disable_an_account(accounts):
    client, owner, ids, tokens = accounts
    csrf = csrf_token(client, tokens["editor"])
    response = client.post(
        f"/api/admin/v1/users/{ids['admin']}/disable",
        headers={"cookie": f"vt_session={tokens['editor']}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM app_user WHERE id = :id"), {"id": ids["admin"]})
            == "active"
        )


def test_a_missing_account_is_reported(accounts):
    client, _owner, _ids, tokens = accounts
    csrf = csrf_token(client, tokens["admin"])
    response = client.post(
        "/api/admin/v1/users/9223372036854775807/disable",
        headers={"cookie": f"vt_session={tokens['admin']}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 404


def test_an_administrator_cannot_disable_their_own_account(accounts):
    client, owner, ids, tokens = accounts
    csrf = csrf_token(client, tokens["admin"])
    response = client.post(
        f"/api/admin/v1/users/{ids['admin']}/disable",
        headers={"cookie": f"vt_session={tokens['admin']}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 409
    with owner.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT status FROM app_user WHERE id = :id"), {"id": ids["admin"]})
            == "active"
        )


def test_a_system_account_cannot_be_disabled(accounts):
    client, _owner, ids, tokens = accounts
    csrf = csrf_token(client, tokens["admin"])
    response = client.post(
        f"/api/admin/v1/users/{ids['system']}/disable",
        headers={"cookie": f"vt_session={tokens['admin']}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 409


def test_an_already_disabled_account_is_reported(accounts):
    client, owner, ids, tokens = accounts
    csrf = csrf_token(client, tokens["admin"])
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE app_user SET status = 'disabled' WHERE id = :id"),
            {"id": ids["editor"]},
        )
    response = client.post(
        f"/api/admin/v1/users/{ids['editor']}/disable",
        headers={"cookie": f"vt_session={tokens['admin']}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 409


def test_the_endpoint_is_unavailable_without_a_configured_connection(database, monkeypatch):
    _owner, urls, owner_url = database
    settings = settings_for(urls, owner_url, user_admin_database_url=None)
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    with TestClient(create_app(), base_url=ORIGIN) as client:
        response = client.post(
            "/api/admin/v1/users/1/disable",
            headers={"cookie": f"vt_session={'a' * 43}", "X-CSRF-Token": "b" * 43},
        )
    assert response.status_code in (401, 503)
    assert response.headers["cache-control"] == "no-store"
