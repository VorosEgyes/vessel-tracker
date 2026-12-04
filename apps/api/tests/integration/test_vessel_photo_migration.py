"""The editorial vessel photos must survive a downgrade attempt."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def _migrated_server(monkeypatch, prefix: str):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(tempfile.mkdtemp(prefix=prefix), cleanup_mode="delete")
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    return config, url


def test_the_empty_photo_table_can_be_dropped(monkeypatch):
    """**Üres képtábla** -> a downgrade eldobhatja (a visszafordíthatósági kapu)."""
    config, url = _migrated_server(monkeypatch, "vt-photo-migration-")
    command.upgrade(config, "20261130_0034")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        command.downgrade(config, "20261130_0033")
        with engine.begin() as conn:
            assert (
                conn.execute(
                    sa.text(
                        "SELECT count(*) FROM information_schema.tables "
                        "WHERE table_name = 'vessel_photo'"
                    )
                ).scalar()
                == 0
            )
    finally:
        engine.dispose()


def test_the_photo_downgrade_preserves_the_photos(monkeypatch):
    """**Képes adatbázison a downgrade megáll** -> a képek nem vesznek el."""
    config, url = _migrated_server(monkeypatch, "vt-photo-migration-")
    command.upgrade(config, "20261130_0034")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel (slug, vessel_type_code, operating_area)
                VALUES ('photo-migration', 'ERI_8000', 'duna')
                """)
            )
            conn.execute(
                sa.text("""
                INSERT INTO app_user (email, display_name, role, password_hash)
                VALUES ('photo-migration@example.test', 'Photo Migration', 'editor', 'x')
                """)
            )
            conn.execute(
                sa.text("""
                INSERT INTO vessel_photo
                    (vessel_id, content, media_type, source, rights, uploaded_by)
                SELECT v.id, '\\x0102'::bytea, 'image/png', 'teszt', 'teszt', u.id
                  FROM vessel v, app_user u
                 WHERE v.slug = 'photo-migration'
                   AND u.email = 'photo-migration@example.test'
                """)
            )
        with pytest.raises(Exception, match="must be preserved"):
            command.downgrade(config, "20261130_0033")
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT count(*) FROM vessel_photo")).scalar() == 1
    finally:
        engine.dispose()
