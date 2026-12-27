#!/usr/bin/env bash
# infra/restore-drill.sh — a heti visszaallitasi proba (a `09` §2.2)
#
# **A probe a legfrissebb TELJES mentest (full-<STAMP>) egy ELDOBHATO
# postgres kontenerbe tolti** (`--rm`, a DB image-evel) -> **a
# `restore-drill-inner.sh` kicsomagolja, a `pg_verifybackup` ellenorzi a
# manifestet es a WAL-t, a szerver a visszaallitott adatkonyvtarbol indul
# (csak a sajat unix socketjen), a psql ellenorzi az alapveto tablakat, az
# alembic-reviziot es a referencia-seedet** -> **a kontener megszunik es
# a munkakonyvtar torlodik** -> **a production/staging adatbazisa nem
# valtozik**.
#
# **Az eredmeny a `job_run` tablaba kerul** (`job_name = 'restore-drill'`,
# `status = 'success' | 'failed'`, `error_text` a hiba uzenete) -> **a
# watchdog A9 figyeli** (sikertelen proba VAGY 8 napja nem volt sikeres)
# -> **hiba eseten a script nem nulla koddal lep ki** (a naplo a cron
# logja).
set -euo pipefail

STARTED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
STAMP=$(date +%Y%m%d-%H%M%S)
ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"
ENVIRONMENT="${DUNA_ENVIRONMENT:-production}"
BACKUP_DIR="${BACKUP_DIR:-/volume1/docker/duna-${ENVIRONMENT}/backups}"

cd "$(dirname "$0")/.."
SCRIPT_DIR="$(pwd)/infra"
COMPOSE_FILE="infra/compose/${ENVIRONMENT}.yml"

# **A beallitasok a fajlbol** (a `compose` a `--env-file`-bol olvas).
env_value() {
  local value
  value=$(sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1)
  value=${value#\"}
  value=${value%\"}
  printf '%s' "$value"
}

if [ ! -r "$ENV_FILE" ]; then
  echo "HIBA: a kornyezet-fajl nem olvashato: ${ENV_FILE} (a cron root-kent fut)" >&2
  exit 1
fi

if [ ! -f "$COMPOSE_FILE" ]; then
  echo "HIBA: a compose fajl nincs meg: ${COMPOSE_FILE} (a DUNA_ENVIRONMENT=${ENVIRONMENT})" >&2
  exit 1
fi

if [ -z "$(env_value DATABASE_URL)" ]; then
  echo "HIBA: a DATABASE_URL nincs a ${ENV_FILE}-ben -> a proba nem mehet" >&2
  exit 1
fi

# **A docker a NAS-on a DSM sajat symlinkje** -> **a cron PATH-je nem
# tartalmazza** -> a script maga keresi meg (a `backup.sh` mintaja).
DOCKER_BIN="${DOCKER_BIN:-}"
if [ -z "$DOCKER_BIN" ]; then
  for candidate in \
    "$(command -v docker 2>/dev/null || true)" \
    /usr/local/bin/docker \
    /var/packages/ContainerManager/target/usr/bin/docker \
    /usr/bin/docker; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then
      DOCKER_BIN="$candidate"
      break
    fi
  done
fi
if [ -z "$DOCKER_BIN" ] || [ ! -x "$DOCKER_BIN" ]; then
  echo "HIBA: a docker CLI nem talalhato (a PATH-on es a DSM helyen sem): ${DOCKER_BIN:-nincs meg}" >&2
  exit 1
fi

compose() {
  "$DOCKER_BIN" compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

# **A `job_run` bejegyzes** a kornyezet sajat DB-jebe, a postgres
# kontener psql-jevel (a hoston nincs psql) -> a `started_at` a proba
# kezdete, az `ended_at` most, a `status` `success` vagy `failed`.
record_job_run() {
  local status="$1"
  local error_text="$2"
  local error_sql="NULL"
  if [ -n "$error_text" ]; then
    error_sql="'$(printf '%s' "$error_text" | tr '\n' ' ' | sed "s/'/''/g")'"
  fi
  printf "%s\n" "INSERT INTO job_run (job_name, started_at, ended_at, status, error_text) VALUES ('restore-drill', '${STARTED_AT}'::timestamptz, now(), '${status}', ${error_sql});" \
    | compose exec -T postgres psql \
      --username=postgres --dbname=duna --no-psqlrc --quiet \
      -v ON_ERROR_STOP=1 > /dev/null
}

failure() {
  local message="$1"
  echo "HIBA: ${message}" >&2
  record_job_run failed "$message" \
    || echo "FIGYELEM: a restore-drill eredmenye nem kerult a job_run tablaba" >&2
  exit 1
}

echo "==> a visszaallitasi proba (${ENVIRONMENT})"

# **A LEGFRISSEBB TELJES MENTES** -> **a legujabb `full-*` konyvtar,
# amelyben mind a harom kotelezo fajl megvan es nem ures** -> **egy
# felig kesz (eppen masolt) konyvtar nem valaszthato**.
FULL_DIR=""
WAL_SOURCE="${BACKUP_DIR}/wal"
OFFSITE_DIR="${DUNA_OFFSITE_DIR:-}"
if [ -n "$OFFSITE_DIR" ]; then
  OFFSITE_ENV_DIR="${OFFSITE_DIR}/${ENVIRONMENT}"
  if [ ! -d "$OFFSITE_ENV_DIR" ]; then
    failure "az offsite mentesi konyvtar nem letezik: ${OFFSITE_ENV_DIR}"
  fi
  while IFS= read -r candidate; do
    [ -n "$candidate" ] || continue
    if [ -s "${candidate}/base.tar.gz" ] \
      && [ -s "${candidate}/pg_wal.tar.gz" ] \
      && [ -s "${candidate}/backup_manifest" ]; then
      FULL_DIR="$candidate"
      break
    fi
  done < <(ls -1dt "${OFFSITE_ENV_DIR}"/full-* 2>/dev/null || true)
  if [ -z "$FULL_DIR" ]; then
    failure "nincs teljes offsite mentes (base.tar.gz, pg_wal.tar.gz, backup_manifest) a ${OFFSITE_ENV_DIR} mappaban"
  fi
  if [ ! -d "${OFFSITE_ENV_DIR}/wal" ]; then
    failure "az offsite WAL-archivum nem letezik: ${OFFSITE_ENV_DIR}/wal"
  fi
  WAL_SOURCE="${OFFSITE_ENV_DIR}/wal"
else
  while IFS= read -r candidate; do
    [ -n "$candidate" ] || continue
    if [ -s "${candidate}/base.tar.gz" ] \
      && [ -s "${candidate}/pg_wal.tar.gz" ] \
      && [ -s "${candidate}/backup_manifest" ]; then
      FULL_DIR="$candidate"
      break
    fi
  done < <(ls -1dt "${BACKUP_DIR}"/full-* 2>/dev/null || true)
fi

if [ -z "$FULL_DIR" ]; then
  failure "nincs teljes mentes (base.tar.gz, pg_wal.tar.gz, backup_manifest) a ${BACKUP_DIR} mappaban"
fi
echo "    a mentes: ${FULL_DIR}"

POSTGRES_CONTAINER=$(compose ps -q postgres)
if [ -z "$POSTGRES_CONTAINER" ]; then
  failure "a postgres kontener nem fut"
fi
POSTGRES_IMAGE=$("$DOCKER_BIN" inspect --format '{{.Config.Image}}' "$POSTGRES_CONTAINER")

# **A munkakonyvtar a mentesi mappaban** (a `/volume1`-en van hely) ->
mkdir -p "$BACKUP_DIR" \
  || failure "a mentesi munkakonyvtar nem hozhato letre: ${BACKUP_DIR}"
# **a kontener `postgres` felhasznalojanak irhato** (a visszaallitas a
# sajat `postgres` felhasznalojaval fut) -> **a kilepeskor torlodik**.
WORK_DIR=$(mktemp -d "${BACKUP_DIR}/.restore-drill-${STAMP}-XXXXXX")
cleanup() {
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT
chmod 0777 "$WORK_DIR"

# **A MENTES OLVASHATO MASOLATA A DRILL KONTENERENEK** -> **a `full-*`
# konyvtar `0700 root`** -> **a kontener `postgres` (uid 999)
# felhasznaloja a `:ro` kotetrol nem tudna olvasni** ("Cannot open:
# Permission denied") -> **a harom fajl a munkakonyvtarba kerul
# (mindig torlodik a `trap`-ben), olvashato moddal**.
DRILL_BACKUP_DIR="${WORK_DIR}/backup"
mkdir -p "$DRILL_BACKUP_DIR"
for required in base.tar.gz pg_wal.tar.gz backup_manifest; do
  cp "${FULL_DIR}/${required}" "${DRILL_BACKUP_DIR}/${required}" \
    || failure "a mentes nem masolhato a drill munkakonyvtaraba: ${required}"
done
chmod 0755 "$DRILL_BACKUP_DIR"
chmod 0644 "${DRILL_BACKUP_DIR}/base.tar.gz" \
  "${DRILL_BACKUP_DIR}/pg_wal.tar.gz" "${DRILL_BACKUP_DIR}/backup_manifest"

echo "==> a visszaallitas eldobhato kontenerben (${POSTGRES_IMAGE})"
set +e
RUN_ARGS=(
  run --rm
  --user postgres \
  --entrypoint sh \
  -e DRILL_BACKUP_DIR=/backup \
  -e DRILL_WORK_DIR=/restore \
)
if [ -n "${PITR_TARGET_TIME:-}" ]; then
  RUN_ARGS+=(-e "PITR_TARGET_TIME=${PITR_TARGET_TIME}")
fi
RUN_ARGS+=(
  -v "${DRILL_BACKUP_DIR}:/backup:ro" \
  -v "${WORK_DIR}:/restore" \
  -v "${SCRIPT_DIR}/restore-drill-inner.sh:/drill.sh:ro" \
)
if [ -d "$WAL_SOURCE" ]; then
  RUN_ARGS+=(-v "${WAL_SOURCE}:/wal:ro")
fi
RUN_ARGS+=("$POSTGRES_IMAGE" /drill.sh)
"$DOCKER_BIN" "${RUN_ARGS[@]}"
RC=$?
set -e

if [ "$RC" -ne 0 ]; then
  ERROR_TEXT=$(cat "${WORK_DIR}/error.txt" 2>/dev/null || true)
  if [ -z "$ERROR_TEXT" ]; then
    ERROR_TEXT="a visszaallitasi proba hibaval leallt (exit ${RC})"
  fi
  echo "HIBA: ${ERROR_TEXT}" >&2
  record_job_run failed "$ERROR_TEXT" \
    || echo "FIGYELEM: a restore-drill eredmenye nem kerult a job_run tablaba" >&2
  exit 1
fi

if ! record_job_run success ""; then
  echo "HIBA: a sikeres proba eredmenye nem kerult a job_run tablaba" >&2
  exit 1
fi

echo "==> a visszaallitasi proba kesz (a mentes: ${FULL_DIR})"
