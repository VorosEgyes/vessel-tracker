#!/bin/bash
# =====================================================================
# A 30 napos AIS-merés indítása a budapesti AIS-vevőn
# =====================================================================
# Az AIS-catcher v0.71 CLI szintaxisa (a 2026-11-22-i próba alapján):
#
#   AIS-catcher -d:0 -s 1536K -a 192K -p <ppm> -o 3 \
#                -D sqlite:<fajl> [tabla-kapcsolok]
#
# FONTOS: a "-gr ..." opció a v0.71-ben NEM működik ("syntax error") —
# a tuner beállítások a config.json "rtl" blokkjában adhatók meg.
# A "-d:0" önmagában kiválasztja az eszközt, a gain automatikus.
#
# A "-D" utáni módosítók (a DB tábláinak kapcsolója):
#   STATION_ID 1  V ON  MSGS ON  NMEA ON  POSITION ON  STATIC ON
#
# A SQLite kimenet a mérési adathalmaz — a helyi fájl a kiesés
# elleni tartalek, a heti lehuzas utan offline feldolgozzuk.
#
# Hasznalat:  sudo bash start_measurement.sh
# =====================================================================

set -euo pipefail

SITE_CODE="${SITE_CODE:-bud01}"
DB_DIR="${DB_DIR:-/var/lib/ais}"
CONFIG_DIR="${CONFIG_DIR:-/etc/ais-receiver}"
DB_FILE="${DB_FILE:-${DB_DIR}/ais.db}"
USER_NAME="${USER_NAME:-ais}"
NAS_TARGET="${NAS_TARGET:-modmj@192.168.0.135}"
NAS_PATH="${NAS_PATH:-/opt/data/martin/work/ais-data}"

log()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }

# ---------------------------------------------------------------------
log "1/5 — a PPM-ertek"
# A sorrend: a PPM env-variablo > a config.json > a kerdes
PPM="${PPM:-}"
if [ -z "$PPM" ]; then
    PPM=$(grep -oP '"ppm_error"\s*:\s*\K-?[0-9.]+' "${CONFIG_DIR}/config.json" 2>/dev/null || echo "")
fi
if [ -z "$PPM" ] || [ "$PPM" = "0" ]; then
    if [ -t 0 ]; then
        warn "a ppm_error 0 vagy nincs beallitva."
        warn "Ha nem kalibraltad meg a donglet, a dekodolas gyenge lesz."
        warn "A kalibracio: sudo rtl_test -p > /tmp/ppm.txt  (10 perc)"
        read -rp "  A ppm-ertek (vagy 0, ha meg nem kalibralt): " PPM
    else
        warn "a ppm_error nincs beallitva es nincs interaktiv terminal."
        warn "A PPM env-variabbal lehet megadni:  PPM=8 sudo bash start_measurement.sh"
        PPM=0
    fi
    [ -z "$PPM" ] && PPM=0
fi
log "    a ppm_error: ${PPM}"

# ---------------------------------------------------------------------
log "2/5 — a felhasznalo és a konyvtarak"
if ! id "$USER_NAME" >/dev/null 2>&1; then
    sudo useradd --system --no-create-home --shell /usr/sbin/nologin "$USER_NAME"
    log "    a '$USER_NAME' rendszerfelhasznalo letrehozva"
fi
sudo mkdir -p "$DB_DIR"
sudo chown -R "$USER_NAME":"$USER_NAME" "$DB_DIR"
sudo chmod 750 "$DB_DIR"

# a sqlite3 CLI (a meres ellenorzesehez) — ha meg nincs
if ! command -v sqlite3 >/dev/null 2>&1; then
    log "    a sqlite3 CLI telepitese"
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq sqlite3 \
        >/dev/null 2>&1 || warn "a sqlite3 telepites nem sikerult"
fi

# **A DB SEMA betoltes** (a v0.71-ben a schema KULON SQL fajl —
# a "DBMS: cannot prepare statements, is the schema loaded?" hiba
# a hianyzo schema miatt van). A fajl az AIS-catcher forrasaban van.
SCHEMA_SQL=""
for c in /usr/local/share/ais-catcher/create_sqlite.sql \
         /usr/local/share/AIS-catcher/create_sqlite.sql \
         /usr/share/ais-catcher/create_sqlite.sql \
         /opt/ais-catcher/create_sqlite.sql; do
    [ -f "$c" ] && SCHEMA_SQL="$c" && break
done
if [ -z "$SCHEMA_SQL" ]; then
    # a build konyvtarabol (a forras a /tmp/AIS-catcher-build alatt van)
    SCHEMA_SQL=$(find /tmp/AIS-catcher-build /opt -name "create_sqlite.sql" 2>/dev/null | head -1)
fi
if [ -n "$SCHEMA_SQL" ] && [ -f "$SCHEMA_SQL" ]; then
    log "    a DB schema betoltese: $SCHEMA_SQL"
    sudo sqlite3 "$DB_FILE" < "$SCHEMA_SQL"
else
    warn "a create_sqlite.sql nem talalhato — a DB semaja manualis"
fi

# ---------------------------------------------------------------------
log "3/5 — a config.json"
sudo mkdir -p "$CONFIG_DIR"
sudo tee "${CONFIG_DIR}/config.json" > /dev/null <<EOF
{
  "_comment": "A 30 napos MERES — a helyi SQLite a mérési adathalmaz.",
  "_ppm": "A ppm_error a rtl_test -p kalibrációból (${PPM})",
  "rtl": {
    "sdr": "RTLSDR",
    "device": 0,
    "centerfreq": 162000000,
    "ppm_error": ${PPM},
    "gain": 20,
    "agc": true
  },
  "ais": {
    "output": true,
    "output_nmea": true,
    "output_json": true,
    "gnz": 4,
    "filters": "161.975M,162.025M"
  },
  "network": {
    "_comment": "A meres idejere KIKAPCSOLVA — a kozponti ingest a 30 nap UTAN indul.",
    "enabled": false
  },
  "server": {
    "port": 8080
  }
}
EOF
sudo chown "$USER_NAME":"$USER_NAME" "${CONFIG_DIR}/config.json"
sudo chmod 640 "${CONFIG_DIR}/config.json"

# ---------------------------------------------------------------------
log "4/5 — a systemd unit"
sudo tee /etc/systemd/system/ais-receiver.service > /dev/null <<EOF
[Unit]
Description=AIS-vevo (${SITE_CODE}) — vessel-tracker R1-0 MERES
After=network-online.target
Wants=network-online.target
# a systemd a [Unit] szakaszban fogadja ezeket (a [Service]-ben
# figyelmeztetve eldobja) — a prof finding alapjan javitva
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=simple
User=${USER_NAME}
Group=${USER_NAME}
WorkingDirectory=${DB_DIR}

# A -D sqlite: a helyi archival (a mérési adathalmaz).
#
# A v0.71-es SEMA (a Source/DBMS/DatabaseOutput.cpp szerint):
#   state     = a hajoallapot (a legutobb ismert adat hajonkent)
#   position  = a pozicio uzenetek (Msg 1/3/18/19/27)
#   static    = a statikus uzenetek (Msg 5/24 + az inland FI 10)
#   nmea      = a nyers NMEA mondatok
#   stats     = a fogadasi statisztikak
#
# A REGI nevek (V, MSGS, VP, VS, BS, SAR, ATON) ELTUNTEK — a
# program hibával leall, ha ezeket kapja:
#   "DBMS: this setting was removed with the new schema, use ... instead"
#
# A DB-kimenet a CLI "-D" parametereivel (a v0.71-es UJ nevek:
# a regi "V ON MSGS ON" helyett "state ON position ON static ON
# nmea ON" — a program elall a regi nevekkel).
#
# A "-o 0" (quiet) — a naplo nem irja ki minden uzenetet (a nyers
# NMEA a DB-be megy).
# A "-M TD" a fogadasi timestampet (T) ES a decoder-metaadatot (D:
# signalpower, ppm) kapcsolja be — a v0.71 a "-M" opcio EGY
# argumentumban varja a ket betut ("-M TD"), nem ket kulonben.
#
# MEGJEGYZES (2026-11-22): a v0.71-ben a DBMS a TAG.level-t a
# JSON-stream utvonalon nem kapja meg, ezert a "signal_level" es a
# "signalpower" oszlop 0 marad a DB-ben (a jelerosseg a stdout JSON-
# ban van, a "-o 3" mellett). A meres szempontjabol ez nem kritikus:
# a szuro kivalasztasa a 30 napos adathalmazbol, a msg/hajo aranybol
# dontendő el.
ExecStart=/usr/local/bin/AIS-catcher -d:0 -s 1536K -a 192K -p ${PPM} \
  -o 0 -M TD \
  -D sqlite:${DB_FILE} STATION_ID 1 RETENTION 35 \
  NMEA ON POSITION ON STATIC ON STATE ON STATS ON

# --- A 2026-12-04-i JAVITAS: a crash-loop megszuntetese ---
#
# A regi unitban ez volt:
#
#   ExecStartPost=-/usr/bin/sudo -n -u miklos /usr/local/bin/ais-pull-after-boot.sh
#   Restart=always
#   RestartSec=10
#
# A ketto egyutt a CRASH-LOOP-ot hozta:
#
#   1. A lehuzas a "ExecStartPost"-ban futott -> MINDEN ujraindulaskor
#      egy ujabb ~762 MB-os lehuzas indult a NAS felé.
#   2. A lehuzas nem fert bele a systemd 90 masodperces
#      "TimeoutStartSec"-ebe -> a systemd "start-post operation timed
#      out"-tal LEALLITOTTA a service-t -> a "Restart=always" ujra
#      inditotta -> a ciklus 3,4 percenkent ismetlodozott (a NAS
#      auth.log-ban 30 ilyen lehuzas volt).
#
# A LEHUZAS MOST KULON UNITBEN VAN (ais-pull.service) -> a vevo
# ujraindulasa NEM indit lehuzast.
#
# A crash-loop védelem: a "Restart=on-failure" (nem "always") a helyes:
# a vevo normalis kilepese (SIGTERM a leallitas miatt) nem inditja ujra,
# de a CRASH (nem-zero exit) igen. A "Restart=always" minden normalis
# leallast is ujrainditana.
#
# A "Restart=always" a FENTI (182. sor) reszben MARADT volna ->
# a systemd a MASODIK direktivat hasznalja -> a "Restart=on-failure"
# hatasa elveszett volna. Az alábbi "Restart=on-failure" az ERVENYES.
Restart=on-failure
RestartSec=30
SupplementaryGroups=plugdev
Nice=-5

[Install]
WantedBy=multi-user.target
EOF

# ---------------------------------------------------------------------
# A KULON "ais-pull.service" unit (a 2026-12-04-i javitas)
#
# A lehuzas a service MINDEN ujraindulasakor futott (ExecStartPost)
# -> crash-loop es 16 serult fajl a NAS /tmp-jeben. A lehuzas most
# egy onallo, "Type=oneshot" + "RemainAfterExit=yes" unitben van:
# a boot utan EGYSZER fut, es a service ujraindulasa NEM inditja ujra.
#
# A "RemainAfterExit=yes" miatt a unit "active (exited)" allapotban
# marad -> a "Wants=" a MASODIK service-indulaskor nem aktiválja ujra
# (a systemd a mar aktiv unitet nem inditja el ujra).
sudo tee /etc/systemd/system/ais-pull.service > /dev/null <<EOF
[Unit]
Description=AIS-adat lehuzasa a NAS-ra (boot utani EGY futas)
After=network-online.target ais-receiver.service
Wants=network-online.target
# ha nincs lehuzo script, a unit nem indul (a "Condition" skip)
ConditionPathExists=/usr/local/bin/ais-pull-after-boot.sh

[Service]
Type=oneshot
RemainAfterExit=yes
#
# A script a "miklos" userrel fut -> a kulcsa a sajt home-jaban van
# (~/.ssh/ais_pull_key) es a "sudo -n sqlite3 .backup" hivasai is
# mukodnek (a "miklos"-nak NOPASSWD: ALL sudo van).
#
# A 2026-12-04-i javitas: az elso verzio "User=ais" volt -> a
# script az "ais" userrel futott -> a benne levo "sudo -n sqlite3"
# DENIED lenne (az "ais"-nak csak egyetlen sudo-szabaly van) -> a
# lehuzas csendben elbukna. A helyes felhasznalo a "miklos".
User=miklos
#
# A 762 MB-os lehuzas a LAN-on tobb percet is eltelik.
# (A "Type=oneshot"-nal a start-timeout alapbont ki van kapcsolva,
# de a hatar explicit, hogy a lehuzas soha ne legyen "start-post
# operation timed out"-os -> ez volt a crash-loop kivalto oka.)
TimeoutStartSec=30min
ExecStart=/usr/local/bin/ais-pull-after-boot.sh

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable ais-pull.service >/dev/null 2>&1 || true
log "    a kulon ais-pull.service unit letolthve (a lehuzas a boot utan egyszer fut)"

# ---------------------------------------------------------------------
log "5/5 — a heti lemezhuzas"
# A heti lehuzas: Pi --> NAS DIREKT (a Mac nem lehet a lancban, mert
# nem mindig van bekapcsolva; a NAS amugy is elerheto a Pirol, 4,5 ms).
#
# A NAS-on a Pi kulcs "command=" korlatozassal fut: csak a
# /usr/local/bin/nas-receive-ais.sh hajthato, a DB masolat a standard
# inputon erkezik.
#
# A script maga a NAS-on van (nem innen masoljuk) — a helye:
#   NAS: /usr/local/bin/nas-receive-ais.sh
#   Pi:  /usr/local/bin/ais-fetch-state.sh (a napi CSV)
#
# A Pi oldali kulcs: ~/.ssh/ais_pull_key (a NAS authorized_keys-en
# a command= korlatozassal).
if [ ! -f "$HOME/.ssh/ais_pull_key" ]; then
    warn "a lehuzas kulcs hianyzik ($HOME/.ssh/ais_pull_key)"
    warn "generalj egy kulcsot: ssh-keygen -t ed25519 -N '' -C 'ais-pull@bud01' -f ~/.ssh/ais_pull_key"
    warn "es add hozza a NAS-on (hermesadmin) a command= korlatozassal:"
    warn "  command=\"sudo -n /usr/local/bin/nas-receive-ais.sh\" ... $(cat "$HOME/.ssh/ais_pull_key.pub" 2>/dev/null || echo '<a publikus kulcs>')"
fi

# A HETI BIZTONSAGI LEHUZAS (a "miklos" CRONTABBA, NEM a /etc/cron.d-be!)
#
# A 2026-11-23-i teszt: a Debian cron a /etc/cron.d fajlokat a
# "run-parts" szurovel olvassa -> a "miklos" userrel a /etc/cron.d-bol
# NEM MUKODIK -> a heti lehuzas SOHA nem futott. A helyes hely a
# felhasznalo sajat CRONTABJA (a crontab -l ezt mutatja).
#
# A 2026-12-06-i valtas: a heti nyers SQLite-lehuzas (-> a heti
# archivalas) a NAPI `ais_state` CSV-lehuzasra cserelt -> a
# `position` elozmenytabla megszunt (a `0036` migracio).
#
# A cron csak BIZTONSAGI hatos: a Fo lehuzas a boot UTAN megy (a
# systemd ExecStartPost) -> a Pi este ki, reggel 8-kor indul ->
# a fix 04:17-es cron soha nem futna.
# **A 2026-12-06-i valtas:** a napi CSV-lehuzas (a `position`
# elozmenytabla megszunt -> a katalogusnak a legutolso pozicio kell) ->
# **a gyakorisag: NAPONTA** (a cronban a `state` lehuzas).
# **A ket lehuzas:**
#
# - a **napi CSV** (`17 4 * * *`) -> a katalogus FRISS pozicioja
#   (a `position` elozmenytabla megszunt -> a legutolso pozicio kell);
# - a **heti nyers SQLite** (`23 4 * * 1`) -> a heti ARCHIVALUM
#   (a hajok nevei, az ENI/IMO azonositok, a hajotipusok) ->
#   **a `load_measurement.py` hetente feldolgozza**.
#
# **A heti a napi UTAN hat perccel** -> **a `ais-data/` mappaban
# mindketto megvan** (a napi a friss allapot, a heti az archivum) ->
# **a heti nem torli a napi allapotot** (a fogadó a sajat STAMP-jevel
# nevez).
(crontab -l 2>/dev/null | grep -v 'ais-fetch-weekly.sh' | grep -v 'ais-fetch-state.sh' ; \
  echo "17 4 * * * DB_FILE=/var/lib/ais/ais.db /usr/local/bin/ais-fetch-state.sh" ; \
  echo "23 4 * * 1 DB_FILE=/var/lib/ais/ais.db /usr/local/bin/ais-fetch-weekly.sh" \
) | crontab -

if crontab -l 2>/dev/null | grep -q 'ais-fetch-state.sh'; then
    log "    a napi hajoallapot-lehuzas a crontabba kerult"
else
    warn "    HIBA: a napi hajoallapot-lehuzas nem kerult a crontabba!"
fi

if crontab -l 2>/dev/null | grep -q 'ais-fetch-weekly.sh'; then
    log "    a heti archivalis lehuzas a crontabba kerult"
else
    warn "    HIBA: a heti archivalis lehuzas nem kerult a crontabba!"
fi

# --- a boot UTANI lehuzas (a KULON "ais-pull.service" unit) ---
# A Pi ejszaka ki van kapcsolva -> a fix oras cron nem mukodik.
# A lehuzas a SERVICE indulasa UTAN fut (a vevo elindulasa nem
# var a lehuzasra, es a lehuzas nem var a vevore -> a sorrend jo).
#
# A 2026-12-04-i javitas: a beagyazott sCRIPT a fenti, kanonikus
# "ais-pull-after-boot.sh" fajl tartalma (a ketto korabban eltert ->
# a telepiteskor a beagyazott (elavult) verzio ment volna fel).
sudo tee /usr/local/bin/ais-pull-after-boot.sh > /dev/null <<'BOOTEOF'
#!/bin/bash
# A heti lehuzas a service indulasa utan (a Pi ejszaka ki van kapcsolva).
#
# A Pi este kikapcsol es reggel 8-kor indul -> a fix 04:17-es cron
# SOHA nem futna -> a lehuzas a BOOT UTAN megy (a kulon
# "ais-pull.service" unitben, a 07 §9.1 szerint).
set -u
# A log a "miklos" SAJAT home-jaba megy — a sudo -u miklos NEM tartja meg
# a HOME env-et (a /root-ra allitja) -> a "$HOME" itt a ROSSZ hely lenne.
# A 2026-11-24-i teszt: a "$HOME/.ais-pull.log" nem jott letre, a
# script csendben elbukott.
MIKLOS_HOME="/home/miklos"
LOG="${LOG:-$MIKLOS_HOME/.ais-pull.log}"
DB_FILE="${DB_FILE:-/var/lib/ais/ais.db}"
export DB_FILE

# a service keszen all-e? (a vevonek meg kell indulnia elotte)
#
# A DB fajl a /var/lib/ais alatt van (0750 ais:ais) -> a "miklos" user
# NEM latja -> a "test -f" a sudo-val mukodik (a 2026-11-24-i teszt:
# a sima "[ -f ]" mindig hamis volt -> a ciklus 12x10 masodpercet vart).
for i in $(seq 1 12); do
    if sudo -n test -f "$DB_FILE" && sudo -n test -s "$DB_FILE"; then break; fi
    sleep 10
done

{
    echo "--- $(date '+%F %T') a boot utani lehuzas indul ---"
    /usr/local/bin/ais-fetch-state.sh
    echo "--- $(date '+%F %T') a boot utani lehuzas vege (a stausz: $?) ---"
} >> "$LOG" 2>&1 || true

# a kesz jelzes a kulcs fajlban (hogy a NAS-on is latszik)
touch "$MIKLOS_HOME/.ais-pull.last" 2>/dev/null || true
BOOTEOF
sudo chmod 755 /usr/local/bin/ais-pull-after-boot.sh

# --- a sudoers-szabaly (a boot utani lehuzashoz!) ---
#
# A 2026-12-04-i javitas: az "ais-pull.service" unit "User=miklos"-zal
# indul -> a script MINDEN jogot anélkül megkap, hogy sudo-t hivjon ->
# a sudoers-szabaly (a "sudo -n -u miklos" alak) MARADT, de nem kell
# a "User=ais"-s ExecStartPost-hoz.
#
# A szabaly a "miklos" userrel kulcs -> a NAS-lehuzas a sajat
# "~/.ssh/ais_pull_key" kulcsaval megy (a kulcs a sajt home-jaban van).
sudo tee /etc/sudoers.d/ais-pull > /dev/null <<'SUDOEOF'
# A heti AIS-lehuzas a service indulasa utan (a 09 — uzemeteles terv).
# A script a "miklos" kulcsaval megy a NAS-ra (a sajat home-jaban van).
ais ALL=(miklos) NOPASSWD: /usr/local/bin/ais-pull-after-boot.sh
SUDOEOF
sudo chmod 440 /etc/sudoers.d/ais-pull
if sudo -n visudo -c -f /etc/sudoers.d/ais-pull > /dev/null 2>&1; then
    log "    a sudoers-szabaly telepitve (/etc/sudoers.d/ais-pull)"
else
    warn "    HIBA: a sudoers-szabaly telepitese nem sikerult!"
fi

# ---------------------------------------------------------------------
sudo systemctl enable ais-receiver
sudo systemctl restart ais-receiver
sleep 6

if systemctl is-active --quiet ais-receiver; then
    log "KESZ — a vevo fut."
else
    warn "A vevo NEM indult el. A naplo:"
    sudo journalctl -u ais-receiver -n 30 --no-pager
    exit 1
fi

IP=$(hostname -I | awk '{print $1}')
echo
log "KESZ."
echo
echo "A helyi ellenorzodes:"
echo "  http://${IP}:8080          — a web-terkep es a szurok"
echo "  sudo sqlite3 ${DB_FILE} 'SELECT count(*) FROM ais_message;'"
echo "  sudo journalctl -u ais-receiver -f"
echo
echo "A 30 NAPOS MERES ELINDULT: $(date '+%Y-%m-%d %H:%M')"
echo "A lemezhuzas: a BOOT UTAN (a systemd ExecStartPost) -> ${NAS_TARGET}:${NAS_PATH}"
echo "  a napi hajoallapot-lehuzas: a crontabban, mindennap 04:17-kor"
echo "  a heti archivalis lehuzas: a crontabban, hetfon 04:23-kor"
echo "  a log: /home/${USER_NAME}/.ais-pull.log"
