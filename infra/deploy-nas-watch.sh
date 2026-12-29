#!/usr/bin/env bash
# infra/deploy-nas-watch.sh — a NAS-i deploy figyelője (az SSH stdinjén fut)
#
# **A `deploy-nas.sh` küldi a NAS-ra `bash -s -- <args>` formában** ->
# **a napló folytatólagos kimenetét adja a helyi oldalnak, és a
# státuszfájlból jelzi a deploy eredményét**:
#   __DUNA_DEPLOY_DONE__ <rc>  — a deploy befejeződött
#   __DUNA_DEPLOY_PENDING__    — a figyelési időablak lejárt (a helyi oldal új SSH-val folytatja)
#   __DUNA_DEPLOY_LOST__       — a futtató eltűnt státusz nélkül (pl. SIGKILL)
#
# **A napló a megadott byte-offsettől folytatódik** -> az SSH-szakadás
# utáni újracsatlakozáskor nem ismétlődik a teljes napló.
#
# **HASZNÁLAT:**
#   bash -s -- <run_id> <status_file> <log_file> <pid_file> <offset> <max_wait>
set -uo pipefail

RUN_ID="${1:-}"
STATUS_FILE="${2:-}"
LOG_FILE="${3:-}"
PID_FILE="${4:-}"
OFFSET="${5:-0}"
MAX_WAIT="${6:-600}"

if ! [[ "$OFFSET" =~ ^[0-9]+$ ]] || ! [[ "$MAX_WAIT" =~ ^[1-9][0-9]*$ ]] || [ -z "$RUN_ID" ]; then
  echo "HIBA: a figyelő paraméterei érvénytelenek" >&2
  exit 1
fi

# **A napló követése a megadott ponttól** (a `tail` a helyi terminálra ír).
tail -c "+$((OFFSET + 1))" -f "$LOG_FILE" </dev/null 2>/dev/null &
TAIL_PID=$!

stop_tail() {
  kill "$TAIL_PID" 2>/dev/null || true
  wait "$TAIL_PID" 2>/dev/null || true
}

# **A futtató PID-je** -> ha a folyamat eltűnt, de a státusz sem készült el
# (pl. SIGKILL), nem kell az időkorlátig várni.
RUNNER_PID=""
if [ -f "$PID_FILE" ]; then
  RUNNER_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
fi
if ! [[ "$RUNNER_PID" =~ ^[0-9]+$ ]]; then
  RUNNER_PID=""
fi

DEADLINE=$(( $(date +%s) + MAX_WAIT ))
while :; do
  STATUS_LINE=""
  if [ -f "$STATUS_FILE" ]; then
    STATUS_LINE="$(cat "$STATUS_FILE" 2>/dev/null || true)"
  fi
  case "$STATUS_LINE" in
    "$RUN_ID "*)
      RC="${STATUS_LINE#* }"
      stop_tail
      printf '\n__DUNA_DEPLOY_DONE__ %s\n' "$RC"
      exit 0
      ;;
  esac
  if [ -n "$RUNNER_PID" ] && [ -f "$PID_FILE" ] && ! kill -0 "$RUNNER_PID" 2>/dev/null; then
    sleep 1
    STATUS_LINE="$(cat "$STATUS_FILE" 2>/dev/null || true)"
    case "$STATUS_LINE" in
      "$RUN_ID "*)
        continue
        ;;
      *)
        stop_tail
        printf '\n__DUNA_DEPLOY_LOST__\n'
        exit 0
        ;;
    esac
  fi
  if [ "$(date +%s)" -ge "$DEADLINE" ]; then
    stop_tail
    printf '\n__DUNA_DEPLOY_PENDING__\n'
    exit 0
  fi
  sleep 2
done
