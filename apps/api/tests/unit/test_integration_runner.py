"""Az integrációs minőségi kapu hibái ne tűnjenek sikeresnek."""

import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import alembic.command
import pytest

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/ci/run_integration.py"
spec = importlib.util.spec_from_file_location("run_integration", SCRIPT)
assert spec is not None and spec.loader is not None
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_database_start_failure_stops_runner(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    def fail():
        raise RuntimeError("postgres startup failed")

    monkeypatch.setattr(runner, "_start_pgserver", fail)
    monkeypatch.setattr(runner.subprocess, "run", lambda *args: pytest.fail("pytest must not run"))
    with pytest.raises(RuntimeError, match="postgres startup failed"):
        runner.main()


def test_migration_failure_stops_runner_and_restores_directory(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runner, "_start_pgserver", lambda: "postgresql+asyncpg://test")

    def fail(*args):
        raise RuntimeError("migration failed")

    monkeypatch.setattr(alembic.command, "upgrade", fail)
    monkeypatch.setattr(runner.subprocess, "run", lambda *args: pytest.fail("pytest must not run"))
    with pytest.raises(RuntimeError, match="migration failed"):
        runner.main()
    assert Path.cwd() == tmp_path
    assert "DATABASE_URL" not in os.environ


@pytest.mark.parametrize("exit_code", [0, 1, 4, 5])
@pytest.mark.parametrize("external_db", [True, False])
def test_pytest_exit_code_is_propagated(monkeypatch, exit_code, external_db):
    if external_db:
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://external")
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    started = []
    migrated = []
    monkeypatch.setattr(
        runner, "_start_pgserver", lambda: started.append(True) or "postgresql+asyncpg://local"
    )
    monkeypatch.setattr(runner, "_run_migrations", lambda: migrated.append(True))
    monkeypatch.setattr(runner.sys, "argv", ["run_integration.py", "integration", "-q"])
    calls = []
    seen_urls = []

    def run(args):
        calls.append(args)
        seen_urls.append(os.environ.get("DATABASE_URL"))
        return SimpleNamespace(returncode=exit_code)

    monkeypatch.setattr(runner.subprocess, "run", run)
    assert runner.main() == exit_code
    assert calls == [[runner.sys.executable, "-m", "pytest", "integration", "-q"]]
    assert started == migrated == ([] if external_db else [True])
    assert seen_urls == [
        "postgresql+asyncpg://external" if external_db else "postgresql+asyncpg://local"
    ]
    if external_db:
        assert os.environ["DATABASE_URL"] == "postgresql+asyncpg://external"
    else:
        assert "DATABASE_URL" not in os.environ
