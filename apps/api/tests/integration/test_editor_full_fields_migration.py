"""A szerkesztoi adatlap minden mezoje (a 0044) migracio felfele es lefele.

**A `vt_vessel_editor` uj jogai** -> **a statusz, a hajotipus, a
terulet, a zaszlo es az azonositok** -> **a szerkesztoi PATCH nem 503**.
**Az `origin` CHECK** -> **az 'editorial' azonosito-origint is engedi**;
a downgrade visszaallitja a regi szukseget.
"""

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


def _privilege(conn, table: str, column: str, privilege: str) -> bool:
    return bool(
        conn.scalar(
            sa.text("SELECT has_column_privilege('vt_vessel_editor', :table, :column, :privilege)"),
            {"table": table, "column": column, "privilege": privilege},
        )
    )


def test_the_editor_role_gets_the_full_data_sheet_privileges(monkeypatch):
    config, url = _migrated_server(monkeypatch, "vt-editor-fields-")
    command.upgrade(config, "20261224_0044")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            vessel_id = conn.scalar(
                sa.text(
                    "INSERT INTO vessel (slug, vessel_type_code) "
                    "VALUES ('editor-fields', (SELECT code FROM vessel_type LIMIT 1)) "
                    "RETURNING id"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO vessel_identifier "
                    "  (vessel_id, identifier_type, value, is_primary, origin) "
                    "VALUES (:id, 'mmsi', '243000555', true, 'editorial')"
                ),
                {"id": vessel_id},
            )
            assert _privilege(conn, "vessel", "status", "UPDATE")
            assert _privilege(conn, "vessel", "vessel_type_code", "UPDATE")
            assert _privilege(conn, "vessel", "operating_area", "UPDATE")
            assert _privilege(conn, "vessel", "flag_country_code", "UPDATE")
            assert _privilege(conn, "vessel", "callsign", "SELECT")
            assert _privilege(conn, "vessel_identifier", "value", "INSERT")
            assert _privilege(conn, "vessel_identifier", "valid_to", "UPDATE")
            assert _privilege(conn, "vessel_identifier", "origin", "SELECT")
            assert _privilege(conn, "vessel_type", "code", "SELECT")
            assert _privilege(conn, "country", "code", "SELECT")
            assert (
                conn.scalar(sa.text("SELECT mmsi FROM vessel WHERE id = :id"), {"id": vessel_id})
                == 243000555
            )
    finally:
        engine.dispose()


def test_the_downgrade_restores_the_identifier_origin_and_revokes_the_new_rights(
    monkeypatch,
):
    config, url = _migrated_server(monkeypatch, "vt-editor-fields-")
    command.upgrade(config, "20261224_0044")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as conn:
            vessel_id = conn.scalar(
                sa.text(
                    "INSERT INTO vessel (slug, vessel_type_code) "
                    "VALUES ('editor-fields', (SELECT code FROM vessel_type LIMIT 1)) "
                    "RETURNING id"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO vessel_identifier "
                    "  (vessel_id, identifier_type, value, is_primary, origin) "
                    "VALUES (:id, 'callsign', 'EDIT1', false, 'editorial')"
                ),
                {"id": vessel_id},
            )
        command.downgrade(config, "20261220_0043")
        with engine.connect() as conn:
            origin = conn.scalar(
                sa.text("SELECT origin FROM vessel_identifier WHERE vessel_id = :id"),
                {"id": vessel_id},
            )
            assert origin == "official"
            assert not _privilege(conn, "vessel", "status", "UPDATE")
            assert not _privilege(conn, "vessel_identifier", "value", "INSERT")
            assert not _privilege(conn, "country", "code", "SELECT")
            # **Az `operator_id` a korabbi migracio joga marad.**
            assert _privilege(conn, "vessel", "operator_id", "UPDATE")
        with pytest.raises(sa.exc.DBAPIError), engine.begin() as conn:
            conn.execute(
                sa.text("UPDATE vessel_identifier SET origin = 'editorial' WHERE vessel_id = :id"),
                {"id": vessel_id},
            )
    finally:
        engine.dispose()
