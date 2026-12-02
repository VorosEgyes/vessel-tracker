#!/usr/bin/env bash
# infra/backup.sh — a heti teljes mentés (a pg_cron vagy a host cron)
#
# **A `pg_basebackup` es a `pg_dump` a HOSTON fut** (a host cron ->
# a PostgreSQL klienseket a VPS-en telepiteni kell) -> **a DB-nek a
# hostrol elerhetonek kell lennie** (a compose a `127.0.0.1:5432`-en
# publikalja) -> **a `postgres` service neve a compose halozaton belul
# ltezik csak** -> **a host oldali URL a `127.0.0.1`-t hasznalja**.
#
# **A `pg_dump` NEM ismeri a `+asyncpg` utagot** (az a SQLAlchemy
# URL-formaja) -> **a libpq URL a `postgresql://`**.
#
# **A jelszot a `/srv/app/.env` adja** (`PGPASSWORD`) -> **a repo-ban
# nincs jelszo** -> **a cron nem inherits a shell kornyezetet** ->
# **a script maga olvas**.
set -euo pipefail

STAMP=$(date +%Y%m%d-%H%M)
BACKUP_DIR="${BACKUP_DIR:-/srv/app/backups}"
ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"

# **A beallitasok a fajlbol.**
env_value() {
  local value
  value=$(sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1)
  value=${value#\"}
  value=${value%\"}
  printf '%s' "$value"
}

# **A libpq URL** (a `+asyncpg` eltavolitasa) -> **a `postgres` a
# compose halozaton belul ltezik** -> **a hoston a `127.0.0.1`**.
DATABASE_URL="${DATABASE_URL:-$(env_value DATABASE_URL)}"
BACKUP_DATABASE_URL="${BACKUP_DATABASE_URL:-$(env_value BACKUP_DATABASE_URL)}"
LIBPQ_URL="${BACKUP_DATABASE_URL:-${DATABASE_URL}}"
LIBPQ_URL="${LIBPQ_URL/postgresql+asyncpg:/postgresql:}"
LIBPQ_URL="${LIBPQ_URL/@postgres:/@127.0.0.1:}"

export PGHOST="${PGHOST:-$(env_value PGHOST)}"
export PGPORT="${PGPORT:-$(env_value PGPORT)}"
export PGUSER="${PGUSER:-$(env_value PGUSER)}"
export PGPASSWORD="${PGPASSWORD:-$(env_value PGPASSWORD)}"
PGHOST="${PGHOST:-127.0.0.1}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:-postgres}"
export PGHOST PGPORT PGUSER

if [ -z "$DATABASE_URL" ] && [ -z "$BACKUP_DATABASE_URL" ]; then
  echo "HIBA: a DATABASE_URL nincs a ${ENV_FILE}-ben -> a mentes nem mehet"
  exit 1
fi

# **A cel konyvtar** -> **a `pg_basebackup` oda ir** -> **a `mkdir` kell,
# ha meg nem ltezik** (az elso futas).
mkdir -p "${BACKUP_DIR}"

# a teljes mentés (a konzisztens pillanatkép)
# **A `-d` a kapcsolati string** -> **a `PG*` env varokbol is olvas**
pg_basebackup --format=tar --gzip \
  --label="full-${STAMP}" \
  -d "${LIBPQ_URL}" \
  -D "${BACKUP_DIR}/full-${STAMP}"

# a séma külön (a gyors visszaállításhoz)
pg_dump --schema-only --no-owner --no-privileges \
  "${LIBPQ_URL}" > "${BACKUP_DIR}/schema-${STAMP}.sql"

# a régi mentések takarítása (a 4 hetesek meg tartása)
find "${BACKUP_DIR}" -maxdepth 1 -name 'full-*' -mtime +28 -exec rm -rf {} +
find "${BACKUP_DIR}" -maxdepth 1 -name 'schema-*.sql' -mtime +28 -delete

# **A WAL SEGMENTEK** -> **a PITR archive** -> **a lemez megtelne**
# (a `09` §3: a heti teljes mentes mellett a WAL is kell) ->
# **a `restore_command` a `/srv/app/backups/wal`-bol olvas** ->
# **a 14 napos archivum a PITR ablakot fedi** (a `09` §3: a 7 napos
# ablak -> **a 14 nap a biztonsagos hatar**).
WAL_DIR="${BACKUP_DIR}/wal"
if [ -d "$WAL_DIR" ]; then
  find "$WAL_DIR" -maxdepth 1 -name '0000*' -mtime +14 -delete
fi
