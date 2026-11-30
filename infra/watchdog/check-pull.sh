#!/usr/bin/env bash
# infra/watchdog/check-pull.sh — a heti lehuzas ellenorzese (a NAS-on)
#
# **A NAS-on fut** (nem a VPS-en) -> **a meresi ut oldali riasztas** ->
# **az A1 check** (a `09` §5.3) -> **a `stat -c` a GNU coreutils
# szintaktikaja** (a NAS Linux, a macOS-en nem mukodik).
#
# **A cron:** hetente, hétfon 09:00 (a lehuzas utan 5 oraval).
set -euo pipefail

LATEST=$(ls -t /volume1/docker/hermes/data/martin/work/ais-data/ais-*.db 2>/dev/null | head -1)
if [ -z "$LATEST" ]; then
  echo "HIBA: egyetlen lehuzott fajl sincs" >&2
  exit 1
fi
# a hatar 4 nap (a prof C-7 / preshaz P-C-1 findingje): a lehuzas heti,
# igy a 8 napos hatar gyakorlatilag sosem lep tul — a 4 nap a heti
# ritmus + 3 nap tartalek, es a 2. heti kimaradast AZONNAL jelzi
AGE_DAYS=$(( ( $(date +%s) - $(stat -c %Y "$LATEST") ) / 86400 ))
if [ "$AGE_DAYS" -gt 4 ]; then
  echo "HIBA: a legutolbi lehuzas ${AGE_DAYS} napos (a hatar: 4)" >&2
  exit 1
fi
