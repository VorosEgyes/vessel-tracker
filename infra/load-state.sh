#!/usr/bin/env bash
# infra/load-state.sh — a napi hajoallapot CSV betoltese a termekadatbazisba
#
# **A napi CSV-ut 3. lepcsonek a fogadas a NAS-on** (a `docs/adatbetoltes-utmutato.md`
# 4. pontja) -> **ez a script a fogado utani betolto** -> **a Pi a fajlt
# 04:17-kor teszi a NAS-ra** -> **a cron 05:17-kor hivja ezt a scriptet**
# (a `deploy.sh` telepiti a crontab bejegyzetet).
#
# **A BETOLTO A KONTAINERBEN FUT** (a `scripts/dev/load_state.py` a Python
# csomaggal es a `db/ddl/schema-source.md`-vel a kepben van) -> **a hoston
# nincs Python kornyezet** (a NAS-on nincs) -> **a compose `run` inditja
# egy egyszeri kontenerben**.
#
# **A DB-JOG A MIGRACIO SZEREPKORREL** (`MIGRATION_DATABASE_URL`) -> **a
# betolto a `vessel` / `vessel_i18n` / `vessel_identifier` /
# `vessel_data_origin` / `job_run` tablakat irja** -> **a sima app
# szerepkor nem eleg**.
#
# **A CSV A KONTAINERBEN** az `/opt/data/martin/work/ais-data/` alatt van
# (a compose ro mountja) -> **a hoston a NAS sajtjainak a mappaja** ->
# **a script a legutolbi `state-*.csv`-t valasztja** (a betolto sajat
# defaultja ezt a hoston nem latja -> **a fajl neve kell**).
set -euo pipefail

ENVIRONMENT="${DUNA_ENVIRONMENT:-staging}"
ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"
COMPOSE="infra/compose/${ENVIRONMENT}.yml"
# **A CSV mappaja a HOSTON** (a NAS-on) -> **a `.env`-bol jothet**
# (`AIS_DATA_DIR`) -> **a default a NAS sajtjainak a mappaja**.
AIS_DATA_DIR_DEFAULT="/volume1/docker/hermes/data/martin/work/ais-data"
# **A forras kodja** (a `data_source` tabla) -> **a bud01 vevo adata**.
AIS_SOURCE_CODE="${AIS_SOURCE_CODE:-own-ais-budapest}"
# **A CSV a kontenerben** (a compose mount celja).
CONTAINER_AIS_DIR="/opt/data/martin/work/ais-data"

# **A KORNYEZET AZONOS A FUTTO KONTENEREEKKEL** -> **a compose a
# `run`-nal a fuggosegeket is elindithatja (a postgres-t) -> **ha a
# port elter, a compose UJRAHOZZA a DB-t** -> **a cron sor a deploy
# scriptbol atadja at ezeket** (a `nas-env.sh` portjai).
export POSTGRES_PORT="${POSTGRES_PORT:-5432}"
export API_PORT="${API_PORT:-8000}"
export WEB_PORT="${WEB_PORT:-8080}"
export DATA_DIR="${DATA_DIR:-/volume1/docker/duna-${ENVIRONMENT}/data}"
export BACKUP_DIR="${BACKUP_DIR:-/volume1/docker/duna-${ENVIRONMENT}/backups}"

# **A DOCKER BINARYJAT A WRAPPER KERESI** -> **a cron PATH-je nem
# tartalmazza a Synology ContainerManager mappajat** -> **a hiba a
# betoltes elejen kiderulne** (nem a deploykor).
DOCKER_BIN="${DOCKER_BIN:-$(command -v docker || true)}"
if [ -z "${DOCKER_BIN:-}" ]; then
  for candidate in \
    /var/packages/ContainerManager/target/usr/bin/docker \
    /usr/local/bin/docker \
    /usr/bin/docker; do
    if [ -x "$candidate" ]; then
      DOCKER_BIN="$candidate"
      break
    fi
  done
fi
if [ -z "${DOCKER_BIN:-}" ]; then
  echo "HIBA: a docker nem talalhato -> a betoltes nem mehet" >&2
  exit 1
fi

cd "$(dirname "$0")/.."

if [ ! -f "$ENV_FILE" ]; then
  echo "HIBA: a ${ENV_FILE} nem ltezik -> a betoltes nem mehet" >&2
  exit 1
fi

env_value() {
  local value
  value=$(sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1)
  value=${value#\"}
  value=${value%\"}
  value=${value#\'}
  value=${value%\'}
  printf '%s' "$value"
}

MIGRATION_DATABASE_URL="${MIGRATION_DATABASE_URL:-$(env_value MIGRATION_DATABASE_URL)}"
if [ -z "$MIGRATION_DATABASE_URL" ]; then
  echo "HIBA: a MIGRATION_DATABASE_URL nincs a ${ENV_FILE}-ben -> a betoltes superuser nelkul nem fut" >&2
  exit 1
fi
AIS_DATA_DIR="$(env_value AIS_DATA_DIR)"
AIS_DATA_DIR="${AIS_DATA_DIR:-${AIS_DATA_DIR_DEFAULT}}"

if [ ! -d "$AIS_DATA_DIR" ]; then
  echo "HIBA: a CSV mappa nem ltezik: ${AIS_DATA_DIR}" >&2
  exit 1
fi

# **A LEGUTOLBI CSV** (a legutolbi modositasi idosorrend szerint) ->
# **a betolto a frissest allitja be** (a `received_at` a fogado oszlopa).
LATEST=$(ls -t "${AIS_DATA_DIR}"/state-*.csv 2>/dev/null | head -1 || true)
if [ -z "$LATEST" ]; then
  echo "HIBA: nincs state-*.csv a ${AIS_DATA_DIR} mappaban -> a betoltes nem mehet" >&2
  exit 1
fi
CSV_NAME=$(basename "$LATEST")

# **AZ IMAGE TAG A FUTO API IMAGE** -> **a betolto ugyanazt a kodot futtatja,
# mint az alkalmazas** -> **a compose ne a `latest` tag-et huzza** (az a
# hoszton nincs) -> **a futo kontener image-e a forras**.
API_CONTAINER=$("${DOCKER_BIN}" compose --env-file "$ENV_FILE" -f "$COMPOSE" ps -q api)
if [ -z "$API_CONTAINER" ]; then
  echo "HIBA: az api kontener nem fut -> a betoltes nem mehet" >&2
  exit 1
fi
CURRENT_IMAGE=$("${DOCKER_BIN}" inspect --format '{{.Config.Image}}' "$API_CONTAINER")
export IMAGE_TAG="${CURRENT_IMAGE##*:}"

echo "==> a napi betoltes (${ENVIRONMENT}, ${CSV_NAME}, image: ${CURRENT_IMAGE})"
# **A `--no-deps` KOTELERO** -> **a fuggoseget (a postgres-t) a compose
# NEM inditja el es nem hozza ujra** -> **a futo DB-t a betolto nem
# bantja** (a port- vagy env-eltérés nem allhatja le a staginget).
"${DOCKER_BIN}" compose --env-file "$ENV_FILE" -f "$COMPOSE" run --rm --no-deps \
  -e DATABASE_URL="${MIGRATION_DATABASE_URL}" \
  api python scripts/dev/load_state.py \
  --csv "${CONTAINER_AIS_DIR}/${CSV_NAME}" \
  --source-code "${AIS_SOURCE_CODE}"

echo "==> a napi betoltes kesz"
