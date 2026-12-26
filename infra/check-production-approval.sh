#!/usr/bin/env bash
# infra/check-production-approval.sh — a production deploy jóváhagyásának ellenőrzése
#
# **A PRODUCTION DEPLOY A LAN-ON FUT** (a GitHub-hosted runner nem éri el
# a NAS-t) -> **a jóváhagyás (a `production` environment reviewer) a
# GitHub oldalán történik** -> **a LAN-on futó deploynek is ellenőriznie
# kell, hogy a deployolt commit JÓVÁHAGYOTT release** ->
# **a GitHub a jóváhagyott jobokat `deployment` objektumként rögzíti**
# (a `environment: production` hivatkozás miatt) -> **a deployment
# sikeres állapota = a jóváhagyott és hibátlanul lefutott release**.
#
# **A HASZNÁLAT:** `infra/check-production-approval.sh <commit SHA>` ->
# **a sikeres ellenőrzés 0-s kilépési kóddal tér vissza**, a hiba 1-gyel.
set -euo pipefail

SHA="${1:?a commit SHA kell}"
REPO="${GITHUB_REPOSITORY:-VorosEgyes/vessel-tracker}"

if ! command -v gh > /dev/null 2>&1; then
  echo "HIBA: a gh (a GitHub CLI) nem talalhato -> a jovahagyas ellenorzese nem mehet" >&2
  exit 1
fi
if ! gh auth status > /dev/null 2>&1; then
  echo "HIBA: a gh nincs bejelentkezve -> a jovahagyas ellenorzese nem mehet (a 'gh auth login')" >&2
  exit 1
fi

# **A `production` ENVIRONMENT DEPLOYMENTJEI** -> **csak az envhez
# kotott deploymentek, szerveroldalon a SHA-ra szurve** (a staging env
# deploymentjei es a mas commitok deploymentjei nem jottnek szoba).
DEPLOYMENTS=$(gh api "repos/${REPO}/deployments?environment=production&sha=${SHA}&per_page=20" \
  --jq '.[] | "\(.id) \(.sha)"' 2> /dev/null || true)

# **A SIKERES DEPLOYMENT STATUS CSAK A `deploy-production.yml` FUTASABOL
# SZAMIT** -> **a regi `build.yml` `web` jobja is `production` environmentet
# hasznalt** -> **a sikeres build-deployment nem jovahagyas** -> **a status
# `target_url`/`log_url`-je az Actions futasra mutat** -> **a futas
# workflow-fajlja, a commitja es az eredmenye is ellenorizve** (a
# `docs/fejlesztesi-iranyok.md` 7. pont).
DEPLOY_WORKFLOW=".github/workflows/deploy-production.yml"
FOUND=0
while read -r ID DEPLOY_SHA; do
  [ -n "${ID:-}" ] || continue
  [ "$DEPLOY_SHA" = "$SHA" ] || continue
  STATUS=$(gh api "repos/${REPO}/deployments/${ID}/statuses?per_page=1" \
    --jq '.[0] | "\(.state // "none")\t\(.target_url // "")\t\(.log_url // "")"' \
    2> /dev/null || printf 'none\t\t')
  STATE=$(printf '%s' "$STATUS" | cut -f1)
  if [ "$STATE" != "success" ]; then
    echo "FIGYELEM: a ${SHA} deploymentje (#${ID}) meg nincs sikeres (allapot: ${STATE})"
    continue
  fi
  TARGET=$(printf '%s' "$STATUS" | cut -f2)
  LOG=$(printf '%s' "$STATUS" | cut -f3)
  STATUS_URL="${TARGET:-$LOG}"
  RUN_ID=$(printf '%s' "$STATUS_URL" | sed -n 's#.*/actions/runs/\([0-9][0-9]*\).*#\1#p')
  if [ -z "$RUN_ID" ]; then
    echo "FIGYELEM: a ${SHA} deploymentje (#${ID}) nem Actions futasbol szarmazik -> nem szamit jovahagyottnak"
    continue
  fi
  RUN=$(gh api "repos/${REPO}/actions/runs/${RUN_ID}" \
    --jq '"\(.path // "")\t\(.head_sha // "")\t\(.conclusion // "")"' 2> /dev/null || true)
  RUN_PATH=$(printf '%s' "$RUN" | cut -f1)
  RUN_SHA=$(printf '%s' "$RUN" | cut -f2)
  RUN_CONCLUSION=$(printf '%s' "$RUN" | cut -f3)
  if [ "$RUN_PATH" = "$DEPLOY_WORKFLOW" ] && [ "$RUN_SHA" = "$SHA" ] && [ "$RUN_CONCLUSION" = "success" ]; then
    FOUND=1
    echo "a ${SHA} jovahagyott (a production deployment #${ID}, a deploy-production.yml futas #${RUN_ID})"
    break
  fi
  echo "FIGYELEM: a ${SHA} deploymentje (#${ID}) nem a deploy-production.yml sikeres futasabol szarmazik (${RUN_PATH:-nincs}, ${RUN_CONCLUSION:-nincs}) -> nem szamit jovahagyottnak"
done <<< "$DEPLOYMENTS"

if [ "$FOUND" -ne 1 ]; then
  echo "HIBA: a ${SHA} nincs jovahagyott production deploymentkent -> a deploy nem mehet" >&2
  echo "     (a 'gh workflow run deploy-production.yml -f release_branch=<release/*> -f image_tag=${SHA}' -> a jovahagyast a GitHub environment reviewer adja)" >&2
  exit 1
fi
