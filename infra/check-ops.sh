#!/usr/bin/env bash
set -euo pipefail

environment="${1:-}"
case "$environment" in
  staging) cron_name=duna-ops; prefix=duna ;;
  production) cron_name=duna-ops-production; prefix=duna-production ;;
  *) echo "HIBA: hasznalat: $0 staging|production" >&2; exit 2 ;;
esac

cron_dir="${DUNA_CRON_DIR:-/etc/cron.d}"
log_dir="${DUNA_LOG_DIR:-/var/log}"
failed=0

check_job() {
  local file="$1" schedule="$2" command="$3"
  if [ ! -r "$file" ] || ! awk -v schedule="$schedule" -v command="$command" '
    $1 " " $2 " " $3 " " $4 " " $5 == schedule && $6 == "root" &&
    index($0, command) && index($0, "flock -s -w 1800 /tmp/duna-deploy.lock") { found = 1 }
    END { exit !found }
  ' "$file"; then
    echo "HIBA: hianyzo vagy hibas cron: ${file}: ${command}" >&2
    failed=1
  fi
}

cron="${cron_dir}/${cron_name}"
shared="${cron_dir}/duna-prune"
check_job "$cron" "17 3 * * 0" "/opt/duna/infra/backup.sh"
check_job "$cron" "47 4 * * 0" "/opt/duna/infra/restore-drill.sh"
check_job "$cron" "17 5 * * *" "/opt/duna/infra/load-state.sh"
check_job "$cron" "0 9 * * 1" "/opt/duna/infra/watchdog/check-pull.sh"
check_job "$cron" "23 * * * *" "/opt/duna/infra/watchdog/watchdog.sh"
check_job "$shared" "7 6 * * 0" "/opt/duna/infra/prune-images.sh"
check_job "$shared" "30 7 * * 0" "/opt/duna/infra/logrotate.conf"

for name in backup restore-drill load-state watchdog check-pull; do
  if [ ! -r "${log_dir}/${prefix}-${name}.log" ]; then
    echo "FIGYELEM: a naplo meg nem olvashato: ${log_dir}/${prefix}-${name}.log" >&2
  fi
done
for name in prune logrotate; do
  if [ ! -r "${log_dir}/duna-${name}.log" ]; then
    echo "FIGYELEM: a naplo meg nem olvashato: ${log_dir}/duna-${name}.log" >&2
  fi
done

if [ "$failed" -ne 0 ]; then
  exit 1
fi
echo "A cron bejegyzesek megvannak; a naplok letezese nem igazolja a sikeres futast."
