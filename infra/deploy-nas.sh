#!/usr/bin/env bash
# infra/deploy-nas.sh — a staging deploy a NAS-ra (a LAN-on lévő hoszton)
#
# **A CI (a GitHub-hosted runner) NEM ÉRI EL A NAS-T** (a privát LAN-cím
# a felhőből nem route-olható) -> **ez a script a LAN-on lévő gépről
# fut** (a Macről) -> **a `just deploy-staging` hívja**.
#
# **A LÉPÉSEK:**
# 1. a checkout frissítése a kívánt commitra (a `git fetch` + a
#    `git checkout`) -> **a NAS-on a `git` nem a forrás** (a fejlesztés
#    a Macen történik) -> **a NAS-i checkout a DEPLOY ARTEFAKTUMA** ->
#    **a helyi módosítások nem érdekesek** (`git checkout -- .`
#    eldobja őket; az untracked segédscriptek megmaradnak);
# 2. `infra/deploy-staging.sh` a NAS-on (a web image buildje, a
#    migráció, a konténerek, a cron, a smoke teszt, a proxy).
#
# **A KULCS** (`~/.ssh/duna_ci_deploy`) -> **a publikus fele a NAS
# `authorized_keys`-ében van** -> **a privát fele soha nem kerül a
# repóba**.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOST="${STAGING_HOST:-192.168.0.207}"
USER_NAME="${STAGING_USER:-hermesadmin}"
KEY="${DEPLOY_SSH_KEY_FILE:-$HOME/.ssh/duna_ci_deploy}"
# **A DEPLOYOLANDÓ COMMIT** -> **a default a helyi HEAD** (a `main`-en
# vagy a friss feature-ágon) -> **a `DEPLOY_SHA` felülírhatja**.
SHA="${DEPLOY_SHA:-$(git -C "$REPO_ROOT" rev-parse HEAD)}"

if [ ! -f "$KEY" ]; then
  echo "HIBA: a deploy kulcs nem ltezik: ${KEY}" >&2
  exit 1
fi

echo "==> a staging deploy (${HOST}, ${SHA})"
ssh -i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=accept-new \
  "${USER_NAME}@${HOST}" \
  "cd /opt/duna && git fetch --quiet origin main && git checkout -- . && git checkout --quiet ${SHA} && DEPLOY_SHA=${SHA} bash infra/deploy-staging.sh"
echo "==> a staging deploy kesz (${SHA})"
