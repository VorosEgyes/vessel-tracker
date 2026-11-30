"""A referenciaadat regressziós kapu (a 08 §7).

**A baseline a jelenlegi készlet** -> **a teszt a DB referenciaadatát
hasonlítja hozzá** -> **a seed vagy a migráció véletlen elcsúszása elbukik.**
"""

import importlib.util
import os
from pathlib import Path

import pytest
import sqlalchemy as sa

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/ci/report_reference_baseline.py"
spec = importlib.util.spec_from_file_location("report_reference_baseline", SCRIPT)
assert spec is not None and spec.loader is not None
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


def test_the_reference_data_matches_the_committed_baseline():
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql+psycopg://")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        current = baseline.collect_baseline(engine)
    finally:
        engine.dispose()
    expected = baseline.read_baseline(baseline.BASELINE_PATH)
    assert expected, "a baseline fajl hianyzik"
    assert current == expected
