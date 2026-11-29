"""Verify editor feedback role migration and operator-safe rollback."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_feedback_reader_migration_rejects_members_on_upgrade_and_downgrade(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-feedback-reader-migration-"), cleanup_mode="delete"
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
            conn.exec_driver_sql("CREATE ROLE vt_feedback_reader NOLOGIN NOINHERIT")
            conn.exec_driver_sql("GRANT vt_feedback_reader TO anon")
        with pytest.raises(sa.exc.DBAPIError, match="restricted, unprivileged"):
            command.upgrade(config, "20261129_0016")
        with engine.begin() as conn:
            conn.exec_driver_sql("REVOKE vt_feedback_reader FROM anon")
        command.upgrade(config, "20261129_0016")
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE ROLE vt_reader_test_login NOLOGIN NOINHERIT")
            conn.exec_driver_sql("GRANT vt_feedback_reader TO vt_reader_test_login")
        with pytest.raises(sa.exc.DBAPIError, match="revoke vt_feedback_reader memberships"):
            command.downgrade(config, "20261129_0015")
        with engine.begin() as conn:
            conn.exec_driver_sql("REVOKE vt_feedback_reader FROM vt_reader_test_login")
        command.downgrade(config, "20261129_0015")
        command.upgrade(config, "20261129_0016")
    finally:
        engine.dispose()
