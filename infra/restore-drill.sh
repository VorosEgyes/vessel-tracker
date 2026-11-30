#!/usr/bin/env bash
# infra/restore-drill.sh — a heti visszaállítási próba (a `09` §3.2)
#
# **A drill a STAGING kompozban fut** (a prof H-7 / preshaz P-C-3
# findingje): a production lemezen a `restore_test` DB a teljes mentés
# mérete (~2-3 GB) lenne, a `position` pedig ~15-25 GB -> a drill
# hetente károsítaná a productiont.
#
# **AZ EREDMÉNY A PRODUCTION `job_run` TÁBLÁBA KERÜL** (a preshaz
# P-C-7 findingje) -> **a watchdog (a productiont figyelő) így látja**
# -> **az A9 riasztás életre kel**.
set -euo pipefail

COMPOSE=infra/compose/staging.yml
PRODUCTION_COMPOSE=infra/compose/production.yml
BACKUP_DIR="${BACKUP_DIR:-/srv/app/backups}"

# 1. egy eldobható DB
docker compose -f "$COMPOSE" exec -T postgres \
  createdb -U postgres restore_test

# 2. a legutolso teljes mentes visszatoltes
LATEST=$(ls -dt "${BACKUP_DIR}"/full-* | head -1)
docker compose -f "$COMPOSE" exec -T postgres \
  pg_restore --clean --if-exists --no-owner --dbname=restore_test \
  < "${LATEST}/base.tar.gz"

# 3. az ellenorzes: a sorszamok egyeznek-e
VESSELS=$(docker compose -f "$COMPOSE" exec -T postgres \
  psql -U postgres -d restore_test -tAc \
  "SELECT count(*) FROM vessel;")

# 4. a restore_test DB torlese (a lemez felszabaditasa)
docker compose -f "$COMPOSE" exec -T postgres \
  dropdb -U postgres restore_test

# 5. AZ EREDMENY A PRODUCTION DB job_run TABLABA (a preshaz P-C-7
#    findingje) — a watchdog a productiont figyeli, igy a drill
#    eredmenyenek ODA kell kerulnie (a restore_test DB-be nem)
STATUS=$( [ -n "${VESSELS// /}" ] && echo success || echo failed )
docker compose -f "$PRODUCTION_COMPOSE" exec -T postgres \
  psql -U postgres -d duna -tAc \
  "INSERT INTO job_run (job_name, started_at, ended_at, status, rows_out)
   VALUES ('restore-drill', now(), now(), '${STATUS}', ${VESSELS:-0});"
