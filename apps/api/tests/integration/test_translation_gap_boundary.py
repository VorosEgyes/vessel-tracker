"""Verify the text-free translation gap database boundary."""

import importlib.util
import tempfile
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from pgserver.postgres_server import get_server

from duna.domain.text import NAME_WHITESPACE

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location(
    "content_report_for_boundary", ROOT / "scripts/ci/report_content_translations.py"
)
assert spec is not None and spec.loader is not None
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def test_translation_gap_view_matches_report_and_restricts_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with tempfile.TemporaryDirectory(prefix="vt-translation-boundary-") as directory:
        server = get_server(directory, cleanup_mode="stop")
        url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.chdir(ROOT)
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
        try:
            command.upgrade(config, "20261129_0019")
            with engine.begin() as conn:
                conn.exec_driver_sql("CREATE ROLE vt_translation_test_login NOLOGIN NOINHERIT")
            for grant, revoke in (
                (
                    "GRANT SELECT ON public.content_text TO PUBLIC",
                    "REVOKE SELECT ON public.content_text FROM PUBLIC",
                ),
                (
                    "GRANT CREATE ON SCHEMA public TO PUBLIC",
                    "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
                ),
                (
                    "ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO PUBLIC",
                    "ALTER DEFAULT PRIVILEGES REVOKE SELECT ON TABLES FROM PUBLIC",
                ),
                (
                    "ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO vt_translation_test_login",
                    "ALTER DEFAULT PRIVILEGES REVOKE SELECT ON TABLES FROM vt_translation_test_login",
                ),
                (
                    "ALTER DEFAULT PRIVILEGES GRANT USAGE ON SCHEMAS TO vt_translation_test_login",
                    "ALTER DEFAULT PRIVILEGES REVOKE USAGE ON SCHEMAS FROM vt_translation_test_login",
                ),
            ):
                with engine.begin() as conn:
                    conn.exec_driver_sql(grant)
                with pytest.raises(
                    sa.exc.DBAPIError,
                    match=r"excessive public privileges|unexpected translation .* privileges",
                ):
                    command.upgrade(config, "20261129_0020")
                with engine.begin() as conn:
                    conn.exec_driver_sql(revoke)
            command.upgrade(config, "20261129_0020")
            with engine.begin() as conn:
                assert not conn.scalar(
                    sa.text("""
                        SELECT pg_catalog.has_column_privilege(
                            'vt_session_reader', 'public.content_text', 'text', 'SELECT')
                    """)
                )
                conn.execute(
                    sa.text("""
                    INSERT INTO public.content_key (key, domain, source_lang, is_placeholder)
                    VALUES ('test.gaps', 'ui', 'hu', false),
                           ('test.missing.source', 'ui', 'hu', true)
                """)
                )
                reviewer = conn.scalar(
                    sa.text("""
                    INSERT INTO public.app_user (auth_provider, role) VALUES ('oidc', 'editor')
                    RETURNING id
                """)
                )
                conn.execute(
                    sa.text("""
                    INSERT INTO public.content_text
                        (content_key, lang, text, status, reviewed_by, updated_at)
                    VALUES ('test.gaps', 'hu', 'secret source', 'published', :reviewer, '2026-01-02'),
                           ('test.gaps', 'de', :blank, 'published', :reviewer, '2026-01-01'),
                           ('test.gaps', 'en', 'secret translation', 'draft', NULL, '2026-01-02'),
                           ('test.missing.source', 'de', 'secret', 'published', :reviewer, '2026-01-01')
                """),
                    {"reviewer": reviewer, "blank": NAME_WHITESPACE},
                )
                expected = report.translation_gaps(conn)
                conn.exec_driver_sql("SET LOCAL ROLE vt_translation_gap_reader")
                actual = [
                    dict(row)
                    for row in conn.execute(
                        sa.text("""
                    SELECT * FROM vt_translation_private.gaps ORDER BY key, lang
                """)
                    ).mappings()
                ]
                assert actual == expected
                assert not conn.execute(
                    sa.text("SELECT * FROM vt_translation_private.gaps WHERE key = :key"),
                    {"key": "no.such.translation"},
                ).all()
                assert (
                    next(
                        row for row in actual if row["key"] == "test.gaps" and row["lang"] == "de"
                    )["is_empty"]
                    is True
                )
                assert (
                    next(
                        row for row in actual if row["key"] == "test.gaps" and row["lang"] == "de"
                    )["source_newer"]
                    is True
                )
                assert (
                    next(
                        row
                        for row in actual
                        if row["key"] == "test.missing.source" and row["lang"] == "de"
                    )["source_newer"]
                    is None
                )
                assert all("text" not in row and "secret" not in str(row) for row in actual)
            for query in (
                "SELECT text FROM public.content_text",
                "SELECT description FROM public.content_key",
                "UPDATE public.content_text SET text = 'changed'",
                "SELECT session_token_hash FROM public.app_user",
            ):
                with engine.connect() as conn, conn.begin():
                    conn.exec_driver_sql("SET LOCAL ROLE vt_translation_gap_reader")
                    with pytest.raises(sa.exc.ProgrammingError):
                        conn.exec_driver_sql(query)
            with engine.begin() as conn:
                conn.exec_driver_sql("GRANT vt_translation_gap_reader TO vt_translation_test_login")
            with pytest.raises(sa.exc.DBAPIError, match="revoke translation gap role memberships"):
                command.downgrade(config, "20261129_0019")
            with engine.begin() as conn:
                conn.exec_driver_sql(
                    "REVOKE vt_translation_gap_reader FROM vt_translation_test_login"
                )
                conn.exec_driver_sql(
                    "GRANT SELECT (key) ON vt_translation_private.gaps TO vt_translation_test_login"
                )
            with pytest.raises(sa.exc.DBAPIError, match="unexpected translation gap"):
                command.downgrade(config, "20261129_0019")
            with engine.begin() as conn:
                conn.exec_driver_sql(
                    "REVOKE SELECT (key) ON vt_translation_private.gaps FROM vt_translation_test_login"
                )
            command.downgrade(config, "20261129_0019")
            command.upgrade(config, "20261129_0020")
        finally:
            engine.dispose()
            server.cleanup()
