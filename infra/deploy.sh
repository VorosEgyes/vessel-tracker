#!/usr/bin/env bash
# infra/deploy.sh — a staging és a production deploy (a `07` §5.3)
#
# **A sorrend betartandó:** a `stop api` -> a migracio -> az `up -d` ->
# a smoke teszt -> a cron telepitese.
# **A `stop` a migracio elott** — a `pg_cron` es a `pg_dump` miatt
# **a DB ne legyen iras alatt** a migracio alatt.
#
# **A `IMAGE_TAG` a `github.sha`** (a deploy workflow exportalja) ->
# **a compose a registry-bol ezt a taget huzza** -> **a kod es az adat
# verzioja egyutt** (a `release-terv` 9.).
set -euo pipefail

ENVIRONMENT="${1:?staging|production}"
cd "$(dirname "$0")/.."

# **A registry es a tag** -> **a compose ezekbol olvas** (a
# `infra/compose/${ENVIRONMENT}.yml`).
export REGISTRY="${REGISTRY:-ghcr.io}"
export IMAGE_TAG="${IMAGE_TAG:-latest}"
# **A VPS-en a `/srv/app` a runtime konyvtar** (a `07` §7.2: a `.env`,
# az adatok, a mentesek) -> **a kod a `/opt/duna` alatt van** (a
# deploy workflow oda `cd`-el).
export DUNA_ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"
export BACKUP_DIR="${BACKUP_DIR:-/srv/app/backups}"
export DATA_DIR="${DATA_DIR:-/srv/app/data}"
# **A smoke teszt alap URL-je** -> **az API a gazdajan a 8000-as
# porton** (a compose `127.0.0.1:${API_PORT}`-re publikalja).
export API_PORT="${API_PORT:-8000}"
export DUNA_BASE_URL="${DUNA_BASE_URL:-http://127.0.0.1:${API_PORT}}"

COMPOSE="infra/compose/${ENVIRONMENT}.yml"

# infra/deploy.sh — a cron telepítése (a production VPS-en)
#
# **A `09` §5.1 (a watchdog) es a §3.1 (a heti mentés) a host
# cron-jara epul** -> **a deploy script telepiti** -> **nem kezi lepes**
# (kulonben elcsuszhattak).
#
# **A `/etc/cron.d` root-jogos** -> **ha a deploy felhasznalo nem root,
# a `sudo` kell** -> **ha nincs `sudo`, figyelmeztetunk** (a manuális
# telepites nem maradhat elcsuszva -> **a deploy inkabb jelez**).
install_crontab() {
  local CRON_FILE=/etc/cron.d/duna-ops
  local CRON_CONTENT
  CRON_CONTENT=$(cat <<'CRON'
# a Duna hajokoveto uzemeltetesi feladatai (a 09 — uzemeteles terv)
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin:/bin

# a heti teljes mentes (a 09 §3.1) — vasarnap 03:00 (a hetfoi lehuzas ELOTT)
17 3 * * 0 root /opt/duna/infra/backup.sh >> /var/log/duna-backup.log 2>&1

# **A visszaallitasi proba** (a 09 §3.2 — heti, kotelezo) -> **a friss
# mentes UTAN** (a 03:17-es backup utan) -> **az eredmenye a production
# `job_run` tabla-ba kerul** (a P-C-7 findingje) -> **a watchdog A9
# riasztasa elethet**.
17 5 * * 0 root /opt/duna/infra/restore-drill.sh >> /var/log/duna-restore-drill.log 2>&1

# a riasztasi watchdog (a 09 §5.1) — orankent
# **A `.sh` indito a HOSTON** -> **a watchdog a API kontenerben fut**
# (a `09` §5.1: az `asyncpg` es az `httpx` ott van).
23 * * * * root /opt/duna/infra/watchdog/watchdog.sh >> /var/log/duna-watchdog.log 2>&1
CRON
  )
  if [ -w "$(dirname "$CRON_FILE")" ]; then
    printf '%s\n' "$CRON_CONTENT" > "$CRON_FILE"
  elif command -v sudo > /dev/null 2>&1; then
    printf '%s\n' "$CRON_CONTENT" | sudo tee "$CRON_FILE" > /dev/null
  else
    echo "HIBA: a cron telepitese nem lehetséges (nincs jogosultság a ${CRON_FILE}-hoz és nincs sudo) -> a kezi telepites kotelezo."
    return 1
  fi
  chmod 0644 "$CRON_FILE"
  chown root:root "$CRON_FILE" 2>/dev/null || true
}

echo "==> a compose leállítása (a migráció előtt)"
docker compose -f "$COMPOSE" stop api

echo "==> a migráció"
docker compose -f "$COMPOSE" run --rm api alembic upgrade head

echo "==> a compose indítása"
docker compose -f "$COMPOSE" up -d

echo "==> a health check"
./infra/smoke.sh "${ENVIRONMENT}"

echo "==> a cron telepítése"
install_crontab

echo "==> a deploy kész (${ENVIRONMENT}, image: ${REGISTRY}/vorosegyes/vessel-tracker-*@${IMAGE_TAG})"
