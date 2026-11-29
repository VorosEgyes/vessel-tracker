"""Verify the account administration role safeguards in a private PostgreSQL cluster."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_user_admin_role_rejects_existing_privileges_and_is_reversible(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-user-admin-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "head")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            assert (
                conn.scalar(
                    sa.text("SELECT rolcanlogin FROM pg_roles WHERE rolname = 'vt_user_admin'")
                )
                is False
            )
            assert conn.scalar(
                sa.text(
                    "SELECT has_column_privilege('vt_user_admin', 'app_user', 'status', 'UPDATE')"
                )
            )
            assert not conn.scalar(
                sa.text(
                    "SELECT has_column_privilege('vt_user_admin', 'app_user', 'password_hash', 'UPDATE')"
                )
            )
            assert not conn.scalar(
                sa.text(
                    "SELECT has_column_privilege('vt_user_admin', 'app_user', 'email', 'SELECT')"
                )
            )
            assert conn.scalar(
                sa.text(
                    "SELECT has_column_privilege('vt_user_admin', 'audit_log', 'actor_id', 'INSERT')"
                )
            )
        command.downgrade(config, "20261129_0020")
        with engine.connect() as conn:
            assert not conn.scalar(
                sa.text(
                    "SELECT has_column_privilege('vt_user_admin', 'app_user', 'status', 'UPDATE')"
                )
            )
        for grant, revoke in (
            (
                "GRANT UPDATE ON vessel TO vt_user_admin",
                "REVOKE UPDATE ON vessel FROM vt_user_admin",
            ),
            (
                "GRANT SELECT ON vessel TO PUBLIC",
                "REVOKE SELECT ON vessel FROM PUBLIC",
            ),
            (
                "GRANT USAGE ON SCHEMA public TO vt_user_admin",
                "REVOKE USAGE ON SCHEMA public FROM vt_user_admin",
            ),
        ):
            with engine.begin() as conn:
                conn.exec_driver_sql(grant)
            with pytest.raises(
                sa.exc.DBAPIError, match="must be a restricted, unprivileged NOLOGIN role"
            ):
                command.upgrade(config, "head")
            with engine.begin() as conn:
                conn.exec_driver_sql(revoke)
        command.upgrade(config, "head")
        command.downgrade(config, "20261129_0020")
        command.upgrade(config, "head")
    finally:
        engine.dispose()
