#!/usr/bin/env bash
# infra/backup.sh — a heti teljes mentés (a pg_cron vagy a host cron)
#
# **A `pg_basebackup` es a `pg_dump` a HOSTON fut** (a host cron ->
# a PostgreSQL klienseket a VPS-en telepiteni kell) -> **a DB
# parametereit a `PGHOST`/`PGUSER`/`PGDATABASE` env varok adnak** ->
# **a jelszot a `PGPASSWORD` (vagy a `~/.pgpass`) adja** -> **a repo-ban
# nincs jelszo**.
set -euo pipefail

STAMP=$(date +%Y%m%d-%H%M)
BACKUP_DIR="${BACKUP_DIR:-/srv/app/backups}"

# **A cel konyvtar** -> **a `pg_basebackup` oda ir** -> **a `mkdir` kell,
# ha meg nem ltezik** (az elso futas).
mkdir -p "${BACKUP_DIR}"

# a teljes mentés (a konzisztens pillanatkép)
pg_basebackup --format=tar --gzip --pgdata \
  --label="full-${STAMP}" \
  -D "${BACKUP_DIR}/full-${STAMP}"

# a séma külön (a gyors visszaállításhoz)
pg_dump --schema-only --no-owner --no-privileges \
  "$DATABASE_URL" > "${BACKUP_DIR}/schema-${STAMP}.sql"

# a régi mentések takarítása (a 4 hetesek meg tartása)
find "${BACKUP_DIR}" -maxdepth 1 -name 'full-*' -mtime +28 -exec rm -rf {} +
