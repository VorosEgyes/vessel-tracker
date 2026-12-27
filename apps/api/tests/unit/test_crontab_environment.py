"""A crontab környezete (a deploy által generált sorok viselkedése).

A teszt a valódi `install_crontab` függvényt futtatja ideiglenes
cron könyvtárba, és a létrejött fájlok tartalmát vizsgálja — a
környezeti változók, a helyettesített értékek és a napló-prefixek
tényleges megjelenését.
"""

from __future__ import annotations

import os
import pathlib
import subprocess

import pytest

from .deploy_support import ROOT, install_crontab, write_executable


def test_the_crontab_carries_the_environment(tmp_path: pathlib.Path) -> None:
    """A `DUNA_ENVIRONMENT` és a többi env-érték a cron sorában van."""
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    install_crontab("staging", cron_dir, DUNA_OFFSITE_DIR="/volume1/offsite")

    content = (cron_dir / "duna-ops").read_text()
    assert "DUNA_ENVIRONMENT=staging" in content
    assert "DUNA_ENV_FILE=/srv/app/staging.env" in content
    assert "BACKUP_DIR=/srv/app/backups" in content
    assert "DUNA_OFFSITE_DIR=/volume1/offsite" in content
    restore_line = next(line for line in content.splitlines() if "/restore-drill.sh" in line)
    assert "DUNA_OFFSITE_DIR=/volume1/offsite" in restore_line
    assert "@@" not in content


def test_the_placeholders_are_substituted(tmp_path: pathlib.Path) -> None:
    """A heredoc idézőjeles -> a helyettesítés utólag, a tényleges
    értékekkel történik; egyetlen `@@` jelölő sem marad a fájlban."""
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    install_crontab("production", cron_dir, DUNA_OFFSITE_DIR="/volume1/offsite")

    content = (cron_dir / "duna-ops-production").read_text()
    assert "@@" not in content
    assert "@@" not in (cron_dir / "duna-prune").read_text()
    assert "DUNA_ENVIRONMENT=production" in content
    assert "DUNA_ENV_FILE=/srv/app/production.env" in content
    assert "BACKUP_DIR=/srv/app/backups" in content
    assert "DUNA_OFFSITE_DIR=/volume1/offsite" in content
    restore_line = next(line for line in content.splitlines() if "/restore-drill.sh" in line)
    assert "DUNA_OFFSITE_DIR=/volume1/offsite" in restore_line
    assert "POSTGRES_PORT=55432" in content
    assert "API_PORT=8002" in content
    assert "WEB_PORT=8083" in content
    assert "DATA_DIR=/srv/app/data-production" in content


def test_the_log_prefix_is_substituted(tmp_path: pathlib.Path) -> None:
    """A napló neve környezetenként különböző: a staging `duna`,
    a production `duna-production` prefixet kap."""
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    install_crontab("staging", cron_dir)

    content = (cron_dir / "duna-ops").read_text()
    assert "/var/log/duna-backup.log" in content
    assert "/var/log/duna-load-state.log" in content
    assert "/var/log/duna-restore-drill.log" in content
    assert "/var/log/duna-watchdog.log" in content
    assert "/var/log/duna-check-pull.log" in content
    assert "0 9 * * 1" in content
    assert "AIS_DATA_DIR=/volume1/docker/hermes/data/martin/work/ais-data" in content
    assert "@@LOG_PREFIX@@" not in content

    install_crontab("production", cron_dir)
    production = (cron_dir / "duna-ops-production").read_text()
    assert "/var/log/duna-production-backup.log" in production
    assert "/var/log/duna-production-load-state.log" in production
    assert "/var/log/duna-production-restore-drill.log" in production
    assert "/var/log/duna-production-watchdog.log" in production
    assert "/var/log/duna-production-check-pull.log" in production
    assert "@@LOG_PREFIX@@" not in production


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_post_deploy_check_accepts_new_cron_without_logs(
    tmp_path: pathlib.Path, environment: str
) -> None:
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    install_crontab(environment, cron_dir)
    result = subprocess.run(
        ["bash", str(ROOT / "infra/check-ops.sh"), environment],
        capture_output=True,
        text=True,
        env=os.environ | {"DUNA_CRON_DIR": str(cron_dir), "DUNA_LOG_DIR": str(tmp_path / "logs")},
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "naplo meg nem olvashato" in result.stderr
    assert "nem igazolja a sikeres futast" in result.stdout


def test_post_deploy_check_rejects_a_commented_out_job(tmp_path: pathlib.Path) -> None:
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    install_crontab("staging", cron_dir)
    cron = cron_dir / "duna-ops"
    content = cron.read_text()
    cron.write_text(content.replace("47 4 * * 0 root", "# 47 4 * * 0 root"))
    result = subprocess.run(
        ["bash", str(ROOT / "infra/check-ops.sh"), "staging"],
        capture_output=True,
        text=True,
        env=os.environ | {"DUNA_CRON_DIR": str(cron_dir), "DUNA_LOG_DIR": str(tmp_path / "logs")},
        check=False,
    )
    assert result.returncode != 0
    assert "/opt/duna/infra/restore-drill.sh" in result.stderr


def test_the_watchdog_selects_the_compose_by_the_environment(tmp_path: pathlib.Path) -> None:
    """A `watchdog.sh` a `DUNA_ENVIRONMENT` alapján választja a compose
    fájlt: a staging a `staging.yml`-t, a production (és a default) a
    `production.yml`-t adja a docker compose-nak."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    write_executable(bin_dir / "docker", f'printf "%s\\n" "$*" >> "{log}"\n')
    watchdog = ROOT / "infra/watchdog/watchdog.sh"

    for environment, expected in (
        ("staging", "infra/compose/staging.yml"),
        ("production", "infra/compose/production.yml"),
    ):
        log.unlink(missing_ok=True)
        env = dict(os.environ)
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        env["DUNA_ENVIRONMENT"] = environment
        env["DUNA_ENV_FILE"] = f"/srv/app/{environment}.env"
        result = subprocess.run(["bash", str(watchdog)], capture_output=True, text=True, env=env)
        assert result.returncode == 0, result.stderr
        assert f"-f {expected}" in log.read_text()

    log.unlink(missing_ok=True)
    env = dict(os.environ)
    env.pop("DUNA_ENVIRONMENT", None)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    result = subprocess.run(["bash", str(watchdog)], capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr
    assert "-f infra/compose/production.yml" in log.read_text()
