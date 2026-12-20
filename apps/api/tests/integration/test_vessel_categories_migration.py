"""A megjelenítési hajókategóriák migrációja (a 0043) felfelé és lefelé."""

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


def test_the_categories_and_type_mapping_are_seeded(monkeypatch):
    """**A 13 kategória és a 93 típus-hozzárendelés** ->
    **minden típusnak van kategóriája**, **a német nevek és a javított
    magyar SOLAS nevek is a helyükön vannak** -> **a szerkesztői
    felülírás a hajó során tárolódik**."""
    config, url = _migrated_server(monkeypatch, "vt-vessel-categories-")
    command.upgrade(config, "20261220_0043")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            categories = conn.execute(sa.text("SELECT count(*) FROM vessel_category")).scalar()
            category_names = conn.execute(
                sa.text("SELECT count(*) FROM vessel_category_i18n WHERE lang = 'de'")
            ).scalar()
            without_category = conn.execute(
                sa.text("SELECT count(*) FROM vessel_type WHERE category_code IS NULL")
            ).scalar()
            german_names = conn.execute(
                sa.text("SELECT count(*) FROM vessel_type_i18n WHERE lang = 'de'")
            ).scalar()
            cruise = conn.execute(
                sa.text(
                    "SELECT name FROM vessel_type_i18n "
                    "WHERE vessel_type_code = 'ERI_8443' AND lang = 'de'"
                )
            ).scalar()
            towing = conn.execute(
                sa.text(
                    "SELECT name FROM vessel_type_i18n "
                    "WHERE vessel_type_code = 'SOLAS_31' AND lang = 'hu'"
                )
            ).scalar()
        assert categories == 13
        assert category_names == 13
        assert without_category == 0
        assert german_names >= 93
        assert cruise == "Flusskreuzfahrtschiff"
        assert towing == "vontatás"
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, category_code)
                    VALUES ('category-override', 'ERI_8000', 'duna', 'cruise_ship')
                """)
            )
            override = conn.execute(
                sa.text("SELECT category_code FROM vessel WHERE slug = 'category-override'")
            ).scalar()
            type_category = conn.execute(
                sa.text("SELECT category_code FROM vessel_type WHERE code = 'ERI_8000'")
            ).scalar()
        assert override == "cruise_ship"
        assert type_category == "unknown"
    finally:
        engine.dispose()


def test_the_category_downgrade_restores_the_previous_schema_and_names(monkeypatch):
    """**A 0043 downgrade** -> **a kategóriatáblák és a két oszlop
    megszűnik**, **a német sorok törlődnek**, **a régi magyar SOLAS
    nevek visszaállnak** -> **a hajó sora érintetlen**."""
    config, url = _migrated_server(monkeypatch, "vt-vessel-categories-")
    command.upgrade(config, "20261220_0043")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO vessel (slug, vessel_type_code, operating_area, category_code)
                    VALUES ('category-override', 'ERI_8000', 'duna', 'cruise_ship')
                """)
            )
        command.downgrade(config, "20261219_0042")
        with engine.connect() as conn:
            tables = conn.execute(
                sa.text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_name IN ('vessel_category', 'vessel_category_i18n')"
                )
            ).scalar()
            vessel_column = conn.execute(
                sa.text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_name = 'vessel' AND column_name = 'category_code'"
                )
            ).scalar()
            type_column = conn.execute(
                sa.text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_name = 'vessel_type' AND column_name = 'category_code'"
                )
            ).scalar()
            german_names = conn.execute(
                sa.text("SELECT count(*) FROM vessel_type_i18n WHERE lang = 'de'")
            ).scalar()
            old_name = conn.execute(
                sa.text(
                    "SELECT name FROM vessel_type_i18n "
                    "WHERE vessel_type_code = 'SOLAS_31' AND lang = 'hu'"
                )
            ).scalar()
            vessels = conn.execute(sa.text("SELECT count(*) FROM vessel")).scalar()
        assert tables == 0
        assert vessel_column == 0
        assert type_column == 0
        assert german_names == 0
        assert old_name == "halászhajó (túzhalog)"
        assert vessels == 1
    finally:
        engine.dispose()
