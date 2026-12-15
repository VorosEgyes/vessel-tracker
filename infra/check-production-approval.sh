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
# kotott deploymentek** (a staging env deploymentjei nem jottnek szoba).
DEPLOYMENTS=$(gh api "repos/${REPO}/deployments?environment=production&per_page=50" \
  --jq '.[] | "\(.id) \(.sha)"' 2> /dev/null || true)

FOUND=0
while read -r ID DEPLOY_SHA; do
  [ -n "${ID:-}" ] || continue
  [ "$DEPLOY_SHA" = "$SHA" ] || continue
  STATE=$(gh api "repos/${REPO}/deployments/${ID}/statuses" --jq '.[0].state // "none"' 2> /dev/null || echo "none")
  if [ "$STATE" = "success" ]; then
    FOUND=1
    echo "a ${SHA} jovahagyott (a production deployment #${ID}, allapot: ${STATE})"
    break
  fi
  echo "FIGYELEM: a ${SHA} deploymentje (#${ID}) meg nincs sikeres (allapot: ${STATE})"
done <<< "$DEPLOYMENTS"

if [ "$FOUND" -ne 1 ]; then
  echo "HIBA: a ${SHA} nincs jovahagyott production deploymentkent -> a deploy nem mehet" >&2
  echo "     (a 'gh workflow run deploy-production.yml -f release_branch=<release/*> -f image_tag=${SHA}' -> a jovahagyast a GitHub environment reviewer adja)" >&2
  exit 1
fi
