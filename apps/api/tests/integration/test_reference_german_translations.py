"""A német referenciafordítások és a basin tartalmi szövegek (0056)."""

import importlib.util
import os
from pathlib import Path

import pytest
import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[4]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reference_report = _load(
    "report_reference_translations",
    ROOT / "scripts/ci/report_reference_translations.py",
)
content_report = _load(
    "report_content_translations",
    ROOT / "scripts/ci/report_content_translations.py",
)

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


def test_no_seeded_german_reference_translation_gaps() -> None:
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            gaps = [
                row
                for row in reference_report.translation_gaps(conn)
                if row["lang"] == "de"
                and row["kind"]
                in {"river_section", "basin", "cargo_type", "operator", "vessel_type", "waterway"}
            ]
            assert gaps == []
    finally:
        engine.dispose()


def test_basin_content_texts_are_published_and_reviewed() -> None:
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            gaps = content_report.translation_gaps(conn)
            basin_gaps = [row for row in gaps if str(row["key"]).startswith("basin.")]
            assert basin_gaps == []
            rows = conn.execute(
                sa.text("""
                    SELECT content_key, lang, text, status, reviewed_by IS NOT NULL
                      FROM content_text
                     WHERE content_key LIKE 'basin.%'
                     ORDER BY content_key, lang
                """)
            ).all()
            assert len(rows) == 12
            assert {row.status for row in rows} == {"published"}
            assert all(row[4] for row in rows)
    finally:
        engine.dispose()
