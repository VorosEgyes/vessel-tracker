"""A build-katalógus seed script idempotens (a workflow újrafuttathatja)."""

import importlib.util
import os
import pathlib
import sys
from collections.abc import Iterator
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)

SCRIPT = pathlib.Path(__file__).resolve().parents[4] / "scripts/ci/seed_build_catalogue.py"
spec = importlib.util.spec_from_file_location("seed_build_catalogue", SCRIPT)
assert spec is not None and spec.loader is not None
seeder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seeder)


@pytest.fixture
def db() -> Iterator[Connection]:
    engine = sa.create_engine(
        os.environ["DATABASE_URL"]
        .replace("postgresql+asyncpg://", "postgresql+psycopg://")
        .replace("postgresql://", "postgresql+psycopg://"),
        poolclass=sa.pool.NullPool,
    )
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()
    engine.dispose()


def test_the_build_catalogue_seed_is_idempotent(
    db: Connection, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**A seed kétszer futtatva** -> **egy operator, egy hajó, három
    fordítás és három azonosító** -> **a workflow újrafuttathatja**."""
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *_args, **_kwargs: SimpleNamespace(
            begin=lambda: nullcontext(db), dispose=lambda: None
        ),
    )
    url_file = tmp_path / "database-url.txt"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "seed_build_catalogue.py",
            "--database-url",
            "postgresql://test",
            "--database-url-file",
            str(url_file),
        ],
    )

    assert seeder.main() == 0
    assert seeder.main() == 0

    assert url_file.read_text(encoding="utf-8") == "postgresql://test"
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM operator WHERE legal_name = 'Build catalogue operator'")
        )
        == 1
    )
    vessel_id = db.scalar(sa.text("SELECT id FROM vessel WHERE slug = 'build-catalogue-vessel'"))
    assert vessel_id is not None
    assert (
        db.scalar(sa.text("SELECT count(*) FROM vessel WHERE slug = 'build-catalogue-vessel'")) == 1
    )
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM vessel_i18n WHERE vessel_id = :id"), {"id": vessel_id}
        )
        == 3
    )
    assert (
        db.scalar(
            sa.text("SELECT count(*) FROM vessel_identifier WHERE vessel_id = :id"),
            {"id": vessel_id},
        )
        == 3
    )
