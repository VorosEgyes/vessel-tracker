#!/bin/sh
# **A REPLIKACIOS (a `pg_basebackup`) JOG A HOSZTON** (a `09` §3.1:
# a `infra/backup.sh` a HOST cronjan fut) ->
# **a Docker publish (a `127.0.0.1:55432`) MIATT a forrascim a bridge
# gateway** (nem a `127.0.0.1`) -> **a PostgreSQL default `pg_hba.conf`
# csak a localhostot engedi a replikaciot** ->
# **a heti mentes `no pg_hba.conf entry for replication connection`
# hibával elbukna** ->
# **a szabaly a `0.0.0.0/0` cimtartomanyra vonatkozik** ->
# **a DB portja a `127.0.0.1`-re van publikalva** (a `compose`) ->
# **csak a hostallapot elerheto** ->
# **a jelszavas hitelesites (a `scram-sha-256`) a normal
# kapcsolatokkal azonos** (a `docker-entrypoint.sh` is ezt appendeli).
set -eu

cat >> "${PGDATA}/pg_hba.conf" <<'EOF'

# **A DOCKER PUBLISH ALT A FORRASCIM A BRIDGE GATEWAY** ->
# **a heti `pg_basebackup` (a `09` §3.1) a HOSTON fut** ->
# **a default hba csak a localhostot engedi** -> **ez a szabaly kell**.
host replication all 0.0.0.0/0 scram-sha-256
EOF

echo "  a replikacios szabaly hozzaadva a pg_hba.conf-hoz (a `09` §3.1)"
