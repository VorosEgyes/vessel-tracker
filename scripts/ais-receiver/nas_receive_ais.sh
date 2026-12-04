#!/bin/bash
# =====================================================================
# A Pi nyers AIS-adatanak fogadasa a NAS-on (Artemis).
#
# A Pi a ~/.ssh/authorized_keys "command=" korlatozas miatt CSAK ezt
# a scriptet futtathatja ezzel a kulccsal. A DB masolat a standard
# inputon erkezik (a Pi igy kuldi: ssh ... < db).
#
# A "/volume1/docker/hermes/data" a hermes kontener "/opt/data"
# bind mountja — a fajl a martin mappajaban lesz elerheto.
#
# --- A 2026-12-04-i javitas (a tmpfs-telitoltes miatt) ---
# A 2026-12-04 reggelen a NAS-on 16 db ~700 MB-os, SERULT SQLite fajl
# halmozodott a /tmp-ben (9,6 GB, a tmpfs 99%-on), mikozben a Pi 3,4
# percenkent kuldott egy uj lehuzast (a vevo crash-loopban volt).
#
# A GYOKEROK:
#   1. a /tmp a NAS-on tmpfs = RAM. A "cat > $TMP" ide irt, es a
#      tmpfs megtelensekor ENOSPC-nel megszakadt -> a fajl felig irt
#      es SERULT lett. A "cp" ezt a serult fajlt masolta tovabb.
#   2. a takaritas (rm -f "$TMP") csak a sikeres agban futott, igy a
#      felig irt fajlok bent maradtak -> a tmpfs soha nem szabadult fel,
#      ezert a kovetkezo lehuzas is serult lett (hosszulo hiba).
#
# A JAVITAS:
#   1. a temp fajl a /volume1-re megy (NEM tmpfs) -> van hely, es a
#      fajl nem fogy RAM-ot
#   2. a "trap ... EXIT" minden kilepesi uton torli a temp fajlt
#      (siker, hiba, megszakítás egyaránt)
#   3. a befolyt DB integritasa ELLENORZOK a mentes elott
#      (PRAGMA integrity_check) -> a serult fajl NEM kerul a lemezre
#   4. a temp fajl a celmappaban van, igy a "cp" helyett atmozgat
#      (rename) mukodik -> atomikus es ket lemezreszt kevesebb ido
#
# A 2026-11-24-i valtozasok:
#   1. a 35 naposnal regebbi fajlok torlese + az azonos napon csak a
#      legutolbi fajl marad (a boot utani napi lehuzas miatt)
#   2. az ures stdin elutasitasa (a 0 bajtos fajl nem mentodik el)
# =====================================================================
set -u

DEST_DIR="/volume1/docker/hermes/data/martin/work/ais-data"
STAMP=$(date +%Y%m%d-%H%M)
# A temp a /volume1-en (nem /tmp) — a /tmp tmpfs, es a megtelt tmpfs
# miatt a korábbi verziok SERULT fajlokat hagytak bent.
TMP="${DEST_DIR}/.ais-${STAMP}.db.part"
DEST="${DEST_DIR}/ais-${STAMP}.db"

# --- a takaritas: MINDEN kilepesi uton fusson (a "trap" miatt a
#     hibaagban is, nem csak a sikeresben) ---
cleanup() {
    rm -f "$TMP" 2>/dev/null || sudo -n rm -f "$TMP" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# --- a celmappa ---
if ! sudo -n mkdir -p "$DEST_DIR"; then
    echo "HIBA: a celmappa nem hozhato letre: $DEST_DIR" >&2
    exit 1
fi

# --- a befolyt adat ---
# A "cat" a standard inputot olvasja es a temp fajlba irja. A tmpfs
# miatti ENOSPC-kat a "set -o pipefail"-szeru ellenorzes nem adja
# tovabb: a cat hibaexit-jel jon vissza, ezert a "if ! cat > ..." az
# hibaagba megy (es a trap torli a temp fajlt).
if ! cat > "$TMP"; then
    echo "HIBA: a befolytadat olvasasa nem sikerult (a /volume1-en nincs hely?)" >&2
    exit 1
fi

# --- a TAKARITAS (a 2026-11-24) ---
# A NAS lemezen a lehuzott fajlok gyulnek (~109 MB/lehuzas a
# 37 oras meresben) -> a fajlokat TOROLNI kell.
#
# A "command=" korlatozas miatt a Pi csak EZT a scriptet futtathatja ->
# a takaritas itt, a fogadon belul tortenik (nem kell kulon cron).
#
# KET szabaly:
#
# 1. a ${RETENTION_DAYS} naposnal regebbi fajlok torolese
#    (a Pi oldalon a DB RETENTION 35 napot tart -> a NAS-on is 35)
#    -> a 09 §7.3
#
# 2. a NAPI lehuzasok: a boot utani lehuzas MINDEN boot utan megy
#    (a Pi naponta bekapcsol) -> azonos napon tobb fajl is lehet
#    -> **csak a legutolbi marad**, a regiek torlodnek (a fajlnev
#    a STAMP-et tartalmazza: ais-YYYYMMDD-HHMM.db)
#
# A 2. szabaly fontos: a heti lehuzas eleg (a Pi a heti cronban is
# futtatja a biztonsagi hatos), a napi fajlok csak a lemezet hogyak.
#
# A 3. szabaly (a 2026-12-04): a MEGSZAKADT lehuzasok .part fajljai
# is torlodnek (a tmpfs-telitoltes nyoma) -> nem foglalnak helyet.
KEEP_PER_DAY="${KEEP_PER_DAY:-1}"
RETENTION_DAYS="${RETENTION_DAYS:-35}"

# --- 1. a regek torlese ---
DELETED=$(sudo -n find "$DEST_DIR" -maxdepth 1 -name 'ais-*.db' -type f \
  -mtime "+${RETENTION_DAYS}" -print -delete 2>/dev/null | wc -l)
if [ "${DELETED:-0}" -gt 0 ]; then
    echo "$(date '+%F %T') a ${RETENTION_DAYS} naposnal regebbi fajlok torlove: ${DELETED}"
fi

# --- 2. az azonos napon csak a legutolbi fajl marad ---
DUPS=$(sudo -n find "$DEST_DIR" -maxdepth 1 -name 'ais-*.db' -type f \
  -printf '%f\n' 2>/dev/null | sed -E 's/^ais-([0-9]{8})-.*/\1/' \
  | sort | uniq -c | awk '$1 > 1 {print $2}')
for DAY in $DUPS; do
    OLDER=$(sudo -n find "$DEST_DIR" -maxdepth 1 -name "ais-${DAY}-*.db" -type f \
      -printf '%T@ %p\n' 2>/dev/null | sort -rn | tail -n +$((KEEP_PER_DAY + 1)) | cut -d' ' -f2-)
    for F in $OLDER; do
        sudo -n rm -f "$F" 2>/dev/null && echo "$(date '+%F %T') a ${DAY} nap regi fajlja torlove: $(basename "$F")"
    done
done

# --- 3. a MEGSZAKADT lehuzasok nyomai (.part) ---
STALE=$(sudo -n find "$DEST_DIR" -maxdepth 1 -name '.ais-*.db.part' -type f \
  -mmin "+60" -print -delete 2>/dev/null | wc -l)
if [ "${STALE:-0}" -gt 0 ]; then
    echo "$(date '+%F %T') a megszakadt lehuzasok (.part) nyomainak torlese: ${STALE}"
fi


# --- a fajl atvitele ---
#
# A 2026-11-24-es teszt: egy URES stdin (a hiba vagy a lehuzas hiany)
# egy 0 bajtos fajlt hozott letre a NAS-on -> ezt nem szabad elmenteni
# (a heti ellenorzo a 0 bajtos fajlt is "lehuzott"-nak venné).
FILE_SIZE=$(wc -c < "$TMP")
if [ "${FILE_SIZE}" -lt 1024 ]; then
    echo "HIBA: a befolyt adat ures vagy túl kicsi (${FILE_SIZE} B) — a fajl nem lett elmentve" >&2
    exit 1
fi

# --- az INTEGRITAS ellenorzes (a 2026-12-04) ---
#
# A serult fajl NEM kerulhet a lemezre: ezt a Pi oldali DB-igy
# allapotban is el kell fogadni (a "malformed" hiba a fogado utan
# a celmappaban is megjelent).
#
# Az "integrity_check" egy teljes SQLite-scan, ezert egy 700 MB-os
# fajlnal 10-30 masodpercet vesz ig — ezt a fogado jobb meg, mint a
# serult fajl a celmappaban (ahol heten mogig ele nem kerul).
#
# Ha nincs sqlite3 a NAS-on, a check kimarad (a "best effort") — de
# a NAS-on a DSM 7.x mindig van sqlite3.
INTEGRITY="unknown"
if command -v sqlite3 >/dev/null 2>&1; then
    INTEGRITY=$(sqlite3 "$TMP" "PRAGMA integrity_check;" 2>/dev/null | head -1)
    if [ "${INTEGRITY}" != "ok" ]; then
        echo "HIBA: a befolyt DB SERULT (integrity_check: ${INTEGRITY:-ismeretlen}) — a fajl nem lett elmentve" >&2
        exit 1
    fi
else
    echo "FIGYELEM: nincs sqlite3 a NAS-on — az integritás-ellenőrzés kimaradt" >&2
fi

# --- az atmozgatas (a cp helyett) ---
#
# A temp fajl es a cel fajl UGYANAZON a lemezen van -> a "mv" (rename)
# atomi es gyors (nincs adat-masolas). A "cp" a tmpfs-es verziokban
# felehagyan is bent hagyott serult fajlokat.
if ! sudo -n mv "$TMP" "$DEST"; then
    echo "HIBA: a fajl atmozgatasa nem sikerult: $DEST" >&2
    exit 1
fi
# a temp fajl elmozgott -> a trap ne torolje a celt
TMP=""

# --- a jogosultsagok: a hermes felhasznalo olvashassa ---
sudo -n chown 10000:10000 "$DEST" 2>/dev/null || true
sudo -n chmod 644 "$DEST" 2>/dev/null || true

echo "$(date '+%F %T') a heti lemezhuzas kesz: ${DEST} (integrity_check: ${INTEGRITY})"

# --- a Pi nyilvanos kulcsa a stdout-on (a NAS kulcs atvitele a Pi-ra) ---
# A Pi a sajat ~/.ssh/ais_pull_key parancsaban kuldi a kulcsot is,
# a fogado pedig ezzel a markerrel adja vissza.
if [ -n "${AIS_PULL_PUBKEY:-}" ]; then
    echo "AIS_PULL_PUBKEY_BEGIN"
    echo "$AIS_PULL_PUBKEY"
    echo "AIS_PULL_PUBKEY_END"
fi
