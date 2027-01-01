"""Real HTTP operator maintenance against an exclusively test-owned migrated PostgreSQL."""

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
ROLES = ("vt_session_reader", "vt_operator_editor")


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".operator-editor-db-{uuid4().hex[:8]}"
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
                login = f"operator_editor_{role}"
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
def operator(database, monkeypatch):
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
        translation_editor_database_url=None,
        operator_editor_database_url=SecretStr(urls["vt_operator_editor"]),
        password_change_database_url=None,
        user_admin_database_url=None,
        vessel_editor_database_url=None,
        vessel_import_database_url=None,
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
    unique = uuid4().hex[:8]
    with owner.begin() as conn:
        operator_id = conn.scalar(
            sa.text(
                "INSERT INTO operator (legal_name, country_code, website, founded) "
                "VALUES (:name, 'HU', 'https://example.test', 1990) RETURNING id"
            ),
            {"name": f"Teszt Üzemeltető {unique} Zrt."},
        )
        conn.execute(
            sa.text(
                "INSERT INTO operator_i18n (operator_id, lang, display_name, description) "
                "VALUES (:id, 'hu', :name, 'Leírás.'), (:id, 'en', :name_en, NULL)"
            ),
            {
                "id": operator_id,
                "name": f"Rövid {unique}",
                "name_en": f"Short {unique}",
            },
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
                "email": f"operator-editor-{unique}@example.test",
                "password": "a test-only password hash",
                "hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
            },
        )
    try:
        with TestClient(create_app(), base_url=ORIGIN) as client:
            yield client, owner, editor_id, token, operator_id, unique
    finally:
        with owner.begin() as conn:
            conn.execute(sa.text("DELETE FROM operator WHERE id = :id"), {"id": operator_id})
            conn.execute(
                sa.text(
                    "DELETE FROM audit_log WHERE (entity_type IN ('operator', 'operator_i18n') "
                    "AND entity_id = :id) OR actor_id = :actor"
                ),
                {"id": operator_id, "actor": editor_id},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": editor_id})


def headers(token, csrf=None):
    result = {"cookie": f"vt_session={token}"}
    if csrf is not None:
        result["X-CSRF-Token"] = csrf
    return result


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers=headers(token))
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def patch_operator(client, token, operator_id, body, csrf=None):
    return client.patch(
        f"/api/admin/v1/operators/{operator_id}", json=body, headers=headers(token, csrf)
    )


def valid_body(legal_name, **overrides):
    body = {
        "legal_name": legal_name,
        "country_code": "HU",
        "website": None,
        "founded": None,
        "translations": [],
    }
    body.update(overrides)
    return body


def test_an_editor_updates_the_operator_and_its_translations(operator):
    client, owner, editor_id, token, operator_id, unique = operator
    listed = client.get("/api/admin/v1/operators", params={"q": unique}, headers=headers(token))
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert payload["meta"]["total"] == 1
    row = payload["data"][0]
    assert row["id"] == operator_id
    assert row["display_name"] == f"Rövid {unique}"
    assert row["country_code"] == "HU"

    detail = client.get(f"/api/admin/v1/operators/{operator_id}", headers=headers(token))
    assert detail.status_code == 200, detail.text
    languages = {item["lang"]: item for item in detail.json()["translations"]}
    assert set(languages) == {"hu", "en", "de"}
    assert languages["de"]["display_name"] is None
    assert languages["hu"]["description"] == "Leírás."

    csrf = csrf_token(client, token)
    body = {
        "legal_name": f"Teszt Üzemeltető {unique} Kft.",
        "country_code": "AT",
        "website": "https://operator.example.at",
        "founded": 2001,
        "translations": [
            {"lang": "hu", "display_name": f"Új rövid {unique}", "description": "Új leírás."},
            {"lang": "de", "display_name": "Test Kurz", "description": "Beschreibung."},
        ],
    }
    updated = patch_operator(client, token, operator_id, body, csrf)
    assert updated.status_code == 204, updated.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text(
                "SELECT legal_name, country_code, website, founded FROM operator WHERE id = :id"
            ),
            {"id": operator_id},
        ).one()
        translations = conn.execute(
            sa.text(
                "SELECT lang, display_name, description FROM operator_i18n "
                "WHERE operator_id = :id ORDER BY lang"
            ),
            {"id": operator_id},
        ).all()
        operator_audit = conn.execute(
            sa.text(
                "SELECT actor_id, action, entity_type, entity_id, before, after "
                "FROM audit_log WHERE entity_type = 'operator' AND entity_id = :id "
                "AND actor_id = :actor ORDER BY id"
            ),
            {"id": operator_id, "actor": editor_id},
        ).all()
        translation_audit = conn.execute(
            sa.text(
                "SELECT actor_id, action, entity_type, entity_id, before, after "
                "FROM audit_log WHERE entity_type = 'operator_i18n' AND entity_id = :id "
                "ORDER BY id"
            ),
            {"id": operator_id},
        ).all()
    assert row == (f"Teszt Üzemeltető {unique} Kft.", "AT", "https://operator.example.at", 2001)
    assert translations == [
        ("de", "Test Kurz", "Beschreibung."),
        ("en", f"Short {unique}", None),
        ("hu", f"Új rövid {unique}", "Új leírás."),
    ]
    assert len(operator_audit) == 1
    assert operator_audit[0][0:4] == (editor_id, "UPDATE", "operator", operator_id)
    assert operator_audit[0][4]["legal_name"] == f"Teszt Üzemeltető {unique} Zrt."
    assert operator_audit[0][5]["legal_name"] == f"Teszt Üzemeltető {unique} Kft."
    assert len(translation_audit) == 2
    assert [item[0:4] for item in translation_audit] == [
        (editor_id, "UPDATE", "operator_i18n", operator_id),
        (editor_id, "UPDATE", "operator_i18n", operator_id),
    ]
    assert [item[5]["lang"] for item in translation_audit] == ["hu", "de"]
    assert translation_audit[0][4]["display_name"] == f"Rövid {unique}"
    assert translation_audit[0][5]["display_name"] == f"Új rövid {unique}"
    assert translation_audit[1][4]["display_name"] is None
    assert translation_audit[1][5]["operation"] == "operator_translation_update"


def test_invalid_updates_are_rejected_without_changes(operator):
    client, owner, editor_id, token, operator_id, unique = operator
    csrf = csrf_token(client, token)
    with owner.connect() as conn:
        before = conn.execute(
            sa.text(
                "SELECT legal_name, country_code, website, founded FROM operator WHERE id = :id"
            ),
            {"id": operator_id},
        ).one()
    invalid_bodies = [
        valid_body(f"Új név {unique}", country_code="ZZ"),
        valid_body(f"Új név {unique}", translations=[{"lang": "xx", "display_name": "X"}]),
        valid_body(f"Új név {unique}", website="javascript:alert(1)"),
        valid_body("   "),
        valid_body(f"Új név {unique}", founded=999),
        valid_body("x" * 301),
    ]
    for body in invalid_bodies:
        response = patch_operator(client, token, operator_id, body, csrf)
        assert response.status_code == 422, (body, response.text)
    with owner.connect() as conn:
        after = conn.execute(
            sa.text(
                "SELECT legal_name, country_code, website, founded FROM operator WHERE id = :id"
            ),
            {"id": operator_id},
        ).one()
        audit_count = conn.execute(
            sa.text("SELECT count(*) FROM audit_log WHERE actor_id = :actor AND entity_id = :id"),
            {"actor": editor_id, "id": operator_id},
        ).scalar_one()
        translation_count = conn.execute(
            sa.text("SELECT count(*) FROM operator_i18n WHERE operator_id = :id"),
            {"id": operator_id},
        ).scalar_one()
    assert after == before
    assert audit_count == 0
    assert translation_count == 2


def test_operator_maintenance_requires_an_editor_session(operator):
    client, _owner, _editor_id, token, operator_id, unique = operator
    assert client.get("/api/admin/v1/operators").status_code == 401
    assert client.get(f"/api/admin/v1/operators/{operator_id}").status_code == 401
    body = valid_body(f"Új név {unique}")
    assert patch_operator(client, token, operator_id, body).status_code == 403
    assert patch_operator(client, token, operator_id, body, "B" * 43).status_code == 403


def test_unknown_operator_is_reported_as_not_found(operator):
    client, _owner, _editor_id, token, _operator_id, _unique = operator
    csrf = csrf_token(client, token)
    missing = 9_000_000_000
    assert (
        client.get(f"/api/admin/v1/operators/{missing}", headers=headers(token)).status_code == 404
    )
    response = patch_operator(client, token, missing, valid_body("Valami"), csrf)
    assert response.status_code == 404


def test_an_editor_deletes_the_operator_and_detaches_the_vessels(operator):
    client, owner, editor_id, token, operator_id, unique = operator
    with owner.begin() as conn:
        vessel_id = conn.scalar(
            sa.text("""
                INSERT INTO vessel
                    (slug, sort_name, vessel_type_code, flag_country_code, operator_id)
                VALUES (:slug, 'DELETE TEST',
                        (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                        (SELECT code FROM country LIMIT 1), :operator_id)
                RETURNING id
            """),
            {"slug": f"operator-delete-{unique}", "operator_id": operator_id},
        )
        conn.execute(
            sa.text(
                "INSERT INTO vessel_ownership (vessel_id, operator_id, valid_from) "
                "VALUES (:vessel_id, :operator_id, CURRENT_DATE)"
            ),
            {"vessel_id": vessel_id, "operator_id": operator_id},
        )
    try:
        url = f"/api/admin/v1/operators/{operator_id}"
        assert client.delete(url).status_code == 401
        assert client.delete(url, headers=headers(token)).status_code == 403
        csrf = csrf_token(client, token)
        deleted = client.delete(url, headers=headers(token, csrf))
        assert deleted.status_code == 204, deleted.text
        with owner.connect() as conn:
            assert (
                conn.scalar(
                    sa.text("SELECT count(*) FROM operator WHERE id = :id"),
                    {"id": operator_id},
                )
                == 0
            )
            assert (
                conn.scalar(
                    sa.text("SELECT count(*) FROM operator_i18n WHERE operator_id = :id"),
                    {"id": operator_id},
                )
                == 0
            )
            vessel = conn.execute(
                sa.text("SELECT operator_id FROM vessel WHERE id = :id"), {"id": vessel_id}
            ).one()
            ownership = conn.execute(
                sa.text("SELECT count(*) FROM vessel_ownership WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).scalar()
            origin = conn.execute(
                sa.text(
                    "SELECT origin, value_snapshot FROM vessel_data_origin "
                    "WHERE vessel_id = :id AND field_name = 'operator_id' AND is_current"
                ),
                {"id": vessel_id},
            ).all()
            vessel_audit = conn.execute(
                sa.text(
                    "SELECT before, after FROM audit_log WHERE entity_type = 'vessel' "
                    "AND entity_id = :id AND action = 'UPDATE' ORDER BY id DESC LIMIT 1"
                ),
                {"id": vessel_id},
            ).one()
            ownership_audit = conn.execute(
                sa.text(
                    "SELECT count(*) FROM audit_log WHERE entity_type = 'vessel_ownership' "
                    "AND entity_id = :id AND action = 'DELETE' AND actor_id = :actor"
                ),
                {"id": vessel_id, "actor": editor_id},
            ).scalar()
            operator_audit = conn.execute(
                sa.text(
                    "SELECT count(*) FROM audit_log WHERE entity_type = 'operator' "
                    "AND entity_id = :id AND action = 'DELETE' AND actor_id = :actor"
                ),
                {"id": operator_id, "actor": editor_id},
            ).scalar()
        assert vessel.operator_id is None
        assert ownership == 0
        assert origin == [("editorial", None)]
        assert vessel_audit.before["operator_id"] == operator_id
        assert vessel_audit.after["operator_id"] is None
        assert ownership_audit == 1
        assert operator_audit == 1
        assert client.delete(url, headers=headers(token, csrf)).status_code == 404
    finally:
        with owner.begin() as conn:
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'vessel' AND entity_id = :id"),
                {"id": vessel_id},
            )


def test_an_editor_creates_an_operator_with_translations(operator):
    client, owner, editor_id, token, _operator_id, unique = operator
    body = {
        "legal_name": f"Létrehozott Üzemeltető {unique} Kft.",
        "country_code": "HU",
        "website": "https://uj-operator.example.hu",
        "founded": 2010,
        "translations": [
            {"lang": "hu", "display_name": f"Új {unique}", "description": "Leírás."},
            {"lang": "en", "display_name": f"New {unique}", "description": None},
            {"lang": "de", "display_name": None, "description": None},
        ],
    }
    url = "/api/admin/v1/operators"
    created_id = None
    try:
        assert client.post(url, json=body).status_code == 401
        assert client.post(url, json=body, headers=headers(token)).status_code == 403
        csrf = csrf_token(client, token)
        response = client.post(url, json=body, headers=headers(token, csrf))
        assert response.status_code == 201, response.text
        payload = response.json()
        created_id = payload["id"]
        assert payload["legal_name"] == body["legal_name"]
        assert payload["country_code"] == "HU"
        assert payload["website"] == "https://uj-operator.example.hu"
        assert payload["founded"] == 2010
        languages = {item["lang"]: item for item in payload["translations"]}
        assert set(languages) == {"hu", "en", "de"}
        assert languages["hu"] == {
            "lang": "hu",
            "display_name": f"Új {unique}",
            "description": "Leírás.",
        }
        assert languages["en"]["display_name"] == f"New {unique}"
        assert languages["de"]["display_name"] is None
        assert languages["de"]["description"] is None
        with owner.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT legal_name, country_code, website, founded FROM operator WHERE id = :id"
                ),
                {"id": created_id},
            ).one()
            translations = conn.execute(
                sa.text(
                    "SELECT lang, display_name, description FROM operator_i18n "
                    "WHERE operator_id = :id ORDER BY lang"
                ),
                {"id": created_id},
            ).all()
            operator_audit = conn.execute(
                sa.text(
                    "SELECT actor_id, action, entity_type FROM audit_log "
                    "WHERE entity_type = 'operator' AND entity_id = :id ORDER BY id"
                ),
                {"id": created_id},
            ).all()
            translation_audit = conn.execute(
                sa.text(
                    "SELECT actor_id, action, entity_type, after FROM audit_log "
                    "WHERE entity_type = 'operator_i18n' AND entity_id = :id ORDER BY id"
                ),
                {"id": created_id},
            ).all()
        assert row == (body["legal_name"], "HU", "https://uj-operator.example.hu", 2010)
        assert translations == [
            ("en", f"New {unique}", None),
            ("hu", f"Új {unique}", "Leírás."),
        ]
        assert [item[0:3] for item in operator_audit] == [(editor_id, "INSERT", "operator")]
        assert [item[0:3] for item in translation_audit] == [
            (editor_id, "INSERT", "operator_i18n"),
            (editor_id, "INSERT", "operator_i18n"),
        ]
        assert [item[3]["lang"] for item in translation_audit] == ["hu", "en"]
        assert translation_audit[0][3]["operation"] == "operator_translation_create"
    finally:
        if created_id is not None:
            with owner.begin() as conn:
                conn.execute(
                    sa.text(
                        "DELETE FROM audit_log WHERE entity_type IN ('operator', 'operator_i18n') "
                        "AND entity_id = :id"
                    ),
                    {"id": created_id},
                )
                conn.execute(sa.text("DELETE FROM operator WHERE id = :id"), {"id": created_id})


def test_invalid_creations_are_rejected_without_changes(operator):
    client, owner, editor_id, token, _operator_id, unique = operator
    csrf = csrf_token(client, token)
    url = "/api/admin/v1/operators"
    invalid_bodies = [
        valid_body(f"Új üzemeltető {unique}", country_code="ZZ"),
        valid_body(f"Új üzemeltető {unique}", translations=[{"lang": "xx", "display_name": "X"}]),
        valid_body("   "),
        valid_body(f"Új üzemeltető {unique}", founded=999),
        valid_body("x" * 301),
    ]
    with owner.connect() as conn:
        before = conn.execute(sa.text("SELECT count(*) FROM operator")).scalar_one()
    for body in invalid_bodies:
        response = client.post(url, json=body, headers=headers(token, csrf))
        assert response.status_code == 422, (body, response.text)
    with owner.connect() as conn:
        after = conn.execute(sa.text("SELECT count(*) FROM operator")).scalar_one()
        audit_count = conn.execute(
            sa.text(
                "SELECT count(*) FROM audit_log WHERE actor_id = :actor "
                "AND entity_type IN ('operator', 'operator_i18n')"
            ),
            {"actor": editor_id},
        ).scalar_one()
    assert after == before
    assert audit_count == 0
