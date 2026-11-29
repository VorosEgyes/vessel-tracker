"""Anonymous feedback works without schema privileges inherited from PUBLIC."""

import os

import pytest
import sqlalchemy as sa

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


def test_anon_can_insert_feedback_without_public_schema_grant() -> None:
    database_url = (
        os.environ["DATABASE_URL"]
        .replace("postgresql+asyncpg://", "postgresql+psycopg://")
        .replace("postgresql://", "postgresql+psycopg://")
    )
    engine = sa.create_engine(database_url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            conn.execute(sa.text("REVOKE USAGE ON SCHEMA public FROM PUBLIC"))
            conn.execute(sa.text("SET LOCAL ROLE anon"))
            assert conn.scalar(sa.text("SELECT has_schema_privilege('public', 'USAGE')"))
            assert conn.scalar(sa.text("SELECT has_table_privilege('feedback', 'INSERT')"))
            assert not conn.scalar(sa.text("SELECT has_table_privilege('feedback', 'SELECT')"))
            conn.execute(sa.text("INSERT INTO feedback (body) VALUES ('integration test')"))
            transaction.rollback()
    finally:
        engine.dispose()
