#!/usr/bin/env bash
# infra/deploy-production.sh — a production deploy a NAS-on (a LAN-on lévő hoszton)
#
# **A CI (a GitHub-hosted runner) NEM ÉRI EL A NAS-T** (a futtató a
# felhőben van, a NAS a LAN-on) -> **ezt a scriptet a LAN-on lévő gép
# hívja** (a `just deploy-production` a Macről) -> **a hálózati függőség
# nyíltan dokumentált** (a `docs/release-terv.md` 5. pontja) -> **a
# jóváhagyás a GitHub environment reviewer marad** (a `production`
# environment).
#
# **A LÉPÉSEK (a sorrend kötelező):**
# 1. **a web image a NAS-on épül** -> **a GitHub-hosted runner nem éri
#    el a LAN-címet** -> **a buildnek a valós API-hoz kell csatlakoznia**
#    -> **a registryben lévő seedelt (1 hajós) image nem használható**;
# 2. **a `deploy.sh`** (a migráció, a `up -d`, a cron, a smoke teszt);
# 3. **a proxy** (a Caddy) -> **a production proxy külön compose fájl**
#    (`nas-proxy-production.yml`) -> **a `duna-production` projekthez
#    tartozik** -> **a staging proxyja érintetlen marad**.
#
# **A KÖRNYEZET A `nas-production-env.sh`-ből** (a portok, a
# `DUNA_PULL_POLICY`, a `.env` tartalmai) -> **a `deploy` függvény a
# `sudo env`-vel adja át** -> **az `IMAGE_TAG`-et a `DEPLOY_SHA`-ból kell
# felülírni** (a `nas-production-env.sh` a régi shát tartalmazza).
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -f ./nas-production-env.sh ]; then
  echo "HIBA: a NAS production kornyezetfajl (/opt/duna/nas-production-env.sh) nem ltezik -> a deploy nem mehet" >&2
  exit 1
fi
# shellcheck disable=SC1091
. ./nas-production-env.sh

# **A DEPLOYOLT SHA** (a hívó adja át) -> **a `nas-production-env.sh` UTAN
# kell felülírni** (a `nas-production-env.sh` a legutolbb kézi deploy
# sháját tartalmazza).
if [ -z "${DEPLOY_SHA:-}" ]; then
  echo "HIBA: a DEPLOY_SHA nincs megadva -> a deploy nem mehet" >&2
  exit 1
fi
export IMAGE_TAG="${DEPLOY_SHA}"

echo "==> a DB és az API (a bootstrap)"
# **A WEB IMAGE-EK A HELYES WEB IMAGE-EK ELLENŐRZÉSE ELŐTT KELL
# LENNIEK** -> **a registrybeli seedelt (1 hajós) image nem használható**
# -> **a web image a valós DB-vel épül** -> **a DB-nek és az API-nak
# előbb fel kell állnia** -> **a `--api-only` csak a DB-t és az API-t
# állítja fel** (a `deploy.sh` 07 §6.1) -> **a web image hiánya nem
# akadályozza a migrációt**.
deploy ./infra/deploy.sh production --api-only

echo "==> a katalógus ellenőrzése (a web image buildnek nem lehet üresnek lennie)"
# **A KATALÓGUS A VALÓS API-BÓL** -> **a build a valós DB-t látja** ->
# **a statikus oldal a valós hajószámot tartalmazza**.
CATALOGUE=$(curl -fsS "http://127.0.0.1:${API_PORT}/api/v1/vessels?area=duna&per_page=1" \
  | jq -r '.meta.total // 0' 2> /dev/null || echo 0)
echo "    a katalógusban ${CATALOGUE} hajó van"
if [ "${CATALOGUE:-0}" -lt 1 ]; then
  # **AZ ÜRES KATALÓGUS A FRISS DB JELZŐJE** -> **a napi CSV
  # betöltése kell** (a `infra/load-state.sh` a konténerben fut) ->
  # **a production a staging mellett indul -> **a DB a CSV-ből épül**.
  echo "==> a napi adat betöltése (a CSV-ből) -> a katalógus nem lehet üres"
  DUNA_ENVIRONMENT=production deploy ./infra/load-state.sh
fi

echo "==> a web image buildje (a NAS-on, a valós API-hoz csatlakozva)"
# **A `--latest-tag` NINCS** -> a `latest` tagek kivezetve (a deploy a SHA
# taget használja, a `docs/uzemeltetes-ujratervezes.md` 3.2).
deploy python3 scripts/ci/build_web_image.py \
  --tag "ghcr.io/vorosegyes/vessel-tracker-web:production-${IMAGE_TAG}" \
  --site-url "$VT_SITE_ADDRESS" \
  --public-api-base-url "$VT_SITE_ADDRESS" \
  --build-api-base-url "http://127.0.0.1:${API_PORT}"

echo "==> a deploy (a migráció, a konténerek, a cron, a smoke teszt)"
# **A `DUNA_WEB_IMAGE_SOURCE=local`** -> **a `deploy.sh` a web image-et NEM
# húzza a registryből** -> **a helyi (a valós DB-vel épített) image marad**
# -> **a seedelt (1 hajós) image nem futhat a productionben**.
DUNA_WEB_IMAGE_SOURCE=local deploy ./infra/deploy.sh production

echo "==> a proxy"
deploy docker compose -f infra/compose/nas-proxy-production.yml up -d

echo "==> a production deploy kesz (${IMAGE_TAG})"
