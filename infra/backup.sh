#!/usr/bin/env bash
# infra/backup.sh — a heti teljes mentés (a host cron)
#
# **A `pg_basebackup` és a `pg_dump` a DB IMAGE SAJÁT KLIENSÉVEL fut**
# -> **a `postgres` KONTÉNERBEN** -> **a kliens verziója MINDIG egyezik
# a DB image-verziójával** -> **a NAS-on a DSM 11.11-es kliensével a
# `pg_basebackup` "incompatible server version" hibával ELBUKOTT**
# (a `docs/deployment-first-run.md` NAS-korlát; a heti mentés így egyetlen
# alkalommal sem készült el: a `pg_basebackup` a `set -e` miatt a
# `pg_dump`-ot is meghiusította).
#
# **A KONTÉNER A UNIX SOCKETEN CSATLAKOZIK** -> **a `pg_hba.conf` `local
# ... trust` szabálya miatt jelsz nem kell** -> **a mentés nem megy át
# a DB publikált portján**.
#
# **A KIÉPÍTETT LAYOUT VÁLTOZATLAN** -> **`full-<STAMP>/base.tar.gz`,
# `full-<STAMP>/pg_wal.tar.gz`, `full-<STAMP>/backup_manifest`** ->
# **a `09` §2.2 visszaállítási próba (a `restore-drill.sh`) ezt várja**.
#
# **A MENTES INTEGRITASA A KONTENERBEN** -> **a `pg_basebackup` utan a
# `pg_verifybackup` ellenorzi a manifestet es a WAL-t** -> **hiba eseten
# a mentes nem kerul a hostra**.
#
# **AZ OFFSITE MASOLAT** a `DUNA_OFFSITE_DIR` (ha be van allitva) ala
# kerul, ugyanazzal a 28 napos retencióval.
set -euo pipefail

STAMP=$(date +%Y%m%d-%H%M)
ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"
ENVIRONMENT="${DUNA_ENVIRONMENT:-production}"
BACKUP_DIR="${BACKUP_DIR:-/volume1/docker/duna-${ENVIRONMENT}/backups}"

# **A `compose` fajl a repó gyökere alatt van** -> **a script a repó
# gyökerébe `cd`-el** -> **a `docker compose` a fájlt a `cwd`-ből
# olvassa** -> **a `cron` a `/opt/duna/infra/backup.sh`-t hívja** ->
# **a `dirname` a `/opt/duna/infra`** -> **a `..` a `/opt/duna`**.
cd "$(dirname "$0")/.."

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
  echo "HIBA: a kornyezet-fajl nem olvashato: ${ENV_FILE} (a cron root-kent fut)"
  exit 1
fi

if [ ! -f "$COMPOSE_FILE" ]; then
  echo "HIBA: a compose fajl nincs meg: ${COMPOSE_FILE} (a DUNA_ENVIRONMENT=${ENVIRONMENT})"
  exit 1
fi

# **A `compose exec` a teljes compose modellt interpolalja** -> **a
# `DATABASE_URL` a `api` service-en kotelezo** -> **a hiany a hiba
# belsejeben lenne elrejtve**.
if [ -z "$(env_value DATABASE_URL)" ]; then
  echo "HIBA: a DATABASE_URL nincs a ${ENV_FILE}-ben -> a mentes nem mehet"
  exit 1
fi

# **A `docker` A NAS-ON A `/usr/local/bin/docker`** (a DSM
# ContainerManager sajat symlinkje) -> **a `sudo env` (a `PATH`-et
# URESEN hagyja) NEM TARTALMAZZA a `/usr/local/bin`-t** -> **a `docker`
# "command not found" hibával elbukna** -> **a script maga keresi meg a
# binárist** -> **a `cron` (a `/etc/cron.d/duna-ops` PATH-ja) és a
# `sudo env` is ugyanazzal a klienssel fut**.
#
# **A `DOCKER_BIN` env-variabel a felhasznalo huzasa** -> **a script
# elfogadja, DE CSAK ha fajl** -> **a nem letezo path ne "No such file or
# directory" nyers bash-hibával bukjon**.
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
  echo "HIBA: a docker CLI nem talalhato (a PATH-on es a DSM helyen sem): ${DOCKER_BIN:-nincs meg}"
  exit 1
fi

# **A `docker compose` a compose v2 plugint keresi** -> **a DSM-en a
# `/usr/local/lib/docker/cli-plugins/docker-compose`** -> **a `docker`
# a sajt gyokere alatt keresi** -> **a `/usr/local/bin/docker` symlink
# ezt automatikusan megtalalja** (a `DOCKER_CONFIG` nem kell).
compose() {
  "$DOCKER_BIN" compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

FULL_DIR="${BACKUP_DIR}/full-${STAMP}"
SCHEMA_FILE="${BACKUP_DIR}/schema-${STAMP}.sql"
SCHEMA_TMP="${SCHEMA_FILE}.tmp"
CONTAINER_DIR="/tmp/duna-backup-${STAMP}"
CONTAINER_VERIFY_DIR="/tmp/duna-verify-${STAMP}"

# **A RESZLEGES MENTES NEM MARADHAT MEG** -> **egy felig kesz
# `full-<STAMP>` konytar nem nezhat ervenyes mentesnek** -> **a `trap`
# a kilepeskor takarít** -> **a sikeres futas utan nem nyul hozza**.
BACKUP_COMPLETE=0
cleanup() {
  rm -f "$SCHEMA_TMP"
  if [ "$BACKUP_COMPLETE" -eq 1 ]; then
    return
  fi
  rm -rf "$FULL_DIR"
}
trap cleanup EXIT

mkdir -p "$BACKUP_DIR"

echo "==> a teljes mentes (a DB image kliensevel, a kontenerben)"
compose exec -T \
  -e DUNA_BACKUP_DIR="${CONTAINER_DIR}" \
  -e DUNA_VERIFY_DIR="${CONTAINER_VERIFY_DIR}" \
  -e DUNA_BACKUP_LABEL="full-${STAMP}" \
  postgres sh -c '
set -eu
# **A KORABBI FUTAS MARADVANYA** -> **a `rm -rf` a `-f` miatt nem hibazik**
# -> **a kontener lemeze nem halmozodik**.
rm -rf "$DUNA_BACKUP_DIR" "$DUNA_VERIFY_DIR"
trap '"'"'rm -rf "$DUNA_VERIFY_DIR"'"'"' EXIT
pg_basebackup \
  --username="${POSTGRES_USER:-postgres}" \
  --dbname="dbname=${POSTGRES_DB:-duna}" \
  --format=tar \
  --gzip \
  --wal-method=stream \
  --label="$DUNA_BACKUP_LABEL" \
  -D "$DUNA_BACKUP_DIR"
# **A MENTES INTEGRITASANAK ELLENORZESE** (a `pg_verifybackup`) ->
# **a tar formatumot kozvetlenul nem ertelmezi** -> **a base.tar.gz es
# a pg_wal.tar.gz kicsomagolasa egy ideiglenes konyvtarba** -> **a
# manifest ellenorzi az osszes fajlt es a WAL-t** -> **hiba eseten a
# script elbukik, a reszleges mentes nem kerul a hostra**.
mkdir -p "$DUNA_VERIFY_DIR/data/pg_wal"
tar -xzf "$DUNA_BACKUP_DIR/base.tar.gz" -C "$DUNA_VERIFY_DIR/data"
tar -xzf "$DUNA_BACKUP_DIR/pg_wal.tar.gz" -C "$DUNA_VERIFY_DIR/data/pg_wal"
pg_verifybackup --manifest-path="$DUNA_BACKUP_DIR/backup_manifest" "$DUNA_VERIFY_DIR/data"
rm -rf "$DUNA_VERIFY_DIR"
'

# **A MENTES A HOSTRA KERUL** -> **a `compose cp` a kontener tartalmat
# a hostra masolja** -> **a layout a `pg_basebackup` sajatja marad**.
compose cp "postgres:${CONTAINER_DIR}/." "$FULL_DIR"

# **A RESZLEGES MENTES NEM NEV** -> **a kotelezo fajlok ellenorzese**
# -> **a `pg_basebackup` hiba eseten a `compose cp` nem fut le**.
for required in base.tar.gz pg_wal.tar.gz backup_manifest; do
  if [ ! -s "${FULL_DIR}/${required}" ]; then
    echo "HIBA: a mentes nem teljes: ${FULL_DIR}/${required} hianyzik vagy ures"
    exit 1
  fi
done

# **A TELJES MENTES ITT MAR IGÉZETT** -> **a `pg_verifybackup` a
# kontenerben ellenorizte** -> **a további hiba (a schema vagy az
# offsite masolat) nem törölheti a valid teljes mentest**.
BACKUP_COMPLETE=1

# **A kontenerbeli maradvany** -> **a `compose cp` utan nem kell** ->
# **a hiba nem buktatja el a mentest** (a mentes mar megvan).
compose exec -T postgres rm -rf "$CONTAINER_DIR" || true

echo "==> a schema (a gyors visszaallitashoz)"
compose exec -T postgres sh -c '
set -eu
exec pg_dump \
  --username="${POSTGRES_USER:-postgres}" \
  --dbname="dbname=${POSTGRES_DB:-duna}" \
  --schema-only \
  --no-owner \
  --no-privileges
' > "$SCHEMA_TMP"
mv "$SCHEMA_TMP" "$SCHEMA_FILE"

# **AZ OFFSITE MASOLAT** (a `fejlesztesi-iranyok` 15. pont) -> **ha a
# `DUNA_OFFSITE_DIR` be van allitva (kulso lemez / masik NAS mountja),
# a teljes mentes es a schema oda is atkerul** -> **ugyanaz a 28 napos
# retencio** -> **ha a cel nem erheto el, a helyi mentes megvan, de a
# script hibaval lep ki** (a cron naploban latszik).
OFFSITE_DIR="${DUNA_OFFSITE_DIR:-}"
OFFSITE_FAILED=0
WAL_DIR="${BACKUP_DIR}/wal"
if [ -n "$OFFSITE_DIR" ]; then
  OFFSITE_ENV_DIR="${OFFSITE_DIR}/${ENVIRONMENT}"
  echo "==> az offsite masolat: ${OFFSITE_ENV_DIR}"
  OFFSITE_TEMP=""
  OFFSITE_FULL="${OFFSITE_ENV_DIR}/full-${STAMP}"
  if mkdir -p "$OFFSITE_ENV_DIR" \
    && [ ! -e "$OFFSITE_FULL" ] \
    && OFFSITE_TEMP=$(mktemp -d "${OFFSITE_ENV_DIR}/.full-${STAMP}.XXXXXXXX") \
    && cp -R "$FULL_DIR/." "$OFFSITE_TEMP" \
    && cp "$SCHEMA_FILE" "${OFFSITE_ENV_DIR}/"; then
    OFFSITE_VERIFIED=1
    for required in base.tar.gz pg_wal.tar.gz backup_manifest; do
      if [ ! -s "${OFFSITE_TEMP}/${required}" ] \
        || ! cmp -s "$FULL_DIR/$required" "${OFFSITE_TEMP}/${required}"; then
        OFFSITE_VERIFIED=0
      fi
    done
    if ! cmp -s "$SCHEMA_FILE" "${OFFSITE_ENV_DIR}/$(basename "$SCHEMA_FILE")"; then
      OFFSITE_VERIFIED=0
    fi
    if [ -d "$WAL_DIR" ]; then
      if mkdir -p "${OFFSITE_ENV_DIR}/wal"; then
        shopt -s nullglob
        for wal_file in "$WAL_DIR"/*; do
          if [ ! -f "$wal_file" ]; then
            echo "HIBA: nem fajl a WAL-archivumban: ${wal_file}" >&2
            OFFSITE_VERIFIED=0
            continue
          fi
          wal_target="${OFFSITE_ENV_DIR}/wal/$(basename "$wal_file")"
          if [ ! -e "$wal_target" ]; then
            wal_tmp=$(mktemp "${OFFSITE_ENV_DIR}/wal/.wal-copy.XXXXXXXX") || {
              OFFSITE_VERIFIED=0
              continue
            }
            if ! cp "$wal_file" "$wal_tmp" || ! cmp -s "$wal_file" "$wal_tmp" \
              || ! mv -n "$wal_tmp" "$wal_target"; then
              OFFSITE_VERIFIED=0
            fi
            rm -f "$wal_tmp"
          fi
          if ! cmp -s "$wal_file" "$wal_target"; then
            echo "HIBA: az offsite WAL elter: ${wal_target}" >&2
            OFFSITE_VERIFIED=0
          fi
        done
        shopt -u nullglob
      else
        OFFSITE_VERIFIED=0
      fi
    else
      echo "HIBA: a helyi WAL-archivum nem letezik: ${WAL_DIR}" >&2
      OFFSITE_VERIFIED=0
    fi
    if [ "$OFFSITE_VERIFIED" -eq 1 ]; then
      if [ -e "$OFFSITE_FULL" ] || ! mv -n "$OFFSITE_TEMP" "$OFFSITE_FULL" \
        || [ -e "$OFFSITE_TEMP" ]; then
        OFFSITE_VERIFIED=0
      fi
    fi
    if [ "$OFFSITE_VERIFIED" -eq 0 ]; then
      echo "HIBA: az offsite masolat ellenorzese sikertelen (${OFFSITE_ENV_DIR}) -> a helyi mentes megvan" >&2
      OFFSITE_FAILED=1
    else
      find "$OFFSITE_ENV_DIR" -maxdepth 1 -name 'full-*' -mtime +28 -exec rm -rf {} +
      find "$OFFSITE_ENV_DIR" -maxdepth 1 -name 'schema-*.sql' -mtime +28 -delete
      echo "    az offsite masolat kesz: ${OFFSITE_ENV_DIR}/full-${STAMP}"
    fi
  else
    echo "HIBA: az offsite masolat sikertelen (${OFFSITE_ENV_DIR}) -> a helyi mentes megvan" >&2
    OFFSITE_FAILED=1
  fi
  if [ "$OFFSITE_FAILED" -eq 1 ] && [ -n "$OFFSITE_TEMP" ] && [ -d "$OFFSITE_TEMP" ]; then
    echo "FIGYELEM: a felig kesz offsite masolat kezi ellenorzesre megmaradt: ${OFFSITE_TEMP}" >&2
  fi
fi

if [ "$OFFSITE_FAILED" -eq 1 ]; then
  exit 1
fi

# **A regi mentesek takaritasa** (a 4 hetesek meg tartasa)
find "${BACKUP_DIR}" -maxdepth 1 -name 'full-*' -mtime +28 -exec rm -rf {} +
find "${BACKUP_DIR}" -maxdepth 1 -name 'schema-*.sql' -mtime +28 -delete

# **A WAL SEGMENTEK** -> **a PITR archive** -> **a lemez megtelne**
# (a `09` §3: a heti teljes mentes mellett a WAL is kell) ->
# **a `restore_command` a `/srv/app/backups/wal`-bol olvas** ->
# **a 14 napos archivum a PITR ablakot fedi** (a `09` §3: a 7 napos
# ablak -> **a 14 nap a biztonsagos hatar**).
if [ -d "$WAL_DIR" ]; then
  find "$WAL_DIR" -maxdepth 1 -name '0000*' -mtime +14 -delete
fi

echo "==> a kesz: ${FULL_DIR} + ${SCHEMA_FILE}"
