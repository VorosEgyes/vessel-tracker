# infra/nas/nas-production-env.sh — a production NAS környezet SABLONJA
#
# **A valódi fájl a NAS-on: `/opt/duna/nas-production-env.sh`** (untracked)
# -> ez a sablon a repóban a dokumentáció és az újratelepítés alapja.
# A staging mintájára, de KÜLÖN portokkal, `.env`-vel, könyvtárakkal és
# cron-fájllal -> a production deploy a stagingot nem érintheti.
#
# **A `DATA_DIR` és a `BACKUP_DIR` a `/volume1`-en** -> a NAS
# rendszerkötete 7,9 GB (nincs rajta alkalmazásadat).
#
# **A `DUNA_WEB_IMAGE_SOURCE=local`** -> a web image a gazdán épül (a
# registry seedelt, 1 hajós DB-s image-e itt nem futhat).
export PATH=/var/packages/ContainerManager/target/usr/bin:$PATH
cd /opt/duna
export REGISTRY=ghcr.io
# **A `deploy-production.sh` a `DEPLOY_SHA`-ból felülírja.**
export IMAGE_TAG=3e32fc94dd780359fced5131ec9ff601bde40ad2
export POSTGRES_PORT=55433
export API_PORT=8002
export WEB_PORT=8083
export PROXY_PORT=9446
export VT_SITE_ADDRESS="https://192.168.0.207:9446"
# **A Caddy `default_sni`-je** (a böngésző IP-címre nem küld SNI-t)
export VT_SITE_HOST="192.168.0.207"
export DUNA_PULL_POLICY=ignore-failures
# **A WEB IMAGE A GAZDÁN ÉPÜL** -> a deploy nem húzza a registryből.
export DUNA_WEB_IMAGE_SOURCE=local
# **A KÖRNYEZET A DEPLOY HELYZÉRŐ HELYÉN** -> a betöltő a production DB-be
# töltsön -> a `deploy` helper ezt a listában adja át.
export DUNA_ENVIRONMENT=production
export DUNA_ENV_FILE=/srv/app/production.env
export BACKUP_DIR=/volume1/docker/duna-production/backups
export DATA_DIR=/volume1/docker/duna-production/data
# **AZ OFFSITE MASOLAT** (a `fejlesztesi-iranyok` 15. pontja) -> **a
# külön fizikai kötetre** (USB) -> **a `backup.sh` a sikeres mentés után
# oda is másolja a `full-<STAMP>`-et és a `schema-<STAMP>.sql`-t** ->
# **a cron a `deploy.sh`-ból kapja**.
export DUNA_OFFSITE_DIR=/volumeUSB1/usbshare/duna-offsite
export PSQL_BIN=/usr/bin/psql
export PGHOST=127.0.0.1
export PGPORT=55433
export PGUSER=postgres
export PGDATABASE=duna
export POSTGRES_PASSWORD=$(sudo -n grep '^POSTGRES_PASSWORD=' /srv/app/production.env | cut -d= -f2-)
export DATABASE_URL=$(sudo -n grep '^DATABASE_URL=' /srv/app/production.env | cut -d= -f2-)
export MIGRATION_DATABASE_URL=$(sudo -n grep '^MIGRATION_DATABASE_URL=' /srv/app/production.env | cut -d= -f2-)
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
    DUNA_WEB_IMAGE_SOURCE="$DUNA_WEB_IMAGE_SOURCE" \
    DUNA_ENVIRONMENT="$DUNA_ENVIRONMENT" \
    POSTGRES_PASSWORD="$POSTGRES_PASSWORD" DATABASE_URL="$DATABASE_URL" \
    MIGRATION_DATABASE_URL="$MIGRATION_DATABASE_URL" \
    PSQL_BIN="$PSQL_BIN" PGHOST="$PGHOST" PGPORT="$PGPORT" \
    PGUSER="$PGUSER" PGDATABASE="$PGDATABASE" PGPASSWORD="$PGPASSWORD" \
    "$@"
}
