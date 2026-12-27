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
# - **a `DATABASE_URL` (a `public_api`), az `ANON_DATABASE_URL` (az
#   `anon`) es a `WATCHDOG_DATABASE_URL` (a watchdog kozvetlenul a
#   LOGIN szereppel kapcsolodik, nem `SET LOCAL ROLE`-lal) NEM
#   `SET LOCAL ROLE`-lal lep** -> **a LOGIN szerepnek `INHERIT` kell**
#   -> **a tagsagi jogot orokli** (a `GRANT ... WITH INHERIT ...` a
#   PostgreSQL 16+ tagsagi opciojat is a megfelelo ertekre allitja).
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
  value=${value#\'}
  value=${value%\'}
  printf '%s' "$value"
}

# A SQLAlchemy URL parser a username/password reszeken unquote-ot hasznal,
# nem unquote_plus-t. A base64 biztonsagosan viszi at a sorvegeket is.
url_credentials() {
  printf '%s' "$1" | python3 -c '
import base64
import re
import sys
from urllib.parse import unquote

url = sys.stdin.read()
match = re.match(r"[\w+]+://(?P<username>[^:/]*)(?::(?P<password>[^@]*))?@", url)
if not match or not match.group("username") or not match.group("password"):
    sys.exit(1)
encoded = [match.group(name) for name in ("username", "password")]
if any(re.search(r"%(?![0-9a-fA-F]{2})", value) for value in encoded):
    sys.exit(1)
username, password = (unquote(value, errors="strict") for value in encoded)
if "\0" in username or "\0" in password:
    sys.exit(1)
print(":".join(base64.b64encode(value.encode()).decode() for value in (username, password)))
'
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
  "OPERATOR_EDITOR_DATABASE_URL|vt_operator_editor|NOINHERIT"
  "VESSEL_IMPORT_DATABASE_URL|vt_vessel_import|NOINHERIT"
  "FEEDBACK_READER_DATABASE_URL|vt_feedback_reader|NOINHERIT"
  "FEEDBACK_REVIEW_DATABASE_URL|vt_feedback_review_caller|NOINHERIT"
  "FEEDBACK_LIMITER_DATABASE_URL|vt_feedback_limiter|NOINHERIT"
  "TRANSLATION_READER_DATABASE_URL|vt_translation_gap_reader|NOINHERIT"
  "WATCHDOG_DATABASE_URL|vt_watchdog_reader|INHERIT"
)

if [ ! -f "$ENV_FILE" ]; then
  echo "HIBA: a ${ENV_FILE} nem ltezik -> a LOGIN szerepek nem hozhatok letre"
  exit 1
fi

for entry in "${MAPPING[@]}"; do
  IFS='|' read -r variable role inherit <<< "$entry"
  url=$(env_value "$variable")
  [ -n "$url" ] || continue
  if ! credentials=$(url_credentials "$url" 2> /dev/null); then
    echo "HIBA: a ${variable} nem tartalmaz ervenyes login nevet es jelszot"
    exit 1
  fi
  IFS=: read -r login_encoded password_encoded <<< "$credentials"
  login=$(printf '%s' "$login_encoded" | base64 -d; printf '.')
  login=${login%.}
  password=$(printf '%s' "$password_encoded" | base64 -d; printf '.')
  password=${password%.}
  echo "==> a ${variable} LOGIN szerep (${inherit}, a ${role} tagja)"
  # **A `:'valtozo'` a psql literal (apos tronyekkel)** -> **a
  # dollar-IDEZOJELT megben a psql NEM helyettesiti** -> **aertekek
  # a SET parancsokban menjenek (kulon SET-ekben)** ->
  # **a `current_setting` olvassa vissza**.
  if ! psql_run -U "${PGUSER:-postgres}" -d "${PGDATABASE:-duna}" -v ON_ERROR_STOP=1 \
      -v duna_login="$login" -v duna_password="$password" \
      -v duna_role="$role" -v duna_inherit="$inherit" > /dev/null 2>&1 <<'SQL'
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
    -- **A PostgreSQL 16+ tagsagi opcioja** (`pg_auth_members.inherit_option`):
    -- a puszta `GRANT` a tagsagot a LOGIN szerep AKBORI `rolinherit`
    -- ertekebe allitja -> ha a szerep korabban `NOINHERIT` volt, a
    -- kesobbi `ALTER ROLE ... INHERIT` a meglevo tagsagot NEM irja at
    -- -> a jogok nem oroklodnek (`WATCHDOG_DATABASE_URL` ->
    -- `permission denied for table job_run`). A `WITH INHERIT ...` a
    -- tagsagot is a megfelelo allapotba teszi (idempotens).
    EXECUTE format(
        'GRANT %I TO %I WITH INHERIT %s, SET TRUE',
        r, l, CASE WHEN i = 'INHERIT' THEN 'TRUE' ELSE 'FALSE' END
    );
    -- **A NAPLÓZASI BIZTONSAG (a `log_error_verbosity`)**
    -- **A PostgreSQL alapertelmezettje `default`** -> **a hiba
    -- reszletei (a `DETAIL`/`HINT`) a naplóba kerulnek** ->
    -- **a bejelentkezes-kapcsolat ellenorzese
    -- (`editor_login.py`: `log_error_verbosity = 'terse'`) ezt
    -- ELUTASITJA** -> **a bejelentkezes 503 lenne** ->
    -- **a szerep SZINTEN kell beallitani** (a `SET LOCAL ROLE` a
    -- NOLOGIN szerepet allitja be -> **a LOGIN szerep beallitasa
    -- atmeg** -> **ez a `SET ROLE` utan is ervenyben marad**).
    -- **A teszt fixture-ok igy csinaljak** (a `test_vessel_editor.py`
    -- stb.) -> **a produkcios utnak is ezt kell adnia**.
    EXECUTE format('ALTER ROLE %I SET log_error_verbosity = %L', l, 'terse');
END
$$;
SQL
  then
    echo "HIBA: a ${variable} LOGIN szerep nem hozhato letre"
    exit 1
  fi
done

echo "==> a LOGIN szerepek keszen allnak"
