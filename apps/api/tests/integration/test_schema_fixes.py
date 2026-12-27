"""A P2 séma-javítások viselkedése (0055 migráció)."""

import datetime as dt
import os
from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.fixture
def db() -> Iterator[Connection]:
    engine = sa.create_engine(
        os.environ["DATABASE_URL"]
        .replace("postgresql+asyncpg://", "postgresql+psycopg://")
        .replace("postgresql://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()
    engine.dispose()


def _free_mmsi(db: Connection) -> int:
    mmsi = db.scalar(
        sa.text("""
            SELECT candidate FROM generate_series(201003000, 201003099) AS candidate
            WHERE NOT EXISTS (SELECT 1 FROM vessel WHERE mmsi = candidate)
              AND NOT EXISTS (
                  SELECT 1 FROM vessel_identifier
                  WHERE identifier_type = 'mmsi' AND value = candidate::text AND valid_to IS NULL
              )
            LIMIT 1
        """)
    )
    assert mmsi is not None
    return int(mmsi)


def _free_eni(db: Connection) -> str:
    eni = db.scalar(
        sa.text("""
            SELECT candidate::text FROM generate_series(90000000, 90000099) AS candidate
            WHERE NOT EXISTS (
                SELECT 1 FROM vessel_identifier
                WHERE identifier_type = 'eni' AND value = candidate::text AND valid_to IS NULL
            )
            LIMIT 1
        """)
    )
    assert eni is not None
    return str(eni)


def _assert_refreshed(db: Connection, updated_at: dt.datetime | None) -> None:
    threshold = db.scalar(sa.text("SELECT now() - interval '1 minute'"))
    assert updated_at is not None
    assert updated_at > threshold


def test_flat_identifiers_survive_an_unrelated_vessel_update(db: Connection) -> None:
    mmsi = _free_mmsi(db)
    vessel_id = db.scalar(
        sa.text("""
            INSERT INTO vessel (mmsi, slug, callsign, vessel_type_code, operating_area,
                                flag_country_code)
            VALUES (:mmsi, :slug, 'HGFLAT', 'ERI_8444', 'duna', 'HU')
            RETURNING id
        """),
        {"mmsi": mmsi, "slug": f"schema-fix-flat-{mmsi}"},
    )
    assert vessel_id is not None

    updated = db.execute(
        sa.text("""
            UPDATE vessel SET sort_name = 'SCHEMA FIX' WHERE id = :id
            RETURNING mmsi, callsign
        """),
        {"id": vessel_id},
    ).one()
    assert (int(updated.mmsi), updated.callsign) == (mmsi, "HGFLAT")


def test_changing_the_identifier_type_resyncs_the_flat_columns(db: Connection) -> None:
    mmsi = _free_mmsi(db)
    eni = _free_eni(db)
    vessel_id = db.scalar(
        sa.text("""
            INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code)
            VALUES (:slug, 'ERI_8444', 'duna', 'HU')
            RETURNING id
        """),
        {"slug": f"schema-fix-type-{mmsi}"},
    )
    assert vessel_id is not None
    db.execute(
        sa.text("""
            INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:vessel_id, 'mmsi', :value, true, 'ais')
        """),
        {"vessel_id": vessel_id, "value": str(mmsi)},
    )
    assert db.scalar(sa.text("SELECT mmsi FROM vessel WHERE id = :id"), {"id": vessel_id}) == mmsi

    db.execute(
        sa.text("""
            UPDATE vessel_identifier
               SET identifier_type = 'eni', value = :value
             WHERE vessel_id = :vessel_id AND identifier_type = 'mmsi'
        """),
        {"vessel_id": vessel_id, "value": eni},
    )
    row = db.execute(
        sa.text("SELECT mmsi, eni FROM vessel WHERE id = :id"), {"id": vessel_id}
    ).one()
    assert row.mmsi is None
    assert row.eni == eni


def test_updated_at_triggers_refresh_port_notice_article_and_content_text(
    db: Connection,
) -> None:
    port_id = db.scalar(
        sa.text("""
            INSERT INTO port (code, port_type, waterway_id, country_code)
            SELECT 'PT-SF-0055', 'public_port', id, 'HU' FROM waterway
            WHERE code = 'DUNA'
            RETURNING id
        """)
    )
    assert port_id is not None
    db.execute(
        sa.text("UPDATE port SET updated_at = now() - interval '1 day' WHERE id = :id"),
        {"id": port_id},
    )
    port_updated = db.scalar(
        sa.text("UPDATE port SET is_active = is_active WHERE id = :id RETURNING updated_at"),
        {"id": port_id},
    )
    _assert_refreshed(db, port_updated)

    db.execute(
        sa.text("""
            INSERT INTO content_key (key, domain, source_lang)
            VALUES ('test.schema.fix.notice', 'ui', 'hu'),
                   ('test.schema.fix.content', 'ui', 'hu')
        """)
    )
    db.execute(
        sa.text("""
            INSERT INTO notice_type (code, name_key)
            VALUES ('schema_fix_test', 'test.schema.fix.notice')
        """)
    )
    db.execute(
        sa.text("""
            INSERT INTO content_text (content_key, lang, text)
            VALUES ('test.schema.fix.content', 'hu', 'SZOVEG')
        """)
    )
    content_updated = db.scalar(
        sa.text("""
            UPDATE content_text SET text = 'UJ SZOVEG'
             WHERE content_key = 'test.schema.fix.content' AND lang = 'hu'
            RETURNING updated_at
        """)
    )
    _assert_refreshed(db, content_updated)

    notice_id = db.scalar(
        sa.text("""
            INSERT INTO notice (notice_type, source_authority)
            VALUES ('schema_fix_test', 'TEST')
            RETURNING id
        """)
    )
    assert notice_id is not None
    db.execute(
        sa.text("UPDATE notice SET updated_at = now() - interval '1 day' WHERE id = :id"),
        {"id": notice_id},
    )
    notice_updated = db.scalar(
        sa.text("UPDATE notice SET severity = severity WHERE id = :id RETURNING updated_at"),
        {"id": notice_id},
    )
    _assert_refreshed(db, notice_updated)

    db.execute(
        sa.text("""
            INSERT INTO content_key (key, domain, source_lang)
            VALUES ('test.schema.fix.article', 'ui', 'hu')
        """)
    )
    category_id = db.scalar(
        sa.text("""
            INSERT INTO article_category (code, name_key)
            VALUES ('schema_fix_test', 'test.schema.fix.article')
            RETURNING id
        """)
    )
    article_id = db.scalar(
        sa.text("""
            INSERT INTO article (slug, category_id, status)
            VALUES ('schema-fix-test', :category_id, 'draft')
            RETURNING id
        """),
        {"category_id": category_id},
    )
    assert article_id is not None
    db.execute(
        sa.text("UPDATE article SET updated_at = now() - interval '1 day' WHERE id = :id"),
        {"id": article_id},
    )
    article_updated = db.scalar(
        sa.text("UPDATE article SET status = 'review' WHERE id = :id RETURNING updated_at"),
        {"id": article_id},
    )
    _assert_refreshed(db, article_updated)


def test_p2_indexes_exist_and_the_ineffective_unique_index_is_gone(db: Connection) -> None:
    names = set(
        db.scalars(sa.text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")).all()
    )
    assert {
        "terminal_port_idx",
        "lock_port_idx",
        "vessel_alias_vessel_idx",
        "convoy_lead_vessel_idx",
        "notice_type_idx",
        "event_port_vessel_idx",
        "article_category_idx",
    } <= names
    assert "ais_message_raw_hash_uniq" not in names
