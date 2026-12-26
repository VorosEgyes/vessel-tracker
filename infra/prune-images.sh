#!/usr/bin/env bash
# infra/prune-images.sh — a vessel-tracker image-ek életciklus-takarítása a NAS-on
#
# **MIT TART MEG** (a `docs/uzemeltetes-ujratervezes.md` 3.2):
# - a **konténerek által használt** image-eket (élő és leállított is);
# - `api`: a legutóbbi 3 SHA taget (a commit időrendje szerint) + a használtakat;
# - `web`: környezetenként (`staging-*`, `production-*`) a legutóbbi 3 SHA
#   taget + a használtakat; a `staging-latest` / `production-latest` NEM
#   marad (a `latest` tagek kivezetve, a deploy SHA taget használ);
# - `postgres`: a legutóbbi 1 taget + a használtakat;
# - utána `docker image prune -f` (csak a dangling image-ek) és a
#   `docker builder prune -f --filter until=<óra>` (a 7 napnál régebbi
#   build cache — a friss cache marad a gyors újraépítéshez).
#
# **AMIT NEM CSINÁL**: `docker image prune -a` SOHA -> a NAS-on más appok
# (plex, paperless, influxdb, hermes stb.) image-ei is futnak -> egy `-a`
# azokat is törölné (a `docs/uzemeltetes-ujratervezes.md` 5. kockázat).
#
# **HASZNÁLAT**:
#   infra/prune-images.sh              # dry-run: mit törölne (nincs változás)
#   infra/prune-images.sh --apply      # tényleges törlés (heti cron)
set -euo pipefail

APPLY=0
for arg in "$@"; do
  case "$arg" in
    --apply) APPLY=1 ;;
    --dry-run) APPLY=0 ;;
    -h|--help)
      echo "használat: $0 [--apply|--dry-run]"
      echo "  (alapértelmezés: dry-run; a --apply töröl)"
      exit 0
      ;;
    *)
      echo "HIBA: ismeretlen argumentum: ${arg}" >&2
      exit 2
      ;;
  esac
done

DOCKER="${DOCKER:-docker}"
IMAGE_PREFIX="${DUNA_IMAGE_PREFIX:-ghcr.io/vorosegyes/vessel-tracker}"
KEEP_PER_ENVIRONMENT="${DUNA_PRUNE_KEEP_PER_ENV:-3}"
KEEP_POSTGRES="${DUNA_PRUNE_KEEP_POSTGRES:-1}"
BUILD_CACHE_HOURS="${DUNA_PRUNE_BUILD_CACHE_HOURS:-168}"

API_REPO="${IMAGE_PREFIX}-api"
WEB_REPO="${IMAGE_PREFIX}-web"
POSTGRES_REPO="${IMAGE_PREFIX}-postgres"

if ! command -v "$DOCKER" > /dev/null 2>&1; then
  echo "HIBA: a docker nem található (${DOCKER})" >&2
  exit 1
fi
for value in "$KEEP_PER_ENVIRONMENT" "$KEEP_POSTGRES" "$BUILD_CACHE_HOURS"; do
  if ! [[ "$value" =~ ^[0-9]+$ ]]; then
    echo "HIBA: a darabszám/óraszám csak nemnegatív egész lehet (${value})" >&2
    exit 1
  fi
done

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

# **A KONTÉNEREK ÁLTAL HASZNÁLT IMAGE-EK** (élő és leállított) -> egyik sem
# törölhető (a Docker amúgy sem törölné, de a listában sem szerepelhet).
IN_USE_FILE="${WORK_DIR}/in-use"
"$DOCKER" ps -a --format '{{.Image}}' | sort -u > "$IN_USE_FILE"

IMAGES_FILE="${WORK_DIR}/images"
"$DOCKER" images --format '{{.Repository}}|{{.Tag}}|{{.ID}}|{{.CreatedAt}}|{{.Size}}' \
  > "$IMAGES_FILE"

KEEP_FILE="${WORK_DIR}/keep"
: > "$KEEP_FILE"
REMOVE_FILE="${WORK_DIR}/remove"
: > "$REMOVE_FILE"

# **A HASZNÁLT TAG VÉDETT** -> a `keep` listába kerül.
keep_ref() {
  printf '%s\n' "$1" >> "$KEEP_FILE"
}

# **EGY REPÓ EGYSZERŰ RETENCIÓJA** (api, postgres): a legutóbbi N tag marad,
# a többi megy. A használtakat a hívó előbb a `keep`-be teszi.
# $1 = repo, $2 = megtartandó legutóbbi tagek száma
process_single_repo() {
  local repo="$1" keep_count="$2"
  local rows="${WORK_DIR}/rows-${keep_count}"
  : > "$rows"
  local r t id created size
  while IFS='|' read -r r t id created size; do
    [ -n "${r:-}" ] || continue
    [ "$r" = "$repo" ] || continue
    [ "$t" = "<none>" ] && continue
    # **A használt tag VÉDETT** -> a `keep` listába kerül, DE a rangsorban
    # is szerepel -> az „utolsó N” a használtat is számolja (ha az a
    # legutóbbi, nem marad plusz tag) -> a lenti `keep` felülírás védi,
    # ha a használt régebbi lenne.
    if grep -Fxq "${r}:${t}" "$IN_USE_FILE"; then
      keep_ref "${r}:${t}"
    fi
    printf '%s|%s|%s\n' "$created" "$size" "$t" >> "$rows"
  done < "$IMAGES_FILE"
  # **A LEGUTÓBBI N** (a CreatedAt szerint csökkenő sorrend; a `sed` mindent
  # elolvas -> a `pipefail` mellett nincs SIGPIPE).
  sort -r "$rows" | sed -n "1,${keep_count}p" | while IFS='|' read -r created size t; do
    [ -n "${t:-}" ] || continue
    printf '%s:%s\n' "$repo" "$t"
  done >> "$KEEP_FILE"
  # **A TÖBBI** -> törlésre (a `sort -u` a végén deduplikál).
  sort -r "$rows" | tail -n "+$((keep_count + 1))" | while IFS='|' read -r created size t; do
    [ -n "${t:-}" ] || continue
    printf '%s|%s|%s:%s\n' "$created" "$size" "$repo" "$t"
  done >> "$REMOVE_FILE"
}

# **A WEB REPÓ RETENCIÓJA**: környezetenként (staging, production) külön
# legutóbbi N SHA tag; a `latest` tagek mindig mennek (ha nincs használatban).
process_web_repo() {
  local repo="$1" keep_count="$2"
  local rows staging_rows="${WORK_DIR}/rows-staging" production_rows="${WORK_DIR}/rows-production"
  : > "$staging_rows"
  : > "$production_rows"
  local r t id created size
  while IFS='|' read -r r t id created size; do
    [ -n "${r:-}" ] || continue
    [ "$r" = "$repo" ] || continue
    [ "$t" = "<none>" ] && continue
    case "$t" in
      *-latest)
        if grep -Fxq "${r}:${t}" "$IN_USE_FILE"; then
          keep_ref "${r}:${t}"
        else
          printf '%s|%s|%s:%s\n' "$created" "$size" "$repo" "$t" >> "$REMOVE_FILE"
        fi
        continue
        ;;
      staging-*) rows="$staging_rows" ;;
      production-*) rows="$production_rows" ;;
      *)
        if grep -Fxq "${r}:${t}" "$IN_USE_FILE"; then
          keep_ref "${r}:${t}"
        else
          printf '%s|%s|%s:%s\n' "$created" "$size" "$repo" "$t" >> "$REMOVE_FILE"
        fi
        continue
        ;;
    esac
    # **A használt SHA tag VÉDETT** (a `keep` listába) és a rangsorban is
    # szerepel (a legutóbbi N a használtat is számolja).
    if grep -Fxq "${r}:${t}" "$IN_USE_FILE"; then
      keep_ref "${r}:${t}"
    fi
    printf '%s|%s|%s\n' "$created" "$size" "$t" >> "$rows"
  done < "$IMAGES_FILE"
  local prefix rows2
  for prefix in staging production; do
    if [ "$prefix" = "staging" ]; then rows2="$staging_rows"; else rows2="$production_rows"; fi
    sort -r "$rows2" | sed -n "1,${keep_count}p" | while IFS='|' read -r created size t; do
      [ -n "${t:-}" ] || continue
      printf '%s:%s\n' "$repo" "$t"
    done >> "$KEEP_FILE"
    sort -r "$rows2" | tail -n "+$((keep_count + 1))" | while IFS='|' read -r created size t; do
      [ -n "${t:-}" ] || continue
      printf '%s|%s|%s:%s\n' "$created" "$size" "$repo" "$t"
    done >> "$REMOVE_FILE"
  done
}

process_single_repo "$API_REPO" "$KEEP_PER_ENVIRONMENT"
process_single_repo "$POSTGRES_REPO" "$KEEP_POSTGRES"
process_web_repo "$WEB_REPO" "$KEEP_PER_ENVIRONMENT"

sort -u "$KEEP_FILE" -o "$KEEP_FILE"
# **A VÉDETT TAG SOHA NEM TÖRLENDŐ** -> a keep felülírja a remove listát.
awk -F'|' 'FILENAME==ARGV[1] { keep[$0]=1; next } !($3 in keep)' \
  "$KEEP_FILE" "$REMOVE_FILE" | sort -r -u > "${WORK_DIR}/remove-final"
mv "${WORK_DIR}/remove-final" "$REMOVE_FILE"

KEEP_COUNT=$(wc -l < "$KEEP_FILE" | tr -d ' ')
REMOVE_COUNT=$(wc -l < "$REMOVE_FILE" | tr -d ' ')

echo "==> vessel-tracker image retenció (${IMAGE_PREFIX}-{api,web,postgres})"
echo "    megtartott tag: ${KEEP_COUNT}"
sed 's/^/      = /' "$KEEP_FILE"
echo "    eltávolítandó tag: ${REMOVE_COUNT}"
while IFS='|' read -r created size ref; do
  [ -n "${ref:-}" ] || continue
  echo "      - ${ref} (${size})"
done < "$REMOVE_FILE"

if [ "$APPLY" -ne 1 ]; then
  echo "==> a dangling image-ek (a --apply a 'docker image prune -f'-fel törli):"
  "$DOCKER" images --filter dangling=true --format '      - {{.ID}} ({{.Size}})' || true
  echo "==> a ${BUILD_CACHE_HOURS} óránál régebbi build cache a --apply kapcsolóval törlődik"
  echo "==> DRY-RUN: nem történt változás (a törléshez: --apply)"
  exit 0
fi

echo "==> a tag-ek eltávolítása"
while IFS='|' read -r created size ref; do
  [ -n "${ref:-}" ] || continue
  if ! "$DOCKER" image rm "$ref" > /dev/null 2>&1; then
    echo "FIGYELEM: a(z) ${ref} nem távolítható el (használatban van?)" >&2
  fi
done < "$REMOVE_FILE"

echo "==> a dangling image-ek törlése (docker image prune -f)"
"$DOCKER" image prune -f

echo "==> a ${BUILD_CACHE_HOURS} óránál régebbi build cache törlése"
if ! "$DOCKER" builder prune -f --filter "until=${BUILD_CACHE_HOURS}h"; then
  echo "FIGYELEM: a build cache takarítása nem sikerült" >&2
fi

echo "==> a retenció kész"
