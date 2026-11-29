"""Verify the feedback limiter migration on a disposable database."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_feedback_limit_migration_reverses_and_reapplies(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-feedback-limit-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261129_0015")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO feedback_attempt_limit (key_hash, attempts, expires_at)
                    VALUES (:key, ARRAY[now()], now() + interval '1 hour')
                """),
                {"key": "a" * 64},
            )
            conn.exec_driver_sql("CREATE ROLE vt_feedback_test_login NOLOGIN NOINHERIT")
            conn.exec_driver_sql("GRANT vt_feedback_limiter TO vt_feedback_test_login")
        with pytest.raises(sa.exc.DBAPIError, match="revoke vt_feedback_limiter memberships"):
            command.downgrade(config, "20261129_0014")
        with engine.begin() as conn:
            assert conn.scalar(sa.text("SELECT count(*) FROM feedback_attempt_limit")) == 1
            conn.exec_driver_sql("REVOKE vt_feedback_limiter FROM vt_feedback_test_login")
        command.downgrade(config, "20261129_0014")
        command.upgrade(config, "20261129_0015")
        with engine.begin() as conn:
            assert conn.scalar(sa.text("SELECT count(*) FROM feedback_attempt_limit")) == 0
            conn.exec_driver_sql("GRANT vt_feedback_limiter TO vt_feedback_test_login")
    finally:
        engine.dispose()


def test_feedback_limit_migration_rejects_existing_members(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-feedback-role-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261129_0014")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE ROLE vt_feedback_limiter NOLOGIN NOINHERIT")
            conn.exec_driver_sql("GRANT vt_feedback_limiter TO anon")
        with pytest.raises(sa.exc.DBAPIError, match="restricted, unprivileged"):
            command.upgrade(config, "20261129_0015")
    finally:
        engine.dispose()
