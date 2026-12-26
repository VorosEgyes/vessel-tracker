import os
import subprocess
import time
from pathlib import Path

import pytest

RECEIVER = Path(__file__).resolve().parents[4] / "scripts/ais-receiver/nas_receive_ais.sh"


@pytest.mark.parametrize(
    ("mode", "payload", "published"),
    [
        ("ok", b"SQLite format 3\0" + b"x" * 64, "ais-*.db"),
        ("missing", b"SQLite format 3\0" + b"x" * 64, None),
        ("error", b"SQLite format 3\0" + b"x" * 64, None),
        ("corrupt", b"SQLite format 3\0" + b"x" * 64, None),
        ("missing", b"mmsi,received_at\n" + b"123456789,2026-12-23T00:00:00Z\n" * 3, "state-*.csv"),
    ],
)
def test_receiver_publishes_sqlite_only_after_a_successful_check(
    tmp_path, mode, payload, published
):
    sudo = tmp_path / "sudo"
    sudo.write_text(
        """#!/bin/sh
shift
case "$1" in
    chown) exit 0 ;;
    sqlite3)
        case "$SQLITE_MODE" in
            ok) echo ok ;;
            missing) exit 127 ;;
            error) echo ok; exit 1 ;;
            corrupt) printf 'ok\\nmalformed page\\n' ;;
        esac
        ;;
    *) exec "$@" ;;
esac
"""
    )
    sudo.chmod(0o700)
    dest = tmp_path / "incoming"
    result = subprocess.run(
        ["bash", str(RECEIVER)],
        input=payload,
        capture_output=True,
        env=os.environ
        | {"DEST_DIR": str(dest), "PATH": f"{tmp_path}:{os.environ['PATH']}", "SQLITE_MODE": mode},
    )
    assert not list(dest.glob("*.part"))
    if published is None:
        assert result.returncode == 1
        assert b"HIBA" in result.stderr
        assert not list(dest.iterdir())
    else:
        assert result.returncode == 0, result.stderr
        (saved,) = dest.glob(published)
        assert saved.read_bytes() == payload


def test_the_receiver_removes_files_older_than_35_days(tmp_path):
    """**A 35 napnál régebbi `ais-*.db` és `state-*.csv` törlődik** -> **a
    friss fájlok és a más mintájú fájlok megmaradnak** (a 20. pont)."""
    sudo = tmp_path / "sudo"
    sudo.write_text(
        '#!/bin/sh\nshift\ncase "$1" in chown) exit 0 ;; sqlite3) echo ok ;; *) exec "$@" ;; esac\n'
    )
    sudo.chmod(0o700)
    dest = tmp_path / "incoming"
    dest.mkdir()
    old = time.time() - 40 * 86400
    fresh = time.time() - 2 * 86400
    for name, timestamp in (
        ("ais-20260901-1200.db", old),
        ("state-20260901-0417.csv", old),
        ("ais-20261225-1200.db", fresh),
        ("state-20261225-0417.csv", fresh),
        ("jegyzet-20260901.txt", old),
    ):
        path = dest / name
        path.write_text("tartalom")
        os.utime(path, (timestamp, timestamp))
    payload = b"SQLite format 3\0" + b"x" * 64
    result = subprocess.run(
        ["bash", str(RECEIVER)],
        input=payload,
        capture_output=True,
        env=os.environ | {"DEST_DIR": str(dest), "PATH": f"{tmp_path}:{os.environ['PATH']}"},
    )
    assert result.returncode == 0, result.stderr
    remaining = sorted(path.name for path in dest.iterdir())
    assert "ais-20260901-1200.db" not in remaining
    assert "state-20260901-0417.csv" not in remaining
    assert "ais-20261225-1200.db" in remaining
    assert "state-20261225-0417.csv" in remaining
    assert "jegyzet-20260901.txt" in remaining
    assert any(name.startswith("ais-") and name.endswith(".db") for name in remaining)
