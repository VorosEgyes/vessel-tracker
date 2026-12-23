#!/bin/bash
# A napi allapot CSV lehuzasa a service indulasa utan.
#
# A Pi este kikapcsol es reggel 8-kor indul -> a fix 04:17-es cron
# SOHA nem futna -> a lehuzas a BOOT UTAN megy (a kulon
# "ais-pull.service" unitben, a 07 §9.1 szerint).
set -euo pipefail
# A log a "miklos" SAJAT home-jaba megy — a sudo -u miklos NEM tartja meg
# a HOME env-et (a /root-ra allitja) -> a "$HOME" itt a ROSSZ hely lenne.
# A 2026-11-24-i teszt: a "$HOME/.ais-pull.log" nem jott letre, a
# script csendben elbukott.
MIKLOS_HOME="/home/miklos"
LOG="${LOG:-$MIKLOS_HOME/.ais-pull.log}"
DB_FILE="${DB_FILE:-/var/lib/ais/ais.db}"
export DB_FILE

# a service keszen all-e? (a vevonek meg kell indulnia elotte)
#
# A DB fajl a /var/lib/ais alatt van (0750 ais:ais) -> a "miklos" user
# NEM latja -> a "test -f" a sudo-val mukodik (a 2026-11-24-i teszt:
# a sima "[ -f ]" mindig hamis volt -> a ciklus 12x10 masodpercet vart).
attempts=0
until sudo -n test -f "$DB_FILE" && sudo -n test -s "$DB_FILE"; do
    if (( attempts >= 12 )); then
        echo "HIBA: az AIS adatbazis nem elerheto vagy ures: $DB_FILE" >&2
        exit 1
    fi
    sleep 10
    attempts=$((attempts + 1))
done

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
status=0
{
    echo "--- $(date '+%F %T') a boot utani lehuzas indul ---"
    "$SCRIPT_DIR/ais-fetch-state.sh" || status=$?
    echo "--- $(date '+%F %T') a boot utani lehuzas vege (a statusz: $status) ---"
} >> "$LOG" 2>&1
if (( status != 0 )); then
    echo "HIBA: a boot utani lehuzas sikertelen ($status); reszletek: $LOG" >&2
    exit "$status"
fi

touch "$MIKLOS_HOME/.ais-pull.last"
