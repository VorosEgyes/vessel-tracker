"""Verify session-reader migration safeguards in a private PostgreSQL cluster."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_session_reader_rejects_existing_privileges_and_is_reversible(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-session-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "head")
    command.downgrade(config, "20261128_0006")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            user_id = conn.scalar(
                sa.text("INSERT INTO app_user (auth_provider) VALUES ('oidc') RETURNING id")
            )
        command.upgrade(config, "head")
        with engine.connect() as conn:
            assert (
                conn.scalar(
                    sa.text("SELECT password_change_required FROM app_user WHERE id = :id"),
                    {"id": user_id},
                )
                is False
            )
            assert conn.scalar(
                sa.text(
                    "SELECT has_column_privilege("
                    "'vt_session_reader', 'app_user', 'password_change_required', 'SELECT')"
                )
            )
            assert not conn.scalar(
                sa.text(
                    "SELECT has_column_privilege("
                    "'vt_session_reader', 'app_user', 'password_hash', 'SELECT')"
                )
            )
        command.downgrade(config, "20261128_0004")
        for grant, revoke, privilege in (
            (
                "GRANT SELECT (id) ON app_user TO vt_session_reader",
                "REVOKE SELECT (id) ON app_user FROM vt_session_reader",
                "has_column_privilege('vt_session_reader', 'app_user', 'id', 'SELECT')",
            ),
            (
                "GRANT UPDATE ON vessel TO vt_session_reader",
                "REVOKE UPDATE ON vessel FROM vt_session_reader",
                "has_table_privilege('vt_session_reader', 'vessel', 'UPDATE')",
            ),
            (
                "GRANT SELECT ON vessel TO PUBLIC",
                "REVOKE SELECT ON vessel FROM PUBLIC",
                "has_table_privilege('vt_session_reader', 'vessel', 'SELECT')",
            ),
            (
                "GRANT USAGE ON SCHEMA public TO vt_session_reader",
                "REVOKE USAGE ON SCHEMA public FROM vt_session_reader",
                """EXISTS (
                    SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                    WHERE n.nspname = 'public'
                    AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_session_reader')
                    AND a.privilege_type = 'USAGE'
                )""",
            ),
        ):
            with engine.begin() as conn:
                conn.exec_driver_sql(grant)
            with pytest.raises(sa.exc.DBAPIError, match="already has database privileges"):
                command.upgrade(config, "head")
            with engine.begin() as conn:
                assert conn.scalar(sa.text(f"SELECT {privilege}"))
                conn.exec_driver_sql(revoke)
        command.upgrade(config, "head")
        command.downgrade(config, "20261128_0004")
        command.upgrade(config, "head")
    finally:
        engine.dispose()
