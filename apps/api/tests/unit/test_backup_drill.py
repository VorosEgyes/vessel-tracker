import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


@pytest.mark.parametrize("environment", ["production", "staging"])
@pytest.mark.parametrize("backup_exists", [False, True])
def test_restore_drill_is_blocked_without_accessing_docker(tmp_path, environment, backup_exists):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker-called"
    mock = bin_dir / "docker"
    mock.write_text('#!/bin/sh\nprintf called > "$COMMAND_LOG"\n')
    mock.chmod(0o755)
    backup_dir = tmp_path / "backups"
    if backup_exists:
        latest = backup_dir / "full-20261130-0317"
        latest.mkdir(parents=True)
        (latest / "base.tar.gz").write_bytes(b"backup")
        (latest / "pg_wal.tar.gz").write_bytes(b"wal")
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "COMMAND_LOG": str(log),
        "BACKUP_DIR": str(backup_dir),
        "DUNA_ENVIRONMENT": environment,
    }
    result = subprocess.run(
        ["bash", str(ROOT / "infra/restore-drill.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "blocked" in result.stderr
    assert not result.stdout
    assert not log.exists()
    if backup_exists:
        assert (latest / "base.tar.gz").read_bytes() == b"backup"
        assert (latest / "pg_wal.tar.gz").read_bytes() == b"wal"


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_wal_archive_command_works_repeatedly(tmp_path, environment):
    command = next(
        line.strip().removeprefix("- archive_command=")
        for line in (ROOT / f"infra/compose/{environment}.yml").read_text().splitlines()
        if line.strip().startswith("- archive_command=")
    )
    source = tmp_path / "source"
    source.write_text("wal")
    archive = tmp_path / "archive"
    command = command.replace("/srv/app/backups/wal", shlex.quote(str(archive)))
    for filename in ("segment1", "segment2"):
        subprocess.run(
            command.replace("%p", shlex.quote(str(source))).replace("%f", filename),
            shell=True,
            check=True,
        )
        assert (archive / filename).read_text() == "wal"
    segment1 = command.replace("%p", shlex.quote(str(source))).replace("%f", "segment1")
    subprocess.run(segment1, shell=True, check=True)
    source.write_text("different wal")
    assert subprocess.run(segment1, shell=True, check=False).returncode != 0
    assert (archive / "segment1").read_text() == "wal"


def test_basebackup_receives_single_data_directory(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "backup-args.json"
    basebackup = bin_dir / "pg_basebackup"
    basebackup.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\n"
        'open(os.environ["BACKUP_LOG"], "w").write(json.dumps(sys.argv[1:]))\n'
    )
    basebackup.chmod(0o755)
    for name in ("pg_dump", "find"):
        command = bin_dir / name
        command.write_text("#!/bin/sh\nexit 0\n")
        command.chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text("")
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "BACKUP_LOG": str(log),
        "BACKUP_DIR": str(tmp_path / "backups"),
        "DUNA_ENV_FILE": str(env_file),
        "DATABASE_URL": "postgresql://localhost/duna",
    }
    result = subprocess.run(
        ["bash", str(ROOT / "infra/backup.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    args = json.loads(log.read_text())
    assert "--pgdata" not in args
    assert args.count("-D") == 1
    assert args[args.index("-D") + 1].startswith(env["BACKUP_DIR"] + "/full-")
    assert any(arg.startswith("--label=full-") for arg in args)


def test_deploy_rejects_unwritable_wal_before_stopping_api(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\nif [ "$1" = run ]; then exit 1; fi\n'
    )
    docker.chmod(0o755)
    wal = tmp_path / "backups" / "wal"
    wal.mkdir(parents=True)
    env_file = tmp_path / "env"
    env_file.write_text(
        "POSTGRES_PASSWORD=test\n"
        "DATABASE_URL=postgresql://test:test@host/db\n"
        # **A MIGRACIO URL KOTELEZO** (a deploy megall, ha hianyzik) ->
        # **a WAL-ellenorzesig el kell jutnia**.
        "MIGRATION_DATABASE_URL=postgresql://super:super@host/db\n"
    )
    log = tmp_path / "calls"
    result = subprocess.run(
        ["bash", str(ROOT / "infra/deploy.sh"), "staging"],
        env=os.environ
        | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CALLS": str(log),
            "DUNA_ENV_FILE": str(env_file),
            "BACKUP_DIR": str(wal.parent),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "WAL" in result.stderr
    calls = log.read_text()
    assert "compose -f infra/compose/staging.yml pull" in calls
    assert " stop " not in calls


@pytest.mark.parametrize(
    ("policy", "expected"),
    [("", False), ("ignore-failures", True)],
)
def test_the_pull_policy_is_opt_in(tmp_path, policy, expected):
    """**A huzas POLITIKaja opt-in** -> **a produkcios ut (a VPS-en,
    a registry image-ek) VALTOZATLAN** -> **a NAS-on (a helyi image-ek)
    a huzas nem bukik el** -> **a `--ignore-pull-failures` a compose
    opcioja**.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\nexit 1\n')
    docker.chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text(
        "POSTGRES_PASSWORD=test\n"
        "DATABASE_URL=postgresql://test:test@host/db\n"
        "MIGRATION_DATABASE_URL=postgresql://super:super@host/db\n"
    )
    log = tmp_path / "calls"
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "CALLS": str(log),
        "DUNA_ENV_FILE": str(env_file),
        "BACKUP_DIR": str(tmp_path),
    }
    if policy:
        env["DUNA_PULL_POLICY"] = policy
    result = subprocess.run(
        ["bash", str(ROOT / "infra/deploy.sh"), "staging"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    calls = log.read_text()
    assert "pull" in calls
    assert ("--ignore-pull-failures" in calls) is expected


def test_the_deploy_waits_for_the_database_before_the_migration(tmp_path):
    """**A FRISS INSTALLACIÓ** -> **a postgres kontener ekkor indul el**
    -> **a `docker compose run` a fuggoseget elinditja, de NEM VAR meg
    az egészseget** -> **a migracio a DB inicializalasa elott futna**
    -> **"Connection refused"** -> **a deploy elbukik** ->
    **a `--wait` a health checkre var, a migracio ELOTT**.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    # **A MOCK MINDENBEN SIKERES** -> **a deploy a crontab telepitesen
    # all meg** (a root jog hianyzik a tesztben) -> **a hivasok sorrendje
    # vizsgalhato**.
    docker.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\nexit 0\n')
    docker.chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text(
        "POSTGRES_PASSWORD=test\n"
        "DATABASE_URL=postgresql://test:test@host/db\n"
        "MIGRATION_DATABASE_URL=postgresql://super:super@host/db\n"
    )
    log = tmp_path / "calls"
    result = subprocess.run(
        ["bash", str(ROOT / "infra/deploy.sh"), "staging"],
        env=os.environ
        | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CALLS": str(log),
            "DUNA_ENV_FILE": str(env_file),
            "BACKUP_DIR": str(tmp_path),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    calls = log.read_text().splitlines()
    wait = [index for index, call in enumerate(calls) if "up -d --wait" in call]
    migration = [index for index, call in enumerate(calls) if "alembic upgrade head" in call]
    assert wait, f"a deploy nem var a DB-re: {calls}"
    assert migration, f"a migracio nem futott: {calls}"
    assert wait[0] < migration[0], f"a DB-varas a migracio UTAN van: {calls}"
