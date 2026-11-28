"""Verify measurement quality events are persisted and deduplicated in PostgreSQL."""

import importlib.util
import os
import time
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/dev/load_measurement.py"
spec = importlib.util.spec_from_file_location("load_measurement", SCRIPT)
assert spec is not None and spec.loader is not None
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)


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


def test_quality_events_are_persisted_deduplicated_and_reopened(
    db: Connection,
) -> None:
    entity_id = time.time_ns()
    detail = f"parser_error: test {uuid4()}"
    event = {"entity_id": entity_id, "detail": detail}

    loader._record_quality_events(db, [event])
    loader._record_quality_events(db, [event])
    rows = db.execute(
        sa.text("""
        SELECT severity, detail, resolved_at
          FROM data_quality_event
         WHERE entity_type = 'ais_message' AND entity_id = :entity_id
        """),
        {"entity_id": entity_id},
    ).fetchall()
    assert rows == [("warning", detail, None)]

    db.execute(
        sa.text("""
        UPDATE data_quality_event
           SET resolved_at = now()
         WHERE entity_type = 'ais_message' AND entity_id = :entity_id
        """),
        {"entity_id": entity_id},
    )
    loader._record_quality_events(db, [event])
    rows = db.execute(
        sa.text("""
        SELECT resolved_at
          FROM data_quality_event
         WHERE entity_type = 'ais_message' AND entity_id = :entity_id
        """),
        {"entity_id": entity_id},
    ).fetchall()
    assert len(rows) == 2
    assert sum(resolved_at is None for (resolved_at,) in rows) == 1
