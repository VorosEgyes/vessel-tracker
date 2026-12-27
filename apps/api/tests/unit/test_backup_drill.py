import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


RESTORE_DOCKER_MOCK = """#!/usr/bin/env python3
import os, pathlib, sys

argv = sys.argv[1:]
with open(os.environ["DOCKER_LOG"], "a") as fh:
    fh.write("\\t".join(argv) + "\\n")

if "ps" in argv and "-q" in argv:
    print("postgres-container-id")
    sys.exit(0)

if "inspect" in argv:
    print("ghcr.io/vorosegyes/vessel-tracker-postgres:test")
    sys.exit(0)

if "exec" in argv:
    data = sys.stdin.read().strip()
    with open(os.environ["JOB_RUN_LOG"], "a") as fh:
        fh.write(data + "\\n")
    sys.exit(0)

if "run" in argv:
    work_dir = None
    for index, arg in enumerate(argv):
        if arg == "-v" and argv[index + 1].endswith(":/restore"):
            work_dir = argv[index + 1].split(":", 1)[0]
        if arg == "-v" and argv[index + 1].endswith(":/backup:ro"):
            backup = pathlib.Path(argv[index + 1].split(":", 1)[0])
            listing = ",".join(
                sorted(f"{p.name}:{p.stat().st_size}" for p in backup.iterdir())
            )
            with open(os.environ["DOCKER_LOG"], "a") as fh:
                fh.write("backup\\t" + listing + "\\n")
    exit_code = int(os.environ.get("DRILL_RUN_EXIT", "0"))
    if exit_code and work_dir:
        (pathlib.Path(work_dir) / "error.txt").write_text(
            os.environ.get("DRILL_ERROR", "a teszthez beallitott hiba")
        )
    sys.exit(exit_code)

sys.exit(0)
"""


def _restore_drill_env(tmp_path, *, backup_dir, run_exit="0", error="", **extra_env):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(RESTORE_DOCKER_MOCK)
    docker.chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text("DATABASE_URL=postgresql://localhost/duna\n")
    return (
        os.environ
        | extra_env
        | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "BACKUP_DIR": str(backup_dir),
            "DUNA_ENV_FILE": str(env_file),
            "DUNA_ENVIRONMENT": "staging",
            "DOCKER_LOG": str(tmp_path / "docker.log"),
            "JOB_RUN_LOG": str(tmp_path / "job-run.log"),
            "DRILL_RUN_EXIT": run_exit,
            "DRILL_ERROR": error,
        }
    )


def _make_complete_backup(path):
    path.mkdir(parents=True, exist_ok=True)
    for name in ("base.tar.gz", "pg_wal.tar.gz", "backup_manifest"):
        (path / name).write_bytes(b"backup")
    return path


def test_restore_drill_restores_the_newest_complete_backup(tmp_path):
    backup_dir = tmp_path / "backups"
    older = _make_complete_backup(backup_dir / "full-20261130-0317")
    newer = backup_dir / "full-20261207-0317"
    newer.mkdir(parents=True)
    (newer / "base.tar.gz").write_bytes(b"partial")
    os.utime(older, (1_700_000_000, 1_700_000_000))
    os.utime(newer, (1_700_100_000, 1_700_100_000))

    result = subprocess.run(
        ["bash", str(ROOT / "infra/restore-drill.sh")],
        env=_restore_drill_env(tmp_path, backup_dir=backup_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    calls = (tmp_path / "docker.log").read_text().splitlines()
    run_call = next(call for call in calls if call.startswith("run\t"))
    assert "--user\tpostgres" in run_call
    assert "--entrypoint\tsh" in run_call
    assert f"{older}:/backup:ro" not in run_call
    assert ":/backup:ro" in run_call
    assert ":/restore" in run_call
    backup_call = next(call for call in calls if call.startswith("backup\t"))
    assert backup_call == ("backup\tbackup_manifest:6,base.tar.gz:6,pg_wal.tar.gz:6")
    assert "restore-drill-inner.sh:/drill.sh:ro" in run_call
    assert "ghcr.io/vorosegyes/vessel-tracker-postgres:test" in run_call

    job_run = (tmp_path / "job-run.log").read_text()
    assert "INSERT INTO job_run" in job_run
    assert "'restore-drill'" in job_run
    assert "'success'" in job_run
    assert ", NULL);" in job_run
    assert not list(backup_dir.glob(".restore-drill-*"))


def test_restore_drill_records_the_failure_and_exits_nonzero(tmp_path):
    backup_dir = tmp_path / "backups"
    _make_complete_backup(backup_dir / "full-20261130-0317")

    result = subprocess.run(
        ["bash", str(ROOT / "infra/restore-drill.sh")],
        env=_restore_drill_env(
            tmp_path,
            backup_dir=backup_dir,
            run_exit="1",
            error="a mentes serult: 'teszt'",
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "a mentes serult" in result.stderr
    job_run = (tmp_path / "job-run.log").read_text()
    assert "'failed'" in job_run
    assert "a mentes serult: ''teszt''" in job_run
    assert not list(backup_dir.glob(".restore-drill-*"))


def test_restore_drill_without_a_complete_backup_records_a_failure(tmp_path):
    backup_dir = tmp_path / "backups"
    incomplete = backup_dir / "full-20261130-0317"
    incomplete.mkdir(parents=True)
    (incomplete / "base.tar.gz").write_bytes(b"partial")

    result = subprocess.run(
        ["bash", str(ROOT / "infra/restore-drill.sh")],
        env=_restore_drill_env(tmp_path, backup_dir=backup_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "nincs teljes mentes" in result.stderr
    job_run = (tmp_path / "job-run.log").read_text()
    assert "'failed'" in job_run
    assert "nincs teljes mentes" in job_run


def test_restore_drill_uses_the_offsite_backup_when_configured(tmp_path):
    backup_dir = tmp_path / "backups"
    offsite = tmp_path / "offsite"
    offsite_full = offsite / "staging" / "full-20261130-0317"
    _make_complete_backup(offsite_full)
    (offsite / "staging" / "wal").mkdir(parents=True)

    result = subprocess.run(
        ["bash", str(ROOT / "infra/restore-drill.sh")],
        env=_restore_drill_env(
            tmp_path,
            backup_dir=backup_dir,
            DUNA_OFFSITE_DIR=str(offsite),
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    calls = (tmp_path / "docker.log").read_text().splitlines()
    run_call = next(call for call in calls if call.startswith("run\t"))
    assert ":/backup:ro" in run_call
    assert f"{offsite}/staging/wal:/wal:ro" in run_call


def test_offsite_drill_does_not_fall_back_to_local_wal(tmp_path):
    backup_dir = tmp_path / "backups"
    (backup_dir / "wal").mkdir(parents=True)
    offsite = tmp_path / "offsite"
    _make_complete_backup(offsite / "staging" / "full-20261130-0317")

    result = subprocess.run(
        ["bash", str(ROOT / "infra/restore-drill.sh")],
        env=_restore_drill_env(tmp_path, backup_dir=backup_dir, DUNA_OFFSITE_DIR=str(offsite)),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "offsite WAL-archivum nem letezik" in result.stderr
    assert "'failed'" in (tmp_path / "job-run.log").read_text()


def test_restore_drill_passes_the_pitr_target_and_mounts_the_wal_archive(tmp_path):
    backup_dir = tmp_path / "backups"
    _make_complete_backup(backup_dir / "full-20261130-0317")
    (backup_dir / "wal").mkdir()

    result = subprocess.run(
        ["bash", str(ROOT / "infra/restore-drill.sh")],
        env=_restore_drill_env(
            tmp_path,
            backup_dir=backup_dir,
            PITR_TARGET_TIME="2026-12-27 12:34:56+00",
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    calls = (tmp_path / "docker.log").read_text().splitlines()
    run_call = next(call for call in calls if call.startswith("run\t"))
    assert "PITR_TARGET_TIME=2026-12-27 12:34:56+00" in run_call
    assert f"{backup_dir}/wal:/wal:ro" in run_call


def test_the_restore_drill_inner_script_checks_the_restored_database():
    source = (ROOT / "infra/restore-drill-inner.sh").read_text()
    assert "pg_verifybackup" in source
    assert "pg_ctl" in source
    assert "recovery.signal" in source
    assert "recovery_target_time" in source
    assert "restore_command" in source
    assert "vessel_last_position" in source
    assert "alembic_version" in source
    subprocess.run(["sh", "-n", str(ROOT / "infra/restore-drill-inner.sh")], check=True)
    subprocess.run(["bash", "-n", str(ROOT / "infra/restore-drill.sh")], check=True)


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
    for name in ("pg_dump", "find", "tar", "gzip"):
        command = bin_dir / name
        command.write_text("#!/bin/sh\nexit 0\n")
        command.chmod(0o755)
    verify_log = tmp_path / "verify-args.json"
    verify = bin_dir / "pg_verifybackup"
    verify.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\n"
        'open(os.environ["VERIFY_LOG"], "w").write(json.dumps(sys.argv[1:]))\n'
    )
    verify.chmod(0o755)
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
        "VERIFY_LOG": str(verify_log),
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

    verify_args = json.loads(verify_log.read_text())
    assert f"--manifest-path={container_dir}/backup_manifest" in verify_args
    assert any(arg.startswith("/tmp/duna-verify-") for arg in verify_args)


def test_a_failed_backup_verification_does_not_publish_the_backup(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    basebackup = bin_dir / "pg_basebackup"
    basebackup.write_text("#!/bin/sh\nexit 0\n")
    basebackup.chmod(0o755)
    for name in ("pg_dump", "find", "tar", "gzip"):
        command = bin_dir / name
        command.write_text("#!/bin/sh\nexit 0\n")
        command.chmod(0o755)
    verify = bin_dir / "pg_verifybackup"
    verify.write_text("#!/bin/sh\necho 'corrupt' >&2\nexit 1\n")
    verify.chmod(0o755)
    docker_log = tmp_path / "docker-calls.log"
    docker = bin_dir / "docker"
    docker.write_text(DOCKER_MOCK)
    docker.chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text("DATABASE_URL=postgresql://localhost/duna\n")
    backups = tmp_path / "backups"
    result = subprocess.run(
        ["bash", str(ROOT / "infra/backup.sh")],
        env=os.environ
        | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "BACKUP_LOG": str(tmp_path / "backup-args.json"),
            "BACKUP_DIR": str(backups),
            "DUNA_ENV_FILE": str(env_file),
            "DUNA_APP_ENV_FILE": str(tmp_path / "app.env"),
            "DOCKER_LOG": str(docker_log),
            "DATABASE_URL": "postgresql://localhost/duna",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    calls = docker_log.read_text().splitlines()
    assert not [call for call in calls if "\tcp\t" in call]
    assert not list(backups.glob("full-*"))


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


def _mock_backup_bins(bin_dir):
    bin_dir.mkdir(exist_ok=True)
    for name in ("pg_basebackup", "pg_dump", "find", "tar", "gzip", "pg_verifybackup"):
        command = bin_dir / name
        command.write_text("#!/bin/sh\nexit 0\n")
        command.chmod(0o755)
    docker = bin_dir / "docker"
    docker.write_text(DOCKER_MOCK)
    docker.chmod(0o755)


def _run_backup(tmp_path, extra_env):
    env_file = tmp_path / "env"
    env_file.write_text("DATABASE_URL=postgresql://localhost/duna\n")
    return subprocess.run(
        ["bash", str(ROOT / "infra/backup.sh")],
        env=os.environ
        | {
            "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
            "BACKUP_DIR": str(tmp_path / "backups"),
            "DUNA_ENV_FILE": str(env_file),
            "DUNA_APP_ENV_FILE": str(tmp_path / "app.env"),
            "DOCKER_LOG": str(tmp_path / "docker.log"),
            "DATABASE_URL": "postgresql://localhost/duna",
        }
        | extra_env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_an_optional_offsite_copy_receives_the_backup(tmp_path):
    _mock_backup_bins(tmp_path / "bin")
    offsite = tmp_path / "offsite"
    offsite_wal = offsite / "production" / "wal"
    offsite_wal.mkdir(parents=True)
    (offsite_wal / "older").write_bytes(b"preserved")
    local_wal = tmp_path / "backups" / "wal"
    local_wal.mkdir(parents=True)
    (local_wal / "000000010000000000000001").write_bytes(b"wal")
    result = _run_backup(tmp_path, {"DUNA_OFFSITE_DIR": str(offsite)})
    assert result.returncode == 0, result.stderr
    copies = list((offsite / "production").glob("full-*"))
    assert len(copies) == 1
    for name in ("base.tar.gz", "pg_wal.tar.gz", "backup_manifest"):
        assert (copies[0] / name).is_file()
    assert list((offsite / "production").glob("schema-*.sql"))
    assert (offsite / "production" / "wal" / "000000010000000000000001").read_bytes() == b"wal"
    assert (offsite_wal / "older").read_bytes() == b"preserved"


def test_a_missing_offsite_target_fails_the_backup_but_keeps_the_local_copy(tmp_path):
    _mock_backup_bins(tmp_path / "bin")
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory")
    result = _run_backup(tmp_path, {"DUNA_OFFSITE_DIR": str(blocker / "offsite")})
    assert result.returncode != 0
    assert "offsite masolat sikertelen" in result.stderr
    assert list((tmp_path / "backups").glob("full-*"))


def test_offsite_backup_fails_if_local_wal_archive_is_missing(tmp_path):
    _mock_backup_bins(tmp_path / "bin")
    result = _run_backup(tmp_path, {"DUNA_OFFSITE_DIR": str(tmp_path / "offsite")})
    assert result.returncode != 0
    assert "helyi WAL-archivum nem letezik" in result.stderr
    assert "offsite masolat kesz" not in result.stdout
    assert list((tmp_path / "backups").glob("full-*"))
    assert not list((tmp_path / "offsite" / "production").glob("full-*"))


def test_offsite_wal_conflict_preserves_existing_archive_and_reports_failure(tmp_path):
    _mock_backup_bins(tmp_path / "bin")
    find_marker = tmp_path / "find-called"
    (tmp_path / "bin" / "find").write_text(f"#!/bin/sh\ntouch '{find_marker}'\n")
    local_wal = tmp_path / "backups" / "wal"
    local_wal.mkdir(parents=True)
    name = "000000010000000000000001"
    (local_wal / name).write_bytes(b"new")
    offsite_wal = tmp_path / "offsite" / "production" / "wal"
    offsite_wal.mkdir(parents=True)
    (offsite_wal / name).write_bytes(b"old")
    (offsite_wal / "older").write_bytes(b"preserve")

    result = _run_backup(tmp_path, {"DUNA_OFFSITE_DIR": str(tmp_path / "offsite")})
    assert result.returncode != 0
    assert "offsite WAL elter" in result.stderr
    assert "offsite masolat kesz" not in result.stdout
    assert (offsite_wal / name).read_bytes() == b"old"
    assert (offsite_wal / "older").read_bytes() == b"preserve"
    assert list((tmp_path / "backups").glob("full-*"))
    assert not list((tmp_path / "offsite" / "production").glob("full-*"))
    assert not find_marker.exists()
