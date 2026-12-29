"""Real HTTP vessel corrections against an exclusively test-owned migrated PostgreSQL."""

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
        conn.execute(
            sa.text(
                "INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (:id, 'hu', 'TESZTHAJO')"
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
                sa.text("DELETE FROM vessel_photo WHERE vessel_id = :id"), {"id": vessel_id}
            )
            conn.execute(
                sa.text(
                    "DELETE FROM audit_log "
                    "WHERE (entity_type IN ('vessel', 'vessel_cert', 'app_user') "
                    "       AND entity_id = ANY(:ids)) "
                    "   OR actor_id = ANY(:ids)"
                ),
                {"ids": [vessel_id, editor_id]},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": editor_id})
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def test_vessel_photo_upload_publication_replacement_and_removal(vessel):
    client, owner, vessel_id, editor_id, token = vessel
    headers = {"cookie": f"vt_session={token}", "X-CSRF-Token": csrf_token(client, token)}
    image = BytesIO()
    Image.new("RGB", (2, 2), "blue").save(image, format="PNG")
    content = image.getvalue()
    body = {
        "content": base64.b64encode(content).decode("ascii"),
        "source": " Fotós ",
        "rights": " Engedéllyel ",
    }
    # **a FŐ KÉP** (a pozíció 1) -> **a galéria a 2-3**.
    url = f"/api/admin/v1/vessels/{vessel_id}/photos/1"
    assert client.put(url, json=body).status_code == 401
    assert client.put(url, json=body, headers={"cookie": f"vt_session={token}"}).status_code == 403
    result = client.put(url, json=body, headers=headers)
    assert result.status_code == 204, result.text
    detail = client.get(f"/api/v1/vessels/{vessel_id}").json()["data"]
    assert len(detail["photos"]) == 1
    assert detail["photos"][0]["position"] == 1
    assert detail["photos"][0]["source"] == "Fotós"
    assert detail["photos"][0]["rights"] == "Engedéllyel"
    photo_id = detail["photos"][0]["id"]
    photo = client.get(f"/api/v1/vessels/{vessel_id}/photos/{photo_id}")
    assert photo.content == content
    assert photo.headers["content-type"] == "image/png"
    assert photo.headers["x-content-type-options"] == "nosniff"
    assert photo.headers["cache-control"] == "no-store"
    # **a kep a masik hajohoz nem tartozhat** -> **a szuro a hajon van**.
    assert client.get(f"/api/v1/vessels/{vessel_id + 1}/photos/{photo_id}").status_code == 404
    with owner.begin() as conn:
        conn.exec_driver_sql("SET LOCAL ROLE public_api")
        assert (
            conn.scalar(
                sa.text("SELECT source FROM vessel_photo WHERE vessel_id = :id AND position = 1"),
                {"id": vessel_id},
            )
            == "Fotós"
        )
    bad = {**body, "content": base64.b64encode(b"not an image").decode("ascii")}
    assert client.put(url, json=bad, headers=headers).status_code == 422
    assert client.put(url, json={**body, "rights": "  "}, headers=headers).status_code == 422
    assert client.put(url, content=b"x" * 6_680_001, headers=headers).status_code == 413
    assert client.get(f"/api/v1/vessels/{vessel_id}/photos/{photo_id}").content == content
    # **a pozíción kívüli hely elutasítva** -> **legfeljebb három kép**.
    assert (
        client.put(
            f"/api/admin/v1/vessels/{vessel_id}/photos/4", json=body, headers=headers
        ).status_code
        == 422
    )
    # **a GALÉRIA** (a 2-es és a 3-as hely) -> **a fő kép megmarad**.
    for position in (2, 3):
        gallery_url = f"/api/admin/v1/vessels/{vessel_id}/photos/{position}"
        assert client.put(gallery_url, json=body, headers=headers).status_code == 204
    detail = client.get(f"/api/v1/vessels/{vessel_id}").json()["data"]
    assert [photo["position"] for photo in detail["photos"]] == [1, 2, 3]
    gallery_id = detail["photos"][1]["id"]
    # **a feltöltés a HELYET foglalja el** -> **a galéria nem nő**.
    assert (
        client.put(
            f"/api/admin/v1/vessels/{vessel_id}/photos/2",
            json={**body, "source": "Másik"},
            headers=headers,
        ).status_code
        == 204
    )
    detail = client.get(f"/api/v1/vessels/{vessel_id}").json()["data"]
    assert len(detail["photos"]) == 3
    assert detail["photos"][1]["source"] == "Másik"
    # **a hely üresen marad a törlés után** -> **a többi kép megmarad**.
    assert client.delete(url, headers={"cookie": f"vt_session={token}"}).status_code == 403
    assert (
        client.delete(f"/api/admin/v1/vessels/{vessel_id}/photos/2", headers=headers).status_code
        == 204
    )
    assert (
        client.delete(f"/api/admin/v1/vessels/{vessel_id}/photos/2", headers=headers).status_code
        == 404
    )
    detail = client.get(f"/api/v1/vessels/{vessel_id}").json()["data"]
    assert [photo["position"] for photo in detail["photos"]] == [1, 3]
    assert client.get(f"/api/v1/vessels/{vessel_id}/photos/{gallery_id}").status_code == 404
    # **a FŐ KÉP törlése** -> **a maradék galéria kép megmarad**.
    assert client.delete(url, headers=headers).status_code == 204
    detail = client.get(f"/api/v1/vessels/{vessel_id}").json()["data"]
    assert [photo["position"] for photo in detail["photos"]] == [3]
    assert client.get(f"/api/v1/vessels/{vessel_id}/photos/{photo_id}").status_code == 404
    with owner.connect() as conn:
        audits = conn.execute(
            sa.text("""
                SELECT actor_id, after FROM audit_log
                WHERE entity_type = 'vessel' AND entity_id = :id
                    AND after->>'operation' IN ('photo_upload', 'photo_remove')
                ORDER BY id
            """),
            {"id": vessel_id},
        ).all()
    assert [row.after["operation"] for row in audits] == [
        "photo_upload",
        "photo_upload",
        "photo_upload",
        "photo_upload",
        "photo_remove",
        "photo_remove",
    ]
    assert all(row.actor_id == editor_id and "content" not in row.after for row in audits)


def patch_vessel(client, token, vessel_id, body, csrf=None):
    headers = {"cookie": f"vt_session={token}"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.patch(f"/api/admin/v1/vessels/{vessel_id}", json=body, headers=headers)


def test_an_editor_corrects_a_field_and_the_origin_is_recorded(vessel):
    client, owner, vessel_id, editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_vessel(
        client, token, vessel_id, {"length_m": "88.25", "beam_m": "11.50"}, csrf
    )
    assert response.status_code == 204, response.text
    assert response.headers["cache-control"] == "no-store"
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT length_m, beam_m FROM vessel WHERE id = :id"),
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
    assert str(row[1]) == "11.50"
    assert origins == [
        ("beam_m", "editorial", "11.50", 1.0, True),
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
                "fields": {"beam_m": "11.50", "length_m": "88.25"},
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


def test_an_editor_writes_the_engine_description(vessel):
    """**A motor leírása** (a `0040` bővítés) -> **a szabad szöveg a
    szerkesztőből** -> **az eredet is rögzül** -> **a nézet visszaadja**.
    """
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_vessel(client, token, vessel_id, {"engine_description": "2x1544 LE"}, csrf)
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        stored = conn.execute(
            sa.text("SELECT engine_description FROM vessel WHERE id = :id"),
            {"id": vessel_id},
        ).scalar()
        origin = conn.execute(
            sa.text(
                "SELECT origin, value_snapshot FROM vessel_data_origin "
                "WHERE vessel_id = :id AND field_name = 'engine_description'"
            ),
            {"id": vessel_id},
        ).one()
    assert stored == "2x1544 LE"
    assert origin == ("editorial", "2x1544 LE")
    view = client.get(
        f"/api/admin/v1/vessels/{vessel_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert view.status_code == 200, view.text
    assert view.json()["fields"]["engine_description"] == "2x1544 LE"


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


def patch_translation(client, token, vessel_id, body, csrf=None):
    headers = {"cookie": f"vt_session={token}"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.patch(f"/api/admin/v1/vessels/{vessel_id}/i18n", json=body, headers=headers)


def test_an_editor_corrects_the_hungarian_name_and_the_sort_key(vessel):
    client, owner, vessel_id, editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_translation(
        client, token, vessel_id, {"lang": "hu", "name": "TESZTHAJO KFT"}, csrf
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT name FROM vessel_i18n WHERE vessel_id = :id AND lang = 'hu'"),
            {"id": vessel_id},
        ).one()
        sort_name = conn.execute(
            sa.text("SELECT sort_name FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).one()[0]
        origins = conn.execute(
            sa.text("""
                SELECT field_name, origin, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id ORDER BY field_name
            """),
            {"id": vessel_id},
        ).all()
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, after FROM audit_log WHERE entity_type = 'vessel' "
                "AND entity_id = :id AND after->>'operation' IS NOT NULL"
            ),
            {"id": vessel_id},
        ).all()
    assert row[0] == "TESZTHAJO KFT"
    assert sort_name == "teszthajo kft"
    assert origins == [("name.hu", "editorial", "TESZTHAJO KFT")]
    assert audit == [
        (
            editor_id,
            {
                "operation": "editorial_translation_update",
                "lang": "hu",
                "fields": {"name": "TESZTHAJO KFT"},
            },
        )
    ]


def test_clearing_the_name_of_an_existing_translation_is_rejected(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert (
        patch_translation(
            client, token, vessel_id, {"lang": "hu", "name": "MEGLEVO NEV"}, csrf
        ).status_code
        == 204
    )
    response = patch_translation(client, token, vessel_id, {"lang": "hu", "name": None}, csrf)
    assert response.status_code == 422
    with owner.connect() as conn:
        name = conn.execute(
            sa.text("SELECT name FROM vessel_i18n WHERE vessel_id = :id AND lang = 'hu'"),
            {"id": vessel_id},
        ).one()[0]
        snapshot = conn.execute(
            sa.text(
                "SELECT value_snapshot FROM vessel_data_origin "
                "WHERE vessel_id = :id AND field_name = 'name.hu'"
            ),
            {"id": vessel_id},
        ).one()[0]
    assert name == "MEGLEVO NEV"
    assert snapshot == "MEGLEVO NEV"


def test_a_new_language_needs_a_name(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_translation(client, token, vessel_id, {"lang": "de"}, csrf)
    assert response.status_code == 422
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT count(*) FROM vessel_i18n WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).scalar()
            == 1
        )


def test_an_unknown_language_is_rejected(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_translation(client, token, vessel_id, {"lang": "xx", "name": "X"}, csrf)
    assert response.status_code == 422
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT count(*) FROM vessel_data_origin WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).scalar()
            == 0
        )


def test_the_description_can_be_cleared(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    history = "ő" * 1200
    assert (
        patch_translation(
            client, token, vessel_id, {"lang": "hu", "description": history}, csrf
        ).status_code
        == 204
    )
    assert (
        patch_translation(
            client, token, vessel_id, {"lang": "hu", "description": history + "."}, csrf
        ).status_code
        == 422
    )
    assert (
        patch_translation(
            client, token, vessel_id, {"lang": "hu", "description": None}, csrf
        ).status_code
        == 204
    )
    with owner.connect() as conn:
        description = conn.execute(
            sa.text("SELECT description FROM vessel_i18n WHERE vessel_id = :id AND lang = 'hu'"),
            {"id": vessel_id},
        ).one()[0]
        origin = conn.execute(
            sa.text("""
                SELECT value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'description.hu'
            """),
            {"id": vessel_id},
        ).one()
    assert description is None
    assert origin[0] is None


def test_the_editing_view_lists_the_fields_the_translations_and_the_origins(vessel):
    client, _owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    response = client.get(
        f"/api/admin/v1/vessels/{vessel_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["id"] == vessel_id
    assert payload["fields"]["length_m"] == "88.25"
    assert payload["fields"]["beam_m"] is None
    assert payload["translations"]["hu"]["name"] == "TESZTHAJO"
    assert payload["translations"]["hu"]["description"] is None
    assert payload["origins"] == [
        {
            "field_name": "length_m",
            "origin": "editorial",
            "value_snapshot": "88.25",
            "observed_at": payload["origins"][0]["observed_at"],
            "confidence": 1.0,
            "source_name": None,
            "source_code": None,
            "is_current": True,
        }
    ]


def test_the_editing_view_reports_an_unknown_vessel(vessel):
    client, _owner, _vessel_id, _editor_id, token = vessel
    response = client.get(
        "/api/admin/v1/vessels/9223372036854775807",
        headers={"cookie": f"vt_session={token}"},
    )
    assert response.status_code == 404


def test_the_editing_view_requires_a_session(vessel):
    client, _owner, vessel_id, _editor_id, _token = vessel
    response = client.get(f"/api/admin/v1/vessels/{vessel_id}")
    assert response.status_code == 401


def add_certificate(client, token, vessel_id, body, csrf=None):
    headers = {"cookie": f"vt_session={token}"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(
        f"/api/admin/v1/vessels/{vessel_id}/certificates", json=body, headers=headers
    )


def test_an_editor_adds_and_removes_a_certificate(vessel):
    client, owner, vessel_id, editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = add_certificate(
        client,
        token,
        vessel_id,
        {"cert_type": "nemzetkozi hajozasi engedely", "authority": "hatosag"},
        csrf,
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        certs = conn.execute(
            sa.text("""
                SELECT id, cert_type, authority FROM vessel_cert
                WHERE vessel_id = :id ORDER BY id
            """),
            {"id": vessel_id},
        ).all()
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, action, after FROM audit_log "
                "WHERE entity_type = 'vessel_cert' AND after->>'operation' IS NOT NULL"
            ),
        ).all()
    assert len(certs) == 1
    assert certs[0][1] == "nemzetkozi hajozasi engedely"
    assert certs[0][2] == "hatosag"
    assert audit[0][0] == editor_id
    assert audit[0][1] == "INSERT"
    with owner.connect() as conn:
        add_record = conn.execute(
            sa.text(
                "SELECT entity_type, entity_id FROM audit_log "
                "WHERE after->>'operation' = 'certificate_add'"
            )
        ).one()
    assert add_record == ("vessel_cert", certs[0][0])

    response = client.delete(
        f"/api/admin/v1/vessels/{vessel_id}/certificates/{certs[0][0]}",
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT count(*) FROM vessel_cert WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).scalar()
            == 0
        )
        remove_record = conn.execute(
            sa.text(
                "SELECT entity_type, entity_id FROM audit_log "
                "WHERE entity_type = 'vessel_cert' AND after->>'operation' = 'certificate_remove'"
            )
        ).one()
    assert remove_record == ("vessel_cert", certs[0][0])


def test_a_certificate_of_another_vessel_is_not_removed(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    with owner.begin() as conn:
        other_id = conn.scalar(
            sa.text("""
                INSERT INTO vessel (slug, sort_name, vessel_type_code, flag_country_code)
                VALUES (:slug, 'OTHER', (SELECT code FROM vessel_type LIMIT 1),
                        (SELECT code FROM country LIMIT 1))
                RETURNING id
            """),
            {"slug": f"other-vessel-{uuid4().hex}"},
        )
        cert_id = conn.scalar(
            sa.text(
                "INSERT INTO vessel_cert (vessel_id, cert_type) VALUES (:id, 'x') RETURNING id"
            ),
            {"id": other_id},
        )
    try:
        response = client.delete(
            f"/api/admin/v1/vessels/{vessel_id}/certificates/{cert_id}",
            headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
        )
        assert response.status_code == 404
        with owner.connect() as conn:
            assert (
                conn.execute(
                    sa.text("SELECT count(*) FROM vessel_cert WHERE id = :id"), {"id": cert_id}
                ).scalar()
                == 1
            )
    finally:
        with owner.begin() as conn:
            conn.execute(sa.text("DELETE FROM vessel_cert WHERE id = :id"), {"id": cert_id})
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": other_id})


def test_a_missing_certificate_type_is_rejected(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = add_certificate(client, token, vessel_id, {"cert_type": "  "}, csrf)
    assert response.status_code == 422
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT count(*) FROM vessel_cert WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).scalar()
            == 0
        )


def add_ais_origin(owner, vessel_id, field_name, value):
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                INSERT INTO vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, confidence, is_current)
                VALUES (:vessel_id, :field_name, 'ais', :value, 0.9, true)
            """),
            {"vessel_id": vessel_id, "field_name": field_name, "value": value},
        )


def test_the_conflicts_are_listed_with_both_values(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    add_ais_origin(owner, vessel_id, "length_m", "85.50")
    response = client.get("/api/admin/v1/conflicts", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["meta"]["has_more"] is False
    assert payload["meta"]["total"] == len(payload["data"])
    conflict = payload["data"][0]
    assert conflict["vessel_id"] == vessel_id
    assert conflict["field_name"] == "length_m"
    values = {item["origin"]: item["value_snapshot"] for item in conflict["origins"]}
    assert values == {"ais": "85.50", "editorial": "88.25"}


def test_the_row_level_audit_carries_the_editor(vessel):
    """**A trigger szintu audit aktora a valos szerkeszto** (a `02` §5.6:
    a `app.user_id` a sessionben allitva van) -> **nem a `system`**
    (a `audit_row_change` trigger a `current_setting('app.user_id')`-t
    olvassa -> **a tranzakcio elejen be kell allitani**).
    """
    client, owner, vessel_id, editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    with owner.connect() as conn:
        actors = (
            conn.execute(
                sa.text("""
                    SELECT DISTINCT actor_id FROM audit_log
                    WHERE entity_type = 'vessel' AND entity_id = :id
                      AND action = 'UPDATE' AND after IS NOT NULL
                """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
    assert actors == [editor_id]


def test_an_integer_conflict_can_be_decided(vessel):
    """**A szám mező konfliktusa is oldható** -> **a snapshot (egy
    string) a DB oldalon castolódik** -> **a `power_kw` a kivont
    erteket veszi fel** (a `07` §3.1).
    """
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"power_kw": 1200}, csrf).status_code == 204
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                INSERT INTO vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, confidence, is_current)
                VALUES (:vessel_id, 'power_kw', 'operator_claimed', '1000', 0.9, true)
            """),
            {"vessel_id": vessel_id},
        )
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/power_kw",
        json={"decision": "operator_claimed"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        value = conn.execute(
            sa.text("SELECT power_kw FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).one()[0]
    assert value == 1000


def test_a_value_out_of_range_is_rejected(vessel):
    """**A `numeric(6,2)` oszlop hatarai** -> **a hiba 422**, nem 503
    (a `07` §3.1: a hibas bemenet a kereshez tartozik).
    """
    client, _owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_vessel(client, token, vessel_id, {"length_m": "10000"}, csrf)
    assert response.status_code == 422, response.text
    response = patch_vessel(client, token, vessel_id, {"build_year": 40000}, csrf)
    assert response.status_code == 422, response.text


def test_invalid_numeric_forms_and_unknown_relations_are_rejected(vessel):
    """**Alsó korlát, két tizedes, kitevős alak tiltása és a hiányzó
    kapcsolat** -> **mind 422, nem 503**.
    """
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    for body in (
        {"length_m": "-5"},
        {"length_m": "12.345"},
        {"length_m": "1e2"},
        {"length_m": "NaN"},
        {"length_m": "Infinity"},
        {"operator_id": 9223372036854775807},
        {"home_port_id": 9223372036854775807},
    ):
        response = patch_vessel(client, token, vessel_id, body, csrf)
        assert response.status_code == 422, (body, response.text)
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT length_m, operator_id FROM vessel WHERE id = :id"),
            {"id": vessel_id},
        ).one()
        origins = conn.execute(
            sa.text("SELECT count(*) FROM vessel_data_origin WHERE vessel_id = :id"),
            {"id": vessel_id},
        ).scalar()
    assert row == (None, None)
    assert origins == 0


def test_an_outdated_edit_is_rejected_with_conflict(vessel):
    """**Optimista zárás** -> **az elavult `expected_updated_at` 409** ->
    **a későbbi mentés nem írja felül a másik szerkesztő adatát**.
    """
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    first = client.get(
        f"/api/admin/v1/vessels/{vessel_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert first.status_code == 200, first.text
    stale = first.json()["updated_at"]
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    response = patch_vessel(
        client,
        token,
        vessel_id,
        {"length_m": "91.50", "expected_updated_at": stale},
        csrf,
    )
    assert response.status_code == 409, response.text
    with owner.connect() as conn:
        value = conn.execute(
            sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).one()[0]
    assert str(value) == "88.25"
    fresh = client.get(
        f"/api/admin/v1/vessels/{vessel_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert fresh.json()["updated_at"] != stale
    response = patch_vessel(
        client,
        token,
        vessel_id,
        {"length_m": "91.50", "expected_updated_at": fresh.json()["updated_at"]},
        csrf,
    )
    assert response.status_code == 204, response.text


def test_the_ais_value_wins_and_the_editorial_origin_is_archived(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    add_ais_origin(owner, vessel_id, "length_m", "85.50")
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/length_m",
        json={"decision": "ais"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        current = (
            conn.execute(
                sa.text("""
                SELECT origin FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'length_m' AND is_current
            """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
    assert current == ["ais"]
    detail = client.get(f"/api/v1/vessels/{vessel_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["length_m"] == "85.50"


def test_selecting_a_missing_origin_preserves_the_conflict(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    add_ais_origin(owner, vessel_id, "length_m", "85.50")
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/length_m",
        json={"decision": "operator_claimed"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    response = client.get("/api/admin/v1/conflicts", headers={"cookie": f"vt_session={token}"})
    assert {item["origin"] for item in response.json()["data"][0]["origins"]} == {
        "ais",
        "editorial",
    }


def test_the_operator_claim_wins_and_the_vessel_value_follows(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    add_ais_origin(owner, vessel_id, "length_m", "85.50")
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE vessel_data_origin SET origin = 'operator_claimed'
                WHERE vessel_id = :id AND field_name = 'length_m' AND origin = 'editorial'
            """),
            {"id": vessel_id},
        )
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/length_m",
        json={"decision": "operator_claimed"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        current = (
            conn.execute(
                sa.text("""
                SELECT origin FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'length_m' AND is_current
            """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
        length = conn.execute(
            sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).one()[0]
    assert current == ["operator_claimed"]
    assert str(length) == "88.25"


def test_both_values_stay_current(vessel):
    client, owner, vessel_id, editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    add_ais_origin(owner, vessel_id, "length_m", "85.50")
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/length_m",
        json={"decision": "both"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        current = (
            conn.execute(
                sa.text("""
                SELECT origin FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'length_m' AND is_current
                ORDER BY origin
            """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, after FROM audit_log WHERE entity_type = 'vessel' "
                "AND entity_id = :id AND after->>'operation' = 'conflict_decision'"
            ),
            {"id": vessel_id},
        ).all()
        resolution = conn.execute(
            sa.text(
                "SELECT decision, resolved_by FROM vessel_conflict_resolution "
                "WHERE vessel_id = :id AND field_name = 'length_m'"
            ),
            {"id": vessel_id},
        ).one()
    assert current == ["ais", "editorial"]
    assert audit == [
        (
            editor_id,
            {"operation": "conflict_decision", "field_name": "length_m", "decision": "both"},
        )
    ]
    assert resolution == ("both", editor_id)
    listed = client.get("/api/admin/v1/conflicts", headers={"cookie": f"vt_session={token}"})
    assert listed.status_code == 200, listed.text
    assert all(
        not (c["vessel_id"] == vessel_id and c["field_name"] == "length_m")
        for c in listed.json()["data"]
    )
    # **Egy későbbi aktív eredet újra megnyitja a konfliktust.**
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                INSERT INTO vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, confidence,
                     observed_at, is_current)
                VALUES (:vessel_id, 'length_m', 'official', '84.00', 0.95,
                        now() + interval '1 minute', true)
            """),
            {"vessel_id": vessel_id},
        )
    listed = client.get("/api/admin/v1/conflicts", headers={"cookie": f"vt_session={token}"})
    matches = [
        c
        for c in listed.json()["data"]
        if c["vessel_id"] == vessel_id and c["field_name"] == "length_m"
    ]
    assert len(matches) == 1
    assert {item["origin"] for item in matches[0]["origins"]} == {
        "ais",
        "editorial",
        "official",
    }


def test_an_unknown_field_or_decision_is_rejected(vessel):
    client, _owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/not_a_field",
        json={"decision": "ais"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/length_m",
        json={"decision": "unknown"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422


def test_a_field_without_a_conflict_is_reported(vessel):
    client, _owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/length_m",
        json={"decision": "ais"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 404


def test_a_translation_conflict_can_be_decided_with_the_ais_value(vessel):
    """**A `name.hu` konfliktus is oldható** -> **a nyertes snapshot a
    `vessel_i18n`-be kerul** -> **a magyar `sort_name` koveti a nevet**.
    """
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert (
        patch_translation(
            client, token, vessel_id, {"lang": "hu", "name": "RÉGI NÉV"}, csrf
        ).status_code
        == 204
    )
    add_ais_origin(owner, vessel_id, "name.hu", "AGNES")
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/name.hu",
        json={"decision": "ais"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        name = conn.scalar(
            sa.text("SELECT name FROM vessel_i18n WHERE vessel_id = :id AND lang = 'hu'"),
            {"id": vessel_id},
        )
        sort_name = conn.scalar(
            sa.text("SELECT sort_name FROM vessel WHERE id = :id"), {"id": vessel_id}
        )
        current = (
            conn.execute(
                sa.text("""
                    SELECT origin FROM vessel_data_origin
                    WHERE vessel_id = :id AND field_name = 'name.hu' AND is_current
                """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
    assert name == "AGNES"
    assert sort_name == "agnes"
    assert current == ["ais"]


def test_the_editorial_translation_value_can_win(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert (
        patch_translation(
            client, token, vessel_id, {"lang": "hu", "name": "ÁGNES"}, csrf
        ).status_code
        == 204
    )
    add_ais_origin(owner, vessel_id, "name.hu", "AGNES")
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/name.hu",
        json={"decision": "editorial"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        name = conn.scalar(
            sa.text("SELECT name FROM vessel_i18n WHERE vessel_id = :id AND lang = 'hu'"),
            {"id": vessel_id},
        )
        current = (
            conn.execute(
                sa.text("""
                    SELECT origin FROM vessel_data_origin
                    WHERE vessel_id = :id AND field_name = 'name.hu' AND is_current
                """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
    assert name == "ÁGNES"
    assert current == ["editorial"]


def test_a_description_conflict_writes_the_winning_value(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert (
        patch_translation(
            client,
            token,
            vessel_id,
            {"lang": "hu", "description": "Szerkesztői leírás"},
            csrf,
        ).status_code
        == 204
    )
    add_ais_origin(owner, vessel_id, "description.hu", "AIS leírás")
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/description.hu",
        json={"decision": "ais"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        description = conn.scalar(
            sa.text("SELECT description FROM vessel_i18n WHERE vessel_id = :id AND lang = 'hu'"),
            {"id": vessel_id},
        )
        current = (
            conn.execute(
                sa.text("""
                    SELECT origin FROM vessel_data_origin
                    WHERE vessel_id = :id AND field_name = 'description.hu' AND is_current
                """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
    assert description == "AIS leírás"
    assert current == ["ais"]


def test_an_identifier_conflict_can_be_decided(vessel):
    """**Az `eni` konfliktus is oldható** -> **a nyertes ertek a
    `vessel_identifier`-be kerul** -> **a lapos oszlopot a trigger koveti**.
    """
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"eni": "12345678"}, csrf).status_code == 204
    add_ais_origin(owner, vessel_id, "eni", "87654321")
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/eni",
        json={"decision": "ais"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        flat = conn.scalar(sa.text("SELECT eni FROM vessel WHERE id = :id"), {"id": vessel_id})
        active = conn.execute(
            sa.text("""
                SELECT value, origin FROM vessel_identifier
                WHERE vessel_id = :id AND identifier_type = 'eni' AND valid_to IS NULL
            """),
            {"id": vessel_id},
        ).all()
        current = (
            conn.execute(
                sa.text("""
                    SELECT origin FROM vessel_data_origin
                    WHERE vessel_id = :id AND field_name = 'eni' AND is_current
                """),
                {"id": vessel_id},
            )
            .scalars()
            .all()
        )
    assert flat == "87654321"
    assert active == [("87654321", "ais")]
    assert current == ["ais"]


def test_an_unknown_translation_conflict_field_is_rejected(vessel):
    client, _owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/conflicts/{vessel_id}/name.xx",
        json={"decision": "ais"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422


def test_an_editor_corrects_the_operator_and_the_ports(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    with owner.begin() as conn:
        operator_id = conn.scalar(
            sa.text(
                "INSERT INTO operator (legal_name, country_code) VALUES ('Test Operator', 'HU') RETURNING id"
            )
        )
        port_id = conn.scalar(
            sa.text("""
                INSERT INTO port (code, port_type, waterway_id, country_code)
                VALUES ('PT-TEST', 'public_port', (SELECT id FROM waterway LIMIT 1), 'HU')
                RETURNING id
            """)
        )
    response = client.patch(
        f"/api/admin/v1/vessels/{vessel_id}",
        json={"operator_id": operator_id, "home_port_id": port_id},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT operator_id, home_port_id FROM vessel WHERE id = :id"),
            {"id": vessel_id},
        ).one()
        origin = conn.execute(
            sa.text("""
                SELECT origin, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'operator_id' AND is_current
            """),
            {"id": vessel_id},
        ).all()
    assert row == (operator_id, port_id)
    assert origin == [("editorial", str(operator_id))]
    view = client.get(
        f"/api/admin/v1/vessels/{vessel_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert view.status_code == 200, view.text
    fields = view.json()["fields"]
    assert fields["operator_id"] == str(operator_id)
    assert fields["home_port_id"] == str(port_id)


def test_the_origins_are_listed_with_the_conflicts_and_the_sources(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                INSERT INTO vessel_data_origin
                    (vessel_id, field_name, origin, value_snapshot, confidence, is_current)
                VALUES (:id, 'length_m', 'ais', '85.50', 0.9, true)
            """),
            {"id": vessel_id},
        )
    response = client.get(
        f"/api/admin/v1/vessels/{vessel_id}/origins",
        headers={"cookie": f"vt_session={token}"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["vessel_id"] == vessel_id
    assert {item["field_name"] for item in payload["origins"]} == {"length_m"}
    assert payload["conflicts"][0]["field_name"] == "length_m"
    assert payload["conflicts"][0]["origin_count"] == 2
    assert payload["sources"], "a forrasok listaja kell"


def test_an_editor_records_the_origin_of_a_field(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    assert patch_vessel(client, token, vessel_id, {"length_m": "88.25"}, csrf).status_code == 204
    with owner.connect() as conn:
        source_code = conn.scalar(
            sa.text("SELECT code FROM data_source WHERE active ORDER BY is_primary DESC LIMIT 1")
        )
    response = client.post(
        f"/api/admin/v1/vessels/{vessel_id}/origins",
        json={"field_name": "length_m", "origin": "official", "source_code": source_code},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        origin = conn.execute(
            sa.text("""
                SELECT origin, source_id, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'length_m' AND origin = 'official'
            """),
            {"id": vessel_id},
        ).one()
        audit = (
            conn.execute(
                sa.text(
                    "SELECT after FROM audit_log WHERE entity_type = 'vessel' "
                    "AND after->>'operation' = 'origin_recorded'"
                ),
            )
            .mappings()
            .all()
        )
    assert origin[0] == "official"
    assert origin[1] is not None
    assert origin[2] == "88.25"
    assert audit[0]["after"]["field_name"] == "length_m"


def test_an_unknown_source_code_is_rejected(vessel):
    client, _owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/vessels/{vessel_id}/origins",
        json={"field_name": "length_m", "origin": "official", "source_code": "nincs-ilyen"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422


def test_an_editor_changes_the_classification_fields(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    with owner.connect() as conn:
        type_code = conn.scalar(sa.text("SELECT code FROM vessel_type LIMIT 1"))
        country_code = conn.scalar(sa.text("SELECT code FROM country LIMIT 1"))
    response = patch_vessel(
        client,
        token,
        vessel_id,
        {
            "status": "inactive",
            "vessel_type_code": type_code,
            "operating_area": "balaton",
            "flag_country_code": country_code.lower(),
        },
        csrf,
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text(
                "SELECT status, vessel_type_code, operating_area, flag_country_code "
                "FROM vessel WHERE id = :id"
            ),
            {"id": vessel_id},
        ).one()
        origins = conn.execute(
            sa.text(
                "SELECT field_name, origin, value_snapshot FROM vessel_data_origin "
                "WHERE vessel_id = :id ORDER BY field_name"
            ),
            {"id": vessel_id},
        ).all()
    assert row == ("inactive", type_code, "balaton", country_code)
    assert ("flag_country_code", "editorial", country_code) in origins
    view = client.get(
        f"/api/admin/v1/vessels/{vessel_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert view.status_code == 200, view.text
    fields = view.json()["fields"]
    assert fields["status"] == "inactive"
    assert fields["vessel_type_code"] == type_code
    assert fields["operating_area"] == "balaton"
    assert fields["flag_country_code"] == country_code


def test_unknown_or_missing_classification_values_are_rejected(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    for body in (
        {"status": "bogus"},
        {"status": None},
        {"vessel_type_code": "NINCS_ILYEN"},
        {"vessel_type_code": None},
        {"operating_area": "tenger"},
        {"operating_area": None},
        {"flag_country_code": "ZZ"},
        {"flag_country_code": "H"},
    ):
        assert patch_vessel(client, token, vessel_id, body, csrf).status_code == 422, body
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT count(*) FROM vessel_data_origin WHERE vessel_id = :id"),
                {"id": vessel_id},
            ).scalar()
            == 0
        )


def test_an_editor_edits_the_identifiers_and_the_history_stays(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    response = patch_vessel(
        client,
        token,
        vessel_id,
        {
            "mmsi": "243000123",
            "eni": "12345678",
            "imo": "1234567",
            "callsign": "TESZT1",
        },
        csrf,
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        flat = conn.execute(
            sa.text("SELECT mmsi, eni, imo, callsign FROM vessel WHERE id = :id"),
            {"id": vessel_id},
        ).one()
        rows = conn.execute(
            sa.text(
                "SELECT identifier_type, value, is_primary, origin, valid_to "
                "FROM vessel_identifier WHERE vessel_id = :id ORDER BY identifier_type"
            ),
            {"id": vessel_id},
        ).all()
    assert flat == (243000123, "12345678", "1234567", "TESZT1")
    assert rows == [
        ("callsign", "TESZT1", False, "editorial", None),
        ("eni", "12345678", True, "editorial", None),
        ("imo", "1234567", True, "editorial", None),
        ("mmsi", "243000123", True, "editorial", None),
    ]
    # **A mmsi javitasa** -> **a regi sor lezarul (`valid_to`), az uj aktiv**
    # -> **a lapos oszlop a triggerbol koveti**.
    response = patch_vessel(client, token, vessel_id, {"mmsi": "243000124"}, csrf)
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        active = conn.execute(
            sa.text(
                "SELECT value, valid_to FROM vessel_identifier "
                "WHERE vessel_id = :id AND identifier_type = 'mmsi' ORDER BY id"
            ),
            {"id": vessel_id},
        ).all()
        flat = conn.execute(
            sa.text("SELECT mmsi FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).scalar()
    assert active[0][0] == "243000123" and active[0][1] is not None
    assert active[1] == ("243000124", None)
    assert flat == 243000124
    # **Az azonosito torlese** -> **az aktiv sor lezarul, a lapos oszlop null**.
    response = patch_vessel(client, token, vessel_id, {"callsign": None}, csrf)
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        callsign = conn.execute(
            sa.text("SELECT callsign FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).scalar()
        active_callsign = conn.execute(
            sa.text(
                "SELECT count(*) FROM vessel_identifier "
                "WHERE vessel_id = :id AND identifier_type = 'callsign' AND valid_to IS NULL"
            ),
            {"id": vessel_id},
        ).scalar()
    assert callsign is None
    assert active_callsign == 0
    view = client.get(
        f"/api/admin/v1/vessels/{vessel_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert view.status_code == 200, view.text
    payload = view.json()
    assert payload["callsign"] is None
    assert payload["fields"]["mmsi"] == "243000124"
    assert payload["fields"]["callsign"] is None


def test_invalid_identifiers_are_rejected_without_changes(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    for body in (
        {"mmsi": "12345"},
        {"mmsi": "abcdefghi"},
        {"mmsi": "000000000"},
        {"eni": "1234567"},
        {"eni": "00000000"},
        {"imo": "12345"},
        {"imo": "abcdefg"},
        {"callsign": ""},
        {"callsign": "   "},
    ):
        assert patch_vessel(client, token, vessel_id, body, csrf).status_code == 422, body
    with owner.connect() as conn:
        count = conn.execute(
            sa.text("SELECT count(*) FROM vessel_identifier WHERE vessel_id = :id"),
            {"id": vessel_id},
        ).scalar()
    assert count == 0


def test_an_identifier_already_used_by_another_vessel_is_rejected(vessel):
    client, owner, vessel_id, _editor_id, token = vessel
    csrf = csrf_token(client, token)
    with owner.begin() as conn:
        other_id = conn.scalar(
            sa.text(
                "INSERT INTO vessel (slug, sort_name, vessel_type_code) "
                "VALUES (:slug, 'MASIK', (SELECT code FROM vessel_type LIMIT 1)) RETURNING id"
            ),
            {"slug": f"other-vessel-{uuid4().hex}"},
        )
        conn.execute(
            sa.text(
                "INSERT INTO vessel_identifier "
                "  (vessel_id, identifier_type, value, is_primary, origin) "
                "VALUES (:id, 'mmsi', '243000999', true, 'ais')"
            ),
            {"id": other_id},
        )
    response = patch_vessel(client, token, vessel_id, {"length_m": "50", "mmsi": "243000999"}, csrf)
    assert response.status_code == 422
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT length_m, mmsi FROM vessel WHERE id = :id"),
            {"id": vessel_id},
        ).one()
        identifiers = conn.execute(
            sa.text("SELECT count(*) FROM vessel_identifier WHERE vessel_id = :id"),
            {"id": vessel_id},
        ).scalar()
    # **A tranzakcio rollbackje** -> **a tobbi mezo sem valtozik**.
    assert row == (None, None)
    assert identifiers == 0


def test_an_editor_deletes_the_vessel_and_its_dependents(vessel):
    client, owner, vessel_id, editor_id, token = vessel
    with owner.begin() as conn:
        other_vessel_id = conn.scalar(
            sa.text("""
                INSERT INTO vessel (slug, sort_name, vessel_type_code, flag_country_code)
                VALUES (:slug, 'OTHER VESSEL',
                        (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                        (SELECT code FROM country LIMIT 1))
                RETURNING id
            """),
            {"slug": f"vessel-delete-other-{uuid4().hex}"},
        )
        conn.execute(
            sa.text("INSERT INTO vessel_cert (vessel_id, cert_type) VALUES (:id, 'test-cert')"),
            {"id": vessel_id},
        )
        conn.execute(
            sa.text(
                "INSERT INTO vessel_identifier "
                "(vessel_id, identifier_type, value, is_primary, origin, valid_from) "
                "VALUES (:id, 'mmsi', '243999999', true, 'editorial', CURRENT_DATE)"
            ),
            {"id": vessel_id},
        )
        led_convoy_id = conn.scalar(
            sa.text("INSERT INTO convoy (lead_vessel_id) VALUES (:id) RETURNING id"),
            {"id": vessel_id},
        )
        conn.execute(
            sa.text(
                "INSERT INTO convoy_member (convoy_id, vessel_id, role) "
                "VALUES (:convoy_id, :vessel_id, 'lead')"
            ),
            {"convoy_id": led_convoy_id, "vessel_id": vessel_id},
        )
        other_convoy_id = conn.scalar(
            sa.text("INSERT INTO convoy (lead_vessel_id) VALUES (:id) RETURNING id"),
            {"id": other_vessel_id},
        )
        conn.execute(
            sa.text(
                "INSERT INTO convoy_member (convoy_id, vessel_id, role) "
                "VALUES (:convoy_id, :vessel_id, 'barge')"
            ),
            {"convoy_id": other_convoy_id, "vessel_id": vessel_id},
        )
    try:
        url = f"/api/admin/v1/vessels/{vessel_id}"
        assert client.delete(url).status_code == 401
        assert client.delete(url, headers={"cookie": f"vt_session={token}"}).status_code == 403
        headers = {"cookie": f"vt_session={token}", "X-CSRF-Token": csrf_token(client, token)}
        deleted = client.delete(url, headers=headers)
        assert deleted.status_code == 204, deleted.text
        with owner.connect() as conn:
            counts = {
                "vessel": conn.scalar(
                    sa.text("SELECT count(*) FROM vessel WHERE id = :id"), {"id": vessel_id}
                ),
                "vessel_i18n": conn.scalar(
                    sa.text("SELECT count(*) FROM vessel_i18n WHERE vessel_id = :id"),
                    {"id": vessel_id},
                ),
                "vessel_cert": conn.scalar(
                    sa.text("SELECT count(*) FROM vessel_cert WHERE vessel_id = :id"),
                    {"id": vessel_id},
                ),
                "vessel_identifier": conn.scalar(
                    sa.text("SELECT count(*) FROM vessel_identifier WHERE vessel_id = :id"),
                    {"id": vessel_id},
                ),
                "led_convoy": conn.scalar(
                    sa.text("SELECT count(*) FROM convoy WHERE id = :id"),
                    {"id": led_convoy_id},
                ),
                "convoy_member": conn.scalar(
                    sa.text("SELECT count(*) FROM convoy_member WHERE vessel_id = :id"),
                    {"id": vessel_id},
                ),
                "other_vessel": conn.scalar(
                    sa.text("SELECT count(*) FROM vessel WHERE id = :id"),
                    {"id": other_vessel_id},
                ),
                "other_convoy": conn.scalar(
                    sa.text("SELECT count(*) FROM convoy WHERE id = :id"),
                    {"id": other_convoy_id},
                ),
                "delete_audit": conn.scalar(
                    sa.text(
                        "SELECT count(*) FROM audit_log WHERE entity_type = 'vessel' "
                        "AND entity_id = :id AND action = 'DELETE' AND actor_id = :actor"
                    ),
                    {"id": vessel_id, "actor": editor_id},
                ),
            }
        assert counts == {
            "vessel": 0,
            "vessel_i18n": 0,
            "vessel_cert": 0,
            "vessel_identifier": 0,
            "led_convoy": 0,
            "convoy_member": 0,
            "other_vessel": 1,
            "other_convoy": 1,
            "delete_audit": 1,
        }
        assert client.delete(url, headers=headers).status_code == 404
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM convoy WHERE lead_vessel_id = :id"),
                {"id": other_vessel_id},
            )
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": other_vessel_id})
            conn.execute(
                sa.text("DELETE FROM audit_log WHERE entity_type = 'vessel' AND entity_id = :id"),
                {"id": other_vessel_id},
            )
