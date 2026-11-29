"""Raw AIS writes against the actual partitioned PostgreSQL schema."""

import os
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
import sqlalchemy as sa

from duna.ingest.raw_store import store_raw_message

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


def test_raw_store_is_transactional_and_deduplicates_exact_replays() -> None:
    database_url = (
        os.environ["DATABASE_URL"]
        .replace("postgresql+asyncpg://", "postgresql+psycopg://")
        .replace("postgresql://", "postgresql+psycopg://")
    )
    engine = sa.create_engine(database_url, poolclass=sa.pool.NullPool)
    source = f"ingest-test-{uuid4().hex}"
    received_at = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    lines = ["!AIVDM,first", "!AIVDM,second"]

    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            conn.execute(
                sa.text("INSERT INTO data_source (code, name) VALUES (:code, 'test')"),
                {"code": source},
            )
            first = store_raw_message(
                conn, source_code=source, received_at=received_at, raw_nmea=lines, msg_type=5
            )
            assert first is not None
            assert (
                store_raw_message(
                    conn,
                    source_code=source,
                    received_at=received_at.astimezone(timezone(timedelta(hours=1))),
                    raw_nmea=lines,
                    msg_type=5,
                )
                is None
            )
            row = conn.execute(
                sa.text("""
                    SELECT ds.code, raw.raw_nmea, raw.msg_type
                      FROM ais_message_raw raw JOIN data_source ds ON ds.id = raw.source_id
                     WHERE raw.id = :id AND raw.received_at = :received_at
                """),
                {"id": first, "received_at": received_at},
            ).one()
            assert tuple(row) == (source, "\n".join(lines), 5)
            with pytest.raises(ValueError, match="Unknown or inactive"):
                store_raw_message(
                    conn, source_code="not-a-source", received_at=received_at, raw_nmea=lines
                )
            transaction.rollback()
            assert (
                conn.execute(
                    sa.text("SELECT count(*) FROM ais_message_raw WHERE id = :id"), {"id": first}
                ).scalar_one()
                == 0
            )
    finally:
        engine.dispose()
