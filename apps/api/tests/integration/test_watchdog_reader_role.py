"""A watchdog csak-olvasó szerepének jogosultságai (a 6. pont)."""

import os

import pytest
import sqlalchemy as sa

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


def test_the_watchdog_reader_role_reads_only_the_watchdog_tables() -> None:
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    try:
        with owner.connect() as conn:
            role = conn.execute(
                sa.text(
                    "SELECT rolcanlogin, rolinherit, rolsuper, rolbypassrls "
                    "FROM pg_roles WHERE rolname = 'vt_watchdog_reader'"
                )
            ).one()
            assert tuple(role) == (False, False, False, False)
            for relation in (
                "job_run",
                "data_quality_event",
                "ais_receiver_site",
                "vessel_last_position",
            ):
                assert conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege('vt_watchdog_reader', :relation, 'SELECT')"
                    ),
                    {"relation": f"public.{relation}"},
                )
                assert not conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege("
                        "'vt_watchdog_reader', :relation, "
                        "'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')"
                    ),
                    {"relation": f"public.{relation}"},
                )
            for relation in ("app_user", "audit_log", "feedback", "vessel"):
                assert not conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege('vt_watchdog_reader', :relation, 'SELECT')"
                    ),
                    {"relation": f"public.{relation}"},
                )
    finally:
        owner.dispose()
