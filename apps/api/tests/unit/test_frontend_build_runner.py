"""A frontend build gate must fail when its prerequisites are unavailable."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/ci/build_frontend.py"
spec = importlib.util.spec_from_file_location("build_frontend", SCRIPT)
assert spec is not None and spec.loader is not None
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_missing_pnpm_fails(monkeypatch):
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="pnpm"):
        runner.main()


def test_database_start_failure_fails(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(runner.shutil, "which", lambda name: "/usr/bin/pnpm")

    def fail():
        raise RuntimeError("postgres startup failed")

    monkeypatch.setattr(runner, "_start_pgserver", fail)
    with pytest.raises(RuntimeError, match="postgres startup failed"):
        runner.main()
