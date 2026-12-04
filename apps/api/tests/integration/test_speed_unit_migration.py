"""The stored position speed must be in m/s, and the conversion must not run twice."""

import importlib.util
import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations

MIGRATION = Path(__file__).resolve().parents[4] / (
    "db/migrations/versions/20261130_0035_speed_unit_mps.py"
)


def _load_migration_module():
    spec = importlib.util.spec_from_file_location("migration_0035", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_knot_values_are_converted_to_mps(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-speed-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261130_0034")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel (slug, vessel_type_code, operating_area)
                VALUES ('speed-migration', 'ERI_8000', 'duna')
                """)
            )
            # **a régi betöltő csomóban írta be a sebességet**
            conn.execute(
                sa.text("""
                INSERT INTO position (vessel_id, ts, sog_mps, source_kind)
                SELECT id, '2026-11-30 12:00:00+00', 10.00, 'ais' FROM vessel
                WHERE slug = 'speed-migration'
                """)
            )
        command.upgrade(config, "20261130_0035")
        with engine.begin() as conn:
            speeds = conn.execute(sa.text("SELECT sog_mps FROM position")).scalars().all()
            assert [float(speed) for speed in speeds] == [5.14]
            comment = conn.execute(
                sa.text("""
                    SELECT col_description('public.position'::regclass, attnum)
                      FROM pg_attribute
                     WHERE attrelid = 'public.position'::regclass
                       AND attname = 'sog_mps'
                """)
            ).scalar()
            assert "unit=mps" in comment
    finally:
        engine.dispose()


def test_the_conversion_is_not_repeated_by_a_second_run(monkeypatch):
    """**Az egységjelölő a kommentben** -> a migráció nem konvertál kétszer."""
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-speed-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261130_0034")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    module = _load_migration_module()
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel (slug, vessel_type_code, operating_area)
                VALUES ('speed-migration', 'ERI_8000', 'duna')
                """)
            )
            conn.execute(
                sa.text("""
                INSERT INTO position (vessel_id, ts, sog_mps, source_kind)
                SELECT id, '2026-11-30 12:00:00+00', 10.00, 'ais' FROM vessel
                WHERE slug = 'speed-migration'
                """)
            )
        command.upgrade(config, "20261130_0035")
        with engine.begin() as conn:
            module.op = Operations(MigrationContext.configure(conn))
            module.upgrade()
            speeds = conn.execute(sa.text("SELECT sog_mps FROM position")).scalars().all()
            assert [float(speed) for speed in speeds] == [5.14]
    finally:
        engine.dispose()


def test_the_downgrade_refuses_to_undo_the_conversion(monkeypatch):
    """**A `csomó -> m/s` átváltás nem fordítható vissza** -> a downgrade megáll."""
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-speed-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261130_0034")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel (slug, vessel_type_code, operating_area)
                VALUES ('speed-migration', 'ERI_8000', 'duna')
                """)
            )
            conn.execute(
                sa.text("""
                INSERT INTO position (vessel_id, ts, sog_mps, source_kind)
                SELECT id, '2026-11-30 12:00:00+00', 10.00, 'ais' FROM vessel
                WHERE slug = 'speed-migration'
                """)
            )
        command.upgrade(config, "20261130_0035")
        with pytest.raises(Exception, match="cannot be converted back"):
            command.downgrade(config, "20261130_0034")
    finally:
        engine.dispose()
