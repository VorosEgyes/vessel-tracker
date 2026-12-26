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


# **A `docker` MOCK** -> **a `compose exec` a KONTENERBELI shell
# scriptet futtatja** (a mock PATH-on a `pg_basebackup`/`pg_dump`
# mockokkal) -> **a `compose cp` a szukseges fajlokat letrehozza a
# cel konytarban** -> **a hivasok naplozva vannak** (`DOCKER_LOG`).
DOCKER_MOCK = """#!/usr/bin/env python3
import os, pathlib, subprocess, sys

argv = sys.argv[1:]
with open(os.environ["DOCKER_LOG"], "a") as fh:
    fh.write("\\t".join(argv) + "\\n")

if "exec" in argv:
    rest = argv[argv.index("exec") + 1:]
    env_vars = {}
    while rest and rest[0] in ("-T", "-e", "--interactive", "--tty"):
        if rest[0] == "-e":
            key, _, value = rest[1].partition("=")
            env_vars[key] = value
            rest = rest[2:]
        else:
            rest = rest[1:]
    if len(rest) >= 4 and rest[0] == "postgres" and rest[1] == "sh" and rest[2] == "-c":
        env = dict(os.environ)
        env.update(env_vars)
        sys.exit(subprocess.run(["sh", "-c", rest[3]], env=env).returncode)
    sys.exit(0)

if "cp" in argv:
    target = pathlib.Path(argv[argv.index("cp") + 2])
    target.mkdir(parents=True, exist_ok=True)
    for name in ("base.tar.gz", "pg_wal.tar.gz", "backup_manifest"):
        (target / name).write_bytes(b"mock")
    sys.exit(0)

sys.exit(0)
"""


def test_basebackup_receives_single_data_directory(tmp_path):
    """**A `pg_basebackup` A DB IMAGE SAJAT KLIENSEVEL, A KONTENERBEN
    fut** (a NAS DSM kliens 11.11-es volt -> "incompatible server
    version") -> **a `-D` a KONTENERbeli konytar** -> **a hostra
    masolas a `compose cp`-vel** -> **a cel a `BACKUP_DIR/full-<STAMP>`**.

    **A `pg_basebackup` EGYETLEN data directory-t kap** (a `--pgdata`
    tiltilos) -> **a kesz `full-<STAMP>` konytar egyertelmuleg
    ellenorizheto** -> **a label is a STAMP-ot hordozza**.
    """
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
    docker_log = tmp_path / "docker-calls.log"
    docker = bin_dir / "docker"
    docker.write_text(DOCKER_MOCK)
    docker.chmod(0o755)
    env_file = tmp_path / "env"
    # **A `DATABASE_URL` a fajlbol kell** (a script a fajlbol olvas).
    env_file.write_text("DATABASE_URL=postgresql://localhost/duna\n")
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "BACKUP_LOG": str(log),
        "BACKUP_DIR": str(tmp_path / "backups"),
        "DUNA_ENV_FILE": str(env_file),
        "DUNA_APP_ENV_FILE": str(tmp_path / "app.env"),
        "DOCKER_LOG": str(docker_log),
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
    container_dir = args[args.index("-D") + 1]
    assert container_dir.startswith("/tmp/duna-backup-")

    label = next(arg for arg in args if arg.startswith("--label=full-"))
    stamp = container_dir.removeprefix("/tmp/duna-backup-")
    assert label == f"--label=full-{stamp}"

    # **A HOSTI CEL** -> **a `compose cp` a `BACKUP_DIR/full-<STAMP>`-
    # be masol** (a kesz mentes a hoston van) -> **a fajlok megvannak**.
    calls = docker_log.read_text().splitlines()
    copies = [call.split("\t") for call in calls if "\tcp\t" in call]
    assert copies, f"a compose cp nem futott: {calls}"
    source, destination = copies[0][copies[0].index("cp") + 1], copies[0][copies[0].index("cp") + 2]
    assert source == f"postgres:{container_dir}/."
    assert destination == str(tmp_path / "backups" / f"full-{stamp}")
    for name in ("base.tar.gz", "pg_wal.tar.gz", "backup_manifest"):
        assert (tmp_path / "backups" / f"full-{stamp}" / name).is_file()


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
            "DUNA_APP_ENV_FILE": str(tmp_path / "app.env"),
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
        "DUNA_APP_ENV_FILE": str(tmp_path / "app.env"),
        "BACKUP_DIR": str(tmp_path),
        # **A pull policy a registry-s uton vizsgalhato** -> a helyi web
        # image hianyzo `docker image inspect` miatt a `local` ag megallna
        # a pull elott (a `test_nas_production_deploy.py` fedi).
        "DUNA_WEB_IMAGE_SOURCE": "registry",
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
            "DUNA_APP_ENV_FILE": str(tmp_path / "app.env"),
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
