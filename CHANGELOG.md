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
