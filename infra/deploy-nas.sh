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
# 1. a checkout frissítése a kívánt commitra (a `git fetch` + a
#    `git checkout`) -> **a NAS-on a `git` nem a forrás** (a fejlesztés
#    a Macen történik) -> **a NAS-i checkout a DEPLOY ARTEFAKTUMA** ->
#    **a helyi módosítások nem érdekesek** (`git checkout -- .`
#    eldobja őket; az untracked segédscriptek megmaradnak);
# 2. `infra/deploy-staging.sh` / `infra/deploy-production.sh` a NAS-on
#    (a web image buildje, a migráció, a konténerek, a cron, a smoke
#    teszt, a proxy).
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
# **A SHA ELLENŐRZÉSE** -> **a SHA az SSH parancs szövegébe kerül** ->
# **egy oda nem tartozó érték shell parancsként futna a NAS-on** ->
# **csak a teljes 40 karakteres hexa SHA megengedett**.
if ! [[ "$SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "HIBA: a DEPLOY_SHA egy 40 karakteres hexa SHA kell legyen (nem: ${SHA})" >&2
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

# **A BRANCH ELLENŐRZÉSE** -> **a branch az SSH parancs szövegébe kerül**
# -> **a `git check-ref-format` a `;`-t megengedi** (az érvényes ref
# névekben lehet) -> **az engedélyezett karakterlista kell** ->
# **szóköz, `;`, `$` és visszaperjel nélkül**.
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

echo "==> a ${ENVIRONMENT} deploy (${HOST}, ${SHA})"
# **A `--force` KELL** -> **a NAS-on untracked segédfájlok vannak**
# (`nas-env.sh`, `nas-production-env.sh`, a fázis-scriptek) -> **ha a
# checkout egy untracked fájlt felülírna** (a repóban is van ilyen,
# pl. a `scripts/ci/report_missing_vessel_data.py` egy régi másolata)
# -> **a checkout MEGÁLLNA** ("untracked working tree files would be
# overwritten") -> **a deploy nem indulna el** -> **a `--force` az
# ütköző untracked fájlt felülírja a commit változatával**, a többi
# untracked fájl (a NAS env fájljai) érintetlen marad.
# **A ZÁR** -> az `auto-deploy-staging.sh` (a NAS cronja) UGYANEZT a zárat
# használja -> a kézi és az automatikus deploy nem fut egyszerre ugyanazon
# a checkouton (`/opt/duna`) -> a kézi deploy vár (max. 15 perc), az
# auto-deploy kihagyja az aktuális ciklust (a `fejlesztesi-iranyok.md` 13.
# pontja).
REMOTE_COMMAND="cd /opt/duna && git fetch --quiet origin ${REMOTE_BRANCH} && git checkout -- . && git checkout --force --quiet ${SHA} && DEPLOY_SHA=${SHA} bash ${REMOTE_SCRIPT}"
# **A PRODUCTION DEPLOY UTÁN A CHECKOUT VISSZA A `main`-RE** -> **a
# `/opt/duna` a staging auto-deploy (`/etc/cron.d/duna-auto`) és a
# `duna-prune` cron forrása is** -> **a production release-ág
# checkoutja után a main-en lévő scriptek (`auto-deploy-staging.sh`,
# `rollback-nas.sh`, `prune-images.sh`) nem lennének meg** -> **a
# cronok hibáznának, a rollback sem futna** -> **a deploy után
# (sikeres és hibás esetben is) a checkout a `main`-re áll vissza**;
# **a production konténerei a release image-ekkel futnak tovább**.
DEPLOY_STATUS=0
ssh -i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=accept-new \
  "${USER_NAME}@${HOST}" \
  "flock -w 900 /tmp/duna-deploy.lock bash -c '${REMOTE_COMMAND}'" || DEPLOY_STATUS=$?
if [ "$REMOTE_BRANCH" != "main" ]; then
  echo "==> a /opt/duna checkout visszaállítása a main-re"
  ssh -i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=accept-new \
    "${USER_NAME}@${HOST}" \
    "flock -w 900 /tmp/duna-deploy.lock bash -c 'cd /opt/duna && git fetch --quiet origin main && git checkout -- . && git checkout --force --quiet origin/main'" \
    || echo "FIGYELEM: a /opt/duna checkout visszaállítása nem sikerült" >&2
fi
if [ "$DEPLOY_STATUS" -ne 0 ]; then
  echo "HIBA: a ${ENVIRONMENT} deploy elbukott (${SHA})" >&2
  exit "$DEPLOY_STATUS"
fi
echo "==> a ${ENVIRONMENT} deploy kesz (${SHA})"
