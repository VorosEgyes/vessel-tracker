#!/usr/bin/env bash
# infra/deploy-nas-run.sh — a NAS-i deploy futtatója (leválasztva, lock alatt)
#
# **A `infra/deploy-nas.sh` tölti fel a NAS-ra és `setsid`-dal indítja** ->
# **a helyi SSH megszakadása (Ctrl+C, hálózat, laptop alvás) nem öli meg**
# -> **a deploy végigfut, és a zár (`/tmp/duna-deploy.lock`) a teljes
#   futás alatt a folyamaté**.
#
# **A helyi oldal a státuszfájlból (`<run_id> <kilépőkód>`) és a naplóból
# tudja az eredményt** -> **a `deploy-nas-watch.sh` figyeli közben**.
#
# **HASZNÁLAT (a `deploy-nas.sh` hívja):**
#   deploy-nas-run.sh <environment> <sha> <branch> <remote_script> \
#       <lock_file> <lock_wait_seconds> <status_file> <pid_file> <run_id>
#
# **A `75` KILÉPŐKÓD** -> a lock `lock_wait_seconds` alatt nem szabadult fel
# -> **a hívó nem rollbackel ilyenkor** (nem történt változás).
#
# **A `DUNA_REPO_DIR`** (default `/opt/duna`) -> a teszt ideiglenes
# repóval futtathatja.
set -uo pipefail

ENVIRONMENT="${1:-}"
SHA="${2:-}"
BRANCH="${3:-}"
REMOTE_SCRIPT="${4:-}"
LOCK_FILE="${5:-}"
LOCK_WAIT="${6:-}"
STATUS_FILE="${7:-}"
PID_FILE="${8:-}"
RUN_ID="${9:-}"

if ! [[ "$SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "HIBA: a SHA érvénytelen (${SHA})" >&2
  exit 1
fi
if ! [[ "$BRANCH" =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ ]] || [[ "$BRANCH" == *".."* ]]; then
  echo "HIBA: a branch érvénytelen (${BRANCH})" >&2
  exit 1
fi
case "$ENVIRONMENT" in
  staging | production) ;;
  *)
    echo "HIBA: a környezet érvénytelen (${ENVIRONMENT})" >&2
    exit 1
    ;;
esac
case "$REMOTE_SCRIPT" in
  infra/deploy-staging.sh | infra/deploy-production.sh) ;;
  *)
    echo "HIBA: a deploy script érvénytelen (${REMOTE_SCRIPT})" >&2
    exit 1
    ;;
esac
for path in "$LOCK_FILE" "$STATUS_FILE" "$PID_FILE"; do
  case "$path" in
    /*) ;;
    *)
      echo "HIBA: a(z) ${path} csak abszolút út lehet" >&2
      exit 1
      ;;
  esac
done
if ! [[ "$LOCK_WAIT" =~ ^[0-9]+$ ]] || ! [[ "$RUN_ID" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "HIBA: a lock várakozás vagy a run azonosító érvénytelen" >&2
  exit 1
fi

STATUS_WRITTEN=0
write_status() {
  STATUS_WRITTEN=1
  printf '%s %s\n' "$RUN_ID" "$1" > "${STATUS_FILE}.tmp.$$" 2>/dev/null &&
    mv -f "${STATUS_FILE}.tmp.$$" "$STATUS_FILE" 2>/dev/null || true
}

finish() {
  local rc="${1:-1}"
  write_status "$rc"
  rm -f "$PID_FILE" 2>/dev/null || true
  exit "$rc"
}

# **Váratlan kilépés** -> a státusz akkor is kiderüljön (a figyelő ne
# várja meg a teljes időkorlátot); a `finish` már beírta a végleges kódot.
trap 'if [ "$STATUS_WRITTEN" = "0" ]; then write_status 1; fi; rm -f "$PID_FILE" 2>/dev/null || true' EXIT

printf '%s\n' "$$" > "$PID_FILE" 2>/dev/null || true

REPO_DIR="${DUNA_REPO_DIR:-/opt/duna}"
echo "==> a NAS-i deploy futtató (${ENVIRONMENT}, ${SHA:0:12}, ${RUN_ID})"

exec 9>"$LOCK_FILE" || finish 1
echo "==> a deploy lock megvárása (max ${LOCK_WAIT} s)"
if ! flock -w "$LOCK_WAIT" 9; then
  echo "HIBA: a deploy lock (${LOCK_FILE}) ${LOCK_WAIT} s alatt nem szabadult fel"
  finish 75
fi

if ! cd "$REPO_DIR"; then
  echo "HIBA: a NAS-i repo könyvtár nem érhető el (${REPO_DIR})" >&2
  finish 1
fi

DEPLOY_RC=0
if git fetch --quiet origin "$BRANCH" &&
  git checkout -- . &&
  git checkout --force --quiet "$SHA"; then
  DEPLOY_SHA="$SHA" bash "$REMOTE_SCRIPT"
  DEPLOY_RC=$?
else
  echo "HIBA: a NAS-i checkout nem sikerült (${SHA})" >&2
  DEPLOY_RC=1
fi

# **A production deploy után (sikeres és hibás esetben is) a checkout
# visszaáll a `main`-re** -> a `/opt/duna` a staging auto-deploy és a
# `duna-prune` cron forrása -> **a hibakódot megőrizzük**; a visszaállítás
# a lock alatt történik.
if [ "$BRANCH" != "main" ]; then
  echo "==> a /opt/duna checkout visszaállítása a main-re"
  if ! (
    git fetch --quiet origin main &&
      git checkout -- . &&
      git checkout --force --quiet origin/main
  ); then
    echo "FIGYELEM: a /opt/duna checkout visszaállítása nem sikerült" >&2
  fi
fi

finish "$DEPLOY_RC"
