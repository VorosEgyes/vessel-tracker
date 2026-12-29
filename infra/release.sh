#!/usr/bin/env bash
# infra/release.sh — a staging/production kiadás egy paranccsal
#
# **A `docs/uzemeltetes-ujratervezes.md` 3.4 / a `fejlesztesi-iranyok.md` 32.
# pontja.** A kanonikus kiadási út (a `just release-staging` /
# `just release-production` hívja):
#
# 1. **preflight**: a SHA 40 hex; a staging a `main`-en (a `origin/main`
#    tartalmazza), a production `release/*` ágon van; a `build.yml` zöld
#    futása a SHA-ra (`gh run list`); production esetén a
#    `infra/check-production-approval.sh` (a GitHub `production` environment
#    jóváhagyása — a gate változatlan);
# 2. **mentés**: a jelenleg futó staging/production api+web image tagje
#    (a rollback ponthoz);
# 3. **deploy**: `infra/deploy-nas.sh <env>` (SSH a NAS-ra, LAN) — a
#    deploy a NAS-on **leválasztva** fut (`setsid`), a helyi oldal a
#    státusz- és naplófájlt figyeli -> **a helyi megszakítás (Ctrl+C,
#    timeout, hálózat) nem öli meg a NAS-i deployt, és nem rollbackel**
#    (a folyamat a NAS-on befejeződik; az állapot a
#    `/tmp/duna-deploy-<env>.status` fájlban, a napló a
#    `/tmp/duna-deploy-<env>.log`-ban látszik);
# 4. **ellenőrzés**: a site URL, a katalógus `meta.total`, a health (a NAS
#    loopbackjén) — a `deploy.sh` smoke tesztje után, kívülről is;
# 5. **rollback**: ha a deploy vagy az ellenőrzés elbukik, a mentett
#    tagokkal `infra/rollback-nas.sh` (az image-ek visszaállítása; a DB
#    sémáját a `deploy.sh` állapotfájlja alapján a korábbi Alembic-
#    revízióra downgradeli, ha a deploy migrált — lásd a
#    `fejlesztesi-iranyok.md` 12. pontját). **A rollback is a közös
#    deploy-zár alatt fut** (`/tmp/duna-deploy.lock`). Ha a zár
#    `DEPLOY_LOCK_WAIT_SECONDS` (default 2400) alatt nem szabadul fel
#    (75), a deploy el sem indult -> nincs rollback.
#
# **HASZNÁLAT:** `infra/release.sh <staging|production> [<sha>]`
#   - a SHA default: a `DEPLOY_SHA` env, vagy a helyi HEAD;
#   - a várakozás a buildre: `RELEASE_WAIT_SECONDS` (default 900),
#     a lekérdezés: `RELEASE_POLL_SECONDS` (default 15);
#   - a deploy-lock várakozása: `DEPLOY_LOCK_WAIT_SECONDS` (default 2400).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENVIRONMENT="${1:-}"

case "$ENVIRONMENT" in
  staging)
    HOST="${STAGING_HOST:-192.168.0.207}"
    USER_NAME="${STAGING_USER:-hermesadmin}"
    SITE_URL="${STAGING_SITE_URL:-https://192.168.0.207:9443}"
    API_PORT="${STAGING_API_PORT:-8001}"
    EXPECTED_BRANCH="main"
    ;;
  production)
    HOST="${PRODUCTION_HOST:-192.168.0.207}"
    USER_NAME="${PRODUCTION_USER:-hermesadmin}"
    SITE_URL="${PRODUCTION_SITE_URL:-https://192.168.0.207:9446}"
    API_PORT="${PRODUCTION_API_PORT:-8002}"
    EXPECTED_BRANCH="release/*"
    ;;
  *)
    echo "HIBA: használat: $0 <staging|production> [<sha>]" >&2
    exit 2
    ;;
esac

KEY="${DEPLOY_SSH_KEY_FILE:-$HOME/.ssh/duna_ci_deploy}"
SHA="${2:-${DEPLOY_SHA:-$(git -C "$REPO_ROOT" rev-parse HEAD)}}"
if ! [[ "$SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "HIBA: a SHA egy 40 karakteres hexa SHA kell legyen (nem: ${SHA})" >&2
  exit 1
fi
if [ ! -f "$KEY" ]; then
  echo "HIBA: a deploy kulcs nem létezik: ${KEY}" >&2
  exit 1
fi
if ! [[ "$HOST" =~ ^[A-Za-z0-9._:-]+$ ]] || ! [[ "$USER_NAME" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "HIBA: a host vagy a felhasználó érvénytelen (${HOST} / ${USER_NAME})" >&2
  exit 1
fi

LOCK_WAIT="${DEPLOY_LOCK_WAIT_SECONDS:-2400}"
if ! [[ "$LOCK_WAIT" =~ ^[0-9]+$ ]]; then
  echo "HIBA: a DEPLOY_LOCK_WAIT_SECONDS csak nemnegatív egész szám lehet (nem: ${LOCK_WAIT})" >&2
  exit 1
fi

# **A KAPCSOLAT MEGTARTÁSA** -> a rövid hálózati szünet ne szakítsa meg
# a kapcsolatot (a NAS-i deploy amúgy is leválasztva fut).
ssh_nas() {
  ssh -i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=accept-new \
    -o ServerAliveInterval=30 -o ServerAliveCountMax=10 \
    "${USER_NAME}@${HOST}" "$@"
}

# **A MEGSZAKÍTÁS** -> a NAS-i deploy leválasztva tovább fut -> a helyi
# kiadás nem rollbackel (nem tudhatja, mi történik éppen), csak jelzi az
# állapot- és naplófájl helyét.
on_interrupt() {
  echo "" >&2
  echo "FIGYELEM: a kiadás megszakítva; a NAS-i deploy (ha már elindult) leválasztva tovább fut a NAS-on." >&2
  echo "    állapot: /tmp/duna-deploy-${ENVIRONMENT}.status, napló: /tmp/duna-deploy-${ENVIRONMENT}.log" >&2
  exit 130
}
trap on_interrupt INT TERM HUP

# =====================================================================
# 1. PREFLIGHT
# =====================================================================
echo "==> preflight (${ENVIRONMENT}, ${SHA:0:12})"

# **A BRANCH** -> a staging a main-ről, a production a release/* ágról.
if ! git -C "$REPO_ROOT" fetch --quiet origin main > /dev/null 2>&1; then
  echo "HIBA: a git fetch (origin main) sikertelen" >&2
  exit 1
fi
REMOTE_BRANCH=""
if [ "$ENVIRONMENT" = "staging" ]; then
  if ! git -C "$REPO_ROOT" merge-base --is-ancestor "$SHA" origin/main; then
    echo "HIBA: a staging csak a main-en lévő commitot deployolhat (${SHA:0:12} nincs az origin/main-en)" >&2
    exit 1
  fi
  REMOTE_BRANCH="main"
else
  if [ -n "${PRODUCTION_BRANCH:-}" ]; then
    if ! [[ "$PRODUCTION_BRANCH" =~ ^release/[A-Za-z0-9._/-]+$ ]]; then
      echo "HIBA: a PRODUCTION_BRANCH érvénytelen: ${PRODUCTION_BRANCH}" >&2
      exit 1
    fi
    git -C "$REPO_ROOT" fetch --quiet origin "$PRODUCTION_BRANCH" > /dev/null 2>&1 || true
    if ! git -C "$REPO_ROOT" merge-base --is-ancestor "$SHA" "origin/${PRODUCTION_BRANCH}"; then
      echo "HIBA: a ${SHA:0:12} nincs az origin/${PRODUCTION_BRANCH} ágon" >&2
      exit 1
    fi
    REMOTE_BRANCH="$PRODUCTION_BRANCH"
  else
    REMOTE_BRANCH=$(git -C "$REPO_ROOT" branch -r --contains "$SHA" --format='%(refname:short)' \
      | grep -E '^origin/release/' | head -1 | sed 's|^origin/||' || true)
    if [ -z "$REMOTE_BRANCH" ]; then
      echo "HIBA: a production deployhoz release/* branch szükséges (a PRODUCTION_BRANCH env vagy a helyi release branch alapján)" >&2
      exit 1
    fi
  fi
fi

# **A BUILD ZÖLD A SHA-RA** -> a GHCR-ben lennie kell az api image-nek
# (a deploy a SHA taget húzza). A `build.yml` a main/release push után fut.
if ! command -v gh > /dev/null 2>&1; then
  echo "HIBA: a gh (a GitHub CLI) nem található -> a build ellenőrzése nem mehet" >&2
  exit 1
fi
WAIT_SECONDS="${RELEASE_WAIT_SECONDS:-900}"
POLL_SECONDS="${RELEASE_POLL_SECONDS:-15}"
DEADLINE=$(( $(date +%s) + WAIT_SECONDS ))
while :; do
  STATES=$(gh run list --workflow build.yml --commit "$SHA" --limit 20 \
    --json status,conclusion --jq '.[] | "\(.status):\(.conclusion)"' 2> /dev/null || true)
  if printf '%s\n' "$STATES" | grep -q '^completed:success$'; then
    echo "    a build.yml zöld a ${SHA:0:12}-ra"
    break
  fi
  if printf '%s\n' "$STATES" | grep -Eq '^completed:(failure|cancelled|timed_out|startup_failure)$' \
      && ! printf '%s\n' "$STATES" | grep -Eq '^(queued|in_progress|waiting|pending|requested):'; then
    echo "HIBA: a build.yml nem zöld a ${SHA:0:12}-ra (${STATES//$'\n'/, })" >&2
    exit 1
  fi
  if [ "$(date +%s)" -ge "$DEADLINE" ]; then
    echo "HIBA: a build.yml nem fejeződött be időben (${SHA:0:12}, ${WAIT_SECONDS}s)" >&2
    exit 1
  fi
  sleep "$POLL_SECONDS"
done

# **A PRODUCTION GATE** -> változatlanul a `check-production-approval.sh`.
if [ "$ENVIRONMENT" = "production" ]; then
  "$REPO_ROOT/infra/check-production-approval.sh" "$SHA"
fi

# =====================================================================
# 2. A FUTÓ IMAGE-EK MENTÉSE (a rollback ponthoz)
# =====================================================================
echo "==> a jelenlegi image-ek mentése"
PREVIOUS_REFS=$(ssh_nas "export PATH=/var/packages/ContainerManager/target/usr/bin:\$PATH; \
  for service in api web; do \
    container=\$(docker ps -q --filter label=com.docker.compose.project=duna-${ENVIRONMENT} \
      --filter label=com.docker.compose.service=\$service | head -1); \
    if [ -n \"\$container\" ]; then docker inspect --format '{{.Config.Image}}' \"\$container\"; fi; \
  done")
PREVIOUS_API_TAG=""
PREVIOUS_WEB_TAG=""
while IFS= read -r ref; do
  [ -n "$ref" ] || continue
  case "$ref" in
    *vessel-tracker-api:*) PREVIOUS_API_TAG="${ref##*:}" ;;
    *vessel-tracker-web:*) PREVIOUS_WEB_TAG="${ref##*:}" ;;
  esac
done <<< "$PREVIOUS_REFS"
echo "    api=${PREVIOUS_API_TAG:-nincs} web=${PREVIOUS_WEB_TAG:-nincs}"
for tag in "$PREVIOUS_API_TAG" "$PREVIOUS_WEB_TAG"; do
  if [ -n "$tag" ] && ! [[ "$tag" =~ ^[A-Za-z0-9._-]+$ ]]; then
    echo "HIBA: a mentett image tag érvénytelen: ${tag}" >&2
    exit 1
  fi
done

rollback() {
  if [ -z "$PREVIOUS_API_TAG" ]; then
    echo "HIBA: nincs mentett korábbi api tag -> a rollback kézi beavatkozást igényel" >&2
    return 1
  fi
  echo "==> ROLLBACK: a korábbi image-ek visszaállítása (api=${PREVIOUS_API_TAG} web=${PREVIOUS_WEB_TAG:-nincs})" >&2
  if ! ssh_nas "flock -w ${LOCK_WAIT} /tmp/duna-deploy.lock bash -c 'cd /opt/duna && bash infra/rollback-nas.sh ${ENVIRONMENT} ${PREVIOUS_API_TAG} ${PREVIOUS_WEB_TAG}'"; then
    echo "HIBA: a rollback sem sikerült -> kézi beavatkozás kell (api=${PREVIOUS_API_TAG} web=${PREVIOUS_WEB_TAG:-nincs})" >&2
    return 1
  fi
  return 0
}

# =====================================================================
# 3. DEPLOY
# =====================================================================
echo "==> deploy a NAS-ra"
set +e
DEPLOY_SHA="$SHA" PRODUCTION_BRANCH="$REMOTE_BRANCH" \
  bash "$REPO_ROOT/infra/deploy-nas.sh" "$ENVIRONMENT"
DEPLOY_STATUS=$?
set -e
case "$DEPLOY_STATUS" in
  0)
    ;;
  130 | 143)
    echo "FIGYELEM: a kiadás megszakítva; a NAS-i deploy leválasztva tovább fut a NAS-on (állapot: /tmp/duna-deploy-${ENVIRONMENT}.status)." >&2
    exit "$DEPLOY_STATUS"
    ;;
  75)
    echo "HIBA: a deploy nem indult el: a NAS-i deploy lock ${LOCK_WAIT} s alatt nem szabadult fel -> nincs mit visszaállítani" >&2
    exit 75
    ;;
  124)
    echo "FIGYELEM: a NAS-i deploy a helyi várakozási időkorláton belül nem fejeződött be; a folyamat leválasztva tovább futhat -> nincs rollback" >&2
    exit 124
    ;;
  *)
    echo "HIBA: a deploy elbukott (${SHA:0:12})" >&2
    rollback || true
    exit 1
    ;;
esac

# =====================================================================
# 4. ELLENŐRZÉS
# =====================================================================
verify() {
  local attempt
  for attempt in 1 2 3; do
    local health_ok=0 site_code="" total=0
    if ssh_nas "curl -fsS http://127.0.0.1:${API_PORT}/health" 2> /dev/null \
        | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
      health_ok=1
    fi
    # a NAS proxyja saját CA-val (tls internal) -> -k
    site_code=$(curl -ksS -m 20 -o /dev/null -w '%{http_code}' "${SITE_URL}/" 2> /dev/null || true)
    total=$(curl -ksS -m 20 "${SITE_URL}/api/v1/vessels?area=duna&per_page=1" 2> /dev/null \
      | jq -r '.meta.total // 0' 2> /dev/null || echo 0)
    echo "    ellenőrzés (${attempt}/3): health=${health_ok} site=${site_code:-nincs} katalógus=${total:-0}"
    if [ "$health_ok" = "1" ] && [ "$site_code" = "200" ] && [ "${total:-0}" -ge 1 ] 2> /dev/null; then
      return 0
    fi
    sleep "${RELEASE_VERIFY_SLEEP_SECONDS:-5}"
  done
  return 1
}

if ! verify; then
  echo "HIBA: az utólagos ellenőrzés elbukott (${SHA:0:12})" >&2
  rollback || true
  exit 1
fi

echo "==> a ${ENVIRONMENT} kiadás kész (${SHA})"
