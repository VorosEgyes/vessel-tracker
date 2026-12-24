#!/usr/bin/env python3
"""Run browser tests against an isolated database, API and static frontend."""

import functools
import http.server
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import sqlalchemy as sa
from build_frontend import REPO_ROOT, _run_command, _wait_for_health
from run_integration import _run_migrations, _start_pgserver

from duna.config import Settings


def main() -> int:
    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        return _run()
    finally:
        signal.signal(signal.SIGTERM, previous)


def _run() -> int:
    pnpm = shutil.which("pnpm")
    if not pnpm:
        raise RuntimeError("pnpm is required for browser tests")

    os.environ["DATABASE_URL"] = _start_pgserver()
    _run_migrations()
    engine = sa.create_engine(
        os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )
    try:
        with engine.begin() as conn:
            password = secrets.token_hex(32)
            conn.exec_driver_sql(
                f"CREATE ROLE vt_e2e_feedback LOGIN NOINHERIT PASSWORD '{password}'"
            )
            conn.exec_driver_sql("GRANT anon TO vt_e2e_feedback")
            os.environ["ANON_DATABASE_URL"] = (
                sa.engine.make_url(os.environ["DATABASE_URL"])
                .set(username="vt_e2e_feedback", password=password)
                .render_as_string(hide_password=False)
            )
            operator_id = conn.scalar(
                sa.text("""
                    INSERT INTO operator (legal_name, country_code)
                    VALUES ('Browser test operator', 'DE') RETURNING id
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO operator_i18n (operator_id, lang, display_name)
                    VALUES (:id, 'hu', 'Browser test operator')
                """),
                {"id": operator_id},
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO vessel
                            (slug, sort_name, eni, mmsi, callsign, vessel_type_code,
                             flag_country_code,
                             home_river_section_id, length_m, beam_m, draught_max_m,
                             draught_reference, operator_id, build_year,
                             passenger_capacity, engine_description)
                        VALUES ('browser-test-vessel', 'DUNA TEST', '87654321', 243070891, 'BRT1234',
                                (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                                'HU',
                                (SELECT id FROM river_section WHERE code = 'DUNA-01'),
                                85.5, 12.5, 2.5, 'RNW', :operator_id,
                                1985, 190, '2x1544 LE')
                        RETURNING id
                    )
                    INSERT INTO vessel_i18n (vessel_id, lang, name, description)
                    SELECT inserted.id, l.code, 'DUNA TEST',
                           CASE WHEN l.code = 'hu'
                                THEN E'A teszthajó első útja.\\n\\nA következő időszak.' END
                    FROM inserted CROSS JOIN language AS l
                    WHERE l.code IN ('hu', 'de', 'en')
                """),
                {"operator_id": operator_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_data_origin (vessel_id, field_name, origin, value_snapshot)
                    SELECT id, 'length_m', 'ais', '85.50'
                    FROM vessel WHERE slug = 'browser-test-vessel'
                """)
            )
            # **A KEPEK** (a `0039` bovites) -> **a hajon egy fo kep es ket
            # galeria kep** -> **a browseros teszt a kepnezot is nezeli**.
            conn.execute(
                sa.text("""
                    INSERT INTO app_user (email, display_name, role, password_hash)
                    VALUES ('browser-e2e@example.test', 'Browser E2E', 'editor', 'x')
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_photo
                        (vessel_id, position, content, media_type, source, rights, uploaded_by)
                    SELECT v.id, p.position,
                        '\\x89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
                        '0000000d4944415478da63fccfc0500f000485018084a98c210000000049454e44ae426082'
                        ::bytea,
                        'image/png', p.source, 'CC BY-SA 4.0', u.id
                    FROM vessel v, app_user u,
                        (VALUES
                            (1, 'Fő kép (https://example.test/photo-1.jpg)'),
                            (2, 'Galéria kép 1 (https://example.test/photo-2.jpg)'),
                            (3, 'Galéria kép 2 (https://example.test/photo-3.jpg)'))
                            AS p(position, source)
                    WHERE v.slug = 'browser-test-vessel'
                      AND u.email = 'browser-e2e@example.test'
                """)
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO vessel (slug, sort_name, vessel_type_code, flag_country_code)
                        VALUES ('english-only-vessel', 'ENGLISH ONLY',
                                (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                                (SELECT code FROM country LIMIT 1))
                        RETURNING id
                    )
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    SELECT id, 'en', 'ENGLISH ONLY' FROM inserted
                """)
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO vessel
                            (slug, sort_name, operating_area, vessel_type_code, flag_country_code,
                             home_basin_id, passenger_capacity)
                        VALUES ('balaton-registry-vessel', 'REGISTRY TEST', 'balaton',
                                (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                                (SELECT code FROM country LIMIT 1),
                                (SELECT id FROM basin WHERE code = 'BALATON'), 100)
                        RETURNING id
                    )
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    SELECT inserted.id, l.code, 'REGISTRY TEST'
                    FROM inserted CROSS JOIN language AS l
                    WHERE l.code IN ('hu', 'de', 'en')
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_data_origin (vessel_id, field_name, origin, value_snapshot)
                    SELECT id, 'length_m', 'operator_claimed', '85.50'
                    FROM vessel WHERE slug = 'balaton-registry-vessel'
                """)
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO vessel
                            (slug, sort_name, operating_area, vessel_type_code, flag_country_code)
                        VALUES ('balaton-unassigned-vessel', 'OTHER BALATON', 'balaton',
                                (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                                (SELECT code FROM country LIMIT 1))
                        RETURNING id
                    )
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    SELECT id, 'hu', 'OTHER BALATON' FROM inserted
                """)
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO vessel
                            (slug, sort_name, operating_area, vessel_type_code, flag_country_code)
                        VALUES ('balaton-unknown-amenities', 'AMENITY UNKNOWN', 'balaton',
                                (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),
                                (SELECT code FROM country LIMIT 1))
                        RETURNING id
                    )
                    INSERT INTO vessel_i18n (vessel_id, lang, name)
                    SELECT id, 'hu', 'AMENITY UNKNOWN' FROM inserted
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin, valid_from, valid_to)
                    SELECT id, 'national_reg_no', 'OLD-1', false, 'official',
                           DATE '1980-01-01', DATE '2000-01-01'
                    FROM vessel WHERE slug = 'balaton-registry-vessel'
                    UNION ALL
                    SELECT id, 'national_reg_no', 'NEW-2', true, 'official',
                           DATE '2001-01-01', NULL
                    FROM vessel WHERE slug = 'balaton-registry-vessel'
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO content_key (key, domain, source_lang)
                    VALUES ('e2e.article.category', 'article', 'hu')
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO content_text (content_key, lang, text, status)
                    VALUES ('e2e.article.category', 'en', 'Browser category', 'published'),
                           ('e2e.article.category', 'hu', 'Private category', 'draft')
                """)
            )
            category_id = conn.scalar(
                sa.text("""
                    INSERT INTO article_category (code, name_key)
                    VALUES ('e2e-news', 'e2e.article.category') RETURNING id
                """)
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO article (slug, category_id, status)
                        VALUES ('../browser-article', :category_id, 'published') RETURNING id
                    )
                    INSERT INTO article_i18n (article_id, lang, title, summary, body_md)
                    SELECT id, 'en', 'Browser article', 'Browser summary', :body
                    FROM inserted
                """),
                {
                    "category_id": category_id,
                    "body": "# Safe heading\n\n**Bold content**\n\n"
                    "<img src=x onerror=alert(1)> [Bad link](javascript:alert%281%29)",
                },
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO article (slug, category_id, status)
                        VALUES ('draft-browser', :category_id, 'draft') RETURNING id
                    )
                    INSERT INTO article_i18n (article_id, lang, title, body_md)
                    SELECT id, 'en', 'Private draft', 'Private body' FROM inserted
                """),
                {"category_id": category_id},
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO port (code, port_type, waterway_id, country_code, is_active)
                        SELECT 'BROWSER-PORT-' || n, 'public_port',
                               (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU', n <> 1
                        FROM generate_series(1, 51) AS n
                        RETURNING id, code
                    )
                    INSERT INTO port_i18n (port_id, lang, name)
                    SELECT id, 'hu', 'Duna port ' || code FROM inserted
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO port_i18n (port_id, lang, name)
                    SELECT id, 'en', 'English port two'
                    FROM port WHERE code = 'BROWSER-PORT-2'
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO port_i18n (port_id, lang, name)
                    SELECT id, 'de', :blank
                    FROM port WHERE code = 'BROWSER-PORT-1'
                """),
                {"blank": "\t\u00a0"},
            )
            conn.execute(
                sa.text("""
                    UPDATE port SET unlocode = 'ZZQ9Z' WHERE code = 'BROWSER-PORT-1'
                """)
            )
            conn.execute(
                sa.text("""
                    UPDATE vessel
                    SET home_port_id = (SELECT id FROM port WHERE code = 'BROWSER-PORT-1')
                    WHERE slug = 'browser-test-vessel'
                """)
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO lock (code, port_id, chamber_count, chamber_length_m)
                        SELECT 'BROWSER LOCK / 1', id, 2, 120
                        FROM port WHERE code = 'BROWSER-PORT-1'
                        RETURNING id
                    )
                    INSERT INTO lock_i18n (lock_id, lang, name)
                    SELECT id, 'hu', 'Böngészős zsilip' FROM inserted
                """)
            )
            conn.execute(
                sa.text("""
                    WITH inserted AS (
                        INSERT INTO port (code, port_type, waterway_id, country_code)
                        VALUES (:code, 'marina',
                                (SELECT id FROM waterway WHERE code = 'BALATON'), 'HU')
                        RETURNING id
                    )
                    INSERT INTO port_i18n (port_id, lang, name)
                    SELECT id, 'hu', 'Balaton <marina>' FROM inserted
                """),
                {"code": "BROWSER-MARINA\r"},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'eni', '87654321', true, 'official'
                    FROM vessel WHERE slug = 'browser-test-vessel'
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'mmsi', '243070891', true, 'official'
                    FROM vessel WHERE slug = 'browser-test-vessel'
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'callsign', 'BRT1234', false, 'official'
                    FROM vessel WHERE slug = 'browser-test-vessel'
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_identifier
                        (vessel_id, identifier_type, value, is_primary, origin)
                    SELECT id, 'national_reg_no', 'REG-EXACT-123', false, 'official'
                    FROM vessel WHERE slug = 'browser-test-vessel'
                """)
            )
    finally:
        engine.dispose()

    with tempfile.TemporaryDirectory(prefix="vt-web-e2e-") as directory:
        return _run_browser_tests(pnpm, directory)


def _run_browser_tests(pnpm: str, directory: str) -> int:
    output = Path(directory) / "web"
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=output)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    api = None
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        web_url = f"http://127.0.0.1:{server.server_port}"
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        api_port = listener.getsockname()[1]
        api_url = f"http://127.0.0.1:{api_port}"
        settings_names = {name.upper() for name in Settings.model_fields}
        env = {key: value for key, value in os.environ.items() if key.upper() not in settings_names}
        env.update(
            DATABASE_URL=os.environ["DATABASE_URL"],
            ANON_DATABASE_URL=os.environ["ANON_DATABASE_URL"],
            API_BASE_URL=api_url,
            PUBLIC_API_BASE_URL=api_url,
            SITE_URL=web_url,
            E2E_BASE_URL=web_url,
            E2E_OUTPUT_DIR=str(Path(directory) / "playwright"),
            CORS_ORIGINS=json.dumps([web_url]),
        )
        api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "duna.main:app",
                "--fd",
                str(listener.fileno()),
                "--app-dir",
                str(REPO_ROOT / "apps" / "api" / "src"),
                "--log-level",
                "warning",
            ],
            cwd=directory,
            env=env,
            pass_fds=(listener.fileno(),),
        )
        _wait_for_health(api_url)
        if api.poll() is not None:
            raise RuntimeError("The E2E API exited before the frontend build")
        _run_command(
            [pnpm, "--filter", "./apps/web", "build", "--outDir", str(output)],
            env=env,
        )
        thread.start()
        try:
            _run_command([pnpm, "--filter", "./apps/web", "test:e2e"], env=env)
            result = 0
        except subprocess.CalledProcessError as exc:
            result = exc.returncode
        if api.poll() is not None:
            raise RuntimeError("The E2E API exited before the browser tests completed")
        if result == 0:
            _verify_feedback()
        return result
    finally:
        if thread.is_alive():
            server.shutdown()
            thread.join()
        server.server_close()
        if api is not None:
            api.terminate()
            try:
                api.wait(timeout=15)
            except subprocess.TimeoutExpired:
                api.kill()
                api.wait()
        listener.close()


def _verify_feedback() -> None:
    engine = sa.create_engine(
        os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("""
                    SELECT f.body, f.subject, f.category, v.slug
                    FROM feedback f LEFT JOIN vessel v ON v.id = f.vessel_id
                    ORDER BY f.id
                """)
            ).all()
            expected = [
                ("browser e2e missing vessel", "data_correction", "data_correction", None),
                *[
                    (
                        f"browser e2e feedback {number}",
                        "data_correction",
                        "data_correction",
                        "browser-test-vessel",
                    )
                    for number in range(1, 5)
                ],
            ]
            if rows != expected:
                raise RuntimeError("Browser feedback was not persisted as expected")
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
