#!/usr/bin/env bash
# infra/smoke.sh — a deploy utáni ellenőrzés (a `07` §9)
#
# **A két argumentum:**
# 1. a **kornyezet** (`staging` | `production`) -> **a compose fajl neve**;
# 2. az **API alap URL-je** -> **a `DUNA_BASE_URL` env var az alapertelmezett**
#    (a deploy script ezt allitja be) -> **a valtozas a smoke.sh
#    hivasarabol nem kell**.
#
# **A terv hibai (a `07` §9 literalja alapjan):**
# - **`/healthz` nem ltezik** -> **a kodbben `/health` van** (`duna/main.py`)
#   -> **a kodb az igazsag**;
# - **a `curl -f` a 404-nal kilep (22)** -> **a `pipefail` miatt a
#   `set -e` az assertion elott megszakadna** -> **a 404-nél a `-f` NEM
#   kell** (a `-o /dev/null` es a `-w '%{http_code}'` elegendo);
# - **a `${BASE}` egyszerre volt a base URL es a compose fajl neve** ->
#   **a ketto most ket valtozo**.
set -euo pipefail

ENVIRONMENT="${1:-${DUNA_ENVIRONMENT:-staging}}"
BASE_URL="${2:-${DUNA_BASE_URL:-http://127.0.0.1:8000}}"
COMPOSE="infra/compose/${ENVIRONMENT}.yml"
ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"

# **A COMPOSE A HELYETTESITESI VALTOZOKAT A `--env-file`-BOL OLVASSA**
# -> **a fajl hianyakor a compose nem is parse-olhat** -> **a smoke
# teszt a sajat kornyezeteben is mukodjon** (a `local.yml`-ban nincs
# ilyen helyettesites) -> **a `--env-file` csak akkor kell, ha a fajl
# ltezik**.
COMPOSE_ENV=()
if [ -f "$ENV_FILE" ]; then
  COMPOSE_ENV=(--env-file "$ENV_FILE")
fi

echo "==> a health check (${BASE_URL})"
curl -fsS "${BASE_URL}/health" | jq -e '.status == "ok"'

echo "==> a katalógus (a Duna)"
# **A vevo valaszoljon rendben** -> **a burkolo (a `Page`) jo alakja** ->
# **a `curl -f` a HTTP hibara kilep** -> **a hibas valasz elbukik**.
# **AZ URES KATALOGUS FIGYELMEZTETES, NEM HIBA** -> **a nem ures
# katalogus a KIADAS feltetele** (a `release-terv` §3.5 es a `02` §12.4
# ellenorzo lista) -> **a deploy a hatos kornyezetben is zold lehet** ->
# **a smoke teszt a DEPLOYMENT ellenorzi, nem az adatot**.
CATALOG=$(curl -fsS "${BASE_URL}/api/v1/vessels?area=duna&per_page=1")
echo "$CATALOG" | jq -e '.data | type == "array"'
if [ "$(echo "$CATALOG" | jq '.data | length')" -lt 1 ]; then
  echo "FIGYELEM: a katalogus ures -> a kiadas feltetele nem teljesul (a release-terv 3.5 pontja)"
fi

echo "==> a kereső"
curl -fsS "${BASE_URL}/api/v1/search?q=duna&area=duna" | jq -e '.data'

echo "==> a 404 formátuma (a RFC 9457)"
# **A `-f` NEM kell itt:** a 404 szándékos -> **a `curl -f` a valaszon
# 22-vel kilepne** -> **a `pipefail` miatt a script itt elbukna**.
STATUS=$(curl -sS -o /dev/null -w '%{http_code}' "${BASE_URL}/api/v1/vessels/999999")
[ "$STATUS" = "404" ] || { echo "HIBA: a 404 helyett ${STATUS} jott (a base URL: ${BASE_URL})"; exit 1; }

echo "==> a DB elérhetőség"
docker compose ${COMPOSE_ENV[@]+"${COMPOSE_ENV[@]}"} -f "$COMPOSE" exec -T postgres \
  pg_isready -U postgres -d duna

echo "==> a pg_cron (a custom image — a CI-ban nem fut)"
# **A `07` §5.2 egy `create-position-partitions` jobot ír**, de **a
# schema-ban csak a `drop-*` jobok vannak** (a `position_pYYYYMM01`
# particiokat az alkalmazas hozza létre a betolteskor, a `02` §5.1
# szerint) -> **a smoke teszt a valos jobneveket keresi**.
# **A `0036` utan a `position` tabla megszunt** -> **a `drop-position-partitions`
# job nem letezhet** -> **a ket valos retencios job** (`drop-raw-partitions`,
# `drop-water-level-partitions`).
JOBS=$(docker compose ${COMPOSE_ENV[@]+"${COMPOSE_ENV[@]}"} -f "$COMPOSE" exec -T postgres \
  psql -U postgres -d duna -tAc \
  "SELECT count(*) FROM cron.job WHERE jobname IN \
     ('drop-raw-partitions','drop-water-level-partitions')")
STALE=$(docker compose ${COMPOSE_ENV[@]+"${COMPOSE_ENV[@]}"} -f "$COMPOSE" exec -T postgres \
  psql -U postgres -d duna -tAc \
  "SELECT count(*) FROM cron.job WHERE jobname = 'drop-position-partitions'")
[ "${JOBS:-0}" -ge 2 ] || {
  echo "HIBA: a ket retencios pg_cron job nem letezik (a custom postgres image kell)"
  exit 1
}
[ "${STALE:-0}" -eq 0 ] || {
  echo "HIBA: a drop-position-partitions pg_cron job meg utemezve van (a 0047 migracio nem futott?)"
  exit 1
}
