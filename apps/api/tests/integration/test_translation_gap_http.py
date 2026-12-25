"""Translation gap API against an isolated PostgreSQL cluster."""

import hashlib
import importlib.util
import logging
import secrets
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from duna.config import Settings
from duna.main import create_app

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location(
    "content_report_for_http", ROOT / "scripts/ci/report_content_translations.py"
)
assert spec is not None and spec.loader is not None
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


@pytest.fixture
def translation_http(tmp_path, monkeypatch):
    server = pgserver.get_server(tmp_path / "postgres", cleanup_mode="stop")
    url = sa.engine.make_url(server.get_uri()).set(drivername="postgresql+asyncpg")
    url_string = url.render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url_string)
    monkeypatch.chdir(ROOT)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    config.config_file_name = None
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    token = secrets.token_urlsafe(32)
    password = secrets.token_hex(32)
    try:
        command.upgrade(config, "head")
        with owner.begin() as conn:
            for name, role in (
                ("translation_http_auth", "vt_session_reader"),
                ("translation_http_reader", "vt_translation_gap_reader"),
            ):
                conn.exec_driver_sql(f"CREATE ROLE {name} LOGIN NOINHERIT PASSWORD '{password}'")
                conn.exec_driver_sql(f"GRANT {role} TO {name}")
            user_id = conn.scalar(
                sa.text("""
                    INSERT INTO app_user (auth_provider, role, status, session_token_hash,
                                          session_expires_at)
                    VALUES ('oidc', 'editor', 'active', :hash, now() + interval '1 hour')
                    RETURNING id
                """),
                {"hash": hashlib.sha256(token.encode("ascii")).hexdigest()},
            )
            conn.execute(
                sa.text("""
                INSERT INTO content_key (key, domain, source_lang) VALUES
                    ('test.http.a', 'ui', 'hu'), ('test.http.b', 'ui', 'hu')
            """)
            )
            conn.execute(
                sa.text("""
                INSERT INTO content_text (content_key, lang, text, status, updated_at)
                VALUES ('test.http.a', 'hu', 'secret source text', 'published', '2026-01-02'),
                       ('test.http.a', 'de', 'secret translation text', 'draft', '2026-01-01')
            """)
            )
        settings = Settings(
            _env_file=None,
            database_url=url_string,
            admin_database_url=url.set(
                username="translation_http_auth", password=password
            ).render_as_string(hide_password=False),
            translation_reader_database_url=url.set(
                username="translation_http_reader", password=password
            ).render_as_string(hide_password=False),
        )
        monkeypatch.setattr("duna.main.get_settings", lambda: settings)
        monkeypatch.setattr("duna.db.session.get_settings", lambda: settings)
        yield settings, owner, token, user_id
    finally:
        owner.dispose()
        server.cleanup()


async def test_translation_http_auth_pagination_and_report_parity(translation_http, caplog):
    _, owner, token, user_id = translation_http
    caplog.set_level(logging.INFO, logger="sqlalchemy.engine.Engine")
    with owner.connect() as conn:
        expected = report.translation_gaps(conn)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        path = "/api/admin/v1/translation-gaps"
        assert (await client.get(path)).status_code == 401
        assert (
            await client.get(path, headers={"cookie": f"vt_session={secrets.token_urlsafe(32)}"})
        ).status_code == 401
        headers = {"cookie": f"vt_session={token}"}
        rows = []
        page = 1
        while True:
            response = await client.get(path, params={"page": page, "per_page": 2}, headers=headers)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            assert "Cookie" in response.headers["vary"]
            payload = response.json()
            rows.extend(payload["data"])
            if not payload["meta"]["has_more"]:
                break
            page += 1
        assert rows == expected
        assert payload["meta"]["total"] == len(expected)
        assert "secret source text" not in str(rows)
        assert "secret translation text" not in str(rows)
        assert (
            await client.get(
                path, params={"page": 9223372036854775807, "per_page": 2}, headers=headers
            )
        ).status_code == 422
        empty = await client.get(path, params={"page": 100000}, headers=headers)
        assert empty.status_code == 200 and empty.json()["data"] == []
        assert empty.json()["meta"]["total"] == len(expected)
        with owner.begin() as conn:
            conn.execute(
                sa.text("UPDATE app_user SET password_change_required = true WHERE id = :id"),
                {"id": user_id},
            )
        assert (await client.get(path, headers=headers)).status_code == 403
        with owner.begin() as conn:
            conn.execute(
                sa.text("""
                    UPDATE app_user SET password_change_required = false,
                        session_expires_at = now() - interval '1 second' WHERE id = :id
                """),
                {"id": user_id},
            )
        assert (await client.get(path, headers=headers)).status_code == 401
    assert token not in caplog.text
    assert hashlib.sha256(token.encode("ascii")).hexdigest() not in caplog.text
    assert "secret source text" not in caplog.text
    assert "secret translation text" not in caplog.text
    assert "SELECT" in caplog.text


async def test_translation_http_fails_closed_for_excessive_privileges(translation_http):
    _, owner, token, _ = translation_http
    app = create_app()
    mutations = (
        (
            "GRANT SELECT (text) ON content_text TO translation_http_reader",
            "REVOKE SELECT (text) ON content_text FROM translation_http_reader",
        ),
        (
            "GRANT SELECT (text) ON content_text TO vt_translation_gap_reader",
            "REVOKE SELECT (text) ON content_text FROM vt_translation_gap_reader",
        ),
        (
            "GRANT CREATE ON SCHEMA public TO translation_http_reader",
            "REVOKE CREATE ON SCHEMA public FROM translation_http_reader",
        ),
        (
            "ALTER ROLE translation_http_reader INHERIT",
            "ALTER ROLE translation_http_reader NOINHERIT",
        ),
        (
            "GRANT vt_translation_gap_owner TO translation_http_reader",
            "REVOKE vt_translation_gap_owner FROM translation_http_reader",
        ),
        (
            "GRANT SELECT (text) ON content_text TO PUBLIC",
            "REVOKE SELECT (text) ON content_text FROM PUBLIC",
        ),
        (
            "GRANT vt_translation_gap_owner TO vt_translation_gap_reader",
            "REVOKE vt_translation_gap_owner FROM vt_translation_gap_reader",
        ),
        (
            "CREATE FUNCTION public.translation_http_unsafe() RETURNS int "
            "LANGUAGE sql SECURITY DEFINER AS 'SELECT 1'",
            "DROP FUNCTION public.translation_http_unsafe()",
        ),
        (
            "GRANT EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION pg_catalog.pg_read_file(text) FROM PUBLIC",
        ),
        (
            "GRANT EXECUTE ON FUNCTION pg_catalog.pg_ls_dir(text) TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION pg_catalog.pg_ls_dir(text) FROM PUBLIC",
        ),
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        headers = {"cookie": f"vt_session={token}"}
        path = "/api/admin/v1/translation-gaps"
        assert (await client.get(path, headers=headers)).status_code == 200
        for grant, revoke in mutations:
            with owner.begin() as conn:
                conn.exec_driver_sql(grant)
                if "pg_catalog.pg_" in grant:
                    function = grant.split("FUNCTION ", 1)[1].split(" TO ", 1)[0]
                    for role in ("translation_http_reader", "vt_translation_gap_reader"):
                        assert conn.scalar(
                            sa.text(
                                "SELECT pg_catalog.has_function_privilege(:role, :func, 'EXECUTE')"
                            ),
                            {"role": role, "func": function},
                        )
            response = await client.get(path, headers=headers)
            assert response.status_code == 503, grant
            assert response.headers["cache-control"] == "no-store"
            with owner.begin() as conn:
                conn.exec_driver_sql(revoke)
        assert (await client.get(path, headers=headers)).status_code == 200


async def test_translation_http_disabled_and_unsafe_logging(translation_http, caplog):
    settings, owner, token, _ = translation_http
    headers = {"cookie": f"vt_session={token}"}
    path = "/api/admin/v1/translation-gaps"
    valid_url = settings.translation_reader_database_url
    settings.translation_reader_database_url = None
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get(path, headers=headers)).status_code == 503
    settings.translation_reader_database_url = SecretStr(settings.admin_database_url)
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get(path, headers=headers)).status_code == 503
    settings.translation_reader_database_url = valid_url
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        factory = app.state.translation_reader_session_factory
        engine = factory.kw["bind"]
        engine.sync_engine.hide_parameters = False
        assert (await client.get(path, headers=headers)).status_code == 503
        engine.sync_engine.hide_parameters = True
        with owner.begin() as conn:
            conn.exec_driver_sql("DROP VIEW vt_translation_private.gaps")
        assert (await client.get(path, headers=headers)).status_code == 503
    assert token not in caplog.text
    assert hashlib.sha256(token.encode("ascii")).hexdigest() not in caplog.text
    assert "secret source text" not in caplog.text
