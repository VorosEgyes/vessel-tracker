#!/usr/bin/env bash
# infra/watchdog/check-pull.sh — a heti lehuzas ellenorzese (a NAS-on)
#
# **A NAS-on fut** (nem a VPS-en) -> **a meresi ut oldali riasztas** ->
# **az A1 check** (a `09` §5.3) -> **a `stat -c` a GNU coreutils
# szintaktikaja** (a NAS Linux, a macOS-en nem mukodik).
#
# A javasolt ellenorzes ideje: hetfon 09:00, a 04:23-as lehuzas utan.
set -euo pipefail

AIS_DATA_DIR="${AIS_DATA_DIR:-/volume1/docker/hermes/data/martin/work/ais-data}"
shopt -s nullglob
files=("$AIS_DATA_DIR"/ais-*.db)
if [ "${#files[@]}" -eq 0 ]; then
  echo "HIBA: egyetlen lehuzott fajl sincs" >&2
  exit 1
fi
latest="${files[0]}"
for file in "${files[@]}"; do
  if [[ "$file" -nt "$latest" ]]; then
    latest="$file"
  fi
done
if stat -c %Y -- "$latest" >/dev/null 2>&1; then
  modified=$(stat -c %Y -- "$latest")
else
  modified=$(stat -f %m -- "$latest")
fi
now=$(date +%s)
# The Monday check is already scheduled after the pull's grace period.
if (( now - modified >= 7 * 86400 )); then
  echo "HIBA: a legutolbi lehuzas legalabb 7 napos: $latest" >&2
  exit 1
fi
