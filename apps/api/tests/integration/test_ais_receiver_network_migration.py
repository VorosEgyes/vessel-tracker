"""Az AIS-node séma migrációja csak eldobható PostgreSQL-en."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def test_receiver_network_migration_preserves_data_and_restricts_access(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-receiver-network-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(root)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        command.upgrade(config, "20261231_0058")
        with engine.begin() as conn:
            conn.execute(
                sa.text("""
                    INSERT INTO ais_message_raw (received_at, raw_nmea, msg_hash)
                    VALUES ('2026-01-01 00:00:00+00', 'legacy', decode('01', 'hex'))
                """)
            )
        command.upgrade(config, "20261231_0059")
        with engine.begin() as conn:
            assert conn.scalar(
                sa.text("SELECT node_id IS NULL FROM ais_message_raw WHERE raw_nmea = 'legacy'")
            )
            site_id = conn.scalar(sa.text("SELECT id FROM ais_receiver_site WHERE code = 'bud01'"))
            assert site_id is not None
            contributor_id = conn.scalar(
                sa.text("INSERT INTO ais_contributor (code) VALUES ('volunteer') RETURNING id")
            )
            node_id = conn.scalar(
                sa.text("""
                    INSERT INTO ais_receiver_node (code, site_id, contributor_id)
                    VALUES ('node-1', :site_id, :contributor_id) RETURNING id
                """),
                {"site_id": site_id, "contributor_id": contributor_id},
            )
            assert conn.execute(
                sa.text("""
                    SELECT c.status, n.status
                    FROM ais_contributor c JOIN ais_receiver_node n ON n.contributor_id = c.id
                    WHERE n.id = :node_id
                """),
                {"node_id": node_id},
            ).one() == ("pending", "pending")
            conn.execute(
                sa.text("""
                    INSERT INTO ais_message_raw (received_at, raw_nmea, msg_hash, node_id)
                    VALUES ('2026-01-01 00:00:01+00', 'node', decode('02', 'hex'), :node_id)
                """),
                {"node_id": node_id},
            )
            for role in ("public_api", "anon", "admin_api", "editor", "etl", "admin"):
                for table in ("ais_contributor", "ais_receiver_node"):
                    assert not conn.scalar(
                        sa.text(
                            "SELECT has_table_privilege(:role, :table, "
                            "'SELECT, INSERT, UPDATE, DELETE')"
                        ),
                        {"role": role, "table": table},
                    )
                for sequence in ("ais_contributor_id_seq", "ais_receiver_node_id_seq"):
                    assert not conn.scalar(
                        sa.text(
                            "SELECT has_sequence_privilege(:role, :sequence, "
                            "'USAGE, SELECT, UPDATE')"
                        ),
                        {"role": role, "sequence": sequence},
                    )

        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM ais_receiver_node WHERE code = 'node-1'"))
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            conn.execute(
                sa.text("INSERT INTO ais_contributor (code, status) VALUES ('bad', 'unknown')")
            )
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM ais_contributor WHERE code = 'volunteer'"))
        with pytest.raises(sa.exc.DBAPIError, match="AIS node or contributor data exists"):
            command.downgrade(config, "20261231_0058")

        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM ais_message_raw WHERE raw_nmea = 'node'"))
            conn.execute(sa.text("DELETE FROM ais_receiver_node WHERE code = 'node-1'"))
            conn.execute(sa.text("DELETE FROM ais_contributor WHERE code = 'volunteer'"))
        command.downgrade(config, "20261231_0058")
        command.upgrade(config, "20261231_0059")
        with engine.connect() as conn:
            assert conn.scalar(
                sa.text("SELECT node_id IS NULL FROM ais_message_raw WHERE raw_nmea = 'legacy'")
            )
    finally:
        engine.dispose()
