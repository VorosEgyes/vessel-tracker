#!/bin/bash
# =====================================================================
# A Pi AIS-adatának fogadasa a NAS-on (Artemis).
#
# --- A 2026-12-05-i VALTAS: a nyers SQLite FOLYAMAT ---
#
# A Pi mostantol **ketfele adatot** kuldhet:
#
# 1. **a napi hajoallapot CSV** (a `ais_state` exportja) -> **a napi
#    frissites** (a `vessel.last_*` mezok) -> **a `load_state.py`**;
# 2. **a teljes nyers SQLite** (a heti archivalas) -> **a teljes
#    offline elemzes** (a `load_measurement.py`) -> **a hajok nevei,
#    az ENI/IMO azonositok, a hajotipus**.
#
# **A FORMATUMOT A FOGADO DONTI EL** -> **a `command=` korlatozas egy
# kulcsra marad** (a Pi kulcsa nem valtozik) -> **a `command=` egy
# scriptet futtat, a script mindkettot kezeli**.
#
# --- A napi CSV-UT ---
#
# A nyers SQLite 762 MB -> **a VPS lemezmerete blokkolo** volt ->
# **a `position` elozmenytabla megszunt** (a `0036` migracio) ->
# **a katalogusnak a LEGUTOLSO pozicio kell** -> **a vevo (az
# AIS-catcher) ezt mar elallitja** az `ais_state` tablaban ->
# **a lehuzas a ~600 soros CSV exportot kuldhatja** (~0,1 MB) ->
# **a lehuzas egy masodperc, nem negy perc**.
#
# --- A heti nyers-UT ---
#
# A `ais-*.db` fajlok a `ais-data/` mappaban maradnak (35 nap) ->
# **a `load_measurement.py` egy kicsi utan feldolgozhatja** ->
# **a hajonevek, az ENI/IMO azonositok, a hajotipusok innen jonnek**.
#
# --- A biztonsagi modell ---
#
# A Pi a `~/.ssh/ais_pull_key` kulccsal a NAS-on **csak ezt a scriptet**
# futthatja (a `command=` korlatozas) -> **nincs sshd shell**.
#
# --- A ket fontos shell-reszlet ---
#
# 1. **A `tee` a root jogosultsagaval nyitja meg a fajlt** ->
#    **a shell NEM tud irni a celmappaba** (a `10000:hermes`
#    tulajdonu) -> **a `sudo cat > fajl` NEM mukodik** (a shell nyitja
#    meg a fajlt) -> **a `tee` a helyes megoldas**.
# 2. **A formatum ellenorzese a SAJAT FAJLBOL tortenik** (a `tee` UTAN)
#    -> **a standard inputot NEM szabad olvasni** -> **a `head -c 16`
#    a stdin elso 16 bajtjat elfogyasztana** -> **a `tee` (ami utana
#    kovetkezik) csak a 17. bajttol kapna az adatot** -> **a fejlecek
#    csonkulnanak**.
#
# --- A temp a /volume1-en (a /tmp tmpfs a Synology DSM-en) ---
#
# A 2026-12-04 reggelen a megtelt tmpfs miatt 16 db SERULT fajl keletkezett.
# =====================================================================
set -u

DEST_DIR="${DEST_DIR:-/volume1/docker/hermes/data/martin/work/ais-data}"
STAMP=$(date +%Y%m%d-%H%M)

# --- a celmappa ---
if ! sudo -n mkdir -p "$DEST_DIR"; then
    echo "HIBA: a celmappa nem hozhato letre: $DEST_DIR" >&2
    exit 1
fi

# --- a befolyt adat fogadasa (a formum ismeretlen) ---
#
# **Eloszor a `tee` a `TMP`-be** -> **utana a formatum ellenorzese a
# fajlbol** -> **a valaszto a formatumban dont** -> **a stdin nem
# fogy el**.
RAW_TMP="${DEST_DIR}/.ais-raw-${STAMP}.part"
if ! sudo -n tee "$RAW_TMP" > /dev/null; then
    echo "HIBA: a befolytadat olvasasa nem sikerult (a /volume1-en nincs hely?)" >&2
    sudo -n rm -f "$RAW_TMP" 2>/dev/null
    exit 1
fi

FILE_SIZE=$(sudo -n wc -c < "$RAW_TMP")
if [ "${FILE_SIZE}" -lt 64 ]; then
    echo "HIBA: a befolyt adat ures vagy túl kicsi (${FILE_SIZE} B) — a fajl nem lett elmentve" >&2
    sudo -n rm -f "$RAW_TMP" 2>/dev/null
    exit 1
fi

# --- a FORMATUM MEGALLAPITASA (a fajlbol) ---
FIRST_BYTES=$(sudo -n head -c 16 "$RAW_TMP")

if [ "${FIRST_BYTES}" = "SQLite format 3" ]; then
    # ================= a heti NERES SQLite =================
    TMP="${DEST_DIR}/.ais-${STAMP}.db.part"
    DEST="${DEST_DIR}/ais-${STAMP}.db"

    if ! sudo -n mv "$RAW_TMP" "$TMP"; then
        echo "HIBA: a fajl atmozgatasa nem sikerult: $TMP" >&2
        exit 1
    fi

    if ! INTEGRITY=$(sudo -n sqlite3 -batch -readonly "$TMP" "PRAGMA integrity_check;"); then
        echo "HIBA: a sqlite3 ellenorzes nem futott le — a fajl nem lett elmentve" >&2
        sudo -n rm -f "$TMP"
        exit 1
    fi
    if [ "$INTEGRITY" != "ok" ]; then
        echo "HIBA: a befolyt DB SERULT (integrity_check: ${INTEGRITY:-ismeretlen}) — a fajl nem lett elmentve" >&2
        sudo -n rm -f "$TMP"
        exit 1
    fi

    if ! sudo -n mv "$TMP" "$DEST"; then
        echo "HIBA: a fajl atmozgatasa nem sikerult: $DEST" >&2
        exit 1
    fi
    sudo -n chown 10000:10000 "$DEST" 2>/dev/null || true
    sudo -n chmod 644 "$DEST" 2>/dev/null || true
    echo "$(date '+%F %T') a heti lemezhuzas kesz: ${DEST} (integrity_check: ${INTEGRITY})"
else
    # ================= a napi HAJOALLAPOT CSV =================
    TMP="${DEST_DIR}/.state-${STAMP}.csv.part"
    DEST="${DEST_DIR}/state-${STAMP}.csv"

    if ! sudo -n mv "$RAW_TMP" "$TMP"; then
        echo "HIBA: a fajl atmozgatasa nem sikerult: $TMP" >&2
        exit 1
    fi

    # **a fejlecek ellenorzese** (a `mmsi` es a `received_at` kotelezo)
    HEADER=$(sudo -n head -1 "$TMP")
    if ! echo "$HEADER" | grep -q "mmsi" || ! echo "$HEADER" | grep -q "received_at"; then
        echo "HIBA: a befolyt CSV fejlece hibas (a mmsi es a received_at kotelezo)" >&2
        sudo -n rm -f "$TMP" 2>/dev/null
        exit 1
    fi

    if ! sudo -n mv "$TMP" "$DEST"; then
        echo "HIBA: a fajl atmozgatasa nem sikerult: $DEST" >&2
        exit 1
    fi
    sudo -n chown 10000:10000 "$DEST" 2>/dev/null || true
    sudo -n chmod 644 "$DEST" 2>/dev/null || true
    echo "$(date '+%F %T') a hajoallapot fogadva: ${DEST} (${FILE_SIZE} B)"
fi

# --- a TAKARITAS (a docs/fejlesztesi-iranyok.md 20. pont) ---
# **A `ais-*.db` es a `state-*.csv` fajlok 35 napnal regebbiek torlese**
# -> **a fogado mappa ne nojon korlatlanul** -> **a `load_measurement.py`
# a heti nyers SQLite-ot, a `load_state.py` a napi CSV-t csak a megorzott
# ablakon belul dolgozza fel** -> **csak a sajat mintaja (direkt a
# DEST_DIR-ben, regularis fajl), a 35 napnal friss fajlok es a tobbi
# fajl erintetlen marad**.
if [ -n "${DEST_DIR:-}" ] && [ -d "$DEST_DIR" ]; then
    REMOVED=$(sudo -n find "$DEST_DIR" -maxdepth 1 -type f \
        \( -name 'ais-*.db' -o -name 'state-*.csv' \) -mtime +35 \
        -print -delete 2>/dev/null | wc -l | tr -d ' ')
    echo "$(date '+%F %T') a takaritas: ${REMOVED} 35 napnal regebbi db/CSV torolve"
fi

# --- a Pi nyilvanos kulcsa a stdout-on (a NAS kulcs atvitele a Pi-ra) ---
if [ -n "${AIS_PULL_PUBKEY:-}" ]; then
    echo "AIS_PULL_PUBKEY_BEGIN"
    echo "$AIS_PULL_PUBKEY"
    echo "AIS_PULL_PUBKEY_END"
fi
