"""Translation gaps include placeholder and unreviewed published entries."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/ci/report_content_translations.py"
spec = importlib.util.spec_from_file_location("report_content_translations", SCRIPT)
assert spec is not None and spec.loader is not None
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

REFERENCE_SCRIPT = (
    Path(__file__).resolve().parents[4] / "scripts/ci/report_reference_translations.py"
)
reference_spec = importlib.util.spec_from_file_location(
    "report_reference_translations", REFERENCE_SCRIPT
)
assert reference_spec is not None and reference_spec.loader is not None
reference_report = importlib.util.module_from_spec(reference_spec)
reference_spec.loader.exec_module(reference_report)

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


def test_translation_report_distinguishes_unpublished_and_missing():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    key = f"test.translation.{uuid4().hex}"
    review_key = f"test.translation.{uuid4().hex}"
    published_key = f"test.translation.{uuid4().hex}"
    empty_key = f"test.translation.{uuid4().hex}"
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            conn.execute(
                sa.text("""
                    INSERT INTO content_key (key, domain, source_lang, is_placeholder)
                    VALUES (:key, 'ui', 'hu', true), (:review_key, 'ui', 'hu', false),
                           (:published_key, 'ui', 'hu', false),
                           (:empty_key, 'ui', 'hu', false)
                """),
                {
                    "key": key,
                    "review_key": review_key,
                    "published_key": published_key,
                    "empty_key": empty_key,
                },
            )
            reviewer = conn.scalar(
                sa.text("""
                    INSERT INTO app_user (auth_provider, role) VALUES ('oidc', 'editor')
                    RETURNING id
                """)
            )
            conn.execute(
                sa.text("""
                    INSERT INTO content_text (content_key, lang, text, status) VALUES
                        (:key, 'hu', 'published', 'published'),
                        (:key, 'de', 'draft', 'draft'),
                        (:review_key, 'de', 'review', 'review'),
                        (:published_key, 'hu', 'published unreviewed', 'published'),
                        (:published_key, 'de', 'published reviewed', 'published'),
                        (:empty_key, 'hu', :blank, 'published')
                """),
                {
                    "key": key,
                    "review_key": review_key,
                    "published_key": published_key,
                    "empty_key": empty_key,
                    "blank": "\u00a0 \n",
                },
            )
            conn.execute(
                sa.text("""
                    UPDATE content_text SET reviewed_by = :reviewer
                    WHERE (content_key = :key AND lang = 'de')
                       OR (content_key = :empty_key AND lang = 'hu')
                """),
                {"reviewer": reviewer, "key": published_key, "empty_key": empty_key},
            )
            rows = report.translation_gaps(conn)
            gaps = [gap for gap in rows if gap["key"] == key and gap["lang"] in ("hu", "en", "de")]
            assert [(gap["lang"], gap["status"]) for gap in gaps] == [
                ("de", "draft"),
                ("en", "missing"),
                ("hu", "published"),
            ]
            assert all(gap["is_placeholder"] and gap["source_lang"] == "hu" for gap in gaps)
            assert any(
                gap["key"] == review_key and gap["lang"] == "de" and gap["status"] == "review"
                for gap in rows
            )
            assert any(
                gap["key"] == published_key
                and gap["lang"] == "hu"
                and gap["status"] == "published"
                and not gap["has_reviewer"]
                for gap in rows
            )
            assert not any(gap["key"] == published_key and gap["lang"] == "de" for gap in rows)
            empty = next(gap for gap in rows if gap["key"] == empty_key and gap["lang"] == "hu")
            assert empty["status"] == "published"
            assert empty["has_reviewer"] is True
            assert empty["is_empty"] is True
            missing = next(gap for gap in rows if gap["key"] == empty_key and gap["lang"] == "en")
            assert missing["is_empty"] is None
            assert missing["source_newer"] is None
            source_missing = next(
                gap for gap in rows if gap["key"] == review_key and gap["lang"] == "de"
            )
            assert source_missing["source_newer"] is None
            transaction.rollback()
    finally:
        engine.dispose()


def test_translation_report_includes_older_reviewed_translation():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    key = f"test.translation.{uuid4().hex}"
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            conn.execute(
                sa.text("""
                    INSERT INTO content_key (key, domain, source_lang)
                    VALUES (:key, 'ui', 'hu')
                """),
                {"key": key},
            )
            reviewer = conn.scalar(
                sa.text(
                    "INSERT INTO app_user (auth_provider, role) VALUES ('oidc', 'editor') RETURNING id"
                )
            )
            conn.execute(
                sa.text("""
                    INSERT INTO content_text (content_key, lang, text, status, reviewed_by, updated_at)
                    VALUES (:key, 'hu', 'source', 'published', :reviewer, '2026-01-02T00:00:00Z'),
                           (:key, 'de', 'older', 'published', :reviewer, '2026-01-01T00:00:00Z'),
                           (:key, 'en', 'equal', 'published', :reviewer, '2026-01-02T00:00:00Z')
                """),
                {"key": key, "reviewer": reviewer},
            )
            gaps = [row for row in report.translation_gaps(conn) if row["key"] == key]
            assert len(gaps) == 1
            assert gaps[0]["lang"] == "de"
            assert gaps[0]["source_newer"] is True
            assert gaps[0]["is_empty"] is False
            conn.execute(
                sa.text("UPDATE content_key SET is_placeholder = true WHERE key = :key"),
                {"key": key},
            )
            conn.execute(
                sa.text(
                    "UPDATE content_text SET status = 'draft' WHERE content_key = :key AND lang = 'hu'"
                ),
                {"key": key},
            )
            # **A `set_updated_at` trigger minden UPDATE-nel a `now()`-t
            # irja** (a `0055` javitas) -> a teszt idobelyegeit a trigger
            # kikapcsolasaval allitjuk be.
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(
                sa.text(
                    "UPDATE content_text SET updated_at = '2026-01-02T00:00:00Z' "
                    "WHERE content_key = :key AND lang = 'hu'"
                ),
                {"key": key},
            )
            conn.execute(sa.text("SET LOCAL session_replication_role = origin"))
            by_language = {
                row["lang"]: row for row in report.translation_gaps(conn) if row["key"] == key
            }
            assert by_language["hu"]["source_newer"] is None
            assert by_language["en"]["source_newer"] is False
            assert by_language["de"]["source_newer"] is True
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(
                sa.text("""
                    UPDATE content_text SET updated_at = '2026-01-03T00:00:00Z'
                    WHERE content_key = :key AND lang = 'de'
                """),
                {"key": key},
            )
            conn.execute(sa.text("SET LOCAL session_replication_role = origin"))
            by_language = {
                row["lang"]: row for row in report.translation_gaps(conn) if row["key"] == key
            }
            assert by_language["de"]["source_newer"] is False
            conn.execute(
                sa.text("UPDATE content_key SET is_placeholder = false WHERE key = :key"),
                {"key": key},
            )
            conn.execute(
                sa.text(
                    "UPDATE content_text SET status = 'published' WHERE content_key = :key AND lang = 'hu'"
                ),
                {"key": key},
            )
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(
                sa.text(
                    "UPDATE content_text SET updated_at = '2026-01-02T00:00:00Z' "
                    "WHERE content_key = :key AND lang = 'hu'"
                ),
                {"key": key},
            )
            conn.execute(sa.text("SET LOCAL session_replication_role = origin"))
            assert not any(row["key"] == key for row in report.translation_gaps(conn))
            transaction.rollback()
    finally:
        engine.dispose()


def test_reference_report_includes_missing_and_blank_names_for_all_r1_languages():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    type_code, port_code, lock_code, category_code = (
        f"TYPE-{suffix}",
        f"PORT-{suffix}",
        f"LOCK-{suffix}",
        f"CAT-{suffix}",
    )
    second_type_code = f"{type_code}-Z"
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            conn.execute(
                sa.text(
                    "INSERT INTO vessel_type (code, category_code) "
                    "VALUES (:code, 'unknown'), (:second, 'unknown')"
                ),
                {"code": type_code, "second": second_type_code},
            )
            conn.execute(
                sa.text("INSERT INTO vessel_category (code) VALUES (:code)"),
                {"code": category_code},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO vessel_category_i18n (category_code, lang, name) "
                    "VALUES (:code, 'hu', 'Name'), (:code, 'de', :blank)"
                ),
                {"code": category_code, "blank": "\u00a0 \n"},
            )
            port_id = conn.scalar(
                sa.text("""
                    INSERT INTO port (code, port_type, waterway_id, country_code, is_active)
                    VALUES (:code, 'public_port', (SELECT id FROM waterway LIMIT 1), 'HU', false)
                    RETURNING id
                """),
                {"code": port_code},
            )
            lock_id = conn.scalar(
                sa.text("INSERT INTO lock (code, port_id) VALUES (:code, :port) RETURNING id"),
                {"code": lock_code, "port": port_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_type_i18n (vessel_type_code, lang, name)
                    VALUES (:code, 'hu', 'Name'), (:code, 'de', :blank),
                           (:second, 'hu', 'Name'), (:second, 'de', 'Name')
                """),
                {"code": type_code, "second": second_type_code, "blank": "\u00a0 \n"},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO port_i18n (port_id, lang, name)
                    VALUES (:id, 'hu', ' '), (:id, 'de', 'Name')
                """),
                {"id": port_id},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO lock_i18n (lock_id, lang, name)
                    VALUES (:id, 'hu', 'Name'), (:id, 'de', :blank)
                """),
                {"id": lock_id, "blank": "\u00a0"},
            )
            actual = [
                row
                for row in reference_report.translation_gaps(conn)
                if row["code"] in (type_code, second_type_code, port_code, lock_code, category_code)
            ]
            assert actual == [
                {"kind": "lock", "code": lock_code, "lang": "de", "issue": "empty"},
                {"kind": "lock", "code": lock_code, "lang": "en", "issue": "missing"},
                {"kind": "port", "code": port_code, "lang": "en", "issue": "missing"},
                {"kind": "port", "code": port_code, "lang": "hu", "issue": "empty"},
                {
                    "kind": "vessel_category",
                    "code": category_code,
                    "lang": "de",
                    "issue": "empty",
                },
                {
                    "kind": "vessel_category",
                    "code": category_code,
                    "lang": "en",
                    "issue": "missing",
                },
                {"kind": "vessel_type", "code": type_code, "lang": "de", "issue": "empty"},
                {"kind": "vessel_type", "code": type_code, "lang": "en", "issue": "missing"},
                {"kind": "vessel_type", "code": second_type_code, "lang": "en", "issue": "missing"},
            ]
            transaction.rollback()
    finally:
        engine.dispose()


def test_reference_report_operator_names_are_metadata_only():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    secret = f"operator-secret-{uuid4().hex}"
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            ids = [
                conn.scalar(
                    sa.text("""
                        INSERT INTO operator (legal_name, country_code)
                        VALUES (:name, 'HU') RETURNING id
                    """),
                    {"name": secret},
                )
                for _ in range(3)
            ]
            conn.execute(
                sa.text("""
                    INSERT INTO operator_i18n (operator_id, lang, display_name, description)
                    VALUES (:first, 'hu', :secret, :secret),
                           (:first, 'de', :blank, :secret),
                           (:second, 'de', NULL, :secret),
                           (:second, 'en', :secret, :secret),
                           (:third, 'hu', :secret, :secret),
                           (:third, 'de', :secret, :secret),
                           (:third, 'en', :secret, :secret)
                """),
                {
                    "first": ids[0],
                    "second": ids[1],
                    "third": ids[2],
                    "blank": "\u00a0 \n",
                    "secret": secret,
                },
            )
            conn.execute(sa.text("SET LOCAL ROLE public_api"))
            rows = reference_report.translation_gaps(conn)
            actual = [
                row for row in rows if row["kind"] == "operator" and row["code"] in map(str, ids)
            ]
            assert actual == sorted(
                [
                    {"kind": "operator", "code": str(ids[0]), "lang": "de", "issue": "empty"},
                    {"kind": "operator", "code": str(ids[0]), "lang": "en", "issue": "missing"},
                    {"kind": "operator", "code": str(ids[1]), "lang": "de", "issue": "empty"},
                    {"kind": "operator", "code": str(ids[1]), "lang": "hu", "issue": "missing"},
                ],
                key=lambda row: (row["kind"], row["code"], row["lang"]),
            )
            assert secret not in json.dumps(rows)
            transaction.rollback()
    finally:
        engine.dispose()


def test_reference_report_vessel_names_are_metadata_only():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    secret = f"vessel-secret-{uuid4().hex}"
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            vessel_id = conn.scalar(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, status)
                    VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'balaton', 'inactive')
                    RETURNING id
                """),
                {"slug": secret},
            )
            conn.execute(
                sa.text("""
                    INSERT INTO vessel_i18n (vessel_id, lang, name, description)
                    VALUES (:vessel, 'hu', :secret, :secret),
                           (:vessel, 'de', :blank, :secret)
                """),
                {"vessel": vessel_id, "secret": secret, "blank": "\u00a0 "},
            )
            conn.execute(sa.text("SET LOCAL ROLE public_api"))
            rows = reference_report.translation_gaps(conn)
            assert [
                row for row in rows if row["kind"] == "vessel" and row["code"] == str(vessel_id)
            ] == [
                {"kind": "vessel", "code": str(vessel_id), "lang": "de", "issue": "empty"},
                {"kind": "vessel", "code": str(vessel_id), "lang": "en", "issue": "missing"},
            ]
            assert secret not in json.dumps(rows)
            transaction.rollback()
    finally:
        engine.dispose()


def test_reference_report_includes_waterway_section_and_basin_names():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    suffix = uuid4().hex
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            codes = {kind: f"{kind}-{suffix}" for kind in ("waterway", "river_section", "basin")}
            waterway_id = conn.scalar(
                sa.text("""
                    INSERT INTO waterway (code, waterway_type)
                    VALUES (:code, 'lake') RETURNING id
                """),
                {"code": codes["waterway"]},
            )
            section_id = conn.scalar(
                sa.text("""
                    INSERT INTO river_section (waterway_id, code, km_from, km_to, country_code)
                    VALUES (:waterway, :code, 1, 2, 'HU') RETURNING id
                """),
                {"waterway": waterway_id, "code": codes["river_section"]},
            )
            basin_id = conn.scalar(
                sa.text("""
                    INSERT INTO basin (waterway_id, code, name_key)
                    VALUES (:waterway, :code, (SELECT key FROM content_key LIMIT 1))
                    RETURNING id
                """),
                {"waterway": waterway_id, "code": codes["basin"]},
            )
            for table, key, item_id in (
                ("waterway_i18n", "waterway_id", waterway_id),
                ("river_section_i18n", "river_section_id", section_id),
                ("basin_i18n", "basin_id", basin_id),
            ):
                conn.execute(
                    sa.text(
                        f"INSERT INTO {table} ({key}, lang, name) "
                        "VALUES (:id, 'hu', 'Name'), (:id, 'de', :blank)"
                    ),
                    {"id": item_id, "blank": "\u00a0 "},
                )
            rows = [
                row
                for row in reference_report.translation_gaps(conn)
                if row["code"] in codes.values()
            ]
            assert rows == [
                {"kind": kind, "code": codes[kind], "lang": lang, "issue": issue}
                for kind in sorted(codes)
                for lang, issue in (("de", "empty"), ("en", "missing"))
            ]
            transaction.rollback()
    finally:
        engine.dispose()


def test_reference_report_cli_outputs_json():
    result = subprocess.run(
        [sys.executable, str(REFERENCE_SCRIPT)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    rows = json.loads(result.stdout)
    assert isinstance(rows, list)
    assert all(set(row) == {"kind", "code", "lang", "issue"} for row in rows)
