"""The login role migration must not grant privileges to existing role members."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


@pytest.mark.parametrize(
    ("role", "previous"),
    [
        ("vt_login_session", "20261128_0008"),
        ("vt_password_change", "20261128_0009"),
    ],
)
def test_credential_role_rejects_existing_members_and_privileges(monkeypatch, role, previous):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-login-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "head")
    command.downgrade(config, previous)
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE ROLE vt_login_migration_member NOLOGIN")
        for grant, revoke in (
            (
                f"GRANT {role} TO vt_login_migration_member",
                f"REVOKE {role} FROM vt_login_migration_member",
            ),
            (
                f"GRANT CREATE ON SCHEMA public TO {role}",
                f"REVOKE CREATE ON SCHEMA public FROM {role}",
            ),
            (
                "GRANT CREATE ON SCHEMA public TO PUBLIC",
                "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
            ),
            (
                f"ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO {role}",
                f"ALTER DEFAULT PRIVILEGES REVOKE SELECT ON TABLES FROM {role}",
            ),
            (
                "ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO PUBLIC",
                "ALTER DEFAULT PRIVILEGES REVOKE SELECT ON TABLES FROM PUBLIC",
            ),
            (
                f"GRANT SELECT (id) ON vessel TO {role}",
                f"REVOKE SELECT (id) ON vessel FROM {role}",
            ),
            ("GRANT SELECT (id) ON vessel TO PUBLIC", "REVOKE SELECT (id) ON vessel FROM PUBLIC"),
        ):
            with engine.begin() as conn:
                conn.exec_driver_sql(grant)
            with pytest.raises(sa.exc.DBAPIError, match="restricted, unprivileged NOLOGIN role"):
                command.upgrade(config, "head")
            with engine.begin() as conn:
                conn.exec_driver_sql(revoke)
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP ROLE vt_login_migration_member")
        command.upgrade(config, "head")
        command.downgrade(config, previous)
        command.upgrade(config, "head")
    finally:
        engine.dispose()


def test_email_grant_migration_rejects_existing_privilege(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-login-email-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "head")
    command.downgrade(config, "20261128_0010")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        for grantee in ("vt_login_session", "PUBLIC"):
            with engine.begin() as conn:
                conn.exec_driver_sql(f"GRANT SELECT (email) ON app_user TO {grantee}")
            with pytest.raises(sa.exc.DBAPIError, match="already has email read privilege"):
                command.upgrade(config, "head")
            with engine.begin() as conn:
                assert conn.scalar(
                    sa.text(
                        "SELECT has_column_privilege('vt_login_session', 'app_user', 'email', 'SELECT')"
                    )
                )
                conn.exec_driver_sql(f"REVOKE SELECT (email) ON app_user FROM {grantee}")
        command.upgrade(config, "head")
        command.downgrade(config, "20261128_0010")
        command.upgrade(config, "head")
    finally:
        engine.dispose()


def test_disabled_session_migration_invalidates_existing_sessions_and_reverses(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-disabled-session-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261128_0011")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO app_user (email, password_hash, status, session_token_hash, session_expires_at)
                VALUES ('disabled@example.test', 'hash', 'disabled', 'old', now() + interval '1 hour'),
                       ('active@example.test', 'hash', 'active', 'active', now() + interval '1 hour')
            """)
            )
        command.upgrade(config, "head")
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("""
                SELECT status, session_token_hash, session_expires_at IS NOT NULL
                FROM app_user WHERE email IN ('disabled@example.test', 'active@example.test')
                ORDER BY status
            """)
            ).all()
            assert rows == [("active", None, False), ("disabled", None, False)]
        command.downgrade(config, "20261128_0011")
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                UPDATE app_user SET status = 'disabled', session_token_hash = 'old',
                    session_expires_at = now() + interval '1 hour'
                WHERE email = 'active@example.test'
            """)
            )
            conn.execute(
                sa.text("""
                UPDATE app_user SET status = 'active' WHERE email = 'active@example.test'
            """)
            )
        command.upgrade(config, "head")
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("""
                SELECT session_token_hash, session_expires_at FROM app_user
                WHERE email = 'active@example.test'
            """)
            ).one() == (None, None)
            conn.execute(
                sa.text("""
                INSERT INTO app_user (email, password_hash, status, session_token_hash, session_expires_at)
                VALUES ('new-disabled@example.test', 'hash', 'disabled', 'new', now())
            """)
            )
            assert conn.execute(
                sa.text("""
                SELECT session_token_hash, session_expires_at FROM app_user
                WHERE email = 'new-disabled@example.test'
            """)
            ).one() == (None, None)
    finally:
        engine.dispose()
