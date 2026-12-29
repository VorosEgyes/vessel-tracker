"""A NAS-on futó staging + production elkülönítése.

**A staging és a production UGYANAZON A NAS-on fut** -> **a megosztott
állapot (a cron-fájl, a `.env`, a portok) ütközne** ->
**a production deploy felülírná a staging cronját** -> **a staging napi
betöltése a production DB-jébe menne** -> **környezetenként külön
cron-fájl és külön `.env` kell**.

**A WEB IMAGE** -> **a registryben lévő image a seedelt (1 hajós)
DB-vel épül** -> **a productionben nem futhat** -> **a web image a
gazdán épül** (a valós API ellen) -> **a `pull` a webet nem érinti**.
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import time

import pytest

from .deploy_support import (
    run_deploy_sh,
    run_environment_script,
    run_nas_deploy,
    write_executable,
)

ROOT = pathlib.Path(__file__).resolve().parents[4]
DEPLOY = ROOT / "infra/deploy.sh"
DEPLOY_NAS = ROOT / "infra/deploy-nas.sh"
DEPLOY_PRODUCTION = ROOT / "infra/deploy-production.sh"
PROXY_STAGING = ROOT / "infra/compose/nas-proxy.yml"
PROXY_PRODUCTION = ROOT / "infra/compose/nas-proxy-production.yml"


def _install_crontab(environment: str, cron_dir: pathlib.Path) -> None:
    """Az `install_crontab` függvényt futtatja egy ideiglenes könyvtárban.

    **A `DUNA_CRON_DIR`** a `/etc/cron.d` helyett egy ideiglenes
    könyvtárba irányítja a telepítést -> **a teszt nem érinti a gazdát**.
    """
    source = DEPLOY.read_text()
    match = re.search(r"^install_crontab\(\) \{.*?^\}", source, re.S | re.M)
    assert match, "az install_crontab függvény nem található a deploy.sh-ban"
    script = "\n".join(
        [
            "set -euo pipefail",
            f"ENVIRONMENT={environment}",
            "DUNA_ENV_FILE=/srv/app/production.env",
            "BACKUP_DIR=/srv/app/backups-production",
            "POSTGRES_PORT=55433",
            "API_PORT=8002",
            "WEB_PORT=8083",
            "DATA_DIR=/srv/app/data-production",
            f"DUNA_CRON_DIR={cron_dir}",
            match.group(0),
            "install_crontab",
        ]
    )
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_production_does_not_overwrite_the_staging_crontab(tmp_path):
    """**A production cronja külön fájlba kerül** -> **a staging cronja
    érintetlen marad** (a `09` §3.1 heti mentése és a napi betöltés).
    """
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()

    _install_crontab("staging", cron_dir)
    staging_file = cron_dir / "duna-ops"
    assert staging_file.exists()
    staging_content = staging_file.read_text()

    _install_crontab("production", cron_dir)
    assert staging_file.read_text() == staging_content
    assert (cron_dir / "duna-ops-production").exists()


def test_the_production_crontab_carries_the_production_values(tmp_path):
    """**A cron sorai a production portjait és fájljait hordozzák** ->
    **a watchdog és a betöltő a production környezetben dolgozik**.
    """
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    _install_crontab("production", cron_dir)

    content = (cron_dir / "duna-ops-production").read_text()
    assert "DUNA_ENVIRONMENT=production" in content
    assert "DUNA_ENV_FILE=/srv/app/production.env" in content
    assert "POSTGRES_PORT=55433" in content
    assert "API_PORT=8002" in content
    assert "WEB_PORT=8083" in content
    assert "/var/log/duna-production-backup.log" in content
    assert "/var/log/duna-production-load-state.log" in content
    assert "/var/log/duna-production-watchdog.log" in content


def test_the_staging_crontab_keeps_its_own_log_files(tmp_path):
    """**A staging naplói a régi nevűek maradnak** -> **a production
    nem írja felül a staging naplóját**.
    """
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    _install_crontab("staging", cron_dir)

    content = (cron_dir / "duna-ops").read_text()
    assert "/var/log/duna-backup.log" in content
    assert "/var/log/duna-load-state.log" in content
    assert "/var/log/duna-watchdog.log" in content


def test_the_cron_jobs_take_the_shared_deploy_lock(tmp_path):
    """**A cron feladatok és a deploy ne fussanak egyszerre** (a 13. pont):
    a mentés, a napi betöltés, a watchdog és a prune megosztott
    (`flock -s`) zárat tartanak a deploy kizáró (`flock -x`) zárával
    szemben a `/tmp/duna-deploy.lock` fájlon.
    """
    cron_dir = tmp_path / "cron.d"
    cron_dir.mkdir()
    _install_crontab("staging", cron_dir)

    content = (cron_dir / "duna-ops").read_text()
    for script in ("backup.sh", "load-state.sh", "restore-drill.sh", "watchdog.sh"):
        line = next(
            row
            for row in content.splitlines()
            if f"/opt/duna/infra/{script}" in row or f"watchdog/{script}" in row
        )
        assert "flock -s -w 1800 /tmp/duna-deploy.lock" in line, line
        assert line.index("flock -s") < line.index("env DUNA_ENVIRONMENT="), line
    prune = (cron_dir / "duna-prune").read_text()
    prune_line = next(row for row in prune.splitlines() if "prune-images.sh" in row)
    assert "flock -s -w 1800 /tmp/duna-deploy.lock /opt/duna/infra/prune-images.sh" in prune_line


def test_the_web_image_is_not_pulled_from_the_registry(tmp_path):
    """**A helyi (a valós DB-vel épített) web image marad** -> a deploy
    `pull` hívásai csak a postgres-t és az api-t érintik, a webet nem.
    """
    result, docker_lines, _ = run_deploy_sh("staging", tmp_path)
    assert result.returncode == 0, result.stderr
    pulls = [line for line in docker_lines if " pull" in line]
    assert pulls
    assert any("postgres api" in line for line in pulls)
    assert all("web" not in line for line in pulls)


def test_a_missing_local_web_image_stops_the_deploy(tmp_path):
    """**A hiányzó helyi web image hiba** -> a deploy a pull után,
    a konténerek leállítása előtt megáll (nem húzza a seedelt image-et).
    """
    result, docker_lines, _ = run_deploy_sh(
        "staging", tmp_path, extra_env={"FAKE_IMAGE_INSPECT_EXIT": "1"}
    )
    assert result.returncode != 0
    assert "helyi web image" in result.stderr
    assert not any("stop api" in line for line in docker_lines)
    assert not any("up -d" in line for line in docker_lines)


def _run_rollback(tmp_path: pathlib.Path, values: dict[str, str]) -> str:
    """**A `rollback` függvényt futtatja egy hamis `docker` CLI-vel** ->
    **a hívásokat naplózza** -> **a teszt a viselkedést ellenőrzi**.
    """
    source = DEPLOY.read_text()
    match = re.search(r"^rollback\(\) \{.*?^\}", source, re.S | re.M)
    assert match, "a rollback függvény nem található a deploy.sh-ban"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    fake_docker = bin_dir / "docker"
    fake_docker.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s|%s|%s\\n" "${{IMAGE_TAG:-}}" "${{WEB_IMAGE_TAG:-}}" "$*" >> "{log}"\n'
    )
    fake_docker.chmod(0o755)
    script = "\n".join(
        [
            "set -euo pipefail",
            *(f"export {key}={value}" for key, value in values.items()),
            match.group(0),
            "rollback",
        ]
    )
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr
    return log.read_text() if log.exists() else ""


def test_the_rollback_restores_the_previous_images_after_the_recreate(tmp_path):
    """**A `docker compose up -d` a régi konténert törli** -> **a
    rollback nem tudja a `docker start`-tal visszahozni** -> **a
    deploy elején megjegyzett image taggel kell újraépíteni az `api`-t
    és a `web`-et**.
    """
    log = _run_rollback(
        tmp_path,
        {
            "COMPOSE": "infra/compose/staging.yml",
            "IMAGE_TAG": "newsha",
            "WEB_IMAGE_TAG": "staging-newsha",
            "PREVIOUS_API_IMAGE": "ghcr.io/vorosegyes/vessel-tracker-api:oldsha",
            "PREVIOUS_API_TAG": "oldsha",
            "PREVIOUS_WEB_IMAGE": "ghcr.io/vorosegyes/vessel-tracker-web:staging-oldsha",
            "PREVIOUS_WEB_TAG": "staging-oldsha",
        },
    )
    lines = log.splitlines()
    assert (
        "oldsha|staging-newsha|compose -f infra/compose/staging.yml up -d --no-deps "
        "--wait --wait-timeout 120 api" in lines
    )
    assert "newsha|staging-oldsha|compose -f infra/compose/staging.yml up -d --no-deps web" in lines
    assert not any(" start " in line for line in lines)


def test_the_rollback_does_nothing_on_a_fresh_install(tmp_path):
    """**Első telepítéskor nincs korábbi image** -> **a rollback nem
    indít semmit**.
    """
    log = _run_rollback(
        tmp_path,
        {
            "COMPOSE": "infra/compose/staging.yml",
            "IMAGE_TAG": "newsha",
            "WEB_IMAGE_TAG": "staging-newsha",
            "PREVIOUS_API_IMAGE": "",
            "PREVIOUS_API_TAG": "",
            "PREVIOUS_WEB_IMAGE": "",
            "PREVIOUS_WEB_TAG": "",
        },
    )
    assert log == ""


def _run_rollback_process(tmp_path: pathlib.Path, values: dict[str, str], docker_extra: str = ""):
    """A `rollback` függvény futtatása hamis `docker` CLI-vel (a kimenet is kell)."""
    source = DEPLOY.read_text()
    match = re.search(r"^rollback\(\) \{.*?^\}", source, re.S | re.M)
    assert match, "a rollback függvény nem található a deploy.sh-ban"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    fake_docker = bin_dir / "docker"
    fake_docker.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s|%s|%s\\n" "${{IMAGE_TAG:-}}" "${{WEB_IMAGE_TAG:-}}" "$*" >> "{log}"\n'
        + docker_extra
    )
    fake_docker.chmod(0o755)
    script = "\n".join(
        [
            "set -euo pipefail",
            *(f"export {key}={value}" for key, value in values.items()),
            match.group(0),
            "rollback",
        ]
    )
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)
    return result, (log.read_text() if log.exists() else "")


def test_the_rollback_downgrades_the_schema_before_the_old_images(tmp_path):
    """**A migráció után a régi kód nem futhat az új sémán** -> a rollback
    az új image-dzsel a korábbi Alembic-revízióra downgradel, aztán állítja
    vissza a régi image-eket (a 12. pont).
    """
    state = tmp_path / "app.env.state"
    state.write_text("20261227_0049\n20261228_0050\n")
    result, log = _run_rollback_process(
        tmp_path,
        {
            "COMPOSE": "infra/compose/staging.yml",
            "IMAGE_TAG": "newsha",
            "WEB_IMAGE_TAG": "staging-newsha",
            "PREVIOUS_API_IMAGE": "ghcr.io/vorosegyes/vessel-tracker-api:oldsha",
            "PREVIOUS_API_TAG": "oldsha",
            "PREVIOUS_WEB_IMAGE": "ghcr.io/vorosegyes/vessel-tracker-web:staging-oldsha",
            "PREVIOUS_WEB_TAG": "staging-oldsha",
            "SCHEMA_UPGRADED": "1",
            "PREVIOUS_REVISION": "20261227_0049",
            "CURRENT_REVISION": "20261228_0050",
            "MIGRATION_DATABASE_URL": "postgresql://super:super@host/db",
            "STATE_FILE": str(state),
        },
    )
    assert result.returncode == 0, result.stderr
    lines = log.splitlines()
    downgrade = [
        index for index, line in enumerate(lines) if "api alembic downgrade 20261227_0049" in line
    ]
    assert downgrade, lines
    assert lines[downgrade[0]].startswith("newsha|staging-newsha|")
    assert "DATABASE_URL=postgresql://super:super@host/db" in lines[downgrade[0]]
    restore = [index for index, line in enumerate(lines) if "up -d --no-deps" in line]
    assert restore and downgrade[0] < restore[0]
    assert any(line.startswith("oldsha|staging-newsha|") for line in lines)
    assert "a DB sema visszaallitva: 20261227_0049" in result.stdout
    assert not state.exists()


def test_the_rollback_still_restores_the_images_when_the_downgrade_fails(tmp_path):
    state = tmp_path / "app.env.state"
    state.write_text("20261227_0049\n20261228_0050\n")
    result, log = _run_rollback_process(
        tmp_path,
        {
            "COMPOSE": "infra/compose/staging.yml",
            "IMAGE_TAG": "newsha",
            "WEB_IMAGE_TAG": "staging-newsha",
            "PREVIOUS_API_IMAGE": "ghcr.io/vorosegyes/vessel-tracker-api:oldsha",
            "PREVIOUS_API_TAG": "oldsha",
            "PREVIOUS_WEB_IMAGE": "",
            "PREVIOUS_WEB_TAG": "",
            "SCHEMA_UPGRADED": "1",
            "PREVIOUS_REVISION": "20261227_0049",
            "CURRENT_REVISION": "20261228_0050",
            "MIGRATION_DATABASE_URL": "postgresql://super:super@host/db",
            "STATE_FILE": str(state),
        },
        docker_extra='if [[ "$*" == *"alembic downgrade"* ]]; then exit 1; fi\n',
    )
    assert result.returncode == 0, result.stderr
    lines = log.splitlines()
    assert any("api alembic downgrade 20261227_0049" in line for line in lines)
    assert any(line.startswith("oldsha|staging-newsha|") for line in lines)
    assert "FIGYELEM: a DB sema downgrade nem sikerult" in result.stderr
    assert "FIGYELEM: a DB sema downgrade nem sikerult" not in result.stdout
    assert state.exists()


def test_the_deploy_records_the_revision_and_rolls_back_the_schema(tmp_path):
    """**A deploy a migráció előtti és utáni revíziót összeveti** -> ha
    változott, az állapotfájlba írja, és egy későbbi hiba esetén a
    rollback a korábbi revízióra downgradel.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    counter = tmp_path / "counter"
    docker = bin_dir / "docker"
    docker.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$CALLS"\n'
        'case "$*" in\n'
        '  *"alembic current"*)\n'
        '    n=$(cat "$COUNTER" 2>/dev/null || echo 0)\n'
        '    echo $((n + 1)) > "$COUNTER"\n'
        '    if [ "$n" = "0" ]; then echo "20261227_0049"; else echo "20261228_0050 (head)"; fi;;\n'
        "esac\n"
        "exit 0\n"
    )
    docker.chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text(
        "POSTGRES_PASSWORD=test\n"
        "DATABASE_URL=postgresql://test:test@host/db\n"
        "MIGRATION_DATABASE_URL=postgresql://super:super@host/db\n"
    )
    app_env = tmp_path / "app.env"
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory\n")
    result = subprocess.run(
        ["bash", str(DEPLOY), "staging"],
        env=os.environ
        | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CALLS": str(calls),
            "COUNTER": str(counter),
            "DUNA_ENV_FILE": str(env_file),
            "DUNA_APP_ENV_FILE": str(app_env),
            "BACKUP_DIR": str(tmp_path),
            "DUNA_CRON_DIR": str(blocked),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    log = calls.read_text()
    assert log.count("api alembic current") == 2
    assert "api alembic upgrade head" in log
    assert "api alembic downgrade 20261227_0049" in log
    assert log.index("api alembic upgrade head") < log.index("api alembic downgrade 20261227_0049")
    assert not (tmp_path / "app.env.state").exists()
    assert "a DB sema visszaallitva: 20261227_0049" in result.stdout


def test_the_previous_image_is_read_before_the_containers_are_stopped(tmp_path):
    """**A korábbi image tagjét a recreate ELŐTT kell megjegyezni** ->
    **a `docker compose stop api` és az `up -d` után már nincs régi
    konténer** -> a hívásnaplóban a `ps`/`inspect` megelőzi a `stop`-ot.
    """
    result, docker_lines, _ = run_deploy_sh(
        "staging",
        tmp_path,
        extra_env={
            "FAKE_API_CONTAINER": "api-old-container",
            "FAKE_WEB_CONTAINER": "web-old-container",
            "FAKE_API_IMAGE": "ghcr.io/vorosegyes/vessel-tracker-api:oldsha",
            "FAKE_WEB_IMAGE": "ghcr.io/vorosegyes/vessel-tracker-web:staging-oldsha",
        },
    )
    assert result.returncode == 0, result.stderr
    ps = next(i for i, line in enumerate(docker_lines) if "ps -q api" in line)
    capture = next(
        i
        for i, line in enumerate(docker_lines)
        if "inspect --format" in line and "api-old-container" in line
    )
    stop = next(i for i, line in enumerate(docker_lines) if "stop api" in line)
    up = next(
        i
        for i, line in enumerate(docker_lines)
        if "up -d --wait --wait-timeout 180 postgres" in line
    )
    assert ps < capture < stop < up
    assert not any(" start " in line for line in docker_lines)


def test_the_production_has_its_own_proxy_project():
    """**A két proxy külön compose projekt** -> **a staging proxyja és a
    production proxyja nem ütközik** -> a compose fájlok projektneve
    eltérő.
    """
    yaml = pytest.importorskip("yaml")
    staging = yaml.safe_load(PROXY_STAGING.read_text())
    production = yaml.safe_load(PROXY_PRODUCTION.read_text())
    assert staging["name"] == "duna-staging"
    assert production["name"] == "duna-production"
    assert "proxy" in staging["services"]
    assert "proxy" in production["services"]


def test_the_wal_directory_gets_the_postgres_ownership(tmp_path):
    """**A WAL archívumot a postgres felhasználó írja** -> a deploy a
    postgres image-ből kérdezi a UID-et, majd a postgres felhasználóként
    ellenőrzi az írhatóságot; a WAL könyvtár a BACKUP_DIR alatt jön létre.
    """
    result, docker_lines, _ = run_deploy_sh(
        "staging", tmp_path, extra_env={"FAKE_POSTGRES_UID": "999"}
    )
    assert result.returncode == 0, result.stderr
    uid_calls = [line for line in docker_lines if "id -u postgres" in line]
    assert len(uid_calls) == 1
    assert "vessel-tracker-postgres" in uid_calls[0]
    wal_calls = [line for line in docker_lines if "test -w /wal" in line]
    assert len(wal_calls) == 1
    assert "--user postgres" in wal_calls[0]
    assert (tmp_path / "backups" / "wal").is_dir()


def test_an_unwritable_wal_directory_stops_the_deploy_with_the_uid(tmp_path):
    """**A nem írható WAL könyvtár hiba** -> a deploy az UID-et kiírja,
    de nem indít újabb `docker run`-t a hibaüzenet miatt, és a migráció
    el sem indul.
    """
    result, docker_lines, _ = run_deploy_sh(
        "staging",
        tmp_path,
        extra_env={"FAKE_POSTGRES_UID": "999", "FAKE_WAL_EXIT": "1"},
    )
    assert result.returncode != 0
    assert "WAL archivum nem irhato" in result.stderr
    assert "999" in result.stderr
    assert len([line for line in docker_lines if "id -u postgres" in line]) == 1
    assert not any("alembic" in line for line in docker_lines)


PRODUCTION_ENV = "API_PORT=8002\nVT_SITE_ADDRESS=https://duna.example.test\nIMAGE_TAG=stale\n"


def test_the_production_deploy_builds_the_web_image_locally_after_the_api_bootstrap(
    tmp_path,
):
    """**A web image a NAS-on épül** (a valós DB ellen) -> a production
    deploy előbb a DB-t és az API-t hozza fel (`--api-only`), utána
    buildel `production-<sha>` taggel (`--latest-tag` nélkül), utána
    `DUNA_WEB_IMAGE_SOURCE=local`-lal deployol, végül a production
    proxyt indítja. A `nas-production-env.sh` régi `IMAGE_TAG`-jét a
    `DEPLOY_SHA` felülírja.
    """
    sha = "c" * 40
    result, lines = run_environment_script(
        "deploy-production.sh",
        "production",
        tmp_path,
        image_tag=sha,
        env_content=PRODUCTION_ENV,
        extra_env={"FAKE_CATALOGUE": "1"},
    )
    assert result.returncode == 0, result.stderr
    assert all(f"IMAGE_TAG={sha}" in line for line in lines)
    assert lines[0].endswith("./infra/deploy.sh production --api-only")
    build_index = next(i for i, line in enumerate(lines) if "build_web_image.py" in line)
    build = lines[build_index]
    assert f"vessel-tracker-web:production-{sha}" in build
    assert "--latest-tag" not in build
    assert "--site-url https://duna.example.test" in build
    assert "--public-api-base-url https://duna.example.test" in build
    assert "--build-api-base-url http://127.0.0.1:8002" in build
    assert not any("load-state.sh" in line for line in lines)
    deploy_index = next(
        i
        for i, line in enumerate(lines)
        if "./infra/deploy.sh production" in line and "--api-only" not in line
    )
    assert "WEB_IMAGE_SOURCE=local" in lines[deploy_index]
    assert build_index < deploy_index
    assert any("nas-proxy-production.yml up -d" in line for line in lines)


def test_the_production_deploy_loads_the_state_when_the_catalogue_is_empty(tmp_path):
    """**A web image buildnek nem lehet üres a katalógus** -> üres
    katalógusnál a deploy `DUNA_ENVIRONMENT=production`-nal futtatja a
    napi betöltőt a build ELŐTT.
    """
    sha = "c" * 40
    result, lines = run_environment_script(
        "deploy-production.sh",
        "production",
        tmp_path,
        image_tag=sha,
        env_content=PRODUCTION_ENV,
        extra_env={"FAKE_CATALOGUE": "0"},
    )
    assert result.returncode == 0, result.stderr
    load_index = next(i for i, line in enumerate(lines) if "load-state.sh" in line)
    assert "DUNA_ENVIRONMENT=production" in lines[load_index]
    build_index = next(i for i, line in enumerate(lines) if "build_web_image.py" in line)
    assert load_index < build_index


def test_the_production_deploy_requires_the_environment_file(tmp_path):
    """**A `nas-production-env.sh` nélkül a deploy nem indul.**"""
    result, lines = run_environment_script(
        "deploy-production.sh", "production", tmp_path, env_content=None
    )
    assert result.returncode != 0
    assert lines == []


def test_the_lan_deploy_checks_the_production_approval_before_ssh(tmp_path):
    """**A production deploy a LAN-on fut** -> **a jóváhagyást (a
    GitHub environment reviewer) a LAN-on futó deploynek is ellenőriznie
    kell** -> a jóváhagyás után a deploy a NAS-on leválasztva indul
    (`setsid`, `deploy-nas-run.sh`), a helyi oldal a státuszt figyeli.
    """
    result, calls = run_nas_deploy(
        "production",
        tmp_path,
        extra_env={"PRODUCTION_BRANCH": "release/nas-production"},
        approved=True,
    )
    assert result.returncode == 0, result.stderr
    gh_calls = [line for line in calls if line.startswith("gh ")]
    ssh_calls = [line for line in calls if line.startswith("ssh ")]
    assert any(
        line.startswith(
            "gh api repos/VorosEgyes/vessel-tracker/deployments?environment=production&sha="
        )
        for line in gh_calls
    )
    assert len(ssh_calls) == 3
    assert calls.index(gh_calls[0]) < calls.index(ssh_calls[0])
    assert "cat > '/tmp/duna-deploy-run-production.sh'" in ssh_calls[0]
    start = ssh_calls[1]
    assert "setsid bash '/tmp/duna-deploy-run-production.sh'" in start
    assert "'production'" in start
    assert "'" + "a" * 40 + "'" in start
    assert "'release/nas-production'" in start
    assert "'infra/deploy-production.sh'" in start
    assert "ServerAliveInterval=30" in start
    assert "bash -s -- " in ssh_calls[2]


def test_the_lan_deploy_does_not_ssh_without_approval(tmp_path):
    """Jóváhagyás nélkül a production deploy el sem indul (nincs SSH)."""
    result, calls = run_nas_deploy(
        "production",
        tmp_path,
        extra_env={"PRODUCTION_BRANCH": "release/nas-production"},
        approved=False,
    )
    assert result.returncode != 0
    assert not any(line.startswith("ssh ") for line in calls)


def test_the_lan_staging_deploy_starts_the_detached_runner_on_main(tmp_path):
    """A staging a `main` branchről megy, a jóváhagyás-kaput nem hívja; a
    deploy a NAS-on leválasztva indul (`setsid`), a futtató a 40 perces
    lock-várakozást és a státusz-/naplófájlokat kapja.
    """
    result, calls = run_nas_deploy("staging", tmp_path)
    assert result.returncode == 0, result.stderr
    ssh_calls = [line for line in calls if line.startswith("ssh ")]
    assert len(ssh_calls) == 3
    start = ssh_calls[1]
    assert "setsid bash '/tmp/duna-deploy-run-staging.sh'" in start
    assert "'" + "a" * 40 + "'" in start
    assert "'main'" in start
    assert "'infra/deploy-staging.sh'" in start
    assert "'/tmp/duna-deploy.lock' '2400'" in start
    assert "'/tmp/duna-deploy-staging.status'" in start
    assert "'/tmp/duna-deploy-staging.log'" in start
    assert not any(line.startswith("gh ") for line in calls)


def test_the_lan_deploy_uses_the_configured_lock_wait(tmp_path):
    """A lock-várakozás a `DEPLOY_LOCK_WAIT_SECONDS`-ből jön (a default
    2400 s) -> a futtató ezt kapja argumentumként.
    """
    result, calls = run_nas_deploy(
        "staging", tmp_path, extra_env={"DEPLOY_LOCK_WAIT_SECONDS": "2700"}
    )
    assert result.returncode == 0, result.stderr
    start = next(line for line in calls if line.startswith("ssh ") and "setsid bash" in line)
    assert "'/tmp/duna-deploy.lock' '2700'" in start


def test_the_lan_deploy_propagates_the_remote_failure(tmp_path):
    """**A NAS-i deploy hibakódja a helyi oldalig eljut** -> a figyelő a
    státuszfájlból adja vissza; a hibaüzenet a környezetet nevezi meg.
    """
    result, _ = run_nas_deploy(
        "production",
        tmp_path,
        extra_env={"PRODUCTION_BRANCH": "release/nas-production"},
        deploy_rc=7,
    )
    assert result.returncode == 7
    assert "HIBA: a production deploy elbukott" in result.stderr


def test_the_lan_deploy_reports_a_busy_lock_as_75(tmp_path):
    """**Ha a deploy lock nem szabadul fel, a deploy el sem indul** ->
    a `75` kilépőkód jelzi (a `release.sh` ilyenkor nem rollbackel).
    """
    result, _ = run_nas_deploy("staging", tmp_path, deploy_rc=75)
    assert result.returncode == 75
    assert "nem szabadult fel" in result.stderr


def test_the_lan_deploy_reconnects_after_a_dropped_watch(tmp_path):
    """**Ha a figyelő SSH kapcsolata megszakad, a NAS-i deploy leválasztva
    tovább fut** -> a helyi oldal újracsatlakozik, a napló a folytatott
    byte-offsettől folytatódik, és a státuszból kapja az eredményt.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    call_log = tmp_path / "calls.log"
    watch_count = tmp_path / "watch.count"
    write_executable(
        bin_dir / "ssh",
        'printf "ssh %s\\n" "$*" >> "$CALL_LOG"\n'
        'last="${@: -1}"\n'
        'case "$last" in\n'
        '  *"bash -s --"*)\n'
        '    n=$(cat "$WATCH_COUNT" 2>/dev/null || echo 0)\n'
        "    n=$((n + 1))\n"
        '    printf "%s\\n" "$n" > "$WATCH_COUNT"\n'
        '    if [ "$n" -eq 1 ]; then printf "first line\\n"; exit 255; fi\n'
        '    printf "\\n__DUNA_DEPLOY_DONE__ 0\\n"\n'
        "    exit 0;;\n"
        "  *) exit 0;;\n"
        "esac\n",
    )
    write_executable(bin_dir / "gh", "exit 0\n")
    key = tmp_path / "key"
    key.write_text("test")
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "CALL_LOG": str(call_log),
            "WATCH_COUNT": str(watch_count),
            "DEPLOY_SSH_KEY_FILE": str(key),
            "DEPLOY_SHA": "a" * 40,
            "DEPLOY_RETRY_SLEEP_SECONDS": "0",
            "DEPLOY_WATCH_SECONDS": "5",
            "DEPLOY_WAIT_SECONDS": "30",
        }
    )
    result = subprocess.run(
        ["bash", str(DEPLOY_NAS), "staging"],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(ROOT),
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "first line" in result.stdout
    assert watch_count.read_text().strip() == "2"
    ssh_calls = [line for line in call_log.read_text().splitlines() if line.startswith("ssh ")]
    assert len(ssh_calls) == 4
    # az első figyelő 10 karakter + sorvég = 11 byte-ot írt ki -> a folytatás innen megy
    assert "'11'" in ssh_calls[3]


def test_the_lan_deploy_keeps_the_ssh_connection_alive(tmp_path):
    """A rövid hálózati szünet ne szakítsa meg a figyelést: a keepalive
    opciók az SSH hívásokon ott vannak.
    """
    result, calls = run_nas_deploy("staging", tmp_path)
    assert result.returncode == 0, result.stderr
    ssh_calls = [line for line in calls if line.startswith("ssh ")]
    assert ssh_calls
    assert all("ServerAliveInterval=30" in call for call in ssh_calls)
    assert all("ServerAliveCountMax=10" in call for call in ssh_calls)


@pytest.mark.parametrize(
    ("environment", "sha", "extra_env"),
    [
        ("staging", "not-a-sha", {}),
        ("production", "a" * 40, {"PRODUCTION_BRANCH": "release/nas product"}),
        ("staging", "a" * 40, {"STAGING_HOST": "bad host"}),
        ("staging", "a" * 40, {"STAGING_USER": "bad user"}),
        ("staging", "a" * 40, {"DEPLOY_LOCK_WAIT_SECONDS": "15perc"}),
        ("prod", "a" * 40, {}),
    ],
)
def test_the_deploy_values_are_validated_before_the_ssh_command(
    tmp_path, environment, sha, extra_env
):
    """**Egy oda nem tartozó érték shell parancsként futna a NAS-on** ->
    a deploy a hibás SHA-t, brancht, hostot, usert vagy környezetet az
    SSH hívás előtt elutasítja.
    """
    result, calls = run_nas_deploy(
        environment, tmp_path, sha=sha, extra_env=extra_env, approved=True
    )
    assert result.returncode != 0
    assert not any(line.startswith("ssh ") for line in calls)


RUNNER = ROOT / "infra/deploy-nas-run.sh"
WATCH = ROOT / "infra/deploy-nas-watch.sh"


def _run_nas_runner(
    tmp_path: pathlib.Path,
    *,
    branch: str = "main",
    remote_script: str = "infra/deploy-staging.sh",
    deploy_rc: int = 0,
    flock_rc: int = 0,
    git_fail: str = "",
):
    """A `deploy-nas-run.sh` futtatása ideiglenes repóval, hamis git/flock CLI-vel."""
    repo = tmp_path / "repo"
    (repo / "infra").mkdir(parents=True)
    deploy_log = tmp_path / "deploy.log"
    git_log = tmp_path / "git.log"
    (repo / remote_script).write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s|%s\\n" "{remote_script}" "$DEPLOY_SHA" >> "{deploy_log}"\n'
        f"exit {deploy_rc}\n"
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(
        bin_dir / "git",
        'printf "git %s\\n" "$*" >> "$GIT_LOG"\n'
        'if [ -n "$GIT_FAIL" ] && [[ "$*" == *"$GIT_FAIL"* ]]; then exit 1; fi\n'
        "exit 0\n",
    )
    write_executable(
        bin_dir / "flock",
        'printf "flock %s\\n" "$*" >> "$GIT_LOG"\nexit "${FAKE_FLOCK_RC:-0}"\n',
    )
    status = tmp_path / "status"
    pid = tmp_path / "pid"
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "DUNA_REPO_DIR": str(repo),
            "GIT_LOG": str(git_log),
            "GIT_FAIL": git_fail,
            "FAKE_FLOCK_RC": str(flock_rc),
        }
    )
    result = subprocess.run(
        [
            "bash",
            str(RUNNER),
            "staging",
            "a" * 40,
            branch,
            remote_script,
            str(tmp_path / "deploy.lock"),
            "2400",
            str(status),
            str(pid),
            "run-1",
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(tmp_path),
        check=False,
    )
    git_calls = git_log.read_text().splitlines() if git_log.exists() else []
    deployed = deploy_log.read_text().splitlines() if deploy_log.exists() else []
    return result, git_calls, deployed, status, pid


def test_the_runner_deploys_the_sha_and_writes_the_status(tmp_path):
    """**A leválasztott futtató a NAS-on** a kívánt SHA-t `--force`-szal
    checkoutolja (az untracked segédfájlok miatt), lefuttatja a deploy
    scriptet, a státuszfájlba `<run_id> <rc>` kerül, a pid fájl törlődik;
    `main` branchnél nem állítja vissza a checkoutot.
    """
    result, git_calls, deployed, status, pid = _run_nas_runner(tmp_path)
    assert result.returncode == 0, result.stderr
    assert deployed == [f"infra/deploy-staging.sh|{'a' * 40}"]
    assert status.read_text() == "run-1 0\n"
    assert not pid.exists()
    assert "flock -w 2400 9" in git_calls
    assert "git fetch --quiet origin main" in git_calls
    assert "git checkout -- ." in git_calls
    assert f"git checkout --force --quiet {'a' * 40}" in git_calls
    assert "git checkout --force --quiet origin/main" not in git_calls
    assert git_calls.index("git checkout -- .") < git_calls.index(
        f"git checkout --force --quiet {'a' * 40}"
    )


def test_the_runner_restores_the_main_checkout_after_a_failed_production_deploy(tmp_path):
    """**A production deploy után (sikeres és hibás esetben is) a checkout
    visszaáll a `main`-re**, a hibakód megőrzésével; a visszaállítás még a
    lock alatt történik.
    """
    result, git_calls, deployed, status, _ = _run_nas_runner(
        tmp_path,
        branch="release/nas-production",
        remote_script="infra/deploy-production.sh",
        deploy_rc=7,
    )
    assert result.returncode == 7
    assert status.read_text() == "run-1 7\n"
    assert deployed == [f"infra/deploy-production.sh|{'a' * 40}"]
    assert "git checkout --force --quiet origin/main" in git_calls
    assert git_calls.index("git checkout --force --quiet origin/main") > git_calls.index(
        f"git checkout --force --quiet {'a' * 40}"
    )


def test_the_runner_reports_the_lock_timeout_without_deploying(tmp_path):
    """**Ha a deploy lock 2400 s alatt nem szabadul fel** -> a státuszba
    `75` kerül, és a deploy (checkout, deploy script) el sem indul.
    """
    result, git_calls, deployed, status, _ = _run_nas_runner(tmp_path, flock_rc=1)
    assert result.returncode == 75
    assert status.read_text() == "run-1 75\n"
    assert deployed == []
    assert not any("fetch" in call for call in git_calls)


def test_the_runner_reports_a_failed_checkout(tmp_path):
    """**A sikertelen checkout** -> a státusz `1`, a deploy script nem fut."""
    result, git_calls, deployed, status, _ = _run_nas_runner(tmp_path, git_fail="checkout --force")
    assert result.returncode == 1
    assert status.read_text() == "run-1 1\n"
    assert deployed == []
    assert not any("checkout --force --quiet origin/main" in call for call in git_calls)


def test_the_watch_streams_the_log_and_returns_the_status(tmp_path):
    """**A figyelő a napló kimenetét közvetíti és a státuszfájlból adja
    vissza a deploy eredményét** (a `__DUNA_DEPLOY_DONE__ <rc>` markerrel).
    """
    log = tmp_path / "deploy.log"
    log.write_text("first line\n")
    status = tmp_path / "status"
    pid = tmp_path / "pid"
    proc = subprocess.Popen(
        ["bash", str(WATCH), "run-1", str(status), str(log), str(pid), "0", "10"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(0.7)
    with log.open("a") as handle:
        handle.write("second line\n")
    status.write_text("run-1 0\n")
    out, err = proc.communicate(timeout=15)
    assert proc.returncode == 0, err
    assert "first line" in out
    assert "second line" in out
    assert "__DUNA_DEPLOY_DONE__ 0" in out


def test_the_watch_reports_a_lost_runner(tmp_path):
    """**Ha a futtató státusz nélkül eltűnik (pl. SIGKILL)** -> a figyelő
    `__DUNA_DEPLOY_LOST__`-ot jelez, nem vár a teljes időkorlátig.
    """
    log = tmp_path / "deploy.log"
    log.write_text("")
    dead = subprocess.Popen(["true"])
    dead.wait()
    pid = tmp_path / "pid"
    pid.write_text(f"{dead.pid}\n")
    result = subprocess.run(
        ["bash", str(WATCH), "run-1", str(tmp_path / "status"), str(log), str(pid), "0", "10"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0
    assert "__DUNA_DEPLOY_LOST__" in result.stdout


def test_the_approval_check_queries_the_production_environment_for_the_sha(tmp_path):
    """**A jóváhagyás a `production` environment deploymentjeiben van** ->
    a kapu a `production` environmentre és a SHA-ra szűrve kérdez, a
    deployment státuszát és a hozzá tartozó Actions futást is ellenőrzi.
    """
    result = _gate_with_fake_gh(
        tmp_path,
        deployments=f"8868156895 {APPROVAL_SHA}\n",
        status=f"success\t{APPROVAL_URL}\t{APPROVAL_URL}",
        run=f".github/workflows/deploy-production.yml\t{APPROVAL_SHA}\tsuccess",
    )
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "gh.log").read_text().splitlines()
    assert any(f"deployments?environment=production&sha={APPROVAL_SHA}" in call for call in calls)
    assert any("/deployments/8868156895/statuses" in call for call in calls)
    assert any("/actions/runs/123456" in call for call in calls)


APPROVAL_SHA = "a" * 40
APPROVAL_URL = "https://github.com/VorosEgyes/vessel-tracker/actions/runs/123456/job/987654"


def _gate_with_fake_gh(tmp_path, *, deployments: str, status: str, run: str):
    """A kapu futtatása hamis `gh`-val: a deployment/status/run válaszok fixek."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$GH_LOG"\n'
        'if [ "$1 $2" = "auth status" ]; then exit 0; fi\n'
        'case "$2" in\n'
        '  *"/deployments?environment=production"*) printf "%s" "$FAKE_DEPLOYMENTS" ;;\n'
        '  *"/statuses"*) printf "%s" "$FAKE_STATUS" ;;\n'
        '  *"/actions/runs/"*) printf "%s" "$FAKE_RUN" ;;\n'
        "  *) exit 1 ;;\n"
        "esac\n"
    )
    gh.chmod(0o755)
    env = dict(os.environ)
    env.update(
        PATH=f"{bin_dir}:{env['PATH']}",
        FAKE_DEPLOYMENTS=deployments,
        FAKE_STATUS=status,
        FAKE_RUN=run,
        GH_LOG=str(tmp_path / "gh.log"),
    )
    return subprocess.run(
        ["bash", str(ROOT / "infra/check-production-approval.sh"), APPROVAL_SHA],
        capture_output=True,
        text=True,
        env=env,
    )


def test_the_approval_check_accepts_the_deploy_production_workflow(tmp_path):
    """**A `deploy-production.yml` sikeres futásából származó deployment a
    jóváhagyás** -> **a kapu 0-val tér vissza**."""
    result = _gate_with_fake_gh(
        tmp_path,
        deployments=f"8868156895 {APPROVAL_SHA}\n",
        status=f"success\t{APPROVAL_URL}\t{APPROVAL_URL}",
        run=f".github/workflows/deploy-production.yml\t{APPROVAL_SHA}\tsuccess",
    )
    assert result.returncode == 0, result.stderr
    assert "jovahagyott" in result.stdout


def test_the_approval_check_rejects_a_build_workflow_deployment(tmp_path):
    """**A `build.yml` egykori `production` environmentje** -> **a sikeres
    build-deployment nem jóváhagyás** -> **a kapu elutasít**."""
    result = _gate_with_fake_gh(
        tmp_path,
        deployments=f"8863748240 {APPROVAL_SHA}\n",
        status=f"success\t{APPROVAL_URL}\t{APPROVAL_URL}",
        run=f".github/workflows/build.yml\t{APPROVAL_SHA}\tsuccess",
    )
    assert result.returncode != 0
    assert "nem szamit jovahagyottnak" in result.stdout
    assert "HIBA" in result.stderr


def test_the_approval_check_rejects_an_unsuccessful_status(tmp_path):
    """**A nem sikeres deployment (in_progress / failure) nem jóváhagyás**."""
    result = _gate_with_fake_gh(
        tmp_path,
        deployments=f"8868156895 {APPROVAL_SHA}\n",
        status=f"failure\t{APPROVAL_URL}\t{APPROVAL_URL}",
        run=f".github/workflows/deploy-production.yml\t{APPROVAL_SHA}\tsuccess",
    )
    assert result.returncode != 0
    assert "nincs sikeres" in result.stdout


def test_the_approval_check_rejects_a_missing_deployment(tmp_path):
    """**A szerveroldalon SHA-ra szűrt lista üres** -> **nincs jóváhagyás**."""
    result = _gate_with_fake_gh(
        tmp_path,
        deployments="",
        status="",
        run="",
    )
    assert result.returncode != 0
    assert "nincs jovahagyott production deploymentkent" in result.stderr


def _run_write_app_env(tmp_path: pathlib.Path, env_content: str) -> pathlib.Path:
    """A `deploy.sh` `write_app_env` függvénye a minta `.env`-ből."""
    source = DEPLOY.read_text()
    match = re.search(r"^APP_ENV_ALLOWLIST=.*?^write_app_env\(\) \{.*?^\}", source, re.S | re.M)
    assert match, "a write_app_env függvény nem található a deploy.sh-ban"
    env_file = tmp_path / "source.env"
    app_env = tmp_path / "app.env"
    env_file.write_text(env_content)
    script = "\n".join(
        [
            "set -euo pipefail",
            f"export DUNA_ENV_FILE={env_file}",
            f"export DUNA_APP_ENV_FILE={app_env}",
            match.group(0),
            "write_app_env",
        ]
    )
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return app_env


def test_the_api_container_reads_only_the_allowlisted_app_env(tmp_path):
    """**Az API konténer csak az allowlistelt app-env fájlt olvassa** ->
    **a `MIGRATION_DATABASE_URL`, a `POSTGRES_PASSWORD` és a `GHCR_TOKEN`
    nem kerülhet a publikus konténerbe** (a 6. pont).
    """
    app_env = _run_write_app_env(
        tmp_path,
        "MIGRATION_DATABASE_URL=postgresql+asyncpg://postgres:super@postgres:5432/duna\n"
        "DATABASE_URL=postgresql+asyncpg://duna_public_api:first@postgres:5432/duna\n"
        "POSTGRES_PASSWORD=super\n"
        "GHCR_TOKEN=ghp_secret\n"
        "BACKUP_DATABASE_URL=postgresql://postgres:super@127.0.0.1:5432/duna\n"
        "PGPASSWORD=super\n"
        "LOGIN_ENABLED=true\n"
        "LOGIN_LIMITER_SECRET=secret123\n"
        "FEEDBACK_LIMITER_MODE=shared\n"
        'CORS_ORIGINS=["https://example.test"]\n'
        "WATCHDOG_DATABASE_URL=postgresql+asyncpg://duna_watchdog:ro@postgres:5432/duna\n"
        "DATABASE_URL=postgresql+asyncpg://duna_public_api:last@postgres:5432/duna\n"
        "OTHER_SECRET=zzz\n",
    )
    content = app_env.read_text()
    assert "DATABASE_URL=postgresql+asyncpg://duna_public_api:last@postgres:5432/duna" in content
    assert "LOGIN_ENABLED=true" in content
    assert "LOGIN_LIMITER_SECRET=secret123" in content
    assert "FEEDBACK_LIMITER_MODE=shared" in content
    assert "CORS_ORIGINS=" in content
    assert (
        "WATCHDOG_DATABASE_URL=postgresql+asyncpg://duna_watchdog:ro@postgres:5432/duna" in content
    )
    assert sum(1 for line in content.splitlines() if line.startswith("DATABASE_URL=")) == 1
    for forbidden in (
        "MIGRATION_DATABASE_URL=",
        "POSTGRES_PASSWORD=",
        "GHCR_TOKEN=",
        "BACKUP_DATABASE_URL=",
        "PGPASSWORD=",
        "OTHER_SECRET=",
    ):
        assert forbidden not in content, forbidden
    assert (app_env.stat().st_mode & 0o777) == 0o600


def test_the_nas_compose_api_uses_the_app_env_file():
    """**A staging és a production `api` service az app-env fájlt kapja**,
    nem a teljes `.env`-et."""
    yaml = pytest.importorskip("yaml")
    for filename, default in (
        ("staging.yml", "/srv/app/app-staging.env"),
        ("production.yml", "/srv/app/app-production.env"),
    ):
        compose = yaml.safe_load((ROOT / "infra/compose" / filename).read_text())
        api = compose["services"]["api"]
        assert api["env_file"] == [f"${{DUNA_APP_ENV_FILE:-{default}}}"]
        assert "/srv/app/.env" not in api["env_file"]
        assert "DUNA_ENV_FILE" not in (api.get("environment") or {})
