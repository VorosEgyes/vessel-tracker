#!/usr/bin/env bash
# infra/auto-deploy-staging.sh — a main → staging automatikus deploy a NAS-on
#
# **A NAS cronja hívja 5 percenként** (`/etc/cron.d/duna-auto`, hermesadmin):
# a `main` új commitját (a `build.yml` által a GHCR-be tolt
# `vessel-tracker-api:<sha>` manifestjét) látva a staginget magától
# deployolja -> a main → staging út AI nélkül működik
# (a `docs/uzemeltetes-ujratervezes.md` 3.4).
#
# **A LÉPÉSEK:**
# 1. `flock -n` -> ha éppen deploy fut (a `deploy-nas.sh` is ezt a zárat
#    használja), kilép;
# 2. `git fetch origin main` -> a cél SHA (a `origin/main`);
# 3. a futó staging API image tagje (a compose projekt címkéjéből) ->
#    ha egyezik, nincs teendő;
# 4. ha a cél SHA korábban már elbukott (`STATE_FILE`), nem próbálja újra
#    (a `origin/main` változásáig);
# 5. a GHCR manifest ellenőrzése (`docker manifest inspect` — a csomag
#    nyilvános, a build a feltöltés előtt nem látszik) -> ha még nincs,
#    várakozás a következő ciklusra;
# 6. a checkout a cél SHA-ra, a korábbi tagok mentése, a
#    `deploy-staging.sh`, hiba esetén `rollback-nas.sh` a mentett tagokkal.
#
# **SOHA NEM DEPLOYOL MÁST, MINT AZ `origin/main`** -> a production gate
# (a `deploy-production.yml` + `check-production-approval.sh`) érintetlen.
set -euo pipefail

REPO_DIR="${DUNA_REPO_DIR:-/opt/duna}"
cd "$REPO_DIR"

DOCKER_BIN="${DOCKER_BIN:-/var/packages/ContainerManager/target/usr/bin/docker}"
export PATH="$(dirname "$DOCKER_BIN"):$PATH"

LOCK_FILE="${DUNA_AUTO_DEPLOY_LOCK:-/tmp/duna-deploy.lock}"
STATE_FILE="${DUNA_AUTO_DEPLOY_STATE:-$REPO_DIR/.auto-deploy-staging.failed}"
API_IMAGE="${DUNA_AUTO_DEPLOY_API_IMAGE:-ghcr.io/vorosegyes/vessel-tracker-api}"
PROJECT="${DUNA_AUTO_DEPLOY_PROJECT:-duna-staging}"

# **A ZÁR UGYANAZ, MINT A `deploy-nas.sh`-É** -> a kézi deploy és az
# automatikus deploy nem fut egyszerre ugyanazon a checkouton.
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  exit 0
fi

if ! git fetch --quiet origin main; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') HIBA: a git fetch (origin main) sikertelen"
  exit 1
fi
TARGET="$(git rev-parse origin/main)"

# **A FUTÓ STAGING API KONTÉNER** (a compose projekt + service címke alapján,
# komponálás nélkül -> nem kell a compose környezet).
CONTAINER="$("$DOCKER_BIN" ps -q \
  --filter "label=com.docker.compose.project=${PROJECT}" \
  --filter "label=com.docker.compose.service=api" | head -1 || true)"
if [ -z "$CONTAINER" ]; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') nincs futó staging api konténer -> kihagyva"
  exit 0
fi
RUNNING_IMAGE="$("$DOCKER_BIN" inspect --format '{{.Config.Image}}' "$CONTAINER")"
RUNNING_TAG="${RUNNING_IMAGE##*:}"

if [ "$TARGET" = "$RUNNING_TAG" ]; then
  exit 0
fi

if [ -f "$STATE_FILE" ] && [ "$(cat "$STATE_FILE")" = "$TARGET" ]; then
  # **A KORÁBBI PRÓBÁT NEM ISMÉTLI** -> különben 5 percenként újrapróbálná
  # a hibás commitot -> a `origin/main` következő változásáig vár.
  exit 0
fi

# **A GHCR MANIFEST** -> a `build.yml` feltöltötte-e már az image-et?
# (a `docker manifest inspect` a nyilvános csomagnál hitelesítés nélkül megy)
if ! "$DOCKER_BIN" manifest inspect "${API_IMAGE}:${TARGET}" > /dev/null 2>&1; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') a ${API_IMAGE}:${TARGET} még nincs a GHCR-ben -> várakozás"
  exit 0
fi

# **A KORÁBBI STAGING IMAGE-EK** (a rollback ponthoz) -> a futó konténer
# image tagjei (api most, web a staging web konténeréből).
WEB_CONTAINER="$("$DOCKER_BIN" ps -q \
  --filter "label=com.docker.compose.project=${PROJECT}" \
  --filter "label=com.docker.compose.service=web" | head -1 || true)"
PREVIOUS_API_TAG="$RUNNING_TAG"
PREVIOUS_WEB_TAG=""
if [ -n "$WEB_CONTAINER" ]; then
  PREVIOUS_WEB_IMAGE="$("$DOCKER_BIN" inspect --format '{{.Config.Image}}' "$WEB_CONTAINER")"
  PREVIOUS_WEB_TAG="${PREVIOUS_WEB_IMAGE##*:}"
fi

echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') a staging auto-deploy indul: ${RUNNING_TAG} -> ${TARGET}"

if git checkout -- . && git checkout --force --quiet "$TARGET"; then
  if DEPLOY_SHA="$TARGET" bash infra/deploy-staging.sh; then
    rm -f "$STATE_FILE"
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') a staging auto-deploy kész (${TARGET})"
    exit 0
  fi
fi

echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') HIBA: a staging auto-deploy elbukott (${TARGET}) -> visszaállítás" >&2
printf '%s\n' "$TARGET" > "$STATE_FILE"
if [ -f infra/rollback-nas.sh ] && [ -n "$PREVIOUS_API_TAG" ]; then
  bash infra/rollback-nas.sh staging "$PREVIOUS_API_TAG" "$PREVIOUS_WEB_TAG" || true
fi
exit 1
