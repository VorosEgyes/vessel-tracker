"""A referencia-forditasok javitasa (a 0046) migracio felfele es lefele.

**Az angol es nemet tartalom helyesirasi es terminologiai javitasa** ->
**az upgrade utan a javitott ertekek allnak** -> **a downgrade a regi
ertekeket allitja vissza** -> **az ujrafuttatas nem ir felul kesobbi
szerkesztest** -> **az `operator` audit-trigger vissza van kapcsolva**.
"""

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


def test_reference_translation_fixes_upgrade_and_downgrade(monkeypatch):
    config, url = _migrated_server(monkeypatch, "vt-ref-translations-")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        command.upgrade(config, "20261226_0046")
        with engine.begin() as conn:
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8210' AND lang = 'en'"
                    )
                )
                == "pusher pushing one cargo barge"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8430' AND lang = 'en'"
                    )
                )
                == "pusher pushing one barge"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8443' AND lang = 'en'"
                    )
                )
                == "river cruise ship"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'SOLAS_55' AND lang = 'en'"
                    )
                )
                == "law enforcement vessel"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8445' AND lang = 'de'"
                    )
                )
                == "schnelles Tagesausflugsschiff"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'SOLAS_55' AND lang = 'de'"
                    )
                )
                == "Strafverfolgungsboot"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM cargo_type_i18n "
                        "WHERE cargo_type_code = 'GENERAL' AND lang = 'en'"
                    )
                )
                == "general cargo"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM cargo_type_i18n "
                        "WHERE cargo_type_code = 'BULK' AND lang = 'hu'"
                    )
                )
                == "Száraz teher"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT bi.name FROM basin_i18n AS bi JOIN basin AS b ON b.id = bi.basin_id "
                        "WHERE b.code = 'DUNA-UPPER' AND bi.lang = 'hu'"
                    )
                )
                == "Felső-Duna"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT wi.description FROM waterway_i18n AS wi "
                        "JOIN waterway AS w ON w.id = wi.waterway_id "
                        "WHERE w.code = 'BALATON' AND wi.lang = 'hu'"
                    )
                )
                == "A Balaton tó"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_category_i18n "
                        "WHERE category_code = 'unknown' AND lang = 'de'"
                    )
                )
                == "Unbekannt oder Sonstiges"
            )
            assert (
                conn.scalar(sa.text("SELECT legal_name FROM operator WHERE id = 4"))
                == "Balatoni Hajózási Zártkörűen Működő Részvénytársaság"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT display_name FROM operator_i18n "
                        "WHERE operator_id = 5 AND lang = 'hu'"
                    )
                )
                == "Hajózási Szolgáltatók"
            )
            assert (
                conn.scalar(
                    sa.text("SELECT tgenabled FROM pg_trigger WHERE tgname = 'trg_operator_audit'")
                )
                == "O"
            )
        # **Az ujrafuttatott upgrade nem ir felul kesobbi szerkesztest**
        # -> **a stamp a 0046 utan allitja a verziot** -> **az upgrade
        # csak a 0046-ot futtatja ujra**.
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE vessel_type_i18n SET name = 'sajat nev' "
                    "WHERE vessel_type_code = 'ERI_8210' AND lang = 'en'"
                )
            )
        command.stamp(config, "20261225_0045")
        command.upgrade(config, "20261226_0046")
        with engine.begin() as conn:
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8210' AND lang = 'en'"
                    )
                )
                == "sajat nev"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8220' AND lang = 'en'"
                    )
                )
                == "pusher pushing two cargo barges"
            )
        command.downgrade(config, "20261225_0045")
        with engine.begin() as conn:
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8220' AND lang = 'en'"
                    )
                )
                == "pusher towing two cargo barges"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT name FROM vessel_type_i18n "
                        "WHERE vessel_type_code = 'ERI_8443' AND lang = 'en'"
                    )
                )
                == "cruise ship"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT bi.name FROM basin_i18n AS bi JOIN basin AS b ON b.id = bi.basin_id "
                        "WHERE b.code = 'DUNA-UPPER' AND bi.lang = 'hu'"
                    )
                )
                == "Dunakulcs"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT wi.description FROM waterway_i18n AS wi "
                        "JOIN waterway AS w ON w.id = wi.waterway_id "
                        "WHERE w.code = 'BALATON' AND wi.lang = 'hu'"
                    )
                )
                == "A Balaton to"
            )
            assert (
                conn.scalar(sa.text("SELECT legal_name FROM operator WHERE id = 4"))
                == "Balatoni Hahozati Zartkoruen"
            )
            assert (
                conn.scalar(
                    sa.text(
                        "SELECT display_name FROM operator_i18n "
                        "WHERE operator_id = 5 AND lang = 'hu'"
                    )
                )
                == "Hajozasi Szolgaltatok"
            )
    finally:
        engine.dispose()
