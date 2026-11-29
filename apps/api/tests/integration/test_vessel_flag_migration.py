"""Verify that unknown vessel flags remain unknown and downgrade is safe."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_flag_migration_preserves_data_and_refuses_unsafe_downgrade(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-flag-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261129_0018")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code)
                    VALUES ('flag-migration-known', 'ERI_8000', 'duna', 'HU')
                """)
            )
        command.upgrade(config, "20261129_0019")
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area)
                    VALUES ('flag-migration-unknown', 'ERI_8000', 'duna')
                """)
            )
            assert conn.execute(
                sa.text("""
                    SELECT flag_country_code FROM vessel
                    WHERE slug LIKE 'flag-migration-%' ORDER BY slug
                """)
            ).scalars().all() == ["HU", None]
        with pytest.raises(sa.exc.DBAPIError, match="resolve unknown vessel flags"):
            command.downgrade(config, "20261129_0018")
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    UPDATE vessel SET flag_country_code = 'HU'
                    WHERE slug = 'flag-migration-unknown'
                """)
            )
        command.downgrade(config, "20261129_0018")
        command.upgrade(config, "20261129_0019")
    finally:
        engine.dispose()
