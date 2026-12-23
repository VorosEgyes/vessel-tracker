import os
import subprocess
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
