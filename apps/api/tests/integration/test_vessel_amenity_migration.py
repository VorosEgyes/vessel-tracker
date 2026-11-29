"""Verify the amenity migration on a disposable PostgreSQL database."""

import tempfile
from pathlib import Path

import pgserver
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_amenity_migration_preserves_existing_vessels_and_reverses(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-amenity-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261128_0012")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code)
                VALUES ('amenity-migration-test', (SELECT code FROM vessel_type LIMIT 1),
                        'balaton', (SELECT code FROM country LIMIT 1))
            """)
            )
        command.upgrade(config, "20261129_0013")
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("""
                SELECT has_enclosed_deck, has_toilet FROM vessel
                WHERE slug = 'amenity-migration-test'
            """)
            ).one() == (None, None)
            conn.execute(
                sa.text("""
                UPDATE vessel SET has_enclosed_deck = true, has_toilet = false
                WHERE slug = 'amenity-migration-test'
            """)
            )
        command.downgrade(config, "20261128_0012")
        command.upgrade(config, "20261129_0013")
        with engine.connect() as conn:
            assert conn.execute(
                sa.text("""
                SELECT has_enclosed_deck, has_toilet FROM vessel
                WHERE slug = 'amenity-migration-test'
            """)
            ).one() == (None, None)
    finally:
        engine.dispose()


def test_restaurant_migration_preserves_existing_amenities_and_reverses(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-restaurant-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261129_0013")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code,
                                    has_toilet)
                VALUES ('restaurant-migration-test', (SELECT code FROM vessel_type LIMIT 1),
                        'balaton', (SELECT code FROM country LIMIT 1), false)
            """)
            )
        command.upgrade(config, "20261129_0014")
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("""
                SELECT has_toilet, has_restaurant FROM vessel
                WHERE slug = 'restaurant-migration-test'
            """)
            ).one() == (False, None)
            conn.execute(
                sa.text("""
                UPDATE vessel SET has_restaurant = true
                WHERE slug = 'restaurant-migration-test'
            """)
            )
        command.downgrade(config, "20261129_0013")
        command.upgrade(config, "20261129_0014")
        with engine.connect() as conn:
            assert conn.execute(
                sa.text("""
                SELECT has_toilet, has_restaurant FROM vessel
                WHERE slug = 'restaurant-migration-test'
            """)
            ).one() == (False, None)
    finally:
        engine.dispose()


def test_accessibility_migration_preserves_existing_amenities_and_reverses(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-accessibility-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261129_0017")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                INSERT INTO vessel (slug, vessel_type_code, operating_area, flag_country_code,
                                    has_restaurant)
                VALUES ('accessibility-migration-test', (SELECT code FROM vessel_type LIMIT 1),
                        'balaton', (SELECT code FROM country LIMIT 1), false)
            """)
            )
        command.upgrade(config, "20261129_0018")
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("""
                SELECT has_restaurant, has_reported_accessibility FROM vessel
                WHERE slug = 'accessibility-migration-test'
            """)
            ).one() == (False, None)
            conn.execute(
                sa.text("""
                UPDATE vessel SET has_reported_accessibility = true
                WHERE slug = 'accessibility-migration-test'
            """)
            )
        command.downgrade(config, "20261129_0017")
        command.upgrade(config, "20261129_0018")
        with engine.connect() as conn:
            assert conn.execute(
                sa.text("""
                SELECT has_restaurant, has_reported_accessibility FROM vessel
                WHERE slug = 'accessibility-migration-test'
            """)
            ).one() == (False, None)
    finally:
        engine.dispose()
