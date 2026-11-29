#!/usr/bin/env python3
"""Report missing vessel type, port and lock names for the R1 languages."""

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
                SELECT 'port', p.code, l.lang, t.lang IS NULL, t.name
                FROM port p CROSS JOIN languages l
                LEFT JOIN port_i18n t ON t.port_id = p.id AND t.lang = l.lang
                UNION ALL
                SELECT 'lock', k.code, l.lang, t.lang IS NULL, t.name
                FROM lock k CROSS JOIN languages l
                LEFT JOIN lock_i18n t ON t.lock_id = k.id AND t.lang = l.lang
            )
            SELECT kind, code, lang, CASE WHEN missing THEN 'missing' ELSE 'empty' END AS issue
            FROM names
            WHERE missing OR btrim(name, :space) = ''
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
