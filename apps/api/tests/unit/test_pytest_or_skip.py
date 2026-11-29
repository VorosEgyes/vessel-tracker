"""Verify that optional test paths do not trigger unrelated test collection."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
RUNNER = ROOT / "scripts/ci/pytest_or_skip.py"
EXISTING_TEST = "test_a_standard_armor_a_dekodalas_es_visszaalakitas"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("PYTEST_ADDOPTS", None)
    return subprocess.run(
        [sys.executable, str(RUNNER), *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("with_flag", [False, True])
def test_missing_explicit_path_does_not_run_default_tests(tmp_path: Path, with_flag: bool) -> None:
    args = [str(tmp_path / "missing")]
    if with_flag:
        args.extend(["-k", EXISTING_TEST])
    result = _run(*args)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "nincs futtathato tesztutvonal" in result.stdout
    assert "test session starts" not in result.stdout


def test_flags_without_paths_use_configured_testpaths() -> None:
    result = _run("-k", EXISTING_TEST)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_existing_path_still_runs_when_another_is_missing(tmp_path: Path) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_failure.py").write_text(
        "def test_failure():\n    assert False\n", encoding="utf-8"
    )

    result = _run(str(tmp_path / "missing"), str(tests))

    assert result.returncode == 1
    assert "test_failure" in result.stdout


@pytest.mark.parametrize(
    ("node", "flags"),
    [
        ("test_selected", []),
        ("test_selected", ["-k", "selected"]),
        ("TestGroup::test_case", []),
        ("test_value[1]", []),
    ],
)
def test_existing_node_id_runs_only_selected_test(
    tmp_path: Path, node: str, flags: list[str]
) -> None:
    test_file = tmp_path / "test_nodes.py"
    test_file.write_text(
        "import pytest\n"
        "def test_selected():\n    pass\n"
        "def test_other():\n    assert False\n"
        "class TestGroup:\n    def test_case(self):\n        pass\n"
        "@pytest.mark.parametrize('value', [1, 2])\n"
        "def test_value(value):\n    assert value == 1\n",
        encoding="utf-8",
    )

    result = _run(f"{test_file}::{node}", *flags)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_unknown_node_in_existing_file_is_an_error(tmp_path: Path) -> None:
    test_file = tmp_path / "test_nodes.py"
    test_file.write_text("def test_selected():\n    pass\n", encoding="utf-8")

    result = _run(f"{test_file}::test_unknown")

    assert result.returncode == 4
    assert "not found" in result.stderr


def test_missing_file_node_id_does_not_run_default_tests(tmp_path: Path) -> None:
    result = _run(f"{tmp_path / 'missing.py'}::test_selected", "-k", EXISTING_TEST)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "nincs futtathato tesztutvonal" in result.stdout
    assert "test session starts" not in result.stdout
