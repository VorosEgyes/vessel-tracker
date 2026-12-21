# Az AIS-vevő telepítő-, lehúzó- és fogadószkriptjei

A repóban a budapesti AIS-vevő (`bud01`) telepítéséhez, a napi és a heti lehúzáshoz, a
NAS-oldali fogadáshoz és a mérés elemzéséhez tartozó eszközök vannak.

**A részletes telepítési útmutató: [`PI-TELEPITES.md`](PI-TELEPITES.md)**

## A fájlok

### A Pi-n fut

| A fájl | A szerepe |
|---|---|
| `install_ais_receiver.sh` | a telepítés: az `rtl-sdr` csomag, a DVB-T driver blacklista, az AIS-catcher build (forrásból, ARM64), a systemd unit |
| `start_measurement.sh` | az üzemmód beállítása: a helyi SQLite kimenet, a boot utáni lehúzás, a crontab, a sudoers-szabály |
| `ais-pull-after-boot.sh` | a lehúzás a service indulása után |
| `ais-fetch-state.sh` | a **napi** lehúzás: az `ais_state` tábla CSV-exportja (~0,1 MB) a NAS-ra |
| `ais-fetch-weekly.sh` | a **heti** lehúzás: a teljes SQLite adatbázis a NAS-ra |
| `ais-fetch.cron` | a cron-vonal mintája (a felhasználó crontabjába kerül, nem a `/etc/cron.d`-be) |

### A NAS-on fut

| A fájl | A szerepe |
|---|---|
| `nas_receive_ais.sh` | a fogadó: az első bájtok alapján CSV/SQLite felismerés, `.part` fájlba írás, méret- és fejléc-ellenőrzés, integritás-ellenőrzés, majd átnevezés; elutasítja az üres adatot. **A régi fájlokat nem törli** — a `ais-data/` mappa takarítása külön feladat |

### A mérés elemzése (a Pi-n vagy a NAS-on)

| A fájl | A szerepe |
|---|---|
| `analyze_measurement.py` | a mérési metrikák (üzenetszám, hibás arány, statikus adatok, korridor-lefedettség, belvízi FI 10) |
| `report_signals.sh` | a fogott jelek statisztikája (üzenettípus, csatorna, PPM) |
| `report_range.py` | a vevő valódi helyzete, a korridor és a hajólista |
| `report_vessels.sh` | a hajók, a Duna kilométerjelölései és a FI 10 (ENI) tartalma |
| `inspect_schema.py` | a SQLite séma felismerése |
| `make_type_case.py` | a `shiptype` CASE lista generálása a séma seedjéből (a `--check` a CI-ban fut) |

### A telepítéshez (a Mac-en, egyszer)

| A fájl | A szerepe |
|---|---|
| `make_cloudinit.sh` / `make_cloudinit.py` | a cloud-init fájlok a Pi OS első indításához |
| `install_pi_os.sh` | a Raspberry Pi Imager CLI hívása |
| `fix_ssh_key.sh` | az SSH-kulcs betelepítése a Pi-ra |

> A `report_vessels.sh` `shiptype` CASE listáját a `make_type_case.py` generálja, így a
> magyar hajótípus-nevek mindig a DB-vel egyeznek. A seed változásakor:
> `python3 scripts/ais-receiver/make_type_case.py` a repó gyökeréből, majd a CASE blokk
> cseréje; a `just check-type-case` ellenőrzi az egyezést.

## Az ütemezés

- **Napi 04:17** — `ais-fetch-state.sh`: a hajónkénti összesített állapot CSV-je a
  NAS-ra.
- **Hétfő 04:23** — `ais-fetch-weekly.sh`: a teljes nyers SQLite biztonsági másolata.
- **Boot után** — `ais-pull-after-boot.sh` egyszer, külön service-ből.

A Pi a NAS-ra az `ais_pull_key` kulccsal kapcsolódik; a NAS oldali `authorized_keys`
`command=` korlátozása miatt a kulccsal csak a fogadó futtatható.

## A gyors indítás

```bash
# a Pi-n
sudo bash install_ais_receiver.sh     # a telepítés (a build ~10-15 perc)
sudo bash start_measurement.sh        # az üzemmód beállítása
```

## A döntő pontok

1. **`rtl_test -t`** — látja-e a donglet? (a DVB-T driver letiltása után)
2. **`rtl_test -p`** — a PPM-kalibráció (10 perc)
3. **`rtl_ais -p 161975 -s 162025 -g 20`** — jön-e jel?
4. **a belvízi FI 10** — ezen múlik az ENI, azaz a katalógus

## Ismert hibák

- A `start_measurement.sh` a boot utáni lehúzás saját, beágyazott példányát telepíti,
  amely a napi state scriptet hívja, míg a repóban lévő `ais-pull-after-boot.sh` a
  heti, teljes SQLite lehúzást — a két példány eltér.
- A `nas_receive_ais.sh` integritás-ellenőrzése elmarad, ha a `sqlite3` nincs a
  PATH-on (nem interaktív SSH-ban előfordul), és a fájl ilyenkor is éles névre kerül.
- Az `ais-fetch.cron` csak a heti sort tartalmazza, a napi state sor nélkül, és a
  benne lévő felhasználó-mező miatt a felhasználói crontabba nem illeszthető; a
  telepített crontabot a `start_measurement.sh` írja.
- A `nas_receive_ais.sh` nem törli a régi `ais-*.db` és `state-*.csv` fájlokat, így
  a `ais-data/` mappa korlátlanul nő (a heti ~762 MB-os másolatokkal).
- A `start_measurement.sh` a `miklos` felhasználónevet beégeti (`User=miklos`,
  `MIKLOS_HOME=/home/miklos`), ezért a script csak azzal a felhasználóval telepíthető.
- A `check-pull.sh` nincs ütemezve.

A javítások a [fejlesztési irányok](../../docs/fejlesztesi-iranyok.md) 2.3 pontjában
vannak.
