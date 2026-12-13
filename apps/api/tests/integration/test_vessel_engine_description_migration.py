"""The engine description column must survive an upgrade and a downgrade."""

import tempfile
from pathlib import Path

import pgserver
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


def test_the_engine_description_holds_the_free_text(monkeypatch):
    """**A motor leírása** -> **szabad szöveg** (a pl. "2x1544 LE") ->
    **a hajó sora a `0040` után**."""
    config, url = _migrated_server(monkeypatch, "vt-engine-description-")
    command.upgrade(config, "20261213_0039")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        command.upgrade(config, "20261213_0040")
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel
                    (slug, vessel_type_code, operating_area, engine_description)
                VALUES ('engine-description', 'ERI_8000', 'duna', '2x1544 LE')
                """)
            )
            value = conn.execute(
                sa.text("SELECT engine_description FROM vessel WHERE slug = 'engine-description'")
            ).scalar()
        assert value == "2x1544 LE"
    finally:
        engine.dispose()


def test_the_engine_description_downgrade_removes_the_column(monkeypatch):
    """**A `0040` downgrade** -> **az oszlop megszűnik** -> **a hajó
    többi adata érintetlen**."""
    config, url = _migrated_server(monkeypatch, "vt-engine-description-")
    command.upgrade(config, "20261213_0040")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel
                    (slug, vessel_type_code, operating_area, engine_description)
                VALUES ('engine-description', 'ERI_8000', 'duna', '2x1544 LE')
                """)
            )
        command.downgrade(config, "20261213_0039")
        with engine.begin() as conn:
            columns = conn.execute(
                sa.text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_name = 'vessel' AND column_name = 'engine_description'"
                )
            ).scalar()
            vessels = conn.execute(sa.text("SELECT count(*) FROM vessel")).scalar()
        assert columns == 0
        assert vessels == 1
    finally:
        engine.dispose()
