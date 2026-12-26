# infra/nas/nas-env.sh — a staging NAS környezet SABLONJA
#
# **A valódi fájl a NAS-on: `/opt/duna/nas-env.sh`** (untracked, a
# `deploy-nas.sh` a `git checkout --force`-szal is megtartja, mert nem
# követi a repó) -> ez a sablon a repóban a dokumentáció és az
# újratelepítés alapja: ha a NAS-on a fájl hiányzik, innen kell másolni
# (`cp infra/nas/nas-env.sh /opt/duna/nas-env.sh`), majd a portokat /
# útvonalakat a helyi adottságokhoz igazítani.
#
# **A titkok NINCSENEK a fájlban** -> a `POSTGRES_PASSWORD`, `DATABASE_URL`,
# `MIGRATION_DATABASE_URL` a `/srv/app/.env`-ből (0600, root:root) jön, a
# `sudo -n grep` olvassa ki -> a fájl tartalma nem titok.
#
# **A `DATA_DIR` és a `BACKUP_DIR` a `/volume1`-en** (nem a rendszerköteten,
# a `/dev/md0` 7,9 GB) -> a 2026-12-26-i migráció óta.
export PATH=/var/packages/ContainerManager/target/usr/bin:$PATH
cd /opt/duna
export REGISTRY=ghcr.io
# **A `deploy-staging.sh` a `DEPLOY_SHA`-ból felülírja** -> ez az érték
# csak az utolsó kézi deploy maradványa (nem a forrás az aktuális taghez).
export IMAGE_TAG=5bc62cc59ce019a7d5aa6ae49a99b8156b5afbe8
export POSTGRES_PORT=55432
export API_PORT=8001
export WEB_PORT=8082
export PROXY_PORT=9443
export VT_SITE_ADDRESS="https://192.168.0.207:9443"
# **A Caddy `default_sni`-je** (a böngésző IP-címre nem küld SNI-t)
export VT_SITE_HOST="192.168.0.207"
export DUNA_PULL_POLICY=ignore-failures
export DUNA_ENV_FILE=/srv/app/.env
export BACKUP_DIR=/volume1/docker/duna-staging/backups
export DATA_DIR=/volume1/docker/duna-staging/data
# **AZ OFFSITE MASOLAT** (a `fejlesztesi-iranyok` 15. pontja) -> **a
# külön fizikai kötetre** (USB) -> **a `backup.sh` a sikeres mentés után
# oda is másolja a `full-<STAMP>`-et és a `schema-<STAMP>.sql`-t** ->
# **a cron a `deploy.sh`-ból kapja**.
export DUNA_OFFSITE_DIR=/volumeUSB1/usbshare/duna-offsite
export PSQL_BIN=/usr/bin/psql
export PGHOST=127.0.0.1
export PGPORT=55432
export PGUSER=postgres
export PGDATABASE=duna
export POSTGRES_PASSWORD=$(sudo -n grep '^POSTGRES_PASSWORD=' /srv/app/.env | cut -d= -f2-)
export DATABASE_URL=$(sudo -n grep '^DATABASE_URL=' /srv/app/.env | cut -d= -f2-)
export MIGRATION_DATABASE_URL=$(sudo -n grep '^MIGRATION_DATABASE_URL=' /srv/app/.env | cut -d= -f2-)
export PGPASSWORD="$POSTGRES_PASSWORD"
# **A DEPLOY ROOTKÉNT** (a `.env` 0600 root:root) -> **a `sudo env`**.
deploy() {
  sudo -n env \
    PATH="$PATH" REGISTRY="$REGISTRY" IMAGE_TAG="$IMAGE_TAG" \
    POSTGRES_PORT="$POSTGRES_PORT" API_PORT="$API_PORT" WEB_PORT="$WEB_PORT" \
    PROXY_PORT="$PROXY_PORT" VT_SITE_ADDRESS="$VT_SITE_ADDRESS" \
    VT_SITE_HOST="$VT_SITE_HOST" \
    DUNA_PULL_POLICY="$DUNA_PULL_POLICY" DUNA_ENV_FILE="$DUNA_ENV_FILE" \
    BACKUP_DIR="$BACKUP_DIR" DATA_DIR="$DATA_DIR" \
    DUNA_OFFSITE_DIR="$DUNA_OFFSITE_DIR" \
    POSTGRES_PASSWORD="$POSTGRES_PASSWORD" DATABASE_URL="$DATABASE_URL" \
    MIGRATION_DATABASE_URL="$MIGRATION_DATABASE_URL" \
    PSQL_BIN="$PSQL_BIN" PGHOST="$PGHOST" PGPORT="$PGPORT" \
    PGUSER="$PGUSER" PGDATABASE="$PGDATABASE" PGPASSWORD="$PGPASSWORD" \
    "$@"
}
