"""Real HTTP claim handling against an exclusively test-owned migrated PostgreSQL."""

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
    directory = root / f".claim-editor-db-{uuid4().hex[:8]}"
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
                login = f"claim_editor_{role}"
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
def claim(database, monkeypatch):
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
                VALUES (:slug, 'KERELEM HAJO', (SELECT code FROM vessel_type LIMIT 1),
                        (SELECT code FROM country LIMIT 1))
                RETURNING id
            """),
            {"slug": f"claim-vessel-{uuid4().hex}"},
        )
        claim_id = conn.scalar(
            sa.text("""
                INSERT INTO feedback (vessel_id, subject, category, body)
                VALUES (:vessel_id, 'data_correction', 'data_correction', 'Az operator neve helytelen.')
                RETURNING id
            """),
            {"vessel_id": vessel_id},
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
                "email": f"claim-editor-{uuid4().hex}@example.test",
                "password": "a test-only password hash",
                "hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
            },
        )
    try:
        with TestClient(create_app(), base_url=ORIGIN) as client:
            yield client, owner, claim_id, vessel_id, editor_id, token
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text(
                    "DELETE FROM audit_log WHERE entity_type IN ('feedback', 'vessel') "
                    "AND (entity_id = ANY(:ids) OR actor_id = ANY(:ids))"
                ),
                {"ids": [claim_id, vessel_id, editor_id]},
            )
            conn.execute(sa.text("DELETE FROM feedback WHERE id = :id"), {"id": claim_id})
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": editor_id})
            conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def test_the_open_claims_are_listed(claim):
    client, _owner, claim_id, vessel_id, _editor_id, token = claim
    response = client.get("/api/admin/v1/claims", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["meta"]["has_more"] is False
    assert payload["meta"]["total"] == 1
    assert payload["data"][0]["id"] == claim_id
    assert payload["data"][0]["vessel_id"] == vessel_id
    assert "helytelen" in payload["data"][0]["body"]


def test_the_claim_detail_shows_the_current_values(claim):
    client, _owner, claim_id, _vessel_id, _editor_id, token = claim
    response = client.get(
        f"/api/admin/v1/claims/{claim_id}", headers={"cookie": f"vt_session={token}"}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["claim"]["id"] == claim_id
    assert payload["vessel"]["slug"].startswith("claim-vessel-")


def test_an_approval_writes_the_values_and_the_operator_origin(claim):
    client, owner, claim_id, vessel_id, editor_id, token = claim
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/claims/{claim_id}/approve",
        json={"reason": "A hajotarto igazolja", "values": {"length_m": "120.50"}},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).one()
        origin = conn.execute(
            sa.text("""
                SELECT origin, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'length_m' AND is_current
            """),
            {"id": vessel_id},
        ).all()
        feedback = conn.execute(
            sa.text("SELECT status, handled_at, handled_by FROM feedback WHERE id = :id"),
            {"id": claim_id},
        ).one()
        audit = conn.execute(
            sa.text(
                "SELECT actor_id, after FROM audit_log WHERE entity_type = 'feedback' "
                "AND after->>'operation' = 'claim_approval'"
            ),
        ).all()
    assert str(row[0]) == "120.50"
    assert origin == [("operator_claimed", "120.50")]
    assert feedback[0] == "accepted"
    assert feedback[1] is not None
    assert feedback[2] == editor_id
    assert audit[0][0] == editor_id
    assert audit[0][1]["reason"] == "A hajotarto igazolja"


def test_a_rejection_closes_the_claim_with_a_reason(claim):
    client, owner, claim_id, _vessel_id, editor_id, token = claim
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/claims/{claim_id}/reject",
        json={"reason": "Nincs elegendo bizonyitek"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        feedback = conn.execute(
            sa.text("SELECT status, handled_by FROM feedback WHERE id = :id"), {"id": claim_id}
        ).one()
        audit = conn.execute(
            sa.text(
                "SELECT after FROM audit_log WHERE entity_type = 'feedback' "
                "AND after->>'operation' = 'claim_rejection'"
            ),
        ).all()
    assert feedback == ("rejected", editor_id)
    assert audit[0][0]["reason"] == "Nincs elegendo bizonyitek"


def test_a_handled_claim_is_reported_as_a_conflict(claim):
    """**A párhuzamos ág 409 legyen** -> **a már kezelt kérelem újabb
    döntése nem 404**.
    """
    client, _owner, claim_id, _vessel_id, _editor_id, token = claim
    csrf = csrf_token(client, token)
    headers = {"cookie": f"vt_session={token}", "X-CSRF-Token": csrf}
    first = client.post(
        f"/api/admin/v1/claims/{claim_id}/reject",
        json={"reason": "Nincs elegendo bizonyitek"},
        headers=headers,
    )
    assert first.status_code == 204, first.text
    again = client.post(
        f"/api/admin/v1/claims/{claim_id}/approve",
        json={"reason": "Ujra", "values": {"length_m": "120.50"}},
        headers=headers,
    )
    assert again.status_code == 409, again.text
    again = client.post(
        f"/api/admin/v1/claims/{claim_id}/reject",
        json={"reason": "Ujra"},
        headers=headers,
    )
    assert again.status_code == 409, again.text


def test_the_claimed_values_are_applied_without_a_new_request(claim):
    client, owner, claim_id, vessel_id, _editor_id, token = claim
    csrf = csrf_token(client, token)
    with owner.begin() as conn:
        conn.execute(
            sa.text("UPDATE feedback SET claimed_values = :values WHERE id = :id"),
            {
                "id": claim_id,
                "values": '{"length_m": "120.50"}',
            },
        )
    response = client.post(
        f"/api/admin/v1/claims/{claim_id}/approve",
        json={"reason": "A kérelemben megadott ertek"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 204, response.text
    with owner.connect() as conn:
        length = conn.execute(
            sa.text("SELECT length_m FROM vessel WHERE id = :id"), {"id": vessel_id}
        ).one()[0]
        origin = conn.execute(
            sa.text("""
                SELECT origin, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = :id AND field_name = 'length_m' AND is_current
            """),
            {"id": vessel_id},
        ).all()
    assert str(length) == "120.50"
    assert origin == [("operator_claimed", "120.50")]


def test_a_claim_without_values_needs_an_explicit_value(claim):
    client, owner, claim_id, _vessel_id, _editor_id, token = claim
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/claims/{claim_id}/approve",
        json={"reason": "nincs ertek"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": claim_id}
            ).one()[0]
            == "new"
        )


def test_an_unknown_claim_is_reported(claim):
    client, _owner, _claim_id, _vessel_id, _editor_id, token = claim
    csrf = csrf_token(client, token)
    response = client.get(
        "/api/admin/v1/claims/9223372036854775807",
        headers={"cookie": f"vt_session={token}"},
    )
    assert response.status_code == 404
    response = client.post(
        "/api/admin/v1/claims/9223372036854775807/reject",
        json={"reason": "nincs"},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 404


def test_an_approval_without_a_reason_is_rejected(claim):
    client, owner, claim_id, _vessel_id, _editor_id, token = claim
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/claims/{claim_id}/approve",
        json={"reason": "  ", "values": {"length_m": "120.50"}},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": claim_id}
            ).one()[0]
            == "new"
        )


def test_an_unknown_field_is_rejected(claim):
    client, owner, claim_id, _vessel_id, _editor_id, token = claim
    csrf = csrf_token(client, token)
    response = client.post(
        f"/api/admin/v1/claims/{claim_id}/approve",
        json={"reason": "igaz", "values": {"not_a_field": "x"}},
        headers={"cookie": f"vt_session={token}", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    with owner.connect() as conn:
        assert (
            conn.execute(
                sa.text("SELECT status FROM feedback WHERE id = :id"), {"id": claim_id}
            ).one()[0]
            == "new"
        )
