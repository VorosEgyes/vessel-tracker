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
# **A SÉMA NEM ÁLL VISSZA**: ha a deploy migrációt futtatott, a DB az új
# sémán marad -> a visszaállítás csak az image-eket érinti; ha a migráció
# nem visszafordítható, kézi döntés kell (a script jelzi).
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

echo "==> visszaállítás: api=${API_TAG}${WEB_TAG:+ web=${WEB_TAG}} (${ENVIRONMENT})"
if [ -n "$WEB_TAG" ]; then
  deploy env IMAGE_TAG="${API_TAG}" WEB_IMAGE_TAG="${WEB_TAG}" \
    docker compose -f "$COMPOSE" up -d --no-deps --wait --wait-timeout 120 api web
else
  deploy env IMAGE_TAG="${API_TAG}" \
    docker compose -f "$COMPOSE" up -d --no-deps --wait --wait-timeout 120 api
fi

echo "FIGYELEM: a visszaállítás csak az image-eket állította vissza; a DB sémája az új marad."
echo "==> az egészség ellenőrzése"
if ! curl -fsS "http://127.0.0.1:${API_PORT}/health" \
    | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
  echo "HIBA: a visszaállított API nem egészséges (${API_PORT}/health)" >&2
  exit 1
fi
echo "==> a visszaállítás kész (${API_TAG})"
