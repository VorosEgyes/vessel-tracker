"""Real HTTP CSV import against an exclusively test-owned migrated PostgreSQL."""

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
ROLES = ("vt_session_reader", "vt_vessel_import")
HEADER = "eni,name,area,hajotipus_code,operator_legal_name,length_m,beam_m,draught_max_m\n"


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".vessel-import-db-{uuid4().hex[:8]}"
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
                login = f"vessel_import_{role}"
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
def import_client(database, monkeypatch):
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
        vessel_editor_database_url=None,
        vessel_import_database_url=SecretStr(urls["vt_vessel_import"]),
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
        operator_name = f"Import Operator {uuid4().hex}"
        conn.execute(
            sa.text("INSERT INTO operator (legal_name, country_code) VALUES (:name, 'HU')"),
            {"name": operator_name},
        )
        type_code = conn.scalar(sa.text("SELECT code FROM vessel_type LIMIT 1"))
        editor_id = conn.scalar(
            sa.text("""
                INSERT INTO app_user
                    (email, auth_provider, role, status, password_hash,
                     session_token_hash, session_expires_at)
                VALUES (:email, 'local', 'admin', 'active', :password,
                        :hash, now() + interval '1 hour')
                RETURNING id
            """),
            {
                "email": f"vessel-import-{uuid4().hex}@example.test",
                "password": "a test-only password hash",
                "hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
            },
        )
    try:
        with TestClient(create_app(), base_url=ORIGIN) as client:
            yield client, owner, operator_name, type_code, editor_id, token
    finally:
        with owner.begin() as conn:
            conn.execute(sa.text("DELETE FROM audit_log WHERE entity_type = 'vessel_import'"))
            # **A trigger altal irt audit sorok** (a `vessel`, a
            # `vessel_i18n` entitasokon) -> **a szerkeszto aktora** ->
            # **az `app_user` torles elott torolni kell** (a FK).
            conn.execute(sa.text("DELETE FROM audit_log WHERE actor_id = :id"), {"id": editor_id})
            conn.execute(
                sa.text("""
                    DELETE FROM vessel_data_origin WHERE vessel_id IN
                        (SELECT id FROM vessel WHERE eni LIKE '9%')
                """)
            )
            conn.execute(sa.text("DELETE FROM vessel WHERE eni LIKE '9%'"))
            conn.execute(sa.text("DELETE FROM app_user WHERE id = :id"), {"id": editor_id})
            conn.execute(sa.text("DELETE FROM operator WHERE legal_name LIKE 'Import Operator%'"))


def csrf_token(client, token):
    response = client.get("/api/admin/v1/csrf", headers={"cookie": f"vt_session={token}"})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def upload(client, token, csv_text):
    csrf = csrf_token(client, token)
    return client.post(
        "/api/admin/v1/imports",
        content=csv_text.encode("utf-8"),
        headers={
            "content-type": "text/csv",
            "cookie": f"vt_session={token}",
            "X-CSRF-Token": csrf,
        },
    )


def test_the_import_writes_the_vessel_with_its_origin(import_client):
    client, owner, operator_name, type_code, _editor_id, token = import_client
    csv_text = HEADER + f"91234567,IMPORT HAJÓ,duna,{type_code},{operator_name},120.50,15.25,3.40\n"
    response = upload(client, token, csv_text)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["written"] == 1
    assert payload["skipped"] == 0
    assert payload["records"] == 1
    assert payload["errors"] == []
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("""
                SELECT eni, sort_name, length_m, beam_m, draught_max_m, operating_area,
                       operator_id, verification_level
                FROM vessel WHERE eni = '91234567'
            """)
        ).one()
        name = conn.execute(
            sa.text(
                "SELECT name FROM vessel_i18n WHERE vessel_id = (SELECT id FROM vessel WHERE eni = '91234567')"
            )
        ).scalar()
        origins = conn.execute(
            sa.text("""
                SELECT field_name, origin, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = (SELECT id FROM vessel WHERE eni = '91234567')
                ORDER BY field_name
            """)
        ).all()
    assert row[0] == "91234567"
    assert row[1] == "import hajo"
    assert str(row[2]) == "120.50"
    assert str(row[3]) == "15.25"
    assert str(row[4]) == "3.40"
    assert row[5] == "duna"
    assert row[7] == "operator_claimed"
    assert name == "IMPORT HAJÓ"
    assert origins == [
        ("beam_m", "operator_claimed", "15.25"),
        ("draught_max_m", "operator_claimed", "3.40"),
        ("length_m", "operator_claimed", "120.50"),
        ("name.hu", "operator_claimed", "IMPORT HAJÓ"),
        ("operator_id", "operator_claimed", str(row[6])),
    ]


def test_an_unknown_operator_skips_the_row(import_client):
    client, _owner, _operator_name, type_code, _editor_id, token = import_client
    csv_text = HEADER + f"91234568,ISMERETLEN,duna,{type_code},Nincs ilyen üzemeltető,10,10,10\n"
    response = upload(client, token, csv_text)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["written"] == 0
    assert payload["skipped"] == 1


def test_the_empty_fields_do_not_modify_anything(import_client):
    client, owner, operator_name, type_code, _editor_id, token = import_client
    csv_text = HEADER + f"91234569,RESZ {operator_name},duna,{type_code},,,,\n"
    response = upload(client, token, csv_text)
    assert response.status_code == 200, response.text
    assert response.json()["written"] == 1
    with owner.connect() as conn:
        row = conn.execute(
            sa.text("SELECT length_m, beam_m, draught_max_m FROM vessel WHERE eni = '91234569'")
        ).one()
        origins = conn.execute(
            sa.text("""
                SELECT field_name, origin, value_snapshot FROM vessel_data_origin
                WHERE vessel_id = (SELECT id FROM vessel WHERE eni = '91234569')
            """)
        ).all()
    assert row == (None, None, None)
    assert origins == [("name.hu", "operator_claimed", f"RESZ {operator_name}")]


def test_the_invalid_rows_are_reported_and_skipped(import_client):
    client, _owner, operator_name, type_code, _editor_id, token = import_client
    csv_text = HEADER + (
        f"91234570,JO,duna,{type_code},{operator_name},10,10,10\n"
        "91234571,ROSSZ,duna,NEM_LETEZO,Ismeretlen,10,10,10\n"
        "not-an-eni,ROSSZ,duna,X,Y,10,10,10\n"
    )
    response = upload(client, token, csv_text)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["written"] == 1
    # **A validáción elesett sor is a `skipped`-be számít.**
    assert payload["skipped"] == 2
    assert payload["records"] == 3
    codes = {error["code"] for error in payload["errors"]}
    assert "invalid_eni" in codes
    assert "unknown_type" in codes


def test_an_ambiguous_operator_skips_the_row(import_client):
    client, owner, _operator_name, type_code, _editor_id, token = import_client
    duplicate = f"Duplicate Operator {uuid4().hex}"
    with owner.begin() as conn:
        for _ in range(2):
            conn.execute(
                sa.text("INSERT INTO operator (legal_name, country_code) VALUES (:name, 'HU')"),
                {"name": duplicate},
            )
    try:
        csv_text = HEADER + f"91234576,KETERTELMU,duna,{type_code},{duplicate},10,10,10\n"
        response = upload(client, token, csv_text)
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["written"] == 0
        assert payload["skipped"] == 1
        assert payload["errors"][0]["code"] == "ambiguous_operator"
        assert payload["errors"][0]["field"] == "operator_legal_name"
    finally:
        with owner.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM operator WHERE legal_name = :name"), {"name": duplicate}
            )


def test_the_name_origin_surfaces_a_conflict_with_an_existing_origin(import_client):
    client, owner, _owner_name, type_code, _editor_id, token = import_client
    first = HEADER + f"91234577,ELSO NEV,duna,{type_code},,,,\n"
    assert upload(client, token, first).json()["written"] == 1
    with owner.begin() as conn:
        conn.execute(
            sa.text("""
                UPDATE vessel_data_origin SET origin = 'editorial'
                WHERE field_name = 'name.hu'
                  AND vessel_id = (SELECT id FROM vessel WHERE eni = '91234577')
            """)
        )
    second = HEADER + f"91234577,MASODIK NEV,duna,{type_code},,,,\n"
    assert upload(client, token, second).json()["written"] == 1
    with owner.connect() as conn:
        origins = conn.execute(
            sa.text("""
                SELECT origin, value_snapshot FROM vessel_data_origin
                WHERE field_name = 'name.hu'
                  AND vessel_id = (SELECT id FROM vessel WHERE eni = '91234577')
                ORDER BY origin
            """)
        ).all()
    assert origins == [
        ("editorial", "ELSO NEV"),
        ("operator_claimed", "MASODIK NEV"),
    ]


def test_a_name_that_normalises_to_empty_skips_only_that_row(import_client):
    """**A pontból álló név** (a `!!!`) -> **a slug nem generálható** ->
    **a sor kimarad, a fájl többi sora MEGMARAD** (a `07` §3.6).
    """
    client, owner, operator_name, type_code, _editor_id, token = import_client
    csv_text = HEADER + (
        f"91234573,!!!,duna,{type_code},{operator_name},10,10,10\n"
        f"91234574,JO HAJO,duna,{type_code},{operator_name},11,11,11\n"
    )
    response = upload(client, token, csv_text)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["written"] == 1, response.text
    assert payload["skipped"] == 1
    assert payload["errors"][0]["code"] == "invalid_name"
    assert payload["errors"][0]["field"] == "name"
    with owner.connect() as conn:
        written = conn.execute(
            sa.text("SELECT count(*) FROM vessel WHERE eni IN ('91234573','91234574')")
        ).scalar()
    assert written == 1


def test_the_renamed_vessel_gets_the_new_search_key(import_client):
    """**Az átnevezett hajó a `sort_name`-ét is frissíti** -> **a
    keresés az új néven megtalálja** (a `07` §3.1).
    """
    client, owner, operator_name, type_code, _editor_id, token = import_client
    first = HEADER + f"91234575,REG I HAJO,duna,{type_code},{operator_name},10,10,10\n"
    assert upload(client, token, first).json()["written"] == 1
    second = HEADER + f"91234575,UJ NEV,duna,{type_code},{operator_name},10,10,10\n"
    assert upload(client, token, second).json()["written"] == 1
    with owner.connect() as conn:
        sort_name = conn.execute(
            sa.text("SELECT sort_name FROM vessel WHERE eni = '91234575'")
        ).scalar()
    assert sort_name == "uj nev"


def test_the_import_needs_a_session(import_client):
    client, _owner, _operator_name, type_code, _editor_id, _token = import_client
    response = client.post(
        "/api/admin/v1/imports",
        content=(HEADER + f"91234572,X,duna,{type_code},,,,,\n").encode("utf-8"),
        headers={"content-type": "text/csv"},
    )
    assert response.status_code == 401
