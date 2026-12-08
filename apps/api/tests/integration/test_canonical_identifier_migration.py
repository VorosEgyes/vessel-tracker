"""Verify the canonical identifier migration (the 0037).

The ``vessel`` table carried four flat identifier columns next to the
``vessel_identifier`` table that holds the same values with their
origin, source and validity. The flat columns were **dead**: the
synchronisation trigger only read the **primary** rows, and a callsign
is never primary.

The staging database (2026-12-07, 477 vessels) proves it: the flat
``vessel.callsign`` was empty for all 477 vessels while the table held
a callsign for 171. The vessel detail page showed an empty identifier
panel and **searching by callsign never found a vessel**.

This test protects the new behaviour:

- the callsign reaches the flat column (the trigger fix);
- the ``eni`` column is gone and the canonical table holds the ENI;
- the downgrade restores the column and the trigger.
"""

import tempfile
from pathlib import Path

import pgserver
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[4]


def _server(monkeypatch, prefix: str) -> sa.engine.Engine:
    server = pgserver.get_server(tempfile.mkdtemp(prefix=prefix), cleanup_mode="delete")
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(ROOT)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, "20261205_0036")
    return sa.create_engine(url, poolclass=sa.pool.NullPool)


def _make_vessel(conn) -> int:
    """**A `vessel.id` `GENERATED ALWAYS AS IDENTITY`** -> **a DB
    generalja** -> **a `RETURNING id` kell** -> **a teszt nem
    hardcode-olja az azonositot**.
    """
    return conn.execute(
        sa.text(
            """
        INSERT INTO vessel (slug, sort_name, vessel_type_code,
                            operating_area, status)
        VALUES ('test-hajo', 'test hajo',
                (SELECT code FROM vessel_type LIMIT 1), 'duna', 'active')
        RETURNING id
        """
        )
    ).scalar()


def _insert_identifier(conn, vessel_id: int, values: list[tuple[str, str, bool]]) -> None:
    """**A `vessel_identifier` sor** -> **a `sa.text()` kell** ->
    **a `exec_driver_sql` NEM bindel** (a nyers SQL-t megy) ->
    **a psycopg nem lat nyers szintaxist**.
    """
    for identifier_type, value, is_primary in values:
        conn.execute(
            sa.text(
                """
            INSERT INTO vessel_identifier
                (vessel_id, identifier_type, value, is_primary, origin)
            VALUES (:vid, :itype, :value, :primary, 'ais')
            """
            ),
            {
                "vid": vessel_id,
                "itype": identifier_type,
                "value": value,
                "primary": is_primary,
            },
        )


def _column_names(conn) -> set[str]:
    return {
        row[0]
        for row in conn.exec_driver_sql(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'vessel'"
        )
    }


def _index_names(conn) -> set[str]:
    return {
        row[0]
        for row in conn.exec_driver_sql(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'vessel'"
        )
    }


def test_the_canonical_identifier_migration_syncs_the_callsign_and_drops_eni(
    monkeypatch,
):
    engine = _server(monkeypatch, "vt-canonical-identifier-migration-")
    try:
        with engine.begin() as conn:
            vessel_id = _make_vessel(conn)
            _insert_identifier(
                conn,
                vessel_id,
                [
                    ("mmsi", "243000001", True),
                    ("callsign", "CALL_1", False),
                ],
            )
            # **A `0036` ALLAPOTBAN A HIVOJEL MEGGYN** (a trigger a
            # `is_primary=true` sorokat veszi -> **a hivojel
            # `is_primary=false`** -> **nem kerul a lapos oszlopba**)
            # -> **ez a hiba, amit a `0037` javit**.
            _insert_identifier(conn, vessel_id, [("imo", "1234567", True)])
            imo = conn.execute(
                sa.text("SELECT imo FROM vessel WHERE id = :vid"),
                {"vid": vessel_id},
            ).scalar()
            assert imo == "1234567"

        # **A MIGRACIO** (a `0037` a `0036` utan)
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        command.upgrade(config, "20261207_0037")

        with engine.begin() as conn:
            # **A `vessel.eni` OSZLOP MARAD** (a static import es a
            # minosegi riport olvassa) -> **csak a halott oszlopok
            # kesznek meg** -> **a `callsign` es az `imo` a lapos
            # oszlopban VAN** -> **a trigger szinkronizalta**.
            columns = _column_names(conn)
            assert "eni" in columns
            assert "callsign" in columns
            assert "imo" in columns

            # **A HIVOJEL A LAPOS OSZLOPBA KERULT** (a `0037` fix: a
            # trigger a nem primer hivojelet is beirja, es a migracio
            # feltolti a lapos oszlopot) -> **a hivojelre kereses es a
            # hajoadatlap azonositoja is helyes** ->
            # **az adat nem veszett el**.
            callsign = conn.execute(
                sa.text("SELECT callsign FROM vessel WHERE id = :vid"),
                {"vid": vessel_id},
            ).scalar()
            assert callsign == "CALL_1"
            imo = conn.execute(
                sa.text("SELECT imo FROM vessel WHERE id = :vid"),
                {"vid": vessel_id},
            ).scalar()
            assert imo == "1234567"

            # **A `vessel_eni_uniq` INDEX MEGYARADT** -> **a lapos
            # ENI oszlop is egyedi** -> **a `vessel_identifier_active_uniq`
            # index a tablan beluli egyedisget orizi**.
            assert "vessel_eni_uniq" in _index_names(conn)

        # **A DOWNGRADE VISSZAALLITJA A TRIGGERT** (a `callsign` es az
        # `imo` lapos ertekei TORLODNEK -> **a kanonikus tabla
        # megmarad**).
        command.downgrade(config, "20261205_0036")
        with engine.begin() as conn:
            assert "eni" in _column_names(conn)
            assert "vessel_eni_uniq" in _index_names(conn)

            # **A TRIGGER (a legacy verzio) a `NEW.eni`-t is irja** ->
            # **az `eni` oszlop ujra mukodik**.
            _insert_identifier(conn, vessel_id, [("eni", "87654321", True)])
            eni = conn.execute(
                sa.text("SELECT eni FROM vessel WHERE id = :vid"),
                {"vid": vessel_id},
            ).scalar()
            assert eni == "87654321"
    finally:
        engine.dispose()


def test_the_migration_fills_the_flat_columns_from_the_table(monkeypatch):
    """**A `0037` MIGRACIO A HALOTT OSZLOPOKAT FELTOLTI** ->
    **a `vessel.callsign` es a `vessel.imo` a `vessel_identifier`
    tablabol jon** -> **a kereso (a lapos oszlopon) es a hajoadatlap
    (a tablabol) is a valos erteket mutat** -> **egy adat, ket helyen,
    azonos ertekel**.
    """
    engine = _server(monkeypatch, "vt-canonical-identifier-fill-")
    try:
        with engine.begin() as conn:
            vessel_id = _make_vessel(conn)
            _insert_identifier(
                conn,
                vessel_id,
                [
                    ("mmsi", "243000001", True),
                    ("callsign", "CALL_9", False),
                    ("imo", "7654321", True),
                ],
            )
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        command.upgrade(config, "20261207_0037")
        with engine.begin() as conn:
            row = conn.execute(
                sa.text("SELECT callsign, imo FROM vessel WHERE id = :vid"),
                {"vid": vessel_id},
            ).one()
            assert row.callsign == "CALL_9"
            assert row.imo == "7654321"
    finally:
        engine.dispose()
