#!/usr/bin/env bash
# infra/deploy-nas.sh — a staging/production deploy a NAS-ra (a LAN-on lévő hoszton)
#
# **A CI (a GitHub-hosted runner) NEM ÉRI EL A NAS-T** (a privát LAN-cím
# a felhőből nem route-olható) -> **ez a script a LAN-on lévő gépről
# fut** (a Macről) -> **a `just deploy-staging` és a
# `just deploy-production` hívja**.
#
# **A KÖRNYEZET AZ ELSŐ ARGUMENTUM** (`staging` | `production`) ->
# **a kettő ugyanazon a NAS-on fut** -> **a külön komponens, a külön
# portok, a külön `.env`, a külön cron-fájl és a külön proxy kell**
# -> **a staginget a production deploy NEM érintheti**.
#
# **A LÉPÉSEK:**
# 1. a `deploy-nas-run.sh` feltöltése a NAS-ra;
# 2. a deploy indítása a NAS-on **leválasztva** (`setsid`, a
#    `infra/deploy-nas-run.sh`-val) -> **a helyi SSH megszakadása (Ctrl+C,
#    hálózat, laptop alvás) nem öli meg a deployt** -> **a zár a teljes
#    futás alatt a folyamaté**;
# 3. a `deploy-nas-watch.sh` figyeli a naplót és a státuszfájlt ->
#    **a helyi oldal a napló kimenetét látja, és a deploy kilépőkódját
#    kapja vissza**; **SSH-szakadáskor újracsatlakozik**, a napló a
#    folytatott byte-offsettől folytatódik;
# 4. a `deploy-nas-run.sh` a NAS-on: a checkout a kívánt commitra (a
#    `git fetch` + a `git checkout`) -> **a NAS-on a `git` nem a forrás**
#    (a fejlesztés a Macen történik) -> **a NAS-i checkout a DEPLOY
#    ARTEFAKTUMA** -> **a helyi módosítások nem érdekesek** (`git checkout
#    -- .` eldobja őket; az untracked segédscriptek megmaradnak); majd
#    `infra/deploy-staging.sh` / `infra/deploy-production.sh` (a web image
#    buildje, a migráció, a konténerek, a cron, a smoke teszt, a proxy).
#    Production után a checkout visszaáll a `main`-re.
#
# **A `--force` KELL** -> **a NAS-on untracked segédfájlok vannak**
# (`nas-env.sh`, `nas-production-env.sh`, a fázis-scriptek) -> **ha a
# checkout egy untracked fájlt felülírna** -> **a checkout MEGÁLLNA** ->
# **a `--force` az ütköző untracked fájlt felülírja a commit változatával**,
# a többi untracked fájl érintetlen marad.
#
# **A ZÁR** (`/tmp/duna-deploy.lock`) -> az `auto-deploy-staging.sh` (a NAS
# cronja) UGYANEZT a zárat használja -> a kézi és az automatikus deploy
# nem fut egyszerre ugyanazon a checkouton (`/opt/duna`).
# **A várakozás `DEPLOY_LOCK_WAIT_SECONDS` (default 2400 s = 40 perc)** ->
# egy staging deploy ~25-35 perc (az auto-deploy is) -> a rövidebb (15
# perces) várakozás miatt a kézi deploy hibával és rollbackkel lépett ki,
# miközben az auto-deploy még futott. Ha a zár nem szabadul fel, a
# kilépőkód `75` (a `release.sh` ilyenkor NEM rollbackel: nem történt
# változás).
#
# **A `DEPLOY_WAIT_SECONDS` (default 3600 s)** -> a helyi oldal maximális
# várakozása a deploy befejezésére; lejáratkor `124` (a NAS-i folyamat
# leválasztva tovább futhat, rollback nélkül).
#
# **A KULCS** (`~/.ssh/duna_ci_deploy`) -> **a publikus fele a NAS
# `authorized_keys`-ében van** -> **a privát fele soha nem kerül a
# repóba**.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENVIRONMENT="${1:-staging}"
KEY="${DEPLOY_SSH_KEY_FILE:-$HOME/.ssh/duna_ci_deploy}"
# **A DEPLOYOLANDÓ COMMIT** -> **a default a helyi HEAD** (a `main`-en
# vagy a friss feature-ágon) -> **a `DEPLOY_SHA` felülírhatja**.
SHA="${DEPLOY_SHA:-$(git -C "$REPO_ROOT" rev-parse HEAD)}"
# **A SHA ELLENŐRZÉSE** -> **a SHA az SSH parancs és a futtató
# argumentumai közé kerül** -> **csak a teljes 40 karakteres hexa SHA
# megengedett**.
if ! [[ "$SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "HIBA: a DEPLOY_SHA egy 40 karakteres hexa SHA kell legyen (nem: ${SHA})" >&2
  exit 1
fi

LOCK_WAIT="${DEPLOY_LOCK_WAIT_SECONDS:-2400}"
WAIT_SECONDS="${DEPLOY_WAIT_SECONDS:-3600}"
WATCH_SECONDS="${DEPLOY_WATCH_SECONDS:-600}"
RETRY_SLEEP="${DEPLOY_RETRY_SLEEP_SECONDS:-5}"
if ! [[ "$LOCK_WAIT" =~ ^[0-9]+$ ]]; then
  echo "HIBA: a DEPLOY_LOCK_WAIT_SECONDS csak nemnegatív egész szám lehet (nem: ${LOCK_WAIT})" >&2
  exit 1
fi
if ! [[ "$WAIT_SECONDS" =~ ^[0-9]+$ ]]; then
  echo "HIBA: a DEPLOY_WAIT_SECONDS csak nemnegatív egész szám lehet (nem: ${WAIT_SECONDS})" >&2
  exit 1
fi
if ! [[ "$WATCH_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
  echo "HIBA: a DEPLOY_WATCH_SECONDS csak pozitív egész szám lehet (nem: ${WATCH_SECONDS})" >&2
  exit 1
fi
if ! [[ "$RETRY_SLEEP" =~ ^[0-9]+$ ]]; then
  echo "HIBA: a DEPLOY_RETRY_SLEEP_SECONDS csak nemnegatív egész szám lehet (nem: ${RETRY_SLEEP})" >&2
  exit 1
fi

case "$ENVIRONMENT" in
  staging)
    HOST="${STAGING_HOST:-192.168.0.207}"
    USER_NAME="${STAGING_USER:-hermesadmin}"
    REMOTE_SCRIPT="infra/deploy-staging.sh"
    # **A staging a `main`-ről megy** (a CI a `main` CI-ja után).
    REMOTE_BRANCH="${STAGING_BRANCH:-main}"
    ;;
  production)
    HOST="${PRODUCTION_HOST:-192.168.0.207}"
    USER_NAME="${PRODUCTION_USER:-hermesadmin}"
    REMOTE_SCRIPT="infra/deploy-production.sh"
    # **A production a `release/*` branchről megy** (a `release-terv` 9.)
    # -> **a branch kötelező** -> **a `main`-ről nem deployolható**.
    REMOTE_BRANCH="${PRODUCTION_BRANCH:-}"
    if [ -z "$REMOTE_BRANCH" ]; then
      # **A BRANCH A HELYI REPOBÓL** -> **a release branch, ami tartalmazza
      # a deployolt commitot** -> **a remote neve** (`origin/<branch>`).
      REMOTE_BRANCH=$(git -C "$REPO_ROOT" branch --contains "$SHA" --format='%(refname:short)' \
        | grep -E '^release/' | head -1 || true)
      if [ -z "$REMOTE_BRANCH" ]; then
        echo "HIBA: a production deployhoz a release/* branch szukseges (a PRODUCTION_BRANCH env vagy a helyi release branch alapjan)" >&2
        echo "     (a deployolt commit: ${SHA})" >&2
        exit 1
      fi
    fi
    # **A JÓVÁHAGYÁS KAPUJA** -> **a production deploy a LAN-on fut, a
    # GitHub-hosted runner nem éri el a NAS-t** -> **a jóváhagyást
    # (a `production` environment reviewer) a LAN-on futó deploynek is
    # ellenőriznie kell** -> **a jóváhagyott SHA-kat a GitHub
    # deployment-mentések tartalmazzák**.
    "$REPO_ROOT/infra/check-production-approval.sh" "$SHA"
    ;;
  *)
    echo "HIBA: a környezet 'staging' vagy 'production' kell legyen (nem: ${ENVIRONMENT})" >&2
    exit 1
    ;;
esac

# **A BRANCH ELLENŐRZÉSE** -> **a branch az SSH parancs és a futtató
# argumentumai közé kerül** -> **a `git check-ref-format` a `;`-t
# megengedi** (az érvényes ref nevekben lehet) -> **az engedélyezett
# karakterlista kell** -> **szóköz, `;`, `$` és visszaperjel nélkül**.
if ! [[ "$REMOTE_BRANCH" =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ ]] || [[ "$REMOTE_BRANCH" == *".."* ]]; then
  echo "HIBA: a branch neve ervenytelen: ${REMOTE_BRANCH}" >&2
  exit 1
fi
# **A HOST ÉS A FELHASZNÁLÓ** -> **az SSH célargumentumai** ->
# **az engedélyezett karakterlista kell** (a szóköz egy második
# argumentumot hozna létre).
if ! [[ "$HOST" =~ ^[A-Za-z0-9._:-]+$ ]] || ! [[ "$USER_NAME" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "HIBA: a hosz vagy a felhasznalo neve ervenytelen (${HOST} / ${USER_NAME})" >&2
  exit 1
fi

if [ ! -f "$KEY" ]; then
  echo "HIBA: a deploy kulcs nem ltezik: ${KEY}" >&2
  exit 1
fi

RUNNER_LOCAL="${REPO_ROOT}/infra/deploy-nas-run.sh"
WATCH_LOCAL="${REPO_ROOT}/infra/deploy-nas-watch.sh"
if [ ! -f "$RUNNER_LOCAL" ] || [ ! -f "$WATCH_LOCAL" ]; then
  echo "HIBA: a NAS-i deploy segédszkriptjei nem találhatók (infra/deploy-nas-{run,watch}.sh)" >&2
  exit 1
fi

RUNNER_REMOTE="/tmp/duna-deploy-run-${ENVIRONMENT}.sh"
LOCK_FILE="/tmp/duna-deploy.lock"
STATUS_FILE="/tmp/duna-deploy-${ENVIRONMENT}.status"
LOG_FILE="/tmp/duna-deploy-${ENVIRONMENT}.log"
PID_FILE="/tmp/duna-deploy-${ENVIRONMENT}.pid"
RUN_ID="${SHA}-$(date -u +%Y%m%dT%H%M%SZ)-$$"
if ! [[ "$RUN_ID" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "HIBA: a run azonosító érvénytelen: ${RUN_ID}" >&2
  exit 1
fi

# **A KAPCSOLAT MEGTARTÁSA** -> a rövid hálózati szünet ne szakítsa meg a
# figyelést; a NAS-i deploy amúgy is leválasztva fut, a helyi oldal
# újracsatlakozik.
SSH_OPTS=(
  -i "$KEY"
  -o BatchMode=yes
  -o StrictHostKeyChecking=accept-new
  -o ServerAliveInterval=30
  -o ServerAliveCountMax=10
)
ssh_nas() {
  ssh "${SSH_OPTS[@]}" "${USER_NAME}@${HOST}" "$@"
}

on_interrupt() {
  echo "" >&2
  echo "FIGYELEM: a helyi deploy megszakítva; a NAS-i deploy leválasztva tovább fut." >&2
  echo "    állapot: ${STATUS_FILE} (run: ${RUN_ID}), napló: ${LOG_FILE}" >&2
  exit 130
}
trap on_interrupt INT TERM HUP

# **A FIGYELŐ CSATORNÁJA** (FIFO) -> a háttérben indított ssh `SIGINT`-et
# figyelmen kívül hagyja (async parancs) -> a `cleanup` kilövi a
# megszakításkor, hogy ne maradjon életben a helyi oldalon.
WATCH_FIFO="${TMPDIR:-/tmp}/duna-deploy-watch-$$.fifo"
rm -f "$WATCH_FIFO"
if ! mkfifo "$WATCH_FIFO"; then
  echo "HIBA: a figyelő FIFO létrehozása nem sikerült (${WATCH_FIFO})" >&2
  exit 1
fi
WATCH_PID=""
cleanup() {
  if [ -n "$WATCH_PID" ]; then
    kill "$WATCH_PID" 2>/dev/null || true
    wait "$WATCH_PID" 2>/dev/null || true
  fi
  rm -f "$WATCH_FIFO" 2>/dev/null || true
}
trap cleanup EXIT

echo "==> a ${ENVIRONMENT} deploy (${HOST}, ${SHA})"

# 1. a futtató feltöltése a NAS-ra
if ! ssh_nas "cat > '${RUNNER_REMOTE}' && chmod 700 '${RUNNER_REMOTE}'" < "$RUNNER_LOCAL"; then
  echo "HIBA: a NAS-i deploy futtató feltöltése nem sikerült (${RUNNER_REMOTE})" >&2
  exit 1
fi

# 2. az indítás leválasztva (`setsid`) -> a helyi SSH megszakadása nem
# öli meg a deployt; a teljes kimenet a naplóba, az eredmény a státuszfájlba.
if ! ssh_nas "rm -f '${STATUS_FILE}' '${PID_FILE}'; : > '${LOG_FILE}'; setsid bash '${RUNNER_REMOTE}' '${ENVIRONMENT}' '${SHA}' '${REMOTE_BRANCH}' '${REMOTE_SCRIPT}' '${LOCK_FILE}' '${LOCK_WAIT}' '${STATUS_FILE}' '${PID_FILE}' '${RUN_ID}' </dev/null >>'${LOG_FILE}' 2>&1 &"; then
  echo "HIBA: a NAS-i deploy indítása nem sikerült" >&2
  exit 1
fi

# 3. a figyelés: a napló folytatólagos kimenete + a státusz
DEADLINE=$(( $(date +%s) + WAIT_SECONDS ))
WATCH_OFFSET=0
DEPLOY_RC=""
while :; do
  if [ "$(date +%s)" -ge "$DEADLINE" ]; then
    echo "FIGYELEM: a NAS-i deploy a ${WAIT_SECONDS} s-os helyi időkorláton belül nem fejeződött be; a folyamat leválasztva tovább futhat." >&2
    echo "    állapot: ${STATUS_FILE}, napló: ${LOG_FILE}" >&2
    exit 124
  fi
  WATCH_RESULT=""
  ssh "${SSH_OPTS[@]}" "${USER_NAME}@${HOST}" \
    "bash -s -- '${RUN_ID}' '${STATUS_FILE}' '${LOG_FILE}' '${PID_FILE}' '${WATCH_OFFSET}' '${WATCH_SECONDS}'" \
    < "$WATCH_LOCAL" > "$WATCH_FIFO" &
  WATCH_PID=$!
  while IFS= read -r line; do
    case "$line" in
      "__DUNA_DEPLOY_DONE__ "*)
        WATCH_RESULT="done:${line#__DUNA_DEPLOY_DONE__ }"
        ;;
      "__DUNA_DEPLOY_PENDING__")
        WATCH_RESULT="pending"
        ;;
      "__DUNA_DEPLOY_LOST__")
        WATCH_RESULT="lost"
        ;;
      *)
        printf '%s\n' "$line"
        WATCH_OFFSET=$(( WATCH_OFFSET + $(printf '%s\n' "$line" | wc -c) ))
        ;;
    esac
  done < "$WATCH_FIFO"
  wait "$WATCH_PID" 2>/dev/null || true
  WATCH_PID=""
  case "$WATCH_RESULT" in
    done:*)
      DEPLOY_RC="${WATCH_RESULT#done:}"
      break
      ;;
    lost)
      echo "HIBA: a NAS-i deploy folyamat eltűnt státusz nélkül (napló: ${LOG_FILE})" >&2
      exit 1
      ;;
    pending)
      continue
      ;;
  esac
  # **Nincs marker: az SSH kapcsolat megszakadt** -> a NAS-i folyamat
  # leválasztva tovább fut; újracsatlakozás a napló folytatásával.
  sleep "$RETRY_SLEEP"
done

if ! [[ "$DEPLOY_RC" =~ ^[0-9]+$ ]]; then
  echo "HIBA: a NAS-i deploy státusza értelmezhetetlen (${DEPLOY_RC})" >&2
  exit 1
fi
if [ "$DEPLOY_RC" -eq 75 ]; then
  echo "HIBA: a deploy lock (${LOCK_FILE}) ${LOCK_WAIT} s alatt nem szabadult fel -> a ${ENVIRONMENT} deploy nem indult el" >&2
  exit 75
fi
if [ "$DEPLOY_RC" -ne 0 ]; then
  echo "HIBA: a ${ENVIRONMENT} deploy elbukott (${SHA}, napló: ${LOG_FILE})" >&2
  exit "$DEPLOY_RC"
fi
echo "==> a ${ENVIRONMENT} deploy kesz (${SHA})"
