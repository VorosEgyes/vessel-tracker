"""A build- és üzemeltetési automatizálás (retenció, kiadás, rollback,
staging auto-deploy) viselkedése — hamis CLI-kkel, NAS nélkül.

A `docs/uzemeltetes-ujratervezes.md` 3.2/3.4 és a `docs/fejlesztesi-iranyok.md`
29., 32. pontja: a retenció csak a vessel-tracker tageket érinti, a futó
konténerek image-eit soha; a `prune -a` tilos; a `release.sh` preflight →
deploy → ellenőrzés → rollback; az auto-deploy csak az `origin/main`-t
deployolja, a GHCR manifest után, és a hibás SHA-t nem ismétli.
"""

from __future__ import annotations

import os
import pathlib
import re
import signal
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parents[4]
PRUNE = ROOT / "infra/prune-images.sh"
RELEASE = ROOT / "infra/release.sh"
ROLLBACK = ROOT / "infra/rollback-nas.sh"
AUTO_DEPLOY = ROOT / "infra/auto-deploy-staging.sh"
DEPLOY = ROOT / "infra/deploy.sh"

API = "ghcr.io/vorosegyes/vessel-tracker-api"
WEB = "ghcr.io/vorosegyes/vessel-tracker-web"
POSTGRES = "ghcr.io/vorosegyes/vessel-tracker-postgres"

SHA_NEW = "f" * 40
SHA_MID = "e" * 40
SHA_MID2 = "d" * 40
SHA_OLD = "c" * 40
SHA_OLDER = "b" * 40
SHA_OLDEST = "a" * 40


def _write_bin(bin_dir: pathlib.Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text("#!/usr/bin/env bash\n" + body + "\n")
    path.chmod(0o755)


def _run(script: pathlib.Path, args: list[str], env: dict[str, str], cwd: pathlib.Path = ROOT):
    full_env = dict(os.environ) | env
    return subprocess.run(
        ["bash", str(script), *args], capture_output=True, text=True, env=full_env, cwd=cwd
    )


# =====================================================================
# A retenció (infra/prune-images.sh)
# =====================================================================
def _prune_env(
    tmp_path: pathlib.Path, *, in_use_extra: str = ""
) -> tuple[dict[str, str], pathlib.Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    bin_dir.joinpath("docker").write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$FAKE_LOG"\n'
        'case "$1 $2" in\n'
        '  "ps -a") cat "$FAKE_STATE/ps";;\n'
        '  "images --format") cat "$FAKE_STATE/images";;\n'
        '  "image rm") echo "removed $3" >> "$FAKE_LOG";;\n'
        '  "image prune") echo "pruned dangling" >> "$FAKE_LOG";;\n'
        '  "builder prune") echo "pruned builder" >> "$FAKE_LOG";;\n'
        '  *) echo "unexpected: $*" >&2; exit 1;;\n'
        "esac\n"
    )
    bin_dir.joinpath("docker").chmod(0o755)
    state = tmp_path / "state"
    state.mkdir()
    (state / "ps").write_text(
        "\n".join(
            [
                f"{API}:{SHA_NEW}",
                f"{WEB}:staging-{SHA_NEW}",
                f"{WEB}:production-{SHA_NEW}",
                f"{POSTGRES}:{SHA_NEW}",
                "caddy:2-alpine",
                in_use_extra,
            ]
        )
        + "\n"
    )
    (state / "images").write_text(
        "\n".join(
            [
                f"{API}|{SHA_NEW}|a1|2026-12-25 22:24:54 +0100 CET|406MB",
                f"{API}|{SHA_MID}|a2|2026-12-25 21:08:25 +0100 CET|406MB",
                f"{API}|{SHA_MID2}|a3|2026-12-25 20:13:35 +0100 CET|406MB",
                f"{API}|{SHA_OLD}|a4|2026-12-25 16:40:31 +0100 CET|406MB",
                f"{API}|{SHA_OLDER}|a5|2026-12-25 09:41:31 +0100 CET|406MB",
                f"{WEB}|staging-{SHA_NEW}|b1|2026-12-25 22:40:53 +0100 CET|78MB",
                f"{WEB}|staging-latest|b1|2026-12-25 22:40:53 +0100 CET|78MB",
                f"{WEB}|production-{SHA_NEW}|b2|2026-12-25 22:53:00 +0100 CET|78MB",
                f"{WEB}|production-latest|b2|2026-12-25 22:53:00 +0100 CET|78MB",
                f"{WEB}|staging-{SHA_MID}|b3|2026-12-25 21:24:45 +0100 CET|78MB",
                f"{WEB}|production-{SHA_MID}|b4|2026-12-25 21:35:01 +0100 CET|78MB",
                f"{WEB}|staging-{SHA_MID2}|b5|2026-12-25 20:27:10 +0100 CET|78MB",
                f"{WEB}|production-{SHA_MID2}|b6|2026-12-25 20:23:01 +0100 CET|78MB",
                f"{WEB}|staging-{SHA_OLD}|b7|2026-12-25 20:10:38 +0100 CET|78MB",
                f"{WEB}|production-{SHA_OLD}|b8|2026-12-25 18:36:18 +0100 CET|78MB",
                f"{POSTGRES}|{SHA_NEW}|c1|2026-12-21 20:01:05 +0100 CET|719MB",
                f"{POSTGRES}|{SHA_OLD}|c1|2026-12-21 20:01:05 +0100 CET|719MB",
                f"{POSTGRES}|{SHA_OLDER}|c1|2026-12-21 20:01:05 +0100 CET|719MB",
                "plexinc/pms-docker|latest|z1|2026-12-20 10:00:00 +0100 CET|300MB",
                "caddy|2-alpine|z2|2026-12-20 10:00:00 +0100 CET|60MB",
            ]
        )
        + "\n"
    )
    log = tmp_path / "calls"
    log.write_text("")
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE_LOG": str(log),
        "FAKE_STATE": str(state),
    }
    return env, log


def test_prune_dry_run_changes_nothing_and_lists_the_removals(tmp_path):
    env, log = _prune_env(tmp_path)
    result = _run(PRUNE, [], env)
    assert result.returncode == 0, result.stderr
    assert "DRY-RUN" in result.stdout
    # **a dry-run csak olvas** -> nincs `image rm`, nincs prune
    calls = log.read_text()
    assert "image rm" not in calls
    assert "prune" not in calls.replace("images --format", "")
    # **a futó tagek és a legutóbbi 3 + running marad** -> a legrégebbi megy
    removals = result.stdout.split("eltávolítandó")[1]
    assert f"{API}:{SHA_OLDER}" in removals
    assert f"{API}:{SHA_MID}" not in removals
    assert f"{WEB}:staging-{SHA_OLD}" in removals
    assert f"{WEB}:staging-latest" in removals
    assert f"{WEB}:production-latest" in removals
    # **más appok image-ei érintetlenek**
    assert "plexinc" not in result.stdout
    assert "caddy" not in result.stdout


def test_prune_apply_removes_only_vessel_tags_and_never_uses_prune_a(tmp_path):
    env, log = _prune_env(tmp_path)
    result = _run(PRUNE, ["--apply"], env)
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert "image prune -f" in calls
    assert "builder prune -f --filter until=168h" in calls
    # **a `prune -a` TILOS** (a NAS-on más appok image-ei is futnak)
    assert "prune -a" not in calls
    assert "prune --all" not in calls
    removed = [line for line in calls.splitlines() if line.startswith("removed ")]
    # **a futó API/Web/Postgres image nem törlődik**
    assert f"removed {API}:{SHA_NEW}" not in removed
    assert f"removed {WEB}:staging-{SHA_NEW}" not in removed
    assert f"removed {WEB}:production-{SHA_NEW}" not in removed
    assert f"removed {POSTGRES}:{SHA_NEW}" not in removed
    # **a latest tagek és a legrégibb SHA tagek mennek**
    assert f"removed {WEB}:staging-latest" in removed
    assert f"removed {WEB}:production-latest" in removed
    assert f"removed {API}:{SHA_OLDER}" in removed
    assert f"removed {API}:{SHA_OLD}" in removed
    assert f"removed {WEB}:staging-{SHA_OLD}" in removed
    assert f"removed {WEB}:production-{SHA_OLD}" in removed
    # **a legutóbbi 3 megmarad** (a futó tag a legutóbbi, ezért az is a 3-ban van)
    assert f"removed {API}:{SHA_MID}" not in removed
    assert f"removed {API}:{SHA_MID2}" not in removed
    # **más appok image-eihez nem nyúl**
    assert not any("plexinc" in line or "caddy" in line for line in removed)


def test_prune_protects_any_tag_used_by_a_running_or_stopped_container(tmp_path):
    env, log = _prune_env(tmp_path, in_use_extra=f"{WEB}:production-{SHA_OLD}")
    result = _run(PRUNE, ["--apply"], env)
    assert result.returncode == 0, result.stderr
    removed = [line for line in log.read_text().splitlines() if line.startswith("removed ")]
    # a régi tag használatban van (pl. egy leállított konténer) -> nem törölhető
    assert f"removed {WEB}:production-{SHA_OLD}" not in removed


# =====================================================================
# A heti prune cron (infra/deploy.sh install_crontab)
# =====================================================================
def _install_crontab(environment: str, cron_dir: pathlib.Path) -> None:
    source = DEPLOY.read_text()
    match = re.search(r"^install_crontab\(\) \{.*?^\}", source, re.S | re.M)
    assert match, "az install_crontab függvény nem található a deploy.sh-ban"
    script = "\n".join(
        [
            "set -euo pipefail",
            f"ENVIRONMENT={environment}",
            "DUNA_ENV_FILE=/srv/app/.env",
            "BACKUP_DIR=/volume1/docker/duna-staging/backups",
            "POSTGRES_PORT=55432",
            "API_PORT=8001",
            "WEB_PORT=8082",
            "DATA_DIR=/volume1/docker/duna-staging/data",
            f"DUNA_CRON_DIR={cron_dir}",
            match.group(0),
            "install_crontab",
        ]
    )
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_crontab_installs_the_weekly_prune_job(tmp_path):
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    _install_crontab("staging", cron_dir)
    prune_file = cron_dir / "duna-prune"
    assert prune_file.exists()
    content = prune_file.read_text()
    assert "/opt/duna/infra/prune-images.sh --apply" in content
    assert ">> /var/log/duna-prune.log 2>&1" in content
    # **a heti időpont vasárnap** (7 6 * * 0)
    assert "7 6 * * 0 root" in content
    # **a környezeti cronok nem tartalmazzák** (ne fusson kétszer)
    assert "prune-images.sh" not in (cron_dir / "duna-ops").read_text()


# =====================================================================
# A rollback (infra/rollback-nas.sh)
# =====================================================================
def test_rollback_restores_the_previous_api_and_web_tags(tmp_path):
    repo = tmp_path / "repo"
    (repo / "infra").mkdir(parents=True)
    (repo / "infra/rollback-nas.sh").write_text(ROLLBACK.read_text())
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "log"
    # **a nas-env.sh a `deploy` helpert adja** -> a teszt hamis helpert tesz
    # a helyére, ami naplózza a hívást.
    (repo / "nas-env.sh").write_text(
        f'export API_PORT=8001\ndeploy() {{\n  printf "%s\\n" "$*" >> "{log}"\n}}\n'
    )
    _write_bin(bin_dir, "curl", 'echo \'{"status":"ok","database":"ok"}\'')
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}"}
    result = _run(
        repo / "infra/rollback-nas.sh",
        ["staging", SHA_OLD, f"staging-{SHA_OLD}"],
        env,
        cwd=repo,
    )
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert f"IMAGE_TAG={SHA_OLD}" in calls
    assert f"WEB_IMAGE_TAG=staging-{SHA_OLD}" in calls
    assert "docker compose -f infra/compose/staging.yml up -d --no-deps" in calls
    assert "api web" in calls
    assert "a DB sémája változatlan" in result.stdout


def test_rollback_rejects_an_invalid_tag(tmp_path):
    result = _run(ROLLBACK, ["staging", "bad;tag;here"], {})
    assert result.returncode != 0
    assert "érvénytelen" in result.stderr


def _rollback_schema_repo(tmp_path: pathlib.Path, *, failing_downgrade: bool = False):
    repo = tmp_path / "repo"
    (repo / "infra").mkdir(parents=True)
    (repo / "infra/rollback-nas.sh").write_text(ROLLBACK.read_text())
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "log"
    state = tmp_path / "app-staging.env.state"
    state.write_text("20261227_0049\n20261228_0050\n")
    downgrade_rc = 1 if failing_downgrade else 0
    (repo / "nas-env.sh").write_text(
        "export API_PORT=8001\n"
        "export MIGRATION_DATABASE_URL=postgresql://super:super@host/db\n"
        "deploy() {\n"
        f'  printf "%s\\n" "$*" >> "{log}"\n'
        '  case "$*" in\n'
        '    *"ps -q api"*) echo "container-1";;\n'
        '    *"docker inspect"*) echo "ghcr.io/vorosegyes/vessel-tracker-api:newsha";;\n'
        f'    *"alembic downgrade"*) return {downgrade_rc};;\n'
        '    *"rm -f"*) rm -f "${@: -1}";;\n'
        "    *) : ;;\n"
        "  esac\n"
        "}\n"
    )
    _write_bin(bin_dir, "curl", 'echo \'{"status":"ok","database":"ok"}\'')
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "DUNA_APP_ENV_FILE": str(tmp_path / "app-staging.env"),
    }
    return repo, log, state, env


def test_rollback_downgrades_the_schema_before_restoring_the_images(tmp_path):
    repo, log, state, env = _rollback_schema_repo(tmp_path)
    result = _run(
        repo / "infra/rollback-nas.sh",
        ["staging", SHA_OLD, f"staging-{SHA_OLD}"],
        env,
        cwd=repo,
    )
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert "docker inspect --format {{.Config.Image}} container-1" in calls
    assert "IMAGE_TAG=newsha docker compose -f infra/compose/staging.yml stop api" in calls
    assert (
        "IMAGE_TAG=newsha docker compose -f infra/compose/staging.yml run --rm "
        "-e DATABASE_URL=postgresql://super:super@host/db api alembic downgrade 20261227_0049"
        in calls
    )
    assert f"IMAGE_TAG={SHA_OLD}" in calls
    assert calls.index("alembic downgrade") < calls.index("up -d --no-deps")
    assert not state.exists()
    assert "a DB séma visszaállítva: 20261227_0049" in result.stdout


def test_rollback_keeps_the_images_when_the_schema_downgrade_fails(tmp_path):
    repo, log, state, env = _rollback_schema_repo(tmp_path, failing_downgrade=True)
    result = _run(
        repo / "infra/rollback-nas.sh",
        ["staging", SHA_OLD, f"staging-{SHA_OLD}"],
        env,
        cwd=repo,
    )
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert "alembic downgrade 20261227_0049" in calls
    assert f"IMAGE_TAG={SHA_OLD}" in calls
    assert state.exists()
    assert "a DB séma downgrade nem sikerült" in result.stderr
    assert "a DB sémája nem állt vissza" in result.stdout


# =====================================================================
# A staging auto-deploy (infra/auto-deploy-staging.sh)
# =====================================================================
def _auto_deploy_repo(tmp_path: pathlib.Path, *, deploy_rc: int = 0) -> dict[str, str]:
    repo = tmp_path / "repo"
    (repo / "infra").mkdir(parents=True)
    (repo / "infra/deploy-staging.sh").write_text(
        "#!/usr/bin/env bash\n"
        f'echo "deploy-staging ${{DEPLOY_SHA}}" >> "{tmp_path}/deploy.log"\n'
        f"exit {deploy_rc}\n"
    )
    (repo / "infra/rollback-nas.sh").write_text(
        f'#!/usr/bin/env bash\necho "rollback $*" >> "{tmp_path}/deploy.log"\n'
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_bin(
        bin_dir,
        "git",
        'printf "git %s\\n" "$*" >> "$FAKE_LOG"\n'
        'case "$*" in\n'
        '  *"fetch"*) exit 0;;\n'
        '  *"rev-parse origin/main"*) echo "$FAKE_TARGET";;\n'
        "  *) exit 0;;\n"
        "esac\n",
    )
    _write_bin(bin_dir, "flock", 'exit "${FAKE_FLOCK_RC:-0}"')
    _write_bin(
        bin_dir,
        "docker",
        'printf "docker %s\\n" "$*" >> "$FAKE_LOG"\n'
        'case "$1 $2" in\n'
        '  "ps -q") echo "container-1";;\n'
        '  "inspect --format") echo "$FAKE_RUNNING_IMAGE";;\n'
        '  "manifest inspect") exit "${FAKE_MANIFEST_RC:-0}";;\n'
        "  *) exit 0;;\n"
        "esac\n",
    )
    log = tmp_path / "calls"
    log.write_text("")
    return {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "DUNA_REPO_DIR": str(repo),
        "DOCKER_BIN": str(bin_dir / "docker"),
        "DUNA_AUTO_DEPLOY_LOCK": str(tmp_path / "deploy.lock"),
        "DUNA_AUTO_DEPLOY_STATE": str(tmp_path / "failed"),
        "FAKE_LOG": str(log),
        "FAKE_TARGET": SHA_NEW,
        "FAKE_RUNNING_IMAGE": f"{API}:{SHA_OLD}",
    }


def test_auto_deploy_skips_when_main_is_already_running(tmp_path):
    env = _auto_deploy_repo(tmp_path)
    env["FAKE_RUNNING_IMAGE"] = f"{API}:{SHA_NEW}"
    result = _run(AUTO_DEPLOY, [], env, cwd=env["DUNA_REPO_DIR"])
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "deploy.log").exists()
    calls = (tmp_path / "calls").read_text()
    assert "manifest inspect" not in calls


def test_auto_deploy_waits_until_the_image_is_in_the_registry(tmp_path):
    env = _auto_deploy_repo(tmp_path)
    env["FAKE_MANIFEST_RC"] = "1"
    result = _run(AUTO_DEPLOY, [], env, cwd=env["DUNA_REPO_DIR"])
    assert result.returncode == 0, result.stderr
    assert "még nincs a GHCR-ben" in result.stdout
    assert not (tmp_path / "deploy.log").exists()


def test_auto_deploy_deploys_origin_main_after_the_manifest_exists(tmp_path):
    env = _auto_deploy_repo(tmp_path)
    result = _run(AUTO_DEPLOY, [], env, cwd=env["DUNA_REPO_DIR"])
    assert result.returncode == 0, result.stderr
    deployed = (tmp_path / "deploy.log").read_text()
    assert f"deploy-staging {SHA_NEW}" in deployed
    calls = (tmp_path / "calls").read_text()
    assert f"manifest inspect {API}:{SHA_NEW}" in calls
    assert f"checkout --force --quiet {SHA_NEW}" in calls
    assert not (tmp_path / "failed").exists()


def test_auto_deploy_rolls_back_and_does_not_retry_a_failed_sha(tmp_path):
    env = _auto_deploy_repo(tmp_path, deploy_rc=1)
    result = _run(AUTO_DEPLOY, [], env, cwd=env["DUNA_REPO_DIR"])
    assert result.returncode == 1
    deployed = (tmp_path / "deploy.log").read_text()
    assert "rollback staging" in deployed
    assert (
        f"rollback staging {SHA_OLD} staging-{SHA_OLD}" in deployed
        or f"rollback staging {SHA_OLD}" in deployed
    )
    assert (tmp_path / "failed").read_text().strip() == SHA_NEW

    # **a következő ciklusban ugyanaz a SHA nem indul újra**
    result2 = _run(AUTO_DEPLOY, [], env, cwd=env["DUNA_REPO_DIR"])
    assert result2.returncode == 0
    assert (tmp_path / "deploy.log").read_text().count("deploy-staging") == 1


def test_auto_deploy_skips_when_the_deploy_lock_is_held(tmp_path):
    env = _auto_deploy_repo(tmp_path)
    env["FAKE_FLOCK_RC"] = "1"
    result = _run(AUTO_DEPLOY, [], env, cwd=env["DUNA_REPO_DIR"])
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "deploy.log").exists()


# =====================================================================
# A kiadás (infra/release.sh)
# =====================================================================
def _release_env(tmp_path: pathlib.Path, *, deploy_rc: int = 0) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_bin(
        bin_dir,
        "git",
        'printf "git %s\\n" "$*" >> "$FAKE_LOG"\n'
        'case "$*" in\n'
        '  *"rev-parse HEAD"*) echo "$TEST_SHA";;\n'
        '  *"branch -r --contains"*) echo "origin/release/test";;\n'
        "  *) exit 0;;\n"
        "esac\n",
    )
    _write_bin(bin_dir, "gh", 'echo "completed:success"')
    _write_bin(
        bin_dir,
        "ssh",
        'printf "ssh %s\\n" "$*" >> "$FAKE_LOG"\n'
        'last="${@: -1}"\n'
        'case "$last" in\n'
        '  *"bash -s --"*)\n'
        '    printf "\\n__DUNA_DEPLOY_DONE__ %s\\n" "${FAKE_DEPLOY_RC:-0}";;\n'
        '  *"docker inspect --format"*)\n'
        f'    echo "{API}:{SHA_OLD}"; echo "{WEB}:staging-{SHA_OLD}";;\n'
        '  *"curl -fsS http://127.0.0.1"*) echo \'{"status":"ok","database":"ok"}\';;\n'
        '  *"rollback-nas.sh"*) echo "rollback-ok";;\n'
        "  *) exit 0;;\n"
        "esac\n",
    )
    _write_bin(
        bin_dir,
        "curl",
        'case "$*" in\n'
        '  *"-w %{http_code}"*) printf 200;;\n'
        '  *"/api/v1/vessels"*) printf \'{"data":[],"meta":{"total":321}}\';;\n'
        "  *) printf 200;;\n"
        "esac\n",
    )
    key = tmp_path / "key"
    key.write_text("test")
    log = tmp_path / "calls"
    log.write_text("")
    return {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "TEST_SHA": SHA_NEW,
        "FAKE_LOG": str(log),
        "FAKE_DEPLOY_RC": str(deploy_rc),
        "DEPLOY_SSH_KEY_FILE": str(key),
        "STAGING_HOST": "nas.test",
        "STAGING_USER": "user",
        "STAGING_SITE_URL": "https://nas.test:9443",
        "RELEASE_WAIT_SECONDS": "1",
        "RELEASE_POLL_SECONDS": "1",
        "RELEASE_VERIFY_SLEEP_SECONDS": "0",
        "DEPLOY_RETRY_SLEEP_SECONDS": "0",
        "DEPLOY_WAIT_SECONDS": "30",
        "DEPLOY_WATCH_SECONDS": "5",
    }


def test_release_runs_preflight_deploy_and_post_check(tmp_path):
    env = _release_env(tmp_path)
    result = _run(RELEASE, ["staging", SHA_NEW], env)
    assert result.returncode == 0, result.stderr + result.stdout
    calls = (tmp_path / "calls").read_text()
    assert "fetch --quiet origin main" in calls
    assert "merge-base --is-ancestor" in calls
    assert "rollback-nas.sh" not in calls
    assert "deploy-staging.sh" in calls
    assert "kiadás kész" in result.stdout
    assert "katalógus=321" in result.stdout


def test_release_rolls_back_when_the_deploy_fails(tmp_path):
    env = _release_env(tmp_path, deploy_rc=0)
    # a deploy-staging.sh a NAS-on fut: a hamis ssh adja vissza a hibát
    env["FAKE_DEPLOY_RC"] = "1"
    result = _run(RELEASE, ["staging", SHA_NEW], env)
    assert result.returncode != 0
    calls = (tmp_path / "calls").read_text()
    assert f"rollback-nas.sh staging {SHA_OLD} staging-{SHA_OLD}" in calls
    assert "ROLLBACK" in result.stderr


def test_release_rolls_back_when_the_site_is_not_healthy(tmp_path):
    env = _release_env(tmp_path)
    # a site URL nem 200 -> az utólagos ellenőrzés elbukik -> rollback
    _write_bin(
        tmp_path / "bin",
        "curl",
        'case "$*" in\n'
        '  *"-w %{http_code}"*) printf 503;;\n'
        '  *"/api/v1/vessels"*) printf \'{"meta":{"total":0}}\';;\n'
        "  *) printf 503;;\n"
        "esac\n",
    )
    result = _run(RELEASE, ["staging", SHA_NEW], env)
    assert result.returncode != 0
    calls = (tmp_path / "calls").read_text()
    assert f"rollback-nas.sh staging {SHA_OLD} staging-{SHA_OLD}" in calls


def test_release_takes_the_deploy_lock_for_the_rollback(tmp_path):
    """**A rollback is a közös deploy-zár alatt fut** -> nem ír bele egy
    esetleg még futó auto-deployba.
    """
    env = _release_env(tmp_path)
    env["FAKE_DEPLOY_RC"] = "1"
    result = _run(RELEASE, ["staging", SHA_NEW], env)
    assert result.returncode != 0
    calls = (tmp_path / "calls").read_text().splitlines()
    rollback_line = next(line for line in calls if "rollback-nas.sh" in line)
    assert "flock -w 2400 /tmp/duna-deploy.lock" in rollback_line
    assert "cd /opt/duna" in rollback_line
    assert f"rollback-nas.sh staging {SHA_OLD} staging-{SHA_OLD}" in rollback_line


def test_release_does_not_roll_back_when_the_deploy_lock_is_busy(tmp_path):
    """**Ha a zár nem szabadult fel (75), a deploy el sem indult** ->
    nincs mit visszaállítani, a kiadás nem rollbackel.
    """
    env = _release_env(tmp_path)
    env["FAKE_DEPLOY_RC"] = "75"
    result = _run(RELEASE, ["staging", SHA_NEW], env)
    assert result.returncode == 75
    assert "rollback-nas.sh" not in (tmp_path / "calls").read_text()
    assert "nem szabadult fel" in result.stderr


def test_release_does_not_roll_back_when_it_is_interrupted(tmp_path):
    """**Ha a helyi kiadás megszakad (SIGINT), a NAS-i deploy leválasztva
    tovább fut** -> a kiadás `130`-cal kilép, és **nem rollbackel**.
    """
    env = _release_env(tmp_path)
    ready = tmp_path / "watch-ready"
    _write_bin(
        tmp_path / "bin",
        "ssh",
        'printf "ssh %s\\n" "$*" >> "$FAKE_LOG"\n'
        'last="${@: -1}"\n'
        'case "$last" in\n'
        '  *"bash -s --"*)\n'
        '    touch "$WATCH_READY"\n'
        "    exec sleep 30;;\n"
        '  *"docker inspect --format"*)\n'
        f'    echo "{API}:{SHA_OLD}"; echo "{WEB}:staging-{SHA_OLD}";;\n'
        '  *"curl -fsS http://127.0.0.1"*) echo \'{"status":"ok","database":"ok"}\';;\n'
        "  *) exit 0;;\n"
        "esac\n",
    )
    env["WATCH_READY"] = str(ready)
    proc = subprocess.Popen(
        ["bash", str(RELEASE), "staging", SHA_NEW],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=dict(os.environ) | env,
        cwd=str(ROOT),
        start_new_session=True,
    )
    try:
        deadline = time.time() + 20
        while not ready.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert ready.exists(), "a release nem érte el a deploy figyelését"
        os.killpg(os.getpgid(proc.pid), signal.SIGINT)
        out, err = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    assert proc.returncode == 130, (proc.returncode, out, err)
    assert "megszakítva" in err
    assert "rollback-nas.sh" not in (tmp_path / "calls").read_text()


def test_release_rejects_a_sha_that_is_not_on_main(tmp_path):
    env = _release_env(tmp_path)
    _write_bin(
        tmp_path / "bin",
        "git",
        'case "$*" in\n  *"merge-base --is-ancestor"*) exit 1;;\n  *) exit 0;;\nesac\n',
    )
    result = _run(RELEASE, ["staging", SHA_NEW], env)
    assert result.returncode != 0
    assert "origin/main" in result.stderr
    assert "deploy-staging.sh" not in (tmp_path / "calls").read_text()


def test_release_rejects_a_failed_build_run(tmp_path):
    env = _release_env(tmp_path)
    _write_bin(tmp_path / "bin", "gh", 'echo "completed:failure"')
    result = _run(RELEASE, ["staging", SHA_NEW], env)
    assert result.returncode != 0
    assert "build.yml" in result.stderr


def test_release_production_requires_the_approval_gate(tmp_path):
    source = RELEASE.read_text()
    assert "check-production-approval.sh" in source
    assert "release/*" in source
