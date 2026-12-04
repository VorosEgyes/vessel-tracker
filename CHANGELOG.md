# CHANGELOG

A Vessel Tracker projekt (a Duna és Balaton AIS-alapú hajókövetése) változásnaplója.

## [UNRELEASED] — 2026-12-04

### Javítva (fixed)

- **A NAS-on a lehúzás nem ír a `/tmp`-be** (`scripts/ais-receiver/nas_receive_ais.sh`).
  A `/tmp` a Synology DSM-en **tmpfs** (RAM). A 9,7 GB-os keret megtelt → a
  befolyó adatfájl `ENOSPC`-nel félbeszakadt → **sérült** SQLite-fájlok
  maradtak bent (2026-12-04 reggelén 16 db, 9,6 GB), és a mentett
  `ais-data/` fájlok között is volt sérült. A temp most a `/volume1`-en van.
- **A fogadó minden kilépési úton takarít** (`trap cleanup EXIT INT TERM`) →
  a félbeszakadt átvitelek nyomai (`*.part`) nem maradnak meg.
- **A fogadó ellenőrzi a befolyt DB integritását** (`PRAGMA integrity_check`)
  → a sérült fájl **nem kerül a lemezre** (előtte a `cp` továbbmásolta).
- **A fogadó `mv`-vel mozgat** a `cp` helyett → atomi átmozgatás, és a
  temp nem maradhat bent hiba esetén sem.
- **A Pi oldali lehúzás is ellenőrzi a másolatot**
  (`scripts/ais-receiver/ais-fetch-weekly.sh`) → a sérült másolat nem
  indítja el a ~700 MB-os átvitelt.
- **A lehúzás nem ismétlődik a vevő crash-loopja miatt**
  (`scripts/ais-receiver/start_measurement.sh`). A `Restart=always` +
  `ExecStartPost` kombináció miatt a vevő minden újraindulásakor egy
  újabb ~700 MB-os lehúzást indított (a NAS `auth.log` szerint 3,4
  percenként). A lehúzás most külön `ais-pull.service` unitben van
  (`Type=oneshot` + `RemainAfterExit=yes`) → a boot után **egyszer** fut.
- **`Restart=always` → `Restart=on-failure`** a `ais-receiver.service`-ben
  → a szabályos leállítás nem indítja újra a vevőt.
- **A crash-loop VALÓDI gyökéroke: a systemd `TimeoutStartSec`** (Martin,
  a Pi oldalon bizonyítva a `journalctl -u ais-receiver` alapján):
  ```
  07:52:22 ais-receiver.service: start-post operation timed out. Terminating.
  07:52:23 ais-receiver.service: Failed with result 'timeout'.
  07:52:33 ais-receiver.service: Scheduled restart job, restart counter is at 3.
  ```
  A ~762 MB-os lehúzás **nem fért bele** a systemd 90 mp-es
  `TimeoutStartSec`-ébe → a systemd `start-post operation timed out`-tal
  leállította a service-t → a `Restart=always` újraindította → a ciklus
  3,4 percenként ismétlődött. **Nem a dongle, nem az OOM és nem a config
  volt az elsődleges ok.** A `ais-pull.service` unit `Type=oneshot`, ezért
  a start-timeout alapból ki van kapcsolva — de a határ most **explicit**:
  `TimeoutStartSec=30min`.
- **A duplikált `Restart=always` blokk törölve** a `ais-receiver.service`
  generátorából. A systemd a **második** direktívát vette volna → a
  `Restart=on-failure` hatása elveszett volna.
- **A körkörös systemd-függés megszüntetve**: az `ais-receiver.service`
  és az `ais-pull.service` kölcsönösen hivatkozott egymásra
  (`Wants=`/`After=` mindkét irányban) → a `Wants=ais-pull.service`
  kikerült a vevő unitból.
- **`User=ais` → `User=miklos`** az `ais-pull.service`-ben. A `User=ais`
  esetén a scriptben lévő `sudo -n sqlite3 .backup` **DENIED** lenne
  (az `ais` usernek csak egyetlen sudo-szabálya van) → a lehúzás csendben
  elbukna.
- **A beágyazott `ais-pull-after-boot.sh` script kanonizálva** — a
  telepítő korábban egy elavult, beágyazott változatot ment volna fel a
  `/usr/local/bin/ais-pull-after-boot.sh` helyre, ami eltért a repo
  kanonikus `scripts/ais-receiver/ais-pull-after-boot.sh` fájljától.
- **A `sudoers` szabály kommentje frissítve** — a `sudo -n -u miklos`
  alak a `User=miklos` miatt már nem kell a boot utáni lehúzáshoz.

### Dokumentálva (documented)

- `docs/megvalosulas/09-uzemeltetés-es-observability.md` §2.2.1 — a
  2026-12-04-i incidens teljes leírása (a három rétegű gyökérok, a javítás,
  és a szabály: **a NAS-on `/tmp`-be írni = RAM-ot fogyasztani**).

### Operatív adatok (operational)

- A NAS `/tmp` tmpfs: **9,6 GB → 34 MB** (99% → 1%). A felszabaduló
  ~9,5 GB a hoston: `MemAvailable` 3,1 GB → 13,4 GB, `Shmem`
  8,6 GB → 96 MB, load average 8,2 → 4,2.

### Megjegyzés (note)

- A javítások a **kanonikus repóban** (`scripts/ais-receiver/`) készültek,
  nem a NAS-on patchelve — a NAS-on futó `nas-receive-ais.sh` a repóból
  származik. A régebbi NAS-oldali példány mentve van:
  `/usr/local/bin/nas-receive-ais.sh.bak-20261204`.
