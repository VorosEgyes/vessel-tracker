"""The API diagnostic must reject missing, failed or slow measurements."""

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def runner(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    monkeypatch.syspath_prepend(str(root / "scripts/ci"))
    spec = importlib.util.spec_from_file_location(
        "run_perf_api", root / "scripts/ci/run_perf_api.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("name", "field", "value"),
    [
        ("catalog", "count", 19),
        ("detail", "failures", 1),
        ("detail", "interrupted", 1),
        ("detail", "sample_count", 19),
        ("catalog", "p95", 800),
        ("catalog_identifier", "p95", 800),
        ("catalog_destination", "p95", 800),
        ("catalog_filtered", "p95", 800),
        ("catalog_literal", "p95", 800),
        ("detail", "p95", 400),
        ("search", "p95", 200),
        ("search_literal", "p95", 200),
        ("search", "p95", None),
    ],
)
def test_diagnostic_rejects_bad_results(runner, tmp_path, name, field, value):
    rows = {
        key: {"count": 20, "failures": 0, "interrupted": 0, "sample_count": 20, "p95": 1}
        for key in runner.LIMITS_MS
    }
    rows[name][field] = value
    path = tmp_path / "stats.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    with pytest.raises(RuntimeError):
        runner.verify_stats(path)


def test_diagnostic_accepts_valid_results_and_rejects_missing_endpoint(runner, tmp_path):
    rows = {
        key: {"count": 20, "failures": 0, "interrupted": 0, "sample_count": 20, "p95": 1}
        for key in runner.LIMITS_MS
    }
    path = tmp_path / "stats.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    runner.verify_stats(path)
    del rows["search"]
    path.write_text(json.dumps(rows), encoding="utf-8")
    with pytest.raises(RuntimeError, match="No search"):
        runner.verify_stats(path)


def test_movement_diagnostic_requires_both_valid_samples(runner, tmp_path):
    rows = {
        key: {"count": 20, "failures": 0, "interrupted": 0, "sample_count": 20, "p95": 1}
        for key in runner.MOVING_LIMITS_MS
    }
    path = tmp_path / "moving.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    runner.verify_stats(path, runner.MOVING_LIMITS_MS)
    rows["moving_false"]["p95"] = 800
    path.write_text(json.dumps(rows), encoding="utf-8")
    with pytest.raises(RuntimeError, match="moving_false"):
        runner.verify_stats(path, runner.MOVING_LIMITS_MS)
    del rows["moving_true"]
    path.write_text(json.dumps(rows), encoding="utf-8")
    with pytest.raises(RuntimeError, match="No moving_true"):
        runner.verify_stats(path, runner.MOVING_LIMITS_MS)


def test_load_results_use_unrounded_samples_and_record_interruptions(monkeypatch, tmp_path):
    root = Path(__file__).resolve().parents[4]
    monkeypatch.setenv("PERF_VESSEL_ID", "1")
    monkeypatch.setenv("LOCUST_SKIP_MONKEY_PATCH", "1")
    path = tmp_path / "locust.json"
    monkeypatch.setenv("PERF_STATS_PATH", str(path))
    spec = importlib.util.spec_from_file_location(
        "api_locustfile", root / "tests/perf/api_locustfile.py"
    )
    assert spec is not None and spec.loader is not None
    load = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(load)

    for timing in [199.4] * 19 + [201.0]:
        with load.tracked("search") as token:
            load.record_sample("GET", "search", timing, {"perf_token": token})
    with pytest.raises(RuntimeError), load.tracked("catalog"):
        raise RuntimeError("request aborted")

    stats = SimpleNamespace(
        get=lambda name, _method: SimpleNamespace(
            num_requests=20 if name == "search" else 0, num_failures=0
        )
    )
    load.write_final_stats(SimpleNamespace(stats=stats))
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["search"]["p95"] == 199.4
    assert result["catalog"]["interrupted"] == 1


def test_timed_out_command_stops_its_child_process(runner, tmp_path):
    ready = tmp_path / "ready"
    survived = tmp_path / "survived"
    child = (
        "import pathlib,time; "
        f"pathlib.Path({str(ready)!r}).touch(); "
        "time.sleep(2); "
        f"pathlib.Path({str(survived)!r}).touch()"
    )
    parent = f"import subprocess,sys,time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(10)"
    with pytest.raises(subprocess.TimeoutExpired):
        runner._run_command([sys.executable, "-c", parent], dict(os.environ), timeout=1)
    assert ready.exists()
    time.sleep(2)
    assert not survived.exists()


def test_browser_performance_requires_pnpm_before_starting_database(runner, monkeypatch):
    monkeypatch.setattr(
        runner.shutil, "which", lambda name: "/locust" if name == "locust" else None
    )
    with pytest.raises(RuntimeError, match="pnpm is required"):
        runner._run(browser=True)


@pytest.mark.parametrize("browser_fails", [False, True])
def test_browser_load_failure_stops_locust(runner, monkeypatch, tmp_path, browser_fails):
    (tmp_path / "load-ready").touch()

    class Load:
        terminated = False

        def poll(self):
            return 0 if self.terminated else None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout):
            return 0

    load = Load()
    monkeypatch.setattr(runner.subprocess, "Popen", lambda *args, **kwargs: load)

    def run_browser(*args, **kwargs):
        if browser_fails:
            raise subprocess.CalledProcessError(1, ["playwright"])
        (tmp_path / "load-finished").touch()

    monkeypatch.setattr(runner, "_run_command", run_browser)
    expected_error = subprocess.CalledProcessError if browser_fails else RuntimeError
    with pytest.raises(expected_error):
        runner._run_load("locust", "pnpm", "http://localhost", {}, tmp_path)
    assert load.terminated
