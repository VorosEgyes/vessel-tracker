#!/usr/bin/env python3
"""Report translation gaps and newer source timestamps without exposing text."""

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
            SELECT k.key, k.domain, k.source_lang, k.is_placeholder, l.code AS lang,
                   COALESCE(t.status, 'missing') AS status,
                   (t.reviewed_by IS NOT NULL) AS has_reviewer,
                   CASE WHEN t.content_key IS NULL THEN NULL
                        ELSE btrim(t.text, :space) = '' END AS is_empty,
                   CASE WHEN l.code = k.source_lang OR t.content_key IS NULL
                                  OR source.content_key IS NULL THEN NULL
                        ELSE source.updated_at > t.updated_at END AS source_newer
            FROM content_key AS k
            CROSS JOIN language AS l
            LEFT JOIN content_text AS t ON t.content_key = k.key AND t.lang = l.code
            LEFT JOIN content_text AS source
                ON source.content_key = k.key AND source.lang = k.source_lang
            WHERE k.is_placeholder
               OR t.status IS DISTINCT FROM 'published'
               OR t.reviewed_by IS NULL
               OR btrim(t.text, :space) = ''
               OR (l.code <> k.source_lang AND source.updated_at > t.updated_at)
            ORDER BY k.key, l.code
        """),
        {"space": NAME_WHITESPACE},
    ).mappings()
    return [dict(row) for row in rows]


def main() -> int:
    if not os.environ.get("DATABASE_URL"):
        print("DATABASE_URL is required for the translation report", file=sys.stderr)
        return 1
    engine = sa.create_engine(Settings().sync_database_url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            print(json.dumps(translation_gaps(conn), ensure_ascii=False, indent=2))
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
