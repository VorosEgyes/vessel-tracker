"""Real HTTP translation corrections against an exclusively test-owned migrated PostgreSQL."""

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
ROLES = ("vt_session_reader", "vt_translation_editor")
KEY = "test.translation.key"


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".translation-editor-db-{uuid4().hex[:8]}"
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
                login = f"translation_editor_{role}"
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
def translation(database, monkeypatch):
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
        translation_editor_database_url=SecretStr(urls["vt_translation_editor"]),
        password_change_database_url=None,
        user_admin_database_url=None,
        vessel_editor_database_url=None,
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
        conn.execute(
            sa.text("INSERT INTO content_key (key, domain, source_lang) VALUES (:key, 'ui', 'hu')"),
            {"key": KEY},
        )
        conn.execute(
            sa.text(
                "INSERT INTO content_text (content_key, lang, text, status) "
                "VALUES (:key, 'hu', 'forras szoveg', 'draft')"
            ),
            {"key": KEY},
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
                "email": f"translation-editor-{uuid4().hex}@example.test",
                "password": "a test-only password hash",
                "hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
            },
        )
    try:
        with TestClient(create_app(), base_url=ORIGIN) as client:
            yield client, owner, editor_id, token
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text(
                    "DELETE FROM audit_log WHERE entity_type = 'content_text' "
                    "AND (entity_id = :id OR actor_id = :id)"
                ),
                {"id": editor_id},
            )
            conn.execute(sa.text("DELETE FROM content_text WHERE content_key = :key"), {"key": KEY})
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": editor_id})
            conn.execute(sa.text("DELETE FROM content_key WHERE key = :key"), {"key": KEY})


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def write_translation(client, token, key, lang, body, csrf=None):
    headers = {"cookie": f"vt_session={token}"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.patch(f"/api/admin/v1/translations/{key}/{lang}", json=body, headers=headers)


def test_an_editor_writes_a_translation_and_the_status_follows(translation):
    client, owner, editor_id, token = translation
    csrf = csrf_token(client, token)
    response = write_translation(
        client, token, KEY, "de", {"text": "Zieltext", "status": "review"}, csrf
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("""
                SELECT text, status, author_id FROM content_text
                WHERE content_key = :key AND lang = 'de'
            """),
            {"key": KEY},
        ).one()
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, after FROM audit_log WHERE entity_type = 'content_text' "
                "AND after->>'operation' IS NOT NULL"
            ),
        ).all()
    assert row == ("Zieltext", "review", editor_id)
    assert audit == [
        (
            editor_id,
            {
                "operation": "translation_update",
                "content_key": KEY,
                "lang": "de",
                "status": "review",
            },
        )
    ]


def test_the_review_publishes_the_translation(translation):
    client, owner, editor_id, token = translation
    csrf = csrf_token(client, token)
    written = write_translation(
        client, token, KEY, "hu", {"text": "forras szoveg", "status": "review"}, csrf
    )
    assert written.status_code == 204, written.text
    response = client.post(
        f"/api/admin/v1/translations/{KEY}/hu/review",
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT status, reviewed_by FROM content_text WHERE content_key = :key"),
            {"key": KEY},
        ).one()
    assert row == ("published", editor_id)


def test_only_a_translation_in_review_can_be_published(translation):
    client, owner, _editor_id, token = translation
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/translations/{KEY}/hu/review",
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 409, response.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT status, reviewed_by FROM content_text WHERE content_key = :key"),
            {"key": KEY},
        ).one()
    assert row == ("draft", None)


def test_a_published_translation_needs_explicit_demotion(translation):
    client, owner, _editor_id, token = translation
    csrf = csrf_token(client, token)
    assert (
        write_translation(
            client, token, KEY, "hu", {"text": "forras szoveg", "status": "review"}, csrf
        ).status_code
        == 204
    )
    published = client.post(
        f"/api/admin/v1/translations/{KEY}/hu/review",
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert published.status_code == 204, published.text
    locked = write_translation(client, token, KEY, "hu", {"text": "uj szoveg"}, csrf)
    assert locked.status_code == 409, locked.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT text, status FROM content_text WHERE content_key = :key"),
            {"key": KEY},
        ).one()
    assert row == ("forras szoveg", "published")
    demoted = write_translation(
        client, token, KEY, "hu", {"text": "uj szoveg", "status": "draft", "demote": True}, csrf
    )
    assert demoted.status_code == 204, demoted.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT text, status, reviewed_by FROM content_text WHERE content_key = :key"),
            {"key": KEY},
        ).one()
    assert row == ("uj szoveg", "draft", None)


def test_the_translation_is_readable_for_the_editor(translation):
    client, _owner, _editor_id, token = translation
    response = client.get(
        f"/api/admin/v1/translations/{KEY}/hu", headers={"cookie": f"vt_session={token}"}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["content_key"] == KEY
    assert payload["text"] == "forras szoveg"
    assert payload["status"] == "draft"


def test_a_missing_translation_is_reported(translation):
    client, _owner, _editor_id, token = translation
    response = client.get(
        "/api/admin/v1/translations/test.unknown.key/hu",
        headers={"cookie": f"vt_session={token}"},
    )
    assert response.status_code == 404


def test_an_unknown_key_or_language_is_rejected(translation):
    client, owner, _editor_id, token = translation
    csrf = csrf_token(client, token)
    assert (
        write_translation(client, token, "test.unknown.key", "de", {"text": "x"}, csrf).status_code
        == 404
    )
    assert write_translation(client, token, KEY, "xx", {"text": "x"}, csrf).status_code == 422
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text(
                    "SELECT count(*) FROM content_text WHERE content_key = :key AND lang = 'xx'"
                ),
                {"key": KEY},
            ).scalar()
            == 0
        )


def test_a_published_translation_cannot_be_written_as_published(translation):
    client, _owner, _editor_id, token = translation
    csrf = csrf_token(client, token)
    response = write_translation(
        client, token, KEY, "hu", {"text": "x", "status": "published"}, csrf
    )
    assert response.status_code == 422


def test_a_missing_csrf_token_prevents_the_write(translation):
    client, owner, _editor_id, token = translation
    response = write_translation(client, token, KEY, "de", {"text": "x"})
    assert response.status_code == 403
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text(
                    "SELECT count(*) FROM content_text WHERE content_key = :key AND lang = 'de'"
                ),
                {"key": KEY},
            ).scalar()
            == 0
        )
