#!/bin/bash
# =====================================================================
# A hajok LEGUTOLSO allapotának lehuzasa a NAS-ra (bud01 -> Artemis).
#
# --- A 2026-12-05-i VALTAS: a teljes nyers DB helyett az `ais_state` ---
#
# A "heti lehuzas" a 762 MB-os nyers SQLite-fajlt kuldte at -> **a
# NAS-on a `position` elozmenytabla lett belole** (1 488 831 sor, 15-25
# GB a VPS-en) -> **a VPS lemezmerete kiadasi blokkolo lett**.
#
# **A `0036` migracio utan a `position` elozmenytabla NEM kell** ->
# **a katalogusnak a hajok LEGUTOLSO pozicioja kell** -> **a vevo
# (az AIS-catcher) ezt MAR ELALLITJA** az `ais_state` tablaban ->
# **a lehuzas a ~572 soros `ais_state`-et kuldhatja** (~0,1 MB a 762 MB
# helyett) -> **a lehuzas egy masodperc, nem negy perc**.
#
# A CSV-export a `ais_state` oszlopaibol:
# - `mmsi`, `received_at` (a frissesség), `first_seen`,
# - `lat`/`lon`/`speed`/`course`/`heading`/`status` (a pozicio),
# - `shipname`/`callsign`/`shiptype`/`imo`/`draught`/`destination`/
#   `to_bow`/`to_stern`/`to_port`/`to_starboard` (a hajo adatai).
#
# A "speed" a vevőben KNOTBAN van -> **a fogadó m/s-re konvertalja**
# (a `1852/3600` arany, ugyanaz, mint a `0035` migracio).
#
# A "lat"/"lon" FOKBAN van -> **a fogadó e7-re szorozza**.
# =====================================================================
set -u

NAS_HOST="${NAS_HOST:-192.168.0.207}"
NAS_USER="${NAS_USER:-hermesadmin}"
NAS_PATH="${NAS_PATH:-/opt/data/martin/work/ais-data}"
DB_FILE="${DB_FILE:-/var/lib/ais/ais.db}"
KEY="${KEY:-$HOME/.ssh/ais_pull_key}"
STAMP=$(date +%Y%m%d-%H%M)

if [ ! -f "$KEY" ]; then
    echo "HIBA: a lehuzas kulcs nem ltezik: $KEY" >&2
    exit 1
fi

# --- a CSV export ---
#
# **A `sqlite3 -csv` a fejleceket is kiirja** -> **a fogado a
# fejlecekből az oszlopneveket olvassa** (nem a sorrendbol) ->
# **a vevo egy uj oszlopja nem rontja el a fogadast**.
#
# **A `received_at` a `ais_state` oszlopa** -> **a fogado ezt hasznalja
# a frissességhez** (a `last_position_ts`).
WORK_DIR="$HOME/.ais-pull"
mkdir -p "$WORK_DIR"
TMP="${WORK_DIR}/state-${STAMP}.csv"
rm -f "$TMP" 2>/dev/null

# **A `NULL` a CSV-ben üres mező** -> **a fogadó a hiányzó értéket NULL-nak
# tekinti** -> **a `last_*` mezők nullable-ok**.
#
# **A `speed` a knotban megy át** -> **a fogadó konvertál**.
if ! sudo -n sqlite3 -csv -header "$DB_FILE" \
    "SELECT mmsi, received_at, first_seen, lat, lon, speed, course, heading, status,
            shipname, callsign, shiptype, imo, draught, destination,
            to_bow, to_stern, to_port, to_starboard
       FROM ais_state WHERE mmsi IS NOT NULL;" > "$TMP"; then
    echo "HIBA: az ais_state export nem sikerult" >&2
    sudo -n rm -f "$TMP" 2>/dev/null
    exit 1
fi

sudo -n chown "$(id -u):$(id -g)" "$TMP" 2>/dev/null || true
chmod 644 "$TMP" 2>/dev/null || true

# --- az ures export elutasitasa ---
FILE_SIZE=$(wc -c < "$TMP")
if [ "${FILE_SIZE}" -lt 64 ]; then
    echo "HIBA: az ais_state export ures vagy túl kicsi (${FILE_SIZE} B)" >&2
    rm -f "$TMP" 2>/dev/null || sudo -n rm -f "$TMP"
    exit 1
fi

# --- a NAS elerese: a CSV a standard inputon megy ---
if ! ssh -i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=no \
        -o ConnectTimeout=20 -o ServerAliveInterval=30 \
        "${NAS_USER}@${NAS_HOST}" < "$TMP"; then
    echo "HIBA: a NAS elerese nem sikerult" >&2
    rm -f "$TMP" 2>/dev/null || sudo -n rm -f "$TMP"
    exit 1
fi

rm -f "$TMP" 2>/dev/null || sudo -n rm -f "$TMP"
echo "$(date '+%F %T') a heti lemezhuzas kesz: ${NAS_PATH}/state-${STAMP}.csv"
