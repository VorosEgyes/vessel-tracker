import os
import shutil
import subprocess
from pathlib import Path

import pytest

BOOT_SCRIPT = Path(__file__).resolve().parents[4] / "scripts/ais-receiver/ais-pull-after-boot.sh"


@pytest.mark.parametrize(("has_database", "exit_code"), [(False, 1), (True, 42)])
def test_boot_pull_fails_when_database_or_transfer_fails(tmp_path, has_database, exit_code):
    script = shutil.copyfile(BOOT_SCRIPT, tmp_path / BOOT_SCRIPT.name)
    db_file = tmp_path / "ais.db"
    if has_database:
        db_file.write_text("nonempty")
    log = tmp_path / "transfer.log"
    for name, content in {
        "sudo": 'shift; exec "$@"',
        "sleep": "exit 0",
        "ais-fetch-state.sh": "echo 'transfer attempted'; exit 42",
    }.items():
        command = tmp_path / name
        command.write_text(f"#!/bin/sh\n{content}\n")
        command.chmod(0o700)

    result = subprocess.run(
        ["bash", str(script)],
        env=os.environ
        | {"PATH": f"{tmp_path}:{os.environ['PATH']}", "DB_FILE": str(db_file), "LOG": str(log)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == exit_code
    if has_database:
        assert "transfer attempted" in log.read_text()
        assert "lehuzas sikertelen" in result.stderr
    else:
        assert "adatbazis nem elerheto" in result.stderr
        assert not log.exists()
