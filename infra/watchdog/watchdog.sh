#!/usr/bin/env bash
# infra/watchdog/watchdog.sh — a host oldali indito (a 09 §5.1)
#
# **A host cronja ezt hívja** (a `07` §6.1a crontab) ->
# **a watchdog az API KONTENERBEN fut** -> **az `asyncpg` es az `httpx`
# a kontenerben van** (a hoston nincs Python-kornyezet) ->
# **a DB URL es a Telegram-titok a kontener env-jeben** (a `07` §7.2:
# a `/srv/app/.env` a compose `env_file`-ja).
set -euo pipefail

cd "$(dirname "$0")/../.."

ENVIRONMENT="${DUNA_ENVIRONMENT:-production}"
COMPOSE="infra/compose/${ENVIRONMENT}.yml"

# **A `python` a kontener vevenvirtualtereeben van** (`/app/.venv/bin`).
exec docker compose --env-file "${DUNA_ENV_FILE:-/srv/app/.env}" -f "$COMPOSE" exec -T api \
  python infra/watchdog/watchdog.py
