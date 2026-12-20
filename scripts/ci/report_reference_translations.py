#!/usr/bin/env python3
"""Report missing R1 catalogue and reference names without disclosing their text."""

import json
import os
import sys

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from duna.config import Settings
from duna.domain.text import NAME_WHITESPACE


def translation_gaps(conn: Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        sa.text("""
            WITH languages(lang) AS (VALUES ('hu'), ('de'), ('en')),
            names AS (
                SELECT 'vessel_type' AS kind, v.code, l.lang, t.lang IS NULL AS missing,
                       t.name
                FROM vessel_type v CROSS JOIN languages l
                LEFT JOIN vessel_type_i18n t ON t.vessel_type_code = v.code AND t.lang = l.lang
                UNION ALL
                SELECT 'vessel_category', c.code, l.lang, t.lang IS NULL, t.name
                FROM vessel_category c CROSS JOIN languages l
                LEFT JOIN vessel_category_i18n t
                  ON t.category_code = c.code AND t.lang = l.lang
                UNION ALL
                SELECT 'port', p.code, l.lang, t.lang IS NULL, t.name
                FROM port p CROSS JOIN languages l
                LEFT JOIN port_i18n t ON t.port_id = p.id AND t.lang = l.lang
                UNION ALL
                SELECT 'lock', k.code, l.lang, t.lang IS NULL, t.name
                FROM lock k CROSS JOIN languages l
                LEFT JOIN lock_i18n t ON t.lock_id = k.id AND t.lang = l.lang
                UNION ALL
                SELECT 'operator', o.id::text, l.lang, t.lang IS NULL, t.display_name
                FROM operator o CROSS JOIN languages l
                LEFT JOIN operator_i18n t ON t.operator_id = o.id AND t.lang = l.lang
                UNION ALL
                SELECT 'vessel', v.id::text, l.lang, t.lang IS NULL, t.name
                FROM vessel v CROSS JOIN languages l
                LEFT JOIN vessel_i18n t ON t.vessel_id = v.id AND t.lang = l.lang
                UNION ALL
                SELECT 'waterway', w.code, l.lang, t.lang IS NULL, t.name
                FROM waterway w CROSS JOIN languages l
                LEFT JOIN waterway_i18n t ON t.waterway_id = w.id AND t.lang = l.lang
                UNION ALL
                SELECT 'river_section', s.code, l.lang, t.lang IS NULL, t.name
                FROM river_section s CROSS JOIN languages l
                LEFT JOIN river_section_i18n t
                  ON t.river_section_id = s.id AND t.lang = l.lang
                UNION ALL
                SELECT 'basin', b.code, l.lang, t.lang IS NULL, t.name
                FROM basin b CROSS JOIN languages l
                LEFT JOIN basin_i18n t ON t.basin_id = b.id AND t.lang = l.lang
                UNION ALL
                SELECT 'cargo_type', c.code, l.lang, t.lang IS NULL, t.name
                FROM cargo_type c CROSS JOIN languages l
                LEFT JOIN cargo_type_i18n t
                  ON t.cargo_type_code = c.code AND t.lang = l.lang
            )
            SELECT kind, code, lang, CASE WHEN missing THEN 'missing' ELSE 'empty' END AS issue
            FROM names
            WHERE missing OR name IS NULL OR btrim(name, :space) = ''
            ORDER BY kind, code, lang
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    return [dict(row) for row in rows]


def main() -> int:
    if not os.environ.get("DATABASE_URL"):
        print("DATABASE_URL is required for the reference translation report", file=sys.stderr)
        return 1
    engine = sa.create_engine(Settings().sync_database_url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn, conn.begin():
            conn.execute(sa.text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            print(json.dumps(translation_gaps(conn), ensure_ascii=False, indent=2))
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
