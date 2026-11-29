"""Verify feedback review migration rejects unsafe pre-existing privileges."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_feedback_review_migration_is_fail_closed_and_reversible(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-feedback-review-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261129_0016")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE ROLE vt_feedback_review_owner NOLOGIN NOINHERIT")
            conn.exec_driver_sql("CREATE ROLE vt_feedback_review_caller NOLOGIN NOINHERIT")
            conn.exec_driver_sql("CREATE ROLE vt_review_test_member NOLOGIN NOINHERIT")
        for add, remove in (
            (
                "GRANT vt_feedback_review_owner TO vt_review_test_member",
                "REVOKE vt_feedback_review_owner FROM vt_review_test_member",
            ),
            (
                "GRANT vt_review_test_member TO vt_feedback_review_caller",
                "REVOKE vt_review_test_member FROM vt_feedback_review_caller",
            ),
            (
                "ALTER ROLE vt_feedback_review_owner SET search_path = public",
                "ALTER ROLE vt_feedback_review_owner RESET search_path",
            ),
            (
                "GRANT SELECT (id) ON public.app_user TO vt_feedback_review_caller",
                "REVOKE SELECT (id) ON public.app_user FROM vt_feedback_review_caller",
            ),
            (
                "GRANT SELECT (id) ON public.app_user TO PUBLIC",
                "REVOKE SELECT (id) ON public.app_user FROM PUBLIC",
            ),
            (
                "GRANT CREATE ON SCHEMA public TO PUBLIC",
                "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
            ),
            (
                "ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO vt_feedback_review_owner",
                "ALTER DEFAULT PRIVILEGES REVOKE SELECT ON TABLES FROM vt_feedback_review_owner",
            ),
            (
                "ALTER DEFAULT PRIVILEGES GRANT EXECUTE ON FUNCTIONS TO vt_review_test_member",
                "ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM vt_review_test_member",
            ),
            (
                "ALTER DEFAULT PRIVILEGES GRANT USAGE ON SCHEMAS TO vt_review_test_member",
                "ALTER DEFAULT PRIVILEGES REVOKE USAGE ON SCHEMAS FROM vt_review_test_member",
            ),
            (
                "CREATE FUNCTION public.vt_unsafe_review_test() RETURNS int "
                "LANGUAGE sql SECURITY DEFINER AS 'SELECT 1'",
                "DROP FUNCTION public.vt_unsafe_review_test()",
            ),
            ("CREATE SCHEMA vt_feedback_private", "DROP SCHEMA vt_feedback_private"),
        ):
            with engine.begin() as conn:
                conn.exec_driver_sql(add)
            with pytest.raises(sa.exc.DBAPIError):
                command.upgrade(config, "20261129_0017")
            with engine.begin() as conn:
                conn.exec_driver_sql(remove)
        command.upgrade(config, "20261129_0017")
        with engine.begin() as conn:
            conn.exec_driver_sql("GRANT vt_feedback_review_caller TO vt_review_test_member")
        with pytest.raises(sa.exc.DBAPIError, match="revoke feedback review role memberships"):
            command.downgrade(config, "20261129_0016")
        with engine.begin() as conn:
            conn.exec_driver_sql("REVOKE vt_feedback_review_caller FROM vt_review_test_member")
            conn.exec_driver_sql(
                "GRANT EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
                "TO vt_review_test_member"
            )
        with pytest.raises(sa.exc.DBAPIError, match="unexpected feedback review function"):
            command.downgrade(config, "20261129_0016")
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "REVOKE EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) "
                "FROM vt_review_test_member"
            )
        command.downgrade(config, "20261129_0016")
        command.upgrade(config, "20261129_0017")
    finally:
        engine.dispose()
