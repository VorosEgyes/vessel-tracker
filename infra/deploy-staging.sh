#!/usr/bin/env bash
# infra/deploy-staging.sh — a staging deploy a NAS-on (a LAN-on lévő hoszton)
#
# **A CI (a GitHub-hosted runner) NEM ÉRI EL A NAS-T** (a futtató a
# felhőben van, a NAS a LAN-on) -> **ezt a scriptet a LAN-on lévő gép
# hívja** (a `just deploy-staging` a Macről) -> **a hálózati függőség
# nyíltan dokumentált** (a `docs/release-terv.md` 5. pontja).
#
# **A LÉPÉSEK (a sorrend kötelező):**
# 1. **a web image a NAS-on épül** -> **a GitHub-hosted runner nem éri
#    el a LAN-címet** -> **a buildnek a valós API-hoz kell csatlakoznia**
#    -> **a registryben lévő seedelt (1 hajós) image nem használható**;
# 2. **a `deploy.sh`** (a migráció, a `up -d`, a cron, a smoke teszt);
# 3. **a proxy** (a Caddy) -> **a szolgáltatásnevek változatlanok**.
#
# **A KÖRNYEZET A `nas-env.sh`-ből** (a portok, a `DUNA_PULL_POLICY`, a
# `.env` tartalmai) -> **a `deploy` függvény a `sudo env`-vel adja át** ->
# **az `IMAGE_TAG`-et a `DEPLOY_SHA`-ból kell felülírni** (a `nas-env.sh`
# a régi shát tartalmazza).
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -f ./nas-env.sh ]; then
  echo "HIBA: a NAS kornyezetfajl (/opt/duna/nas-env.sh) nem ltezik -> a deploy nem mehet" >&2
  exit 1
fi
# shellcheck disable=SC1091
. ./nas-env.sh

# **A DEPLOYOLT SHA** (a hívó adja át) -> **a `nas-env.sh` UTAN kell
# felülírni** (a `nas-env.sh` a legutolbb kézi deploy sháját tartalmazza).
if [ -z "${DEPLOY_SHA:-}" ]; then
  echo "HIBA: a DEPLOY_SHA nincs megadva -> a deploy nem mehet" >&2
  exit 1
fi
export IMAGE_TAG="${DEPLOY_SHA}"

echo "==> a DB és az API (a bootstrap)"
# **A DB-NEK ÉS AZ API-NAK ELŐBB FEL KELL ÁLLNIA** -> **a web image a
# valós API ellen épül** -> **ha az API régi kódot futtat, a build az
# új végpontparaméterekre 422-t kap** (a production deploy ugyanezt a
# `--api-only` lépést használja) -> **előbb az API-t frissítjük**.
deploy ./infra/deploy.sh staging --api-only

echo "==> a web image buildje (a NAS-on, a valós API-hoz csatlakozva)"
# **A `--latest-tag` NINCS** -> a `latest` tagek kivezetve (a deploy a SHA
# taget használja, a `docs/uzemeltetes-ujratervezes.md` 3.2).
deploy python3 scripts/ci/build_web_image.py \
  --tag "ghcr.io/vorosegyes/vessel-tracker-web:staging-${IMAGE_TAG}" \
  --site-url "$VT_SITE_ADDRESS" \
  --public-api-base-url "$VT_SITE_ADDRESS" \
  --build-api-base-url "http://127.0.0.1:${API_PORT}"

echo "==> a deploy (a migráció, a konténerek, a cron, a smoke teszt)"
# **A `DUNA_WEB_IMAGE_SOURCE=local` KÖTELEZŐ** -> a web image a NAS-on épült
# (a registry seedelt image-e nem futhat) -> a `deploy.sh` a helyi image-et
# ellenőrzi, és hiányában nem indít (a `fejlesztesi-iranyok.md` 14. pontja).
DUNA_WEB_IMAGE_SOURCE=local deploy ./infra/deploy.sh staging

echo "==> a proxy"
deploy docker compose -f infra/compose/nas-proxy.yml up -d

echo "==> a staging deploy kesz (${IMAGE_TAG})"
