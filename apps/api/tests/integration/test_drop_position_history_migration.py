"""A `0036` downgrade a `0035`-ös `position` sémát állítja vissza (a 27. pont)."""

import tempfile
from pathlib import Path

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[4]
RELATIONS = ("position", "position_p20261101", "position_default", "vessel_last_position")


def _columns(conn, relation: str):
    return [
        tuple(row)
        for row in conn.execute(
            sa.text(
                """
                SELECT a.attnum, a.attname, format_type(a.atttypid, a.atttypmod),
                       a.attnotnull, pg_get_expr(d.adbin, d.adrelid)
                  FROM pg_attribute a
                  LEFT JOIN pg_attrdef d
                         ON d.adrelid = a.attrelid AND d.adnum = a.attnum
                 WHERE a.attrelid = CAST(:relation AS regclass)
                   AND a.attnum > 0
                   AND NOT a.attisdropped
                 ORDER BY a.attnum
                """
            ),
            {"relation": f"public.{relation}"},
        )
    ]


def _constraints(conn, relation: str):
    return [
        tuple(row)
        for row in conn.execute(
            sa.text(
                """
                SELECT conname, contype, pg_get_constraintdef(oid, true)
                  FROM pg_constraint
                 WHERE conrelid = CAST(:relation AS regclass)
                 ORDER BY conname
                """
            ),
            {"relation": f"public.{relation}"},
        )
    ]


def _indexes(conn, relation: str):
    return [
        tuple(row)
        for row in conn.execute(
            sa.text(
                """
                SELECT indexname, indexdef
                  FROM pg_indexes
                 WHERE schemaname = 'public' AND tablename = :relation
                 ORDER BY indexname
                """
            ),
            {"relation": relation},
        )
    ]


def _grants(conn, relation: str):
    return [
        tuple(row)
        for row in conn.execute(
            sa.text(
                """
                SELECT grantee, privilege_type
                  FROM information_schema.role_table_grants
                 WHERE table_schema = 'public'
                   AND table_name = :relation
                   AND grantee <> 'postgres'
                 ORDER BY grantee, privilege_type
                """
            ),
            {"relation": relation},
        )
    ]


def _columns_comments(conn, relation: str):
    return [
        tuple(row)
        for row in conn.execute(
            sa.text(
                """
                SELECT a.attname, col_description(c.oid, a.attnum)
                  FROM pg_class c
                  JOIN pg_attribute a
                    ON a.attrelid = c.oid
                   AND a.attnum > 0
                   AND NOT a.attisdropped
                 WHERE c.oid = CAST(:relation AS regclass)
                   AND col_description(c.oid, a.attnum) IS NOT NULL
                 ORDER BY a.attname
                """
            ),
            {"relation": f"public.{relation}"},
        )
    ]


def _snapshot(conn):
    partitions = [
        tuple(row)
        for row in conn.execute(
            sa.text(
                """
                SELECT c.relname, pg_get_expr(c.relpartbound, c.oid)
                  FROM pg_inherits i
                  JOIN pg_class c ON c.oid = i.inhrelid
                 WHERE i.inhparent = 'public.position'::regclass
                 ORDER BY c.relname
                """
            )
        )
    ]
    return {
        "partitions": partitions,
        "relations": {
            relation: {
                "columns": _columns(conn, relation),
                "constraints": _constraints(conn, relation),
                "indexes": _indexes(conn, relation),
                "grants": _grants(conn, relation),
                "comments": _columns_comments(conn, relation),
            }
            for relation in RELATIONS
        },
        "viewdef": conn.scalar(
            sa.text("SELECT pg_get_viewdef('public.vessel_last_position'::regclass, true)")
        ),
    }


def test_the_downgrade_restores_the_0035_position_schema(monkeypatch) -> None:
    server = pgserver.get_server(
        tempfile.mkdtemp(prefix="vt-position-migration-"), cleanup_mode="delete"
    )
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.chdir(ROOT)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("path_separator", "os")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        command.upgrade(config, "20261130_0035")
        with engine.connect() as conn:
            before = _snapshot(conn)

        command.upgrade(config, "20261205_0036")
        with engine.connect() as conn:
            assert not conn.scalar(sa.text("SELECT to_regclass('public.position') IS NOT NULL"))
            view_columns = [
                row.attname
                for row in conn.execute(
                    sa.text(
                        """
                        SELECT a.attname
                          FROM pg_attribute a
                         WHERE a.attrelid = 'public.vessel_last_position'::regclass
                           AND a.attnum > 0
                           AND NOT a.attisdropped
                         ORDER BY a.attnum
                        """
                    )
                )
            ]
            assert "lat_e7" in view_columns
            assert "source_kind" in view_columns

        command.downgrade(config, "20261130_0035")
        with engine.connect() as conn:
            after = _snapshot(conn)
            assert after == before

        # **a visszaállított tábla particionált és a CHECK-ek élnek**
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    """
                    INSERT INTO vessel (slug, vessel_type_code, operating_area)
                    VALUES ('position-downgrade', 'ERI_8000', 'duna')
                    """
                )
            )
            vessel_id = conn.scalar(
                sa.text("SELECT id FROM vessel WHERE slug = 'position-downgrade'")
            )
            conn.execute(
                sa.text(
                    """
                    INSERT INTO position (vessel_id, ts, sog_mps, nav_status, source_kind)
                    VALUES (:vessel_id, '2026-11-15 12:00:00+00', 1.50,
                            'under way using engine', 'ais')
                    """
                ),
                {"vessel_id": vessel_id},
            )
            conn.execute(
                sa.text(
                    """
                    INSERT INTO position (vessel_id, ts, sog_mps)
                    VALUES (:vessel_id, '2026-11-15 13:00:00+00', 2.00)
                    """
                ),
                {"vessel_id": vessel_id},
            )
            partition = conn.scalar(
                sa.text(
                    """
                    SELECT tableoid::regclass::text
                      FROM position
                     WHERE vessel_id = :vessel_id AND ts = '2026-11-15 12:00:00+00'
                    """
                ),
                {"vessel_id": vessel_id},
            )
            assert partition == "position_p20261101"
            latest = conn.execute(
                sa.text(
                    """
                    SELECT ts, sog_mps, source_kind
                      FROM vessel_last_position
                     WHERE vessel_id = :vessel_id
                    """
                ),
                {"vessel_id": vessel_id},
            ).one()
            assert tuple(latest)[1:] == (2.00, "ais")

        with engine.begin() as conn, pytest.raises(sa.exc.IntegrityError):
            conn.execute(
                sa.text(
                    """
                        INSERT INTO position (vessel_id, ts, sog_mps)
                        VALUES (:vessel_id, '2026-11-16 12:00:00+00', 61.00)
                        """
                ),
                {"vessel_id": vessel_id},
            )
        with engine.begin() as conn, pytest.raises(sa.exc.IntegrityError):
            conn.execute(
                sa.text(
                    """
                        INSERT INTO position (vessel_id, ts, nav_status)
                        VALUES (:vessel_id, '2026-11-16 12:00:00+00', 'bogus')
                        """
                ),
                {"vessel_id": vessel_id},
            )
        with engine.connect() as conn:
            editor_has_rights = conn.scalar(
                sa.text(
                    """
                    SELECT bool_or(
                        has_table_privilege('editor', 'public.' || relation,
                                            'SELECT, INSERT, UPDATE, DELETE'))
                      FROM unnest(ARRAY[
                        'position', 'position_p20261101', 'position_default',
                        'vessel_last_position'
                      ]) AS relation
                    """
                )
            )
            assert editor_has_rights is False
            assert conn.scalar(
                sa.text("SELECT has_table_privilege('etl', 'public.position', 'INSERT, UPDATE')")
            )
            assert conn.scalar(
                sa.text("SELECT has_table_privilege('api_client', 'public.position', 'SELECT')")
            )
    finally:
        engine.dispose()
