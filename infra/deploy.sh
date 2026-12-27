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
# **A `--api-only` a BOOTSTRAP** (a `07` §6.1) -> **a web image az
# elo cel-API-RA epul** -> **az elso deploykor a web image meg nem
# ltezik** -> **a `docker compose pull` elbukna** -> **a `--api-only`
# csak a DB-t es az API-t allitja fel** -> **utana a web image a NAS-on
# epul (`build_web_image.py`)** -> **aztan a teljes deploy**. A sorrend:
# **1.** `./infra/deploy.sh staging --api-only`
# **2.** a web image a NAS-on epul (`infra/deploy-staging.sh` /
# `infra/deploy-production.sh`)
# **3.** `./infra/deploy.sh staging`
API_ONLY="${2:-}"
cd "$(dirname "$0")/.."

# **A registry es a tag** -> **a compose ezekbol olvas** (a
# `infra/compose/${ENVIRONMENT}.yml`).
export REGISTRY="${REGISTRY:-ghcr.io}"
export IMAGE_TAG="${IMAGE_TAG:-latest}"
export WEB_IMAGE_TAG="${ENVIRONMENT}-${IMAGE_TAG}"
# **A VPS-en a `/srv/app` a runtime konyvtar** (a `07` §7.2: a `.env`,
# az adatok, a mentesek) -> **a kod a `/opt/duna` alatt van** (a
# deploy workflow oda `cd`-el).
export DUNA_ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"
# **AZ API KONTENER KULON APP-ENV FAJLJA** (a `docs/fejlesztesi-iranyok.md`
# 6. pont) -> **a teljes `.env` a deploy-szintekul (superuser,
# `POSTGRES_PASSWORD`, `GHCR_TOKEN`) -> a publikus API kontenebere nem
# kerulhet** -> **a deploy csak az app-szintu kulcsok allowlistjet irja
# a `DUNA_APP_ENV_FILE`-ba (0600, root)** -> **a compose `api`
# `env_file` ezt olvassa** -> **a watchdog a sajat, csak-olvaso
# `WATCHDOG_DATABASE_URL`-jet kapja az allowlistbol**.
export DUNA_APP_ENV_FILE="${DUNA_APP_ENV_FILE:-/srv/app/app-${ENVIRONMENT}.env}"
export BACKUP_DIR="${BACKUP_DIR:-/volume1/docker/duna-${ENVIRONMENT}/backups}"
export DATA_DIR="${DATA_DIR:-/volume1/docker/duna-${ENVIRONMENT}/data}"
# **A POSTGRES ES A WEB PORTJA IS A COMPOSE-VAL JON** -> **a napi
# betolto (`infra/load-state.sh`) a futo kontenerekkel azonos
# kornyezetet needsz** -> **a cron sorban atadva kell lennie**.
export POSTGRES_PORT="${POSTGRES_PORT:-5432}"
export WEB_PORT="${WEB_PORT:-8080}"
# **A smoke teszt alap URL-je** -> **az API a gazdajan a 8000-as
# porton** (a compose `127.0.0.1:${API_PORT}`-re publikalja).
export API_PORT="${API_PORT:-8000}"
export DUNA_BASE_URL="${DUNA_BASE_URL:-http://127.0.0.1:${API_PORT}}"

COMPOSE="infra/compose/${ENVIRONMENT}.yml"

# **AZ ENV FIJL ERTEKEI** -> **a compose a helyettesitesi valtozokat a
# SHELL KORNYEZETBOL olvasja** (nem az `env_file`-bol: az a KONTENER
# kornyezete) -> **a szukseges ertekeket a `/srv/app/.env`-bol kell
# kiolvasni** -> **kulonben a compose a `POSTGRES_PASSWORD`/`DATABASE_URL`
# hianyara elbukik** ("is required").
env_value() {
  local value
  value=$(sed -n "s/^$1=//p" "$DUNA_ENV_FILE" | tail -n 1)
  value=${value#\"}
  value=${value%\"}
  value=${value#\'}
  value=${value%\'}
  printf '%s' "$value"
}

# **AZ APP-ENV ALLOWLIST** -> **csak az `apps/api/src/duna/config.py`
# `Settings` mezoi es a watchdog futasideju valtozoi** -> **a
# `MIGRATION_DATABASE_URL`, a `POSTGRES_PASSWORD`, a `BACKUP_DATABASE_URL`,
# a `PG*` es a `GHCR_*` kimaradnak**.
APP_ENV_ALLOWLIST="DATABASE_URL ANON_DATABASE_URL ADMIN_DATABASE_URL \
LOGIN_SESSION_DATABASE_URL LOGIN_LIMITER_DATABASE_URL PASSWORD_CHANGE_DATABASE_URL \
USER_ADMIN_DATABASE_URL VESSEL_EDITOR_DATABASE_URL TRANSLATION_EDITOR_DATABASE_URL \
OPERATOR_EDITOR_DATABASE_URL \
VESSEL_IMPORT_DATABASE_URL FEEDBACK_READER_DATABASE_URL FEEDBACK_REVIEW_DATABASE_URL \
FEEDBACK_LIMITER_DATABASE_URL TRANSLATION_READER_DATABASE_URL \
LOGIN_ENABLED LOGIN_ORIGINS LOGIN_LIMITER_SECRET LOGIN_TRUSTED_PROXY_CIDRS \
FEEDBACK_LIMITER_MODE FEEDBACK_LIMITER_SECRET FEEDBACK_LIMITER_TRUSTED_PROXY_CIDRS \
CORS_ORIGINS LOG_LEVEL \
WATCHDOG_DATABASE_URL STALE_RECEIVER_INTERVAL STALE_POSITION_INTERVAL WATCHDOG_DISK_PATH"

# **AZ APP-ENV FAJL IRASA** -> **a `.env`-bol csak az allowlist sorai
# kerulnek at (az utolso elofordulas ervenyes, mint az `env_value`-nal)
# -> **a fajl 0600-as, a temp fajlbol atomikus `mv`-vel**.
write_app_env() {
  local pattern tmp
  pattern="^($(printf '%s' "$APP_ENV_ALLOWLIST" | tr -s ' \n' '|' | sed 's/|$//'))$"
  tmp="${DUNA_APP_ENV_FILE}.tmp.$$"
  mkdir -p "$(dirname "$DUNA_APP_ENV_FILE")"
  (
    umask 077
    awk -v pattern="$pattern" '
      match($0, /^[A-Z0-9_]+=/) {
        key = substr($0, 1, RLENGTH - 1)
        if (key ~ pattern) {
          if (!(key in seen)) { order[++n] = key; seen[key] = 1 }
          value[key] = substr($0, RLENGTH + 1)
        }
      }
      END { for (i = 1; i <= n; i++) print order[i] "=" value[order[i]] }
    ' "$DUNA_ENV_FILE" > "$tmp"
  )
  chmod 600 "$tmp"
  mv -f "$tmp" "$DUNA_APP_ENV_FILE"
}

if [ -f "$DUNA_ENV_FILE" ]; then
  export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-$(env_value POSTGRES_PASSWORD)}"
  export DATABASE_URL="${DATABASE_URL:-$(env_value DATABASE_URL)}"
  # **A MIGRACIO SUPERUSER KELL** (a `CREATE ROLE`-ok a `02` §9 szerint
  # a `postgres` superuserrel jonnek) -> **az app viszont a szuk
  # `public_api` szerepkorrel menjen** -> **a migracio a
  # `MIGRATION_DATABASE_URL`-lel fut** -> **ha nincs megadva, a deploy
  # MEGALL** (nem a restricted URL-lel fut, mert az a `CREATE ROLE`-ok
  # miatt elbukna, es a site leallna).
  MIGRATION_DATABASE_URL="${MIGRATION_DATABASE_URL:-$(env_value MIGRATION_DATABASE_URL)}"
  if [ -z "$MIGRATION_DATABASE_URL" ]; then
    echo "HIBA: a MIGRATION_DATABASE_URL nincs a ${DUNA_ENV_FILE}-ben -> a migracio superuser nelkul nem fut" >&2
    exit 1
  fi
else
  echo "HIBA: a ${DUNA_ENV_FILE} nem ltezik -> a deploy nem mehet (a `02` §9: a titkok a fajl rendszeren vannak)"
  exit 1
fi

# **AZ APP-ENV FAJL** -> **a `docker compose` (a `run`/`up`) ezt olvassa**
# -> **a migracio es az `up -d` elott kell leteznie** ->
# **a hiba itt derul ki, nem a compose belsejeben**.
if ! write_app_env; then
  echo "HIBA: a ${DUNA_APP_ENV_FILE} nem irhato -> a deploy nem mehet" >&2
  exit 1
fi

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
  # **A CRON FÁJL KÖRNYEZETENKÉNT KÜLÖN** -> **a staging és a production
  # UGYANAZON A NAS-on fut** -> **a közös `/etc/cron.d/duna-ops` fájlt a
  # production felülírná** -> **a staging cronja (a heti mentés, a napi
  # betöltés, a watchdog) a production portjaival indulna** -> **a
  # staging betöltése a production DB-jébe menne** ->
  # **környezetenként külön fájl kell** (a `duna-ops` a stagingé marad).
  # **A `DUNA_CRON_DIR` a teszt miatt van** (a `/etc/cron.d` helyett egy
  # ideiglenes könyvtár) -> **a viselkedés változatlan**.
  local CRON_DIR="${DUNA_CRON_DIR:-/etc/cron.d}"
  local CRON_FILE
  local LOG_PREFIX
  case "$ENVIRONMENT" in
    staging) CRON_FILE="${CRON_DIR}/duna-ops"; LOG_PREFIX=duna ;;
    production) CRON_FILE="${CRON_DIR}/duna-ops-production"; LOG_PREFIX=duna-production ;;
    *) CRON_FILE="${CRON_DIR}/duna-ops-${ENVIRONMENT}"; LOG_PREFIX="duna-${ENVIRONMENT}" ;;
  esac
  local CRON_CONTENT
  CRON_CONTENT=$(cat <<'CRON'
# a Duna hajokoveto uzemeltetesi feladatai (a 09 — uzemeteles terv)
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin:/bin

# a heti teljes mentes (a 09 §3.1) — vasarnap 03:00 (a hetfoi lehuzas ELOTT)
# **A KÖZÖS ZÁR** (`/tmp/duna-deploy.lock`, a `fejlesztesi-iranyok.md` 13. pontja):
# a cron feladatok megosztott (`flock -s`) zárat tartanak -> a deploy
# (`flock -x`, a `deploy-nas.sh`-ban) megvárja a futó feladatot, és a
# cron feladat sem fut a deploy közben (a `/opt/duna` checkout és a DB
# nem cserélődik alatta).
17 3 * * 0 root flock -s -w 1800 /tmp/duna-deploy.lock env DUNA_ENVIRONMENT=@@ENVIRONMENT@@ DUNA_ENV_FILE=@@ENV_FILE@@ BACKUP_DIR=@@BACKUP_DIR@@ DUNA_OFFSITE_DIR=@@OFFSITE_DIR@@ /opt/duna/infra/backup.sh >> /var/log/@@LOG_PREFIX@@-backup.log 2>&1

# **A NAPI BETOLTES** (a `docs/adatbetoltes-utmutato.md` 4. pontja) ->
# **a Pi 04:17-kor teszi a CSV-t a NAS-ra** -> **a betoltes egy oraval
# kesobb** -> **a `job_run` a `watchdog` A10 checke is ezt figyeli**
# ("24 ora alatt nem futott egyetlen job_run sem") -> **a kimaradas a
# riasztasban jelenik meg**.
17 5 * * * root flock -s -w 1800 /tmp/duna-deploy.lock env DUNA_ENVIRONMENT=@@ENVIRONMENT@@ DUNA_ENV_FILE=@@ENV_FILE@@ POSTGRES_PORT=@@POSTGRES_PORT@@ API_PORT=@@API_PORT@@ WEB_PORT=@@WEB_PORT@@ DATA_DIR=@@DATA_DIR@@ BACKUP_DIR=@@BACKUP_DIR@@ /opt/duna/infra/load-state.sh >> /var/log/@@LOG_PREFIX@@-load-state.log 2>&1

# **A visszaallitasi proba** (a `09` §2.2) — vasarnap 04:47 (a 03:17-es
# mentes utan, az 05:17-es betoltes elott) -> **a `restore-drill.sh` a
# legfrissebb teljes mentest egy eldobhato kontenerbe tolti, ellenorzi es
# az eredmenyt a `job_run`-ba (`restore-drill`) irja** -> **a watchdog A9
# figyeli** (sikertelen proba vagy 8 napja nem volt sikeres).
47 4 * * 0 root flock -s -w 1800 /tmp/duna-deploy.lock env DUNA_ENVIRONMENT=@@ENVIRONMENT@@ DUNA_ENV_FILE=@@ENV_FILE@@ BACKUP_DIR=@@BACKUP_DIR@@ DUNA_OFFSITE_DIR=@@OFFSITE_DIR@@ /opt/duna/infra/restore-drill.sh >> /var/log/@@LOG_PREFIX@@-restore-drill.log 2>&1

# **A heti lehuzas ellenorzese** (a 09 §5.3) — hetfon 09:00 (a
# Pi 04:17-es lehuzasa es a 05:17-es NAS-betoltes utan elegendo kesessel).
# **A legujabb `ais-*.db` 7 napnal regebb korul elbukik** -> **A1 riasztas**.
0 9 * * 1 root flock -s -w 1800 /tmp/duna-deploy.lock env AIS_DATA_DIR=@@AIS_DATA_DIR@@ /opt/duna/infra/watchdog/check-pull.sh >> /var/log/@@LOG_PREFIX@@-check-pull.log 2>&1

# a riasztasi watchdog (a 09 §5.1) — orankent
# **A `.sh` indito a HOSTON** -> **a watchdog a API kontenerben fut**
# (a `09` §5.1: az `asyncpg` ott van) -> **a riasztas a NAPLOBA megy**
# (a `stderr` -> a `/var/log/duna-watchdog.log`).
23 * * * * root flock -s -w 1800 /tmp/duna-deploy.lock env DUNA_ENVIRONMENT=@@ENVIRONMENT@@ DUNA_ENV_FILE=@@ENV_FILE@@ /opt/duna/infra/watchdog/watchdog.sh >> /var/log/@@LOG_PREFIX@@-watchdog.log 2>&1
CRON
  )
  # **A HEREDOK IDEZOJELES** -> **a valtozok NEM bonthatoak ki** ->
  # **a helyettesites utag tortenik** (a `@@...@@` jeloles).
  CRON_CONTENT=${CRON_CONTENT//@@ENVIRONMENT@@/${ENVIRONMENT}}
  CRON_CONTENT=${CRON_CONTENT//@@LOG_PREFIX@@/${LOG_PREFIX}}
  CRON_CONTENT=${CRON_CONTENT//@@ENV_FILE@@/${DUNA_ENV_FILE}}
  CRON_CONTENT=${CRON_CONTENT//@@BACKUP_DIR@@/${BACKUP_DIR}}
  CRON_CONTENT=${CRON_CONTENT//@@OFFSITE_DIR@@/${DUNA_OFFSITE_DIR:-}}
  CRON_CONTENT=${CRON_CONTENT//@@POSTGRES_PORT@@/${POSTGRES_PORT}}
  CRON_CONTENT=${CRON_CONTENT//@@API_PORT@@/${API_PORT}}
  CRON_CONTENT=${CRON_CONTENT//@@WEB_PORT@@/${WEB_PORT}}
  CRON_CONTENT=${CRON_CONTENT//@@DATA_DIR@@/${DATA_DIR}}
  CRON_CONTENT=${CRON_CONTENT//@@AIS_DATA_DIR@@/${AIS_DATA_DIR:-/volume1/docker/hermes/data/martin/work/ais-data}}
  if [ -w "$(dirname "$CRON_FILE")" ]; then
    printf '%s\n' "$CRON_CONTENT" > "$CRON_FILE"
  elif command -v sudo > /dev/null 2>&1; then
    # **A `-n` KÖTELEZŐ** -> **a deploy nem állhat meg egy
    # jelszókérésnél** (a cron-ból indított deploy futhat) -> **a hiba
    # azonnal a hiba**, nem egy feltétlen felhasználó.
    printf '%s\n' "$CRON_CONTENT" | sudo -n tee "$CRON_FILE" > /dev/null
  else
    echo "HIBA: a cron telepitese nem lehetséges (nincs jogosultság a ${CRON_FILE}-hoz és nincs sudo) -> a kezi telepites kotelezo."
    return 1
  fi
  chmod 0644 "$CRON_FILE"
  chown root:root "$CRON_FILE" 2>/dev/null || true

  # **A HOST-SZINTŰ IMAGE-RETENCIÓ** (nem környezetfüggő) -> külön fájl
  # (`duna-prune`), hogy a staging és a production cronja ne írja felül
  # egymást, és ne is duplikálódjon -> heti egyszer, vasárnap 06:07
  # (a 03:17-es mentés és a napi 05:17-es betöltés után) ->
  # a `prune-images.sh --apply` (a `docs/uzemeltetes-ujratervezes.md` 3.2).
  local PRUNE_FILE="${CRON_DIR}/duna-prune"
  local PRUNE_CONTENT
  PRUNE_CONTENT=$(cat <<'CRON'
# a vessel-tracker image-retrecio (heti) — a docs/uzemeltetes-ujratervezes.md 3.2
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin:/bin

# vasarnap 06:07 (a heti mentes es a napi betoltes utan)
# **A KÖZÖS ZÁR** -> a prune nem futhat a deploy alatt (az image-ek
# cseréje és a prune versenyezne, a `fejlesztesi-iranyok.md` 13. pontja).
7 6 * * 0 root flock -s -w 1800 /tmp/duna-deploy.lock /opt/duna/infra/prune-images.sh --apply >> /var/log/duna-prune.log 2>&1

# A regi naplok megmaradnak; nincs automatikus torles.
30 7 * * 0 root flock -s -w 1800 /tmp/duna-deploy.lock /usr/bin/logrotate -s /var/lib/duna-logrotate.status /opt/duna/infra/logrotate.conf >> /var/log/duna-logrotate.log 2>&1
CRON
  )
  if [ -w "$(dirname "$PRUNE_FILE")" ]; then
    printf '%s\n' "$PRUNE_CONTENT" > "$PRUNE_FILE"
  elif command -v sudo > /dev/null 2>&1; then
    printf '%s\n' "$PRUNE_CONTENT" | sudo -n tee "$PRUNE_FILE" > /dev/null
  fi
  chmod 0644 "$PRUNE_FILE" 2>/dev/null || true
  chown root:root "$PRUNE_FILE" 2>/dev/null || true
}

echo "==> a registry bejelentkezés"
# **A GHCR csomagok privátak** (a GitHub defaultja) -> **a VPS-nek
# be kell jelentkeznie, mielőtt a compose huz** -> **a token a
# `/srv/app/.env`-ben van** (`GHCR_USER` + `GHCR_TOKEN`) -> **ha nincs,
# a kep nyilvanos vagy mar a gepen van**.
GHCR_USER_VALUE="${GHCR_USER:-$(env_value GHCR_USER)}"
GHCR_TOKEN_VALUE="${GHCR_TOKEN:-$(env_value GHCR_TOKEN)}"
if [ -n "$GHCR_USER_VALUE" ] && [ -n "$GHCR_TOKEN_VALUE" ]; then
  printf '%s' "$GHCR_TOKEN_VALUE" \
    | docker login "${REGISTRY}" -u "$GHCR_USER_VALUE" --password-stdin > /dev/null
  echo "    a ${REGISTRY} bejelentkezve (${GHCR_USER_VALUE})"
else
  echo "    a GHCR_USER/GHCR_TOKEN nincs a ${DUNA_ENV_FILE}-ben -> a huzas a gepen mar bejelentkezve"
fi

echo "==> a képek frissítése"
# **A HÚZÁS POLITIKÁJA** -> **a VPS-en a registry image-ek frissülnek**
# (az alapértelmezett: `always` -> **a produkciós út változatlan**) ->
# **a `DUNA_PULL_POLICY=ignore-failures` a HIÁNYZÓ image-eket húzza,
# és a húzási hibát ELNYELI** -> **a NAS-on (ahol a Postgres image
# helyben épül, és a registry private) a helyi image megmarad** ->
# **a `--ignore-pull-failures` a compose opciója** (a 2.20-as
# compose-ban már létezik; a `--policy` csak újabb verzióban).
PULL_FLAGS=()
if [ "${DUNA_PULL_POLICY:-always}" = "ignore-failures" ]; then
  PULL_FLAGS=(--ignore-pull-failures)
  echo "    (a húzási hibák elnyelve -> a helyi image-ek megmaradnak)"
fi
# **A WEB IMAGE FORRASA** -> **a web image a NAS-on, a valos API ellen
# epul** (`infra/deploy-staging.sh` / `infra/deploy-production.sh`, a
# `scripts/ci/build_web_image.py`) -> **a compose a helyi image-et
# hasznalja** -> **a `pull` a webet NEM erinti** -> **a helyi image
# marad** -> **ha a helyi image hianyzik, a deploy hibaval leall**
# (a `fejlesztesi-iranyok.md` 14. pontja). A
# `DUNA_WEB_IMAGE_SOURCE=registry` a regi viselkedes (a registrybol
# huzna a web image-et).
WEB_IMAGE_SOURCE="${DUNA_WEB_IMAGE_SOURCE:-local}"
if [ "$API_ONLY" = "--api-only" ]; then
  docker compose -f "$COMPOSE" pull "${PULL_FLAGS[@]+"${PULL_FLAGS[@]}"}" postgres api
elif [ "$WEB_IMAGE_SOURCE" = "local" ]; then
  # **A WEB IMAGE NEM A REGISTRYBŐL JÖN** -> **a NAS-on a valós API
  # ellen épül** (`build_web_image.py`) -> **a `pull` a webet NEM
  # érintheti** -> **a helyi image marad**.
  echo "    (a web image-et nem húzzuk -> a gazdán épült helyi image marad)"
  if ! docker image inspect "${REGISTRY}/vorosegyes/vessel-tracker-web:${WEB_IMAGE_TAG}" > /dev/null 2>&1; then
    # **A HIÁNYZÓ HELYI WEB IMAGE HIBA** -> a régi viselkedés csak
    # figyelmeztetett, és az `up -d` a registryből a seedelt (1 hajós)
    # image-et húzta volna -> a site üres katalógust mutatott volna ->
    # **a deploy itt megáll** (a `fejlesztesi-iranyok.md` 14. pontja).
    echo "HIBA: a helyi web image (${WEB_IMAGE_TAG}) nem található -> a deploy nem mehet (a registry seedelt image-e nem használható)" >&2
    exit 1
  fi
  docker compose -f "$COMPOSE" pull "${PULL_FLAGS[@]+"${PULL_FLAGS[@]}"}" postgres api
else
  docker compose -f "$COMPOSE" pull "${PULL_FLAGS[@]+"${PULL_FLAGS[@]}"}"
fi

WAL_DIR="${BACKUP_DIR}/wal"
# **A WAL KONYVTAR** -> **a postgres felhasznalo irhat hozza** ->
# **a deploy letrehozza, ha meg nincs** (a `09` §3.1: az archivum a
# gazda lemezen van) -> **a hiba nem a gamesultsag, hanem a hiany**.
mkdir -p "$WAL_DIR"
# **A KONYVTAR A POSTGRES USER MODELLJENE KELL** -> **a UID az
# image-ből jon** (a `postgres` felhasznalo a custom image-ben 999) ->
# **a friss kornyezetben a konyvtar root:root maradna** ->
# **a deploy rootkent fut -> a chown a javitas** (nem kell kezi
# beallitas) -> **a staging beallitasa utan a chown no-op**.
POSTGRES_UID=$(docker run --rm --pull never \
  "${REGISTRY}/vorosegyes/vessel-tracker-postgres:${IMAGE_TAG}" id -u postgres 2>/dev/null || echo "")
if [ -n "$POSTGRES_UID" ] && [ "$(id -u)" = "0" ]; then
  chown "${POSTGRES_UID}" "$WAL_DIR" 2>/dev/null || true
  chmod 700 "$WAL_DIR" 2>/dev/null || true
fi
if ! docker run --rm --pull never --user postgres \
    --entrypoint /bin/sh --mount "type=bind,src=${WAL_DIR},dst=/wal" \
    "${REGISTRY}/vorosegyes/vessel-tracker-postgres:${IMAGE_TAG}" -c 'test -w /wal'; then
  echo "HIBA: a WAL archivum nem irhato a postgres felhasznalo szamara: ${WAL_DIR}" >&2
  echo "     (a `postgres` UID-je: ${POSTGRES_UID:-nincs})" >&2
  exit 1
fi

# **A KORABBI API-KONTENER ES A KORABBI IMAGE-EK** -> **a hiba eseten a
# REGI image-ek indulnak vissza** (a migracio tranzakciokent fut -> a
# sema a regi allapotban marad -> a regi image-ek mukodnek) -> **a site
# nem marad le**.
# **A `docker compose up -d` a kontenert UJRAEPITI** (a regit torli) ->
# **a `docker start` a hibaagban mar nem talalna meg semmit** -> **a
# korabbi image tagjet kell megjegyezni, es a compose-t azzal a taggel
# ujrainditani**.
PREVIOUS_API_CONTAINER=$(docker compose -f "$COMPOSE" ps -q api 2>/dev/null || true)
PREVIOUS_API_IMAGE=""
if [ -n "$PREVIOUS_API_CONTAINER" ]; then
  PREVIOUS_API_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$PREVIOUS_API_CONTAINER" 2>/dev/null || true)
fi
PREVIOUS_API_TAG=""
case "$PREVIOUS_API_IMAGE" in
  *:* ) PREVIOUS_API_TAG="${PREVIOUS_API_IMAGE##*:}" ;;
esac

PREVIOUS_WEB_CONTAINER=$(docker compose -f "$COMPOSE" ps -q web 2>/dev/null || true)
PREVIOUS_WEB_IMAGE=""
if [ -n "$PREVIOUS_WEB_CONTAINER" ]; then
  PREVIOUS_WEB_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$PREVIOUS_WEB_CONTAINER" 2>/dev/null || true)
fi
PREVIOUS_WEB_TAG=""
case "$PREVIOUS_WEB_IMAGE" in
  *:* ) PREVIOUS_WEB_TAG="${PREVIOUS_WEB_IMAGE##*:}" ;;
esac

rollback() {
  # **A SÉMA VISSZAÁLLÍTÁSA** (a `fejlesztesi-iranyok.md` 12. pontja):
  # ha a migráció lefutott és a séma megváltozott, a régi image-ek nem
  # tudnak az új sémán futni -> **a downgrade a migrációt futtató (új)
  # image-dzsel történik, a régi image-ek visszaállítása ELŐTT** -> ha a
  # downgrade elbukik, a script jelzi, és a régi image-eket akkor is
  # visszaállítja.
  if [ "${SCHEMA_UPGRADED:-0}" = "1" ] && [ -n "${PREVIOUS_REVISION:-}" ]; then
    echo "HIBA: a deploy nem sikerult -> a DB sema visszaallitasa (${CURRENT_REVISION:-?} -> ${PREVIOUS_REVISION})" >&2
    docker compose -f "$COMPOSE" stop api > /dev/null 2>&1 || true
    if docker compose -f "$COMPOSE" run --rm \
        -e DATABASE_URL="${MIGRATION_DATABASE_URL:-}" api alembic downgrade "${PREVIOUS_REVISION}" > /dev/null 2>&1; then
      if [ -n "${STATE_FILE:-}" ]; then rm -f "${STATE_FILE}" 2>/dev/null || true; fi
      echo "    a DB sema visszaallitva: ${PREVIOUS_REVISION}"
    else
      echo "FIGYELEM: a DB sema downgrade nem sikerult (${PREVIOUS_REVISION}) -> a DB az uj seman marad; kezi beavatkozas kell" >&2
    fi
  fi
  # **A REGI API IMAGE-VEL** -> **a compose ujraepiti a kontenert** ->
  # **a regi kontener mar nem letezik a recreate utan**.
  if [ -n "${PREVIOUS_API_TAG:-}" ] && [ "${PREVIOUS_API_TAG}" != "${IMAGE_TAG}" ]; then
    echo "HIBA: a deploy nem sikerult -> a korabbi API image visszaallitasa (${PREVIOUS_API_IMAGE})" >&2
    IMAGE_TAG="${PREVIOUS_API_TAG}" docker compose -f "$COMPOSE" up -d --no-deps --wait --wait-timeout 120 api > /dev/null 2>&1 || true
  fi
  # **A WEB IS A REGI IMAGE-T KAPJA** (a teljes deploy a webet is
  # uppalja) -> **a web nem publikalt uj oldalt**.
  if [ -n "${PREVIOUS_WEB_TAG:-}" ] && [ "${PREVIOUS_WEB_TAG}" != "${WEB_IMAGE_TAG}" ]; then
    echo "HIBA: a deploy nem sikerult -> a korabbi web image visszaallitasa (${PREVIOUS_WEB_IMAGE})" >&2
    WEB_IMAGE_TAG="${PREVIOUS_WEB_TAG}" docker compose -f "$COMPOSE" up -d --no-deps web > /dev/null 2>&1 || true
  fi
}
trap 'if [ $? -ne 0 ]; then rollback; fi' EXIT

echo "==> a compose leállítása (a migráció előtt)"
docker compose -f "$COMPOSE" stop api

echo "==> a DB egészségének megvárása"
# **A FRISS INSTALLACIO** -> **a postgres kontener ekkor indul el** ->
# **a `docker compose run` a fuggoseget elinditja, de NEM VAR meg az
# egészseget** -> **a migracio a DB inicializalasa elott futna** ->
# **"Connection refused"** -> **a deploy elbukik** ->
# **a `--wait` a health checkre var** (a meglevo, futo DB-n azonnal
# visszatér).
docker compose -f "$COMPOSE" up -d --wait --wait-timeout 180 postgres

# **A SÉMA-REVÍZIÓ MENTÉSE A ROLLBACK PONTHOZ** (a `fejlesztesi-iranyok.md`
# 12. pontja): a migráció előtt a jelenlegi Alembic-revíziót, utána a
# újat; ha változott, a `STATE_FILE` megjegyzi a korábbi revíziót a
# `rollback` és a `rollback-nas.sh` számára -> a régi image-ek a régi
# sémán indulnak vissza. A fájl nem titok (revízió-azonosítók), ezért
# 0644 (a `rollback-nas.sh` nem rootként olvassa).
STATE_FILE="${DUNA_DEPLOY_STATE_FILE:-${DUNA_APP_ENV_FILE}.state}"
SCHEMA_UPGRADED=0
PREVIOUS_REVISION=$(docker compose -f "$COMPOSE" run --rm \
  -e DATABASE_URL="${MIGRATION_DATABASE_URL}" api alembic current 2>/dev/null \
  | awk 'NF { print $1; exit }')
if [ -n "$PREVIOUS_REVISION" ] && ! [[ "$PREVIOUS_REVISION" =~ ^[A-Za-z0-9_]+$ ]]; then
  echo "HIBA: a séma-revízió értelmezhetetlen: ${PREVIOUS_REVISION}" >&2
  exit 1
fi

echo "==> a migráció"
# **A `-e` felulirja a service kornyezetét** -> **a migracio a
# superuserrel fut** -> **az app a szuk `public_api` szerepkorrel marad**
# (a `02` §9).
docker compose -f "$COMPOSE" run --rm \
  -e DATABASE_URL="${MIGRATION_DATABASE_URL}" api alembic upgrade head

# **A MIGRÁCIÓ UTÁNI REVÍZIÓ** -> ha eltér a korábbitól, a rollbacknak
# vissza kell állítania a korábbi sémát (a `rollback` és a
# `rollback-nas.sh` a `PREVIOUS_REVISION`-re downgradel).
if [ -n "$PREVIOUS_REVISION" ]; then
  SCHEMA_UPGRADED=1
  CURRENT_REVISION=$(docker compose -f "$COMPOSE" run --rm \
    -e DATABASE_URL="${MIGRATION_DATABASE_URL}" api alembic current 2>/dev/null \
    | awk 'NF { print $1; exit }')
  if [ -n "$CURRENT_REVISION" ] && [ "$CURRENT_REVISION" = "$PREVIOUS_REVISION" ]; then
    SCHEMA_UPGRADED=0
    rm -f "$STATE_FILE" 2>/dev/null || true
  else
    (
      umask 022
      printf '%s\n%s\n' "$PREVIOUS_REVISION" "${CURRENT_REVISION:-?}" > "${STATE_FILE}.tmp.$$"
    )
    chmod 0644 "${STATE_FILE}.tmp.$$" 2>/dev/null || true
    mv -f "${STATE_FILE}.tmp.$$" "$STATE_FILE"
  fi
fi

# **A LOGIN SZEREPEK** -> **a migracio hozta letre a NOLOGIN
# szerepeket** -> **a LOGIN szerepeknek ezek TAGJAINAK kell lenniuk**
# -> **a szerepeket a migracio UTAN, az `up -d` ELOTT kell letrehozni**
# -> **a `create-login-roles.sh` a `.env` URL-jeiből veszi a nevet es a
# jelszot** (a `02` §9).
echo "==> a DB LOGIN szerepek"
COMPOSE_FILE="$COMPOSE" ./infra/create-login-roles.sh

echo "==> a compose indítása"
# **A `--wait` megvárja, hogy a kontener EGESZSEG** (a health check) ->
# **a smoke teszt nem versenyez az API indulásával** -> **a deploy nem
# bukik el feleslegesen** (a `07` §9).
if [ "$API_ONLY" = "--api-only" ]; then
  docker compose -f "$COMPOSE" up -d --wait --wait-timeout 120 postgres api
else
  docker compose -f "$COMPOSE" up -d --wait --wait-timeout 120
fi

echo "==> a cron telepítése"
# **A MONITORING A GAZDAN MUKODIK, NEM AZ APPLIKACION** ->
# **a crontab a smoke elott telepedik** -> **akkor is van mentes es
# watchdog, ha a smoke elbukik**.
install_crontab

echo "==> a cron es naplok ellenorzese"
bash infra/check-ops.sh "$ENVIRONMENT"

echo "==> a health check"
./infra/smoke.sh "${ENVIRONMENT}"

echo "==> a deploy kész (${ENVIRONMENT}, image: ${REGISTRY}/vorosegyes/vessel-tracker-*@${IMAGE_TAG})"
