#!/usr/bin/env bash
# infra/rollback-nas.sh — az előző image-ek visszaállítása a NAS-on
#
# **A `release.sh` (a Macről SSH-n) és az `auto-deploy-staging.sh` (a NAS
# cronjából) hívja**, ha a deploy vagy az utólagos ellenőrzés elbukik.
# A NAS-on fut, mert a `nas-env.sh` / `nas-production-env.sh` (portok,
# `.env` útvonala, `deploy` helper) és a compose fájlok ott vannak.
#
# **HASZNÁLAT:**
#   bash infra/rollback-nas.sh <staging|production> <api_tag> [web_tag]
#
# **A SÉMA VISSZAÁLLÍTÁSA** (a `fejlesztesi-iranyok.md` 12. pontja): a
# `deploy.sh` a sikeres migráció után a `STATE_FILE`-ba
# (`${DUNA_APP_ENV_FILE}.state`, alapból
# `/srv/app/app-staging.env.state` / `app-production.env.state`) írja a
# korábbi és az új Alembic-revíziót. Ha a fájl létezik és a kettő eltér,
# a script a régi image-ek visszaállítása ELŐTT a MOSTANI (új) image-dzsel
# lefuttatja a `alembic downgrade <korábbi revízió>`-t; ha a downgrade
# elbukik, jelzi, és a régi image-eket akkor is visszaállítja (a DB az
# új sémán marad). Ha a fájl nincs (a deploy nem migrált), a séma
# változatlan.
#
# **A `WEB_IMAGE_TAG` a `deploy` helper allowlistjében nincs benne** ->
# az `env` paranon át adjuk át a compose-nak (`deploy env IMAGE_TAG=...
# WEB_IMAGE_TAG=... docker compose ...`).
set -euo pipefail

ENVIRONMENT="${1:?staging|production}"
API_TAG="${2:?az api tag kell}"
WEB_TAG="${3:-}"

case "$ENVIRONMENT" in
  staging)
    ENV_FILE="nas-env.sh"
    COMPOSE="infra/compose/staging.yml"
    ;;
  production)
    ENV_FILE="nas-production-env.sh"
    COMPOSE="infra/compose/production.yml"
    ;;
  *)
    echo "HIBA: a környezet 'staging' vagy 'production' kell legyen (nem: ${ENVIRONMENT})" >&2
    exit 1
    ;;
esac

# **A TAG-EK AZ SSH/COMPOSE PARANCSBA KERÜLNEK** -> csak engedélyezett
# karakterek (a SHA tag hexa, a web tag `staging-<sha>` / `production-<sha>`).
if ! [[ "$API_TAG" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "HIBA: az api tag érvénytelen: ${API_TAG}" >&2
  exit 1
fi
if [ -n "$WEB_TAG" ] && ! [[ "$WEB_TAG" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "HIBA: a web tag érvénytelen: ${WEB_TAG}" >&2
  exit 1
fi

cd "$(dirname "$0")/.."
if [ ! -f "./${ENV_FILE}" ]; then
  echo "HIBA: a NAS környezetfájl (${ENV_FILE}) nem létezik -> a visszaállítás nem mehet" >&2
  exit 1
fi
# shellcheck disable=SC1091
. "./${ENV_FILE}"

# **A SÉMA VISSZAÁLLÍTÁSA** (a `fejlesztesi-iranyok.md` 12. pontja):
# a `deploy.sh` által a sikeres migráció után írt állapotfájl alapján ->
# a downgrade a MOSTANI (új) image-dzsel fut, a régi image-ek
# visszaállítása ELŐTT -> ha a downgrade elbukik, a script jelzi, és a
# régi image-eket akkor is visszaállítja.
SCHEMA_NOTE="a DB sémája változatlan (nincs rögzített séma-változás)"
STATE_FILE="${DUNA_DEPLOY_STATE_FILE:-${DUNA_APP_ENV_FILE:-/srv/app/app-${ENVIRONMENT}.env}.state}"
if [ -f "$STATE_FILE" ]; then
  PREVIOUS_REVISION=$(sed -n '1p' "$STATE_FILE")
  CURRENT_REVISION=$(sed -n '2p' "$STATE_FILE")
  if [ -n "$PREVIOUS_REVISION" ] && [ "$PREVIOUS_REVISION" != "$CURRENT_REVISION" ]; then
    echo "==> a DB séma visszaállítása (${CURRENT_REVISION:-?} -> ${PREVIOUS_REVISION})"
    CURRENT_API_CONTAINER=$(deploy docker compose -f "$COMPOSE" ps -q api 2>/dev/null || true)
    CURRENT_API_TAG=""
    if [ -n "$CURRENT_API_CONTAINER" ]; then
      CURRENT_API_IMAGE=$(deploy docker inspect --format '{{.Config.Image}}' \
        "$CURRENT_API_CONTAINER" 2>/dev/null || true)
      case "$CURRENT_API_IMAGE" in
        *:*) CURRENT_API_TAG="${CURRENT_API_IMAGE##*:}" ;;
      esac
    fi
    if [ -z "$CURRENT_API_TAG" ] || ! [[ "$CURRENT_API_TAG" =~ ^[A-Za-z0-9._-]+$ ]]; then
      echo "FIGYELEM: a futó api image tagje nem olvasható -> a séma downgrade kihagyva" >&2
      SCHEMA_NOTE="a DB sémája nem állt vissza (a futó api image tagje nem olvasható)"
    elif deploy env IMAGE_TAG="${CURRENT_API_TAG}" \
          docker compose -f "$COMPOSE" stop api > /dev/null 2>&1 \
        && deploy env IMAGE_TAG="${CURRENT_API_TAG}" \
          docker compose -f "$COMPOSE" run --rm \
          -e DATABASE_URL="${MIGRATION_DATABASE_URL}" api \
          alembic downgrade "${PREVIOUS_REVISION}" > /dev/null 2>&1; then
      echo "    a DB séma visszaállítva: ${PREVIOUS_REVISION}"
      SCHEMA_NOTE="a DB sémája visszaállítva (${PREVIOUS_REVISION})"
      deploy rm -f "$STATE_FILE" > /dev/null 2>&1 || true
    else
      echo "FIGYELEM: a DB séma downgrade nem sikerült -> a DB az új sémán marad; kézi beavatkozás kell" >&2
      SCHEMA_NOTE="a DB sémája nem állt vissza (a downgrade sikertelen) -> a DB az új sémán marad"
    fi
  fi
fi

echo "==> visszaállítás: api=${API_TAG}${WEB_TAG:+ web=${WEB_TAG}} (${ENVIRONMENT})"
if [ -n "$WEB_TAG" ]; then
  deploy env IMAGE_TAG="${API_TAG}" WEB_IMAGE_TAG="${WEB_TAG}" \
    docker compose -f "$COMPOSE" up -d --no-deps --wait --wait-timeout 120 api web
else
  deploy env IMAGE_TAG="${API_TAG}" \
    docker compose -f "$COMPOSE" up -d --no-deps --wait --wait-timeout 120 api
fi

echo "FIGYELEM: a visszaállítás az image-eket állította vissza; ${SCHEMA_NOTE}."
echo "==> az egészség ellenőrzése"
if ! curl -fsS "http://127.0.0.1:${API_PORT}/health" \
    | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
  echo "HIBA: a visszaállított API nem egészséges (${API_PORT}/health)" >&2
  exit 1
fi
echo "==> a visszaállítás kész (${API_TAG})"
