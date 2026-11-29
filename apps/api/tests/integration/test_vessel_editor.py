"""Real HTTP vessel corrections against an exclusively test-owned migrated PostgreSQL."""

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

ORIGIN = "https://editor.example.test"
ROLES = ("vt_session_reader", "vt_vessel_editor")


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".vessel-editor-db-{uuid4().hex[:8]}"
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
                login = f"vessel_editor_{role}"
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
def vessel(database, monkeypatch):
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
        password_change_database_url=None,
        user_admin_database_url=None,
        vessel_editor_database_url=SecretStr(urls["vt_vessel_editor"]),
        login_enabled=False,
        login_session_database_url=None,
        login_limiter_database_url=None,
        login_limiter_secret=None,
        login_trusted_proxy_cidrs=None,
        login_origins=[],
        cors_origins=[ORIGIN],
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    token = secrets.token_urlsafe(32)
    with owner.begin() as conn:
        vessel_id = conn.scalar(
            sa.text("""
                INSERT INTO vessel (slug, sort_name, vessel_type_code, flag_country_code)
                VALUES (:slug, 'TEST VESSEL',
                        (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                        (SELECT code FROM country LIMIT 1))
                RETURNING id
            """),
            {"slug": f"vessel-editor-{uuid4().hex}"},
        )
        editor_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user
                    (email, auth_provider, role, status, password_hash,
                     session_token_hash, session_expires_at)
                VALUES (:email, 'local', 'editor', 'active', :password,
                        :hash, now() + interval '1 hour')
                RETURNING id
            """),
            {
                "email": f"vessel-editor-{uuid4().hex}@example.test",
                "password": "a test-only password hash",
                "hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
            },
        )
    try:
        with TestClient(create_app(), base_url=ORIGIN) as client:
            yield client, owner, vessel_id, editor_id, token
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text(
                    "DELETE FROM audit_log WHERE entity_type IN ('vessel', 'app_user') "
                    "AND (entity_id = ANY(:ids) OR actor_id = ANY(:ids))"
                ),
                {"ids": [vessel_id, editor_id]},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": editor_id})
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def patch_vessel(client, token, vessel_id, body, csrf=None):
    headers = {"cookie": f"vt_session={token}"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.patch(f"/api/admin/v1/vessels/{vessel_id}", json=body, headers=headers)


def test_an_editor_corrects_a_field_and_the_origin_is_recorded(vessel):
    client, owner, vessel_id, editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_vessel(
        client, token, vessel_id, {"length_m": "88.25", "destination": "Budapest"}, csrf
    )
    assert response.status_code == 204, response.text
    assert response.headers["cache-control"] == "no-store"
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT length_m, destination FROM vessel WHERE id = :id"),
            {"id": vessel_id},
        ).one()
        origins = conn.execute(
            sa.text("""
                SELECT field_name, origin, value_snapshot, confidence, is_current
                FROM vessel_data_origin WHERE vessel_id = :id ORDER BY field_name
            """),
            {"id": vessel_id},
        ).all()
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, action, after FROM audit_log "
                "WHERE entity_type = 'vessel' AND entity_id = :id "
                "AND after->>'operation' IS NOT NULL"
            ),
            {"id": vessel_id},
        ).all()
        trail = conn.execute(
            sa.text(
                "SELECT count(*) FROM audit_log WHERE entity_type = 'vessel' AND entity_id = :id"
            ),
            {"id": vessel_id},
        ).scalar()
    assert str(row[0]) == "88.25"
    assert row[1] == "Budapest"
    assert origins == [
        ("destination", "editorial", "Budapest", 1.0, True),
        ("length_m", "editorial", "88.25", 1.0, True),
    ]
    # The trigger writes a trail row for the insert and for the update, and the
    # service writes the operation row next to them.
    assert trail == 3
    assert audit == [
        (
            editor_id,
            "UPDATE",
            {
                "operation": "editorial_field_update",
                "fields": {"destination": "Budapest", "length_m": "88.25"},
            },
        )
    ]


def test_the_editorial_origin_replaces_the_previous_editorial_row(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    assert patch_vessel(client, token, vessel_id, {"length_m": "91.50"}, csrf).status_code == 204
    with owner.connect() as conn:
        origins = conn.execute(
            sa.text("""
                SELECT field_name, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'length_m'
            """),
            {"id": vessel_id},
        ).all()
    assert origins == [("length_m", "91.50")]


def test_an_unknown_vessel_is_reported(vessel):
    client, _owner, _vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_vessel(client, token, 9223372036854775807, {"length_m": "10"}, csrf)
    assert response.status_code == 404


def test_an_empty_or_invalid_update_is_rejected(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {}, csrf).status_code == 422
    assert patch_vessel(client, token, vessel_id, {"length_m": "abc"}, csrf).status_code == 422
    assert (
        patch_vessel(client, token, vessel_id, {"build_year": "not-a-year"}, csrf).status_code
        == 422
    )
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT count(*) FROM vessel_data_origin WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).scalar()
            == 0
        )


def test_a_missing_csrf_token_prevents_the_write(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    response = patch_vessel(client, token, vessel_id, {"length_m": "88.25"})
    assert response.status_code == 403
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}
            ).one()[0]
            is None
        )
