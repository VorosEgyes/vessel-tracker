"""Közös segédek a deploy scriptek viselkedési tesztjeihez.

A teszt a valódi scripteket futtatja hamis `docker`/`curl`/`ssh`/`gh`/`deploy`
CLI-kkel, és a hívásnaplót vizsgálja — nem a scriptek forrásszövegét.
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[4]
DEPLOY = ROOT / "infra/deploy.sh"
DEPLOY_NAS = ROOT / "infra/deploy-nas.sh"


def write_executable(path: pathlib.Path, body: str) -> pathlib.Path:
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(0o755)
    return path


def extract_function(source: str, name: str) -> str:
    match = re.search(rf"^{name}\(\) \{{.*?^\}}", source, re.S | re.M)
    assert match, f"a {name} függvény nem található a deploy.sh-ban"
    return match.group(0)


def install_crontab(environment: str, cron_dir: pathlib.Path, **extra_env: str) -> None:
    """Az `install_crontab` függvény futtatása ideiglenes cron könyvtárba."""
    function = extract_function(DEPLOY.read_text(), "install_crontab")
    script = "\n".join(["set -euo pipefail", function, "install_crontab"])
    env = dict(os.environ)
    env.update(
        {
            "ENVIRONMENT": environment,
            "DUNA_ENV_FILE": f"/srv/app/{environment}.env",
            "BACKUP_DIR": "/srv/app/backups",
            "POSTGRES_PORT": "55432" if environment == "production" else "5532",
            "API_PORT": "8002" if environment == "production" else "8001",
            "WEB_PORT": "8083" if environment == "production" else "8080",
            "DATA_DIR": f"/srv/app/data-{environment}",
            "DUNA_CRON_DIR": str(cron_dir),
        }
    )
    env.update(extra_env)
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr


_FAKE_DOCKER = r"""
printf '%s\n' "$*" >> "$DOCKER_LOG"
if [ -n "${FAIL_ON:-}" ] && [[ "$*" == *"$FAIL_ON"* ]]; then
  exit 1
fi
case "$*" in
  *"image inspect "*)
    exit "${FAKE_IMAGE_INSPECT_EXIT:-0}" ;;
  *"alembic current"*)
    n=$(cat "$DOCKER_COUNTER" 2>/dev/null || echo 0)
    n=$((n + 1))
    printf '%s\n' "$n" > "$DOCKER_COUNTER"
    if [ "$n" -eq 1 ]; then
      printf '%s\n' "${FAKE_PREVIOUS_REV:-20261230_0054}"
    else
      printf '%s\n' "${FAKE_CURRENT_REV:-20261231_0055} (head)"
    fi ;;
  *"id -u postgres"*)
    printf '%s\n' "${FAKE_POSTGRES_UID:-999}" ;;
  *"test -w /wal"*)
    exit "${FAKE_WAL_EXIT:-0}" ;;
  *"ps -q api"*)
    if [ -n "${FAKE_API_CONTAINER:-}" ]; then printf '%s\n' "$FAKE_API_CONTAINER"; fi
    exit 0 ;;
  *"ps -q web"*)
    if [ -n "${FAKE_WEB_CONTAINER:-}" ]; then printf '%s\n' "$FAKE_WEB_CONTAINER"; fi
    exit 0 ;;
  *"inspect --format"*)
    case "$*" in
      *"${FAKE_API_CONTAINER:-__nincs__}"*) printf '%s\n' "${FAKE_API_IMAGE:-}" ;;
      *"${FAKE_WEB_CONTAINER:-__nincs__}"*) printf '%s\n' "${FAKE_WEB_IMAGE:-}" ;;
      *) exit 1 ;;
    esac ;;
  *"pg_isready"*)
    exit 0 ;;
  *"psql"*)
    case "$*" in
      *"drop-position-partitions"*) printf '0\n' ;;
      *) printf '2\n' ;;
    esac ;;
  *"up -d"*)
    exit "${FAKE_UP_EXIT:-0}" ;;
  *)
    exit 0 ;;
esac
"""

_FAKE_CURL = r"""
printf '%s\n' "$*" >> "$CURL_LOG"
case "$*" in
  *"-w %{http_code}"*)
    printf '%s' "${FAKE_HTTP_CODE:-404}" ;;
  *"/health"*)
    printf '{"status":"ok"}' ;;
  *"/api/v1/vessels?"*)
    printf '{"data":[{"slug":"hajo"}],"meta":{"total":%s}}' "${FAKE_CATALOGUE:-1}" ;;
  *"/api/v1/search"*)
    printf '{"data":[]}' ;;
  *)
    printf '{}' ;;
esac
"""


def run_deploy_sh(
    environment: str,
    tmp_path: pathlib.Path,
    *,
    extra_env: dict[str, str] | None = None,
    image_tag: str = "a" * 40,
) -> tuple[subprocess.CompletedProcess[str], list[str], list[str]]:
    """A valódi `infra/deploy.sh` futtatása hamis `docker`/`curl` CLI-vel."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker_log = tmp_path / "docker.log"
    curl_log = tmp_path / "curl.log"
    write_executable(bin_dir / "docker", _FAKE_DOCKER)
    write_executable(bin_dir / "curl", _FAKE_CURL)

    env_file = tmp_path / "deploy.env"
    env_file.write_text(
        "POSTGRES_PASSWORD=test\n"
        "DATABASE_URL=postgresql://test:test@host/db\n"
        "MIGRATION_DATABASE_URL=postgresql://super:super@host/db\n"
    )
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir(exist_ok=True)
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "DOCKER_LOG": str(docker_log),
            "DOCKER_COUNTER": str(tmp_path / "docker.counter"),
            "CURL_LOG": str(curl_log),
            "DUNA_ENV_FILE": str(env_file),
            "DUNA_APP_ENV_FILE": str(tmp_path / "app.env"),
            "BACKUP_DIR": str(tmp_path / "backups"),
            "DUNA_CRON_DIR": str(cron_dir),
            "IMAGE_TAG": image_tag,
        }
    )
    env.update(extra_env or {})
    result = subprocess.run(
        ["bash", str(DEPLOY), environment],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(ROOT),
        check=False,
    )
    docker_lines = docker_log.read_text().splitlines() if docker_log.exists() else []
    curl_lines = curl_log.read_text().splitlines() if curl_log.exists() else []
    return result, docker_lines, curl_lines


_FAKE_DEPLOY = r"""
printf 'deploy|IMAGE_TAG=%s|WEB_IMAGE_SOURCE=%s|DUNA_ENVIRONMENT=%s|%s\n' \
  "${IMAGE_TAG:-}" "${DUNA_WEB_IMAGE_SOURCE:-}" "${DUNA_ENVIRONMENT:-}" "$*" >> "$DEPLOY_LOG"
exit "${FAKE_DEPLOY_EXIT:-0}"
"""


def run_environment_script(
    script_name: str,
    environment: str,
    tmp_path: pathlib.Path,
    *,
    image_tag: str = "b" * 40,
    env_content: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """A `deploy-staging.sh` / `deploy-production.sh` futtatása temp repóban.

    A script a saját mappájához képest `../`-et használ, ezért egy
    ideiglenes repó-mappába másoljuk, a `deploy`/`curl` CLI-k hamisak.
    """
    repo = tmp_path / "repo"
    (repo / "infra").mkdir(parents=True, exist_ok=True)
    source = (ROOT / "infra" / script_name).read_text()
    target = repo / "infra" / script_name
    target.write_text(source)
    target.chmod(0o755)
    if env_content is not None:
        env_name = "nas-production-env.sh" if environment == "production" else "nas-env.sh"
        (repo / env_name).write_text(env_content)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    deploy_log = tmp_path / "deploy.log"
    curl_log = tmp_path / "curl.log"
    write_executable(bin_dir / "deploy", _FAKE_DEPLOY)
    write_executable(bin_dir / "curl", _FAKE_CURL)
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "DEPLOY_LOG": str(deploy_log),
            "CURL_LOG": str(curl_log),
            "DEPLOY_SHA": image_tag,
        }
    )
    env.update(extra_env or {})
    result = subprocess.run(
        ["bash", str(target)],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(repo),
        check=False,
    )
    lines = deploy_log.read_text().splitlines() if deploy_log.exists() else []
    return result, lines


_FAKE_SSH = r"""
printf 'ssh %s\n' "$*" >> "$CALL_LOG"
last="${@: -1}"
case "$last" in
  *"bash -s --"*)
    printf '\n__DUNA_DEPLOY_DONE__ %s\n' "${FAKE_DEPLOY_RC:-0}"
    exit 0 ;;
  *"setsid bash"*)
    exit "${FAKE_START_RC:-0}" ;;
  *)
    exit 0 ;;
esac
"""

_FAKE_GH = r"""
printf 'gh %s\n' "$*" >> "$CALL_LOG"
if [ "$1 $2" = "auth status" ]; then exit 0; fi
if [ -n "${FAKE_GH_FAIL:-}" ]; then exit 1; fi
case "$2" in
  *"/deployments?environment=production"*) printf '%s' "${FAKE_DEPLOYMENTS:-}" ;;
  *"/statuses"*) printf '%s' "${FAKE_STATUS:-}" ;;
  *"/actions/runs/"*) printf '%s' "${FAKE_RUN:-}" ;;
  *) exit 1 ;;
esac
"""

APPROVAL_SHA = "a" * 40
APPROVAL_URL = "https://github.com/VorosEgyes/vessel-tracker/actions/runs/123456/job/987654"


def run_nas_deploy(
    environment: str,
    tmp_path: pathlib.Path,
    *,
    extra_env: dict[str, str] | None = None,
    approved: bool = True,
    deploy_rc: int = 0,
    sha: str = APPROVAL_SHA,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """A `infra/deploy-nas.sh` futtatása hamis `ssh`/`gh` CLI-vel."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    call_log = tmp_path / "calls.log"
    write_executable(bin_dir / "ssh", _FAKE_SSH)
    write_executable(bin_dir / "gh", _FAKE_GH)
    key = tmp_path / "deploy-key"
    key.write_text("not a real key")
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "CALL_LOG": str(call_log),
            "DEPLOY_SSH_KEY_FILE": str(key),
            "DEPLOY_SHA": sha,
            "FAKE_DEPLOY_RC": str(deploy_rc),
            "FAKE_DEPLOYMENTS": f"8868156895 {sha}\n" if approved else "",
            "FAKE_STATUS": (f"success\t{APPROVAL_URL}\t{APPROVAL_URL}" if approved else ""),
            "FAKE_RUN": (
                f".github/workflows/deploy-production.yml\t{sha}\tsuccess" if approved else ""
            ),
            "DEPLOY_RETRY_SLEEP_SECONDS": "0",
            "DEPLOY_WAIT_SECONDS": "30",
            "DEPLOY_WATCH_SECONDS": "5",
        }
    )
    env.update(extra_env or {})
    result = subprocess.run(
        ["bash", str(DEPLOY_NAS), environment],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(ROOT),
        check=False,
    )
    calls = call_log.read_text().splitlines() if call_log.exists() else []
    return result, calls
