#!/usr/bin/env bash
# infra/create-login-roles.sh — a DB LOGIN szerepek letrehozasa a `.env`
# URL-jei alapjan (a `02` §9: minden DB-funkciohoz kulon LOGIN szerep).
#
# **A CSAPDA:** a migracio hozza letre a **NOLOGIN** szerepeket (a
# `vt_vessel_editor` stb.) -> **a LOGIN szerepnek ezek TAGJának kell
# lennie** -> **de a `GRANT` csak a migracio UTAN mehet** -> **a
# szerepeket a migracio es az `up -d` KEZOTT** kell letrehozni ->
# **ez a script a `deploy.sh` migracio UTANI resze**.
#
# **A LOGIN nevet es a jelszot a URL-bol veszi** -> **nincs külon
# jelszo-variabel** -> **a `.env` a hiteles forras**.
#
# **A SZULO JOG:**
# - a **`SET LOCAL ROLE`-lal lepo** URL-ek (a session, a szerkeszto, az
#   import, ...) -> **a LOGIN szerep `NOINHERIT`** -> **a `SET LOCAL
#   ROLE` kulcsolja a jogot** (a `duna/db/session.py` mintaja);
# - **a `DATABASE_URL` (a `public_api`) es az `ANON_DATABASE_URL` (az
#   `anon`) NEM `SET LOCAL ROLE`-lal lep** -> **a LOGIN szerepnek
#   `INHERIT` kell** -> **a tagsagi jogot orokli".
set -euo pipefail

ENV_FILE="${DUNA_ENV_FILE:-/srv/app/.env}"
COMPOSE_FILE="${COMPOSE_FILE:-infra/compose/staging.yml}"

# **A PSQL HOGYAN?** -> **a compose-on keresztul** (a staging/production
# VPS-en) -> **vagy kozvetlenul** (a Docker nelkuli helyi uton, a
# `pgserver` socketen) -> **a `PSQL_BIN` env var a kozvetlen
# `psql`)** -> **a `PGHOST`/`PGPORT`/`PGUSER`/`PGPASSWORD` env varok
# ekkor szuksegesek**.
if [ -n "${PSQL_BIN:-}" ]; then
  psql_run() { "$PSQL_BIN" "$@"; }
else
  psql_run() { docker compose -f "$COMPOSE_FILE" exec -T postgres psql "$@"; }
fi

# **A beallitasok a fajlbol.**
env_value() {
  local value
  value=$(sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1)
  value=${value#\"}
  value=${value%\"}
  printf '%s' "$value"
}

# **A LOGIN nevet a URL-bol** (a `postgresql+asyncpg://user:pw@host/db`).
url_login() {
  printf '%s' "$1" | sed -E 's|^[a-zA-Z0-9+]+://([^:@/]+).*$|\1|'
}

# **A jelszot a URL-bol** -> **a `%xx` es a `+` a jelsz specialis
# karakterei** -> **a kódolt alakot a PostgreSQL a `CREATE ROLE`
# utan dekodolja?** -> **NEM** -> **a jelszot URL-ENCODED formaban kell
# megadni, es a script dekodolja**.
url_password() {
  printf '%s' "$1" | sed -E 's|^[a-zA-Z0-9+]+://[^:@/]+:([^@/]*)@.*$|\1|' \
    | sed -e 's/%3A/:/g' -e 's/%2F/\//g' -e 's/%40/@/g' -e 's/%25/%/g'
}

# **A tabla: "<env var>|<NOLOGIN szerep>|<INHERIT|NOINHERIT>"**
MAPPING=(
  "DATABASE_URL|public_api|INHERIT"
  "ANON_DATABASE_URL|anon|INHERIT"
  "ADMIN_DATABASE_URL|vt_session_reader|NOINHERIT"
  "LOGIN_SESSION_DATABASE_URL|vt_login_session|NOINHERIT"
  "LOGIN_LIMITER_DATABASE_URL|vt_login_limiter|NOINHERIT"
  "PASSWORD_CHANGE_DATABASE_URL|vt_password_change|NOINHERIT"
  "USER_ADMIN_DATABASE_URL|vt_user_admin|NOINHERIT"
  "VESSEL_EDITOR_DATABASE_URL|vt_vessel_editor|NOINHERIT"
  "TRANSLATION_EDITOR_DATABASE_URL|vt_translation_editor|NOINHERIT"
  "VESSEL_IMPORT_DATABASE_URL|vt_vessel_import|NOINHERIT"
  "FEEDBACK_READER_DATABASE_URL|vt_feedback_reader|NOINHERIT"
  "FEEDBACK_REVIEW_DATABASE_URL|vt_feedback_review_caller|NOINHERIT"
  "FEEDBACK_LIMITER_DATABASE_URL|vt_feedback_limiter|NOINHERIT"
  "TRANSLATION_READER_DATABASE_URL|vt_translation_gap_reader|NOINHERIT"
)

if [ ! -f "$ENV_FILE" ]; then
  echo "HIBA: a ${ENV_FILE} nem ltezik -> a LOGIN szerepek nem hozhatok letre"
  exit 1
fi

for entry in "${MAPPING[@]}"; do
  IFS='|' read -r variable role inherit <<< "$entry"
  url=$(env_value "$variable")
  [ -n "$url" ] || continue
  login=$(url_login "$url")
  password=$(url_password "$url")
  if [ -z "$login" ] || [ "$login" = "$url" ]; then
    echo "HIBA: a ${variable} nem tartalmaz login nevet -> a szerep nem hozhato letre"
    exit 1
  fi
  if [ -z "$password" ]; then
    echo "HIBA: a ${variable} nem tartalmaz jelszot -> a szerep nem hozhato letre"
    exit 1
  fi
  echo "==> a ${variable}: a ${login} LOGIN szerep (${inherit}, a ${role} tagja)"
  # **A `:'valtozo'` a psql literal (apos tronyekkel)** -> **a
  # dollar-IDEZOJELT megben a psql NEM helyettesiti** -> **aertekek
  # a SET parancsokban menjenek (kulon SET-ekben)** ->
  # **a `current_setting` olvassa vissza**.
  psql_run -U "${PGUSER:-postgres}" -d "${PGDATABASE:-duna}" -v ON_ERROR_STOP=1 \
      -v duna_login="$login" -v duna_password="$password" \
      -v duna_role="$role" -v duna_inherit="$inherit" <<'SQL'
SET duna.login = :'duna_login';
SET duna.password = :'duna_password';
SET duna.role = :'duna_role';
SET duna.inherit = :'duna_inherit';
DO $$
DECLARE
    l text := current_setting('duna.login');
    p text := current_setting('duna.password');
    r text := current_setting('duna.role');
    i text := current_setting('duna.inherit');
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = l) THEN
        EXECUTE format('CREATE ROLE %I LOGIN %s PASSWORD %L', l, i, p);
    ELSE
        EXECUTE format('ALTER ROLE %I LOGIN %s PASSWORD %L', l, i, p);
    END IF;
    EXECUTE format('GRANT %I TO %I', r, l);
END
$$;
SQL
done

echo "==> a LOGIN szerepek keszen allnak"
