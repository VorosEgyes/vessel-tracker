"""A visitor photo stays private until an editor approves it into the vessel photos."""

import base64
import hashlib
import os
import secrets
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from duna.api import auth
from duna.config import Settings
from duna.db import session as db_session
from duna.main import create_app
from duna.services.vessel_photo import UPLOADER_RIGHTS_DECLARATION

ORIGIN = "https://editor.example.test"
ROLES = ("vt_session_reader", "vt_vessel_editor", "anon")


def png_bytes() -> bytes:
    image = BytesIO()
    Image.new("RGB", (2, 2), "blue").save(image, format="PNG")
    return image.getvalue()


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".feedback-photo-db-{uuid4().hex[:8]}"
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
                login = f"feedback_photo_{role}"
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
def photo_env(database, monkeypatch):
    owner, urls, owner_url = database
    settings = Settings(
        _env_file=None,
        database_url=owner_url,
        admin_database_url=urls["vt_session_reader"],
        anon_database_url=urls["anon"],
        feedback_reader_database_url=None,
        feedback_review_database_url=None,
        feedback_limiter_mode="local",
        feedback_limiter_database_url=None,
        feedback_limiter_secret=None,
        feedback_limiter_trusted_proxy_cidrs=None,
        translation_reader_database_url=None,
        translation_editor_database_url=None,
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
                INSERT INTO vessel (slug, sort_name, vessel_type_code, flag_country_code,
                                    operating_area)
                VALUES (:slug, 'FOTOS HAJO', (SELECT code FROM vessel_type LIMIT 1),
                        (SELECT code FROM country LIMIT 1), 'duna')
                RETURNING id
            """),
            {"slug": f"photo-claim-{uuid4().hex}"},
        )
        conn.execute(
            sa.text(
                "INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (:id, 'hu', 'FOTOS HAJO')"
            ),
            {"id": vessel_id},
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
                "email": f"photo-claim-{uuid4().hex}@example.test",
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
                sa.text("DELETE FROM vessel_photo WHERE vessel_id = :id"), {"id": vessel_id}
            )
            conn.execute(
                sa.text("""
                    DELETE FROM audit_log
                    WHERE actor_id = :editor
                       OR (entity_type = 'vessel' AND entity_id = :vessel)
                       OR (entity_type = 'feedback' AND entity_id IN (
                              SELECT id FROM feedback WHERE vessel_id = :vessel))
                """),
                {"editor": editor_id, "vessel": vessel_id},
            )
            conn.execute(sa.text("DELETE FROM feedback WHERE vessel_id = :id"), {"id": vessel_id})
            conn.execute(
                sa.text("DELETE FROM vessel_i18n WHERE vessel_id = :id"), {"id": vessel_id}
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": editor_id})
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def photo_payload(vessel_id, content, **overrides):
    photo = {
        "content": base64.b64encode(content).decode("ascii"),
        "source": " Készítő ",
        "consent": True,
    }
    photo.update(overrides.pop("photo", {}))
    return {
        "vessel_id": vessel_id,
        "subject": "data_correction",
        "category": "data_correction",
        "body": "",
        "photo": photo,
        **overrides,
    }


def test_a_public_photo_upload_waits_for_approval_and_becomes_public(photo_env):
    client, owner, vessel_id, editor_id, token = photo_env
    content = png_bytes()
    response = client.post("/api/v1/feedback", json=photo_payload(vessel_id, content))
    assert response.status_code == 201, response.text
    feedback_id = response.json()["id"]
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("""
                SELECT status, body, photo_content, photo_media_type,
                       photo_source, photo_rights
                FROM feedback WHERE id = :id
            """),
            {"id": feedback_id},
        ).one()
    assert row[0] == "new"
    assert row[1] == ""
    assert bytes(row[2]) == content
    assert row[3] == "image/png"
    assert row[4] == "Készítő"
    assert row[5] == UPLOADER_RIGHTS_DECLARATION
    # **A jóváhagyás előtt a nyilvános oldal nem látja a képet.**
    public = client.get(f"/api/v1/vessels/{vessel_id}")
    assert public.status_code == 200, public.text
    assert public.json()["data"]["photos"] == []

    headers = {"cookie": f"vt_session={token}"}
    claims = client.get("/api/admin/v1/claims", headers=headers)
    assert claims.status_code == 200, claims.text
    item = next(row for row in claims.json()["data"] if row["id"] == feedback_id)
    assert item["has_photo"] is True
    detail = client.get(f"/api/admin/v1/claims/{feedback_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    claim = detail.json()["claim"]
    assert claim["has_photo"] is True
    assert claim["photo_source"] == "Készítő"
    assert claim["photo_rights"] == UPLOADER_RIGHTS_DECLARATION
    assert detail.json()["photo_positions"] == []
    assert client.get(f"/api/admin/v1/claims/{feedback_id}/photo").status_code == 401
    preview = client.get(f"/api/admin/v1/claims/{feedback_id}/photo", headers=headers)
    assert preview.status_code == 200
    assert preview.content == content
    assert preview.headers["content-type"] == "image/png"

    csrf = csrf_token(client, token)
    approved = client.post(
        f"/api/admin/v1/claims/{feedback_id}/approve",
        json={"reason": "Jó kép a hajóról"},
        headers={**headers, "X-CSRF-Token": csrf},
    )
    assert approved.status_code == 204, approved.text
    with owner.connect() as conn:
        photo = conn.execute(
            sa.text("""
                SELECT position, content, media_type, source, rights, uploaded_by
                FROM vessel_photo WHERE vessel_id = :id
            """),
            {"id": vessel_id},
        ).one()
        feedback = conn.execute(
            sa.text("""
                SELECT status, handled_by, photo_content, photo_media_type,
                       photo_source, photo_rights
                FROM feedback WHERE id = :id
            """),
            {"id": feedback_id},
        ).one()
        upload_audit = conn.execute(
            sa.text("""
                SELECT actor_id, entity_type, entity_id, after
                FROM audit_log
                WHERE after->>'operation' = 'photo_upload' AND entity_id = :vessel
            """),
            {"vessel": vessel_id},
        ).all()
        approval_audit = conn.execute(
            sa.text("""
                SELECT after FROM audit_log
                WHERE entity_type = 'feedback' AND entity_id = :id
                  AND after->>'operation' = 'claim_approval'
            """),
            {"id": feedback_id},
        ).all()
    assert photo[0] == 1
    assert bytes(photo[1]) == content
    assert photo[2] == "image/png"
    assert photo[3] == "Készítő"
    assert photo[4] == UPLOADER_RIGHTS_DECLARATION
    assert photo[5] == editor_id
    assert feedback == ("accepted", editor_id, None, None, None, None)
    assert upload_audit[0][0] == editor_id
    assert upload_audit[0][1] == "vessel"
    assert upload_audit[0][2] == vessel_id
    assert upload_audit[0][3]["position"] == 1
    assert upload_audit[0][3]["size"] == len(content)
    assert approval_audit[0][0]["photo_position"] == 1
    # **A jóváhagyás után a nyilvános API és a képvégpont is adja.**
    public = client.get(f"/api/v1/vessels/{vessel_id}")
    assert public.status_code == 200, public.text
    photos = public.json()["data"]["photos"]
    assert len(photos) == 1
    assert photos[0]["position"] == 1
    assert photos[0]["source"] == "Készítő"
    served = client.get(f"/api/v1/vessels/{vessel_id}/photos/{photos[0]['id']}")
    assert served.status_code == 200
    assert served.content == content
    # **A függőben lévő kép eltűnt a kérelemből.**
    assert (
        client.get(f"/api/admin/v1/claims/{feedback_id}/photo", headers=headers).status_code == 404
    )


def test_a_rejected_photo_is_not_published_and_the_bytes_are_removed(photo_env):
    client, owner, vessel_id, _editor_id, token = photo_env
    response = client.post("/api/v1/feedback", json=photo_payload(vessel_id, png_bytes()))
    assert response.status_code == 201, response.text
    feedback_id = response.json()["id"]
    headers = {"cookie": f"vt_session={token}"}
    csrf = csrf_token(client, token)
    rejected = client.post(
        f"/api/admin/v1/claims/{feedback_id}/reject",
        json={"reason": "Rossz minőségű kép"},
        headers={**headers, "X-CSRF-Token": csrf},
    )
    assert rejected.status_code == 204, rejected.text
    with owner.connect() as conn:
        feedback = conn.execute(
            sa.text("""
                SELECT status, photo_content, photo_media_type, photo_source, photo_rights
                FROM feedback WHERE id = :id
            """),
            {"id": feedback_id},
        ).one()
        photo_count = conn.execute(
            sa.text("SELECT count(*) FROM vessel_photo WHERE vessel_id = :id"),
            {"id": vessel_id},
        ).scalar()
    assert feedback == ("rejected", None, None, None, None)
    assert photo_count == 0
    assert (
        client.get(f"/api/admin/v1/claims/{feedback_id}/photo", headers=headers).status_code == 404
    )
    assert client.get(f"/api/v1/vessels/{vessel_id}").json()["data"]["photos"] == []


def test_the_photo_uses_the_first_free_slot(photo_env):
    client, owner, vessel_id, editor_id, token = photo_env
    old = png_bytes()
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                INSERT INTO vessel_photo
                    (vessel_id, position, content, media_type, source, rights, uploaded_by)
                VALUES (:id, 1, :content, 'image/png', 'Régi forrás', 'Régi jog', :editor)
            """),
            {"id": vessel_id, "content": old, "editor": editor_id},
        )
    new = png_bytes()
    response = client.post("/api/v1/feedback", json=photo_payload(vessel_id, new))
    assert response.status_code == 201, response.text
    feedback_id = response.json()["id"]
    headers = {"cookie": f"vt_session={token}"}
    detail = client.get(f"/api/admin/v1/claims/{feedback_id}", headers=headers)
    assert detail.json()["photo_positions"] == [1]
    csrf = csrf_token(client, token)
    approved = client.post(
        f"/api/admin/v1/claims/{feedback_id}/approve",
        json={"reason": "Jó kép"},
        headers={**headers, "X-CSRF-Token": csrf},
    )
    assert approved.status_code == 204, approved.text
    with owner.connect() as conn:
        rows = conn.execute(
            sa.text("""
                SELECT position, source FROM vessel_photo
                WHERE vessel_id = :id ORDER BY position
            """),
            {"id": vessel_id},
        ).all()
    assert [(row[0], row[1]) for row in rows] == [(1, "Régi forrás"), (2, "Készítő")]


def test_a_full_vessel_needs_an_explicit_position_to_replace(photo_env):
    client, owner, vessel_id, editor_id, token = photo_env
    with owner.begin() as conn:
        for position in (1, 2, 3):
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_photo
                        (vessel_id, position, content, media_type, source, rights, uploaded_by)
                    VALUES (:id, :position, :content, 'image/png', :source, 'Régi jog', :editor)
                """),
                {
                    "id": vessel_id,
                    "position": position,
                    "content": png_bytes(),
                    "source": f"Régi {position}",
                    "editor": editor_id,
                },
            )
    content = png_bytes()
    response = client.post("/api/v1/feedback", json=photo_payload(vessel_id, content))
    assert response.status_code == 201, response.text
    feedback_id = response.json()["id"]
    headers = {"cookie": f"vt_session={token}"}
    csrf = csrf_token(client, token)
    detail = client.get(f"/api/admin/v1/claims/{feedback_id}", headers=headers)
    assert detail.json()["photo_positions"] == [1, 2, 3]
    missing = client.post(
        f"/api/admin/v1/claims/{feedback_id}/approve",
        json={"reason": "Jó kép"},
        headers={**headers, "X-CSRF-Token": csrf},
    )
    assert missing.status_code == 422, missing.text
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id}
            ).scalar()
            == "new"
        )
    replaced = client.post(
        f"/api/admin/v1/claims/{feedback_id}/approve",
        json={"reason": "Jó kép", "photo_position": 2},
        headers={**headers, "X-CSRF-Token": csrf},
    )
    assert replaced.status_code == 204, replaced.text
    with owner.connect() as conn:
        rows = conn.execute(
            sa.text("""
                SELECT position, source FROM vessel_photo
                WHERE vessel_id = :id ORDER BY position
            """),
            {"id": vessel_id},
        ).all()
        status = conn.execute(
            sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": feedback_id}
        ).scalar()
    assert [(row[0], row[1]) for row in rows] == [(1, "Régi 1"), (2, "Készítő"), (3, "Régi 3")]
    assert status == "accepted"


def test_invalid_photo_submissions_are_rejected(photo_env):
    client, owner, vessel_id, _editor_id, _token = photo_env
    content = png_bytes()

    def post(payload):
        return client.post("/api/v1/feedback", json=payload)

    assert post(photo_payload(None, content)).status_code == 422
    assert post(photo_payload(vessel_id, content, photo={"consent": False})).status_code == 422
    assert post(photo_payload(vessel_id, content, photo={"source": "   "})).status_code == 422
    assert post(photo_payload(vessel_id, b"not an image")).status_code == 422
    with owner.connect() as conn:
        assert conn.execute(sa.text("SELECT count(*) FROM feedback")).scalar() == 0
    ok = post({"vessel_id": vessel_id, "body": "Szöveges javaslat"})
    assert ok.status_code == 201, ok.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text(
                "SELECT photo_content, photo_source, photo_rights FROM feedback WHERE id = :id"
            ),
            {"id": ok.json()["id"]},
        ).one()
    assert row == (None, None, None)
