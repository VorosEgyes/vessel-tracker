#!/bin/sh
# infra/restore-drill-inner.sh — a visszaallitasi proba kontenerbeli resze
#
# **A `infra/restore-drill.sh` hivja** az eldobhato postgres kontenerben
# (`--user postgres --entrypoint sh ... /drill.sh`) -> **a mentes
# `/backup`-ra olvasasra, a munkakonyvtar `/restore`-ra irasra van
# csatolva**.
#
# **A lepesek:**
# 1. a `base.tar.gz` es a `pg_wal.tar.gz` kicsomagolasa a
#    `/restore/data` ala;
# 2. `pg_verifybackup` a `/backup/backup_manifest` ellen;
# 3. a szerver inditasa a visszaallitott adatkonyvtarbol (csak a sajat
#    unix socketjen);
# 4. a sema- es adatellenorzes (alapveto tablak, alembic-revizio,
#    referencia-seed, hajok es a `vessel_last_position` nezet);
# 5. a szerver leallitasa (a `trap` akkor is, ha a proba elbukik).
#
# **A hiba oka a `/restore/error.txt`-be is beirja** -> **a hivo ezt
# irja a `job_run.error_text`-be**.
set -eu

DATA_DIR="${DRILL_WORK_DIR}/data"
SOCK_DIR="${DRILL_WORK_DIR}/sock"
PITR_TARGET_TIME="${PITR_TARGET_TIME:-}"
PITR_WAL_DIR="${PITR_WAL_DIR:-/wal}"

fail() {
  printf '%s\n' "$*" > "${DRILL_WORK_DIR}/error.txt"
  printf 'HIBA: %s\n' "$*" >&2
  exit 1
}

mkdir -p "${DATA_DIR}/pg_wal" "${SOCK_DIR}"

echo "==> a mentes kicsomagolasa"
tar -xzf "${DRILL_BACKUP_DIR}/base.tar.gz" -C "${DATA_DIR}" \
  || fail "a base.tar.gz kicsomagolasa sikertelen"
tar -xzf "${DRILL_BACKUP_DIR}/pg_wal.tar.gz" -C "${DATA_DIR}/pg_wal" \
  || fail "a pg_wal.tar.gz kicsomagolasa sikertelen"
chmod 0700 "${DATA_DIR}"

echo "==> pg_verifybackup"
pg_verifybackup --manifest-path="${DRILL_BACKUP_DIR}/backup_manifest" "${DATA_DIR}" \
  || fail "a pg_verifybackup sikertelen (a mentes serult)"

echo "==> a szerver inditasa"
cat >> "${DATA_DIR}/postgresql.auto.conf" <<EOF
unix_socket_directories = '${SOCK_DIR}'
EOF

if [ -n "${PITR_TARGET_TIME}" ]; then
  [ -d "${PITR_WAL_DIR}" ] \
    || fail "a PITR WAL-archivum nem erheto el: ${PITR_WAL_DIR}"
  cat >> "${DATA_DIR}/postgresql.auto.conf" <<EOF
restore_command = 'cp ${PITR_WAL_DIR}/%f %p'
recovery_target_time = '${PITR_TARGET_TIME}'
recovery_target_action = 'promote'
EOF
  touch "${DATA_DIR}/recovery.signal"
  echo "    a PITR celido: ${PITR_TARGET_TIME}"
fi

pg_ctl -D "${DATA_DIR}" -l "${DRILL_WORK_DIR}/postgres.log" \
  -w start > /dev/null || fail "a visszaallitott szerver nem indult el"
stop_server() {
  pg_ctl -D "${DATA_DIR}" -m fast -w stop > /dev/null 2>&1 || true
}
trap stop_server EXIT

run_sql() {
  psql -h "${SOCK_DIR}" --username=postgres --dbname=duna --no-psqlrc \
    --quiet --tuples-only --no-align -v ON_ERROR_STOP=1 -c "$1"
}

echo "==> a sema es az adatok ellenorzese"
tables=$(run_sql "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name IN ('vessel','vessel_i18n','vessel_identifier','alembic_version','job_run','data_source','ais_receiver_site')") \
  || fail "a tabla-lekerdezes sikertelen"
[ "${tables}" = "7" ] \
  || fail "a visszaallitott DB-bol hianyzik az alapveto tabla (${tables}/7)"

revision=$(run_sql "SELECT version_num FROM alembic_version LIMIT 1") \
  || fail "az alembic_version nem olvashato"
[ -n "${revision}" ] || fail "az alembic_version ures"
echo "    az alembic revizio: ${revision}"

languages=$(run_sql "SELECT count(*) FROM language") \
  || fail "a language tabla nem olvashato"
[ "${languages}" -ge 3 ] || fail "a referencia-seed hianyos (language: ${languages})"
types=$(run_sql "SELECT count(*) FROM vessel_type") \
  || fail "a vessel_type tabla nem olvashato"
[ "${types}" -ge 1 ] || fail "a referencia-seed hianyos (vessel_type: ${types})"

vessels=$(run_sql "SELECT count(*) FROM vessel") \
  || fail "a vessel tabla nem olvashato"
positions=$(run_sql "SELECT count(*) FROM vessel_last_position") \
  || fail "a vessel_last_position nezet nem olvashato"
echo "    a hajok: ${vessels}, a nezet sorai: ${positions}"

echo "==> a visszaallitasi proba rendben"
