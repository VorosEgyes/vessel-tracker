# Adatbetöltés: a Pi-től a termékadatbázisba

**Kapcsolódó dokumentumok:** [`ingest-terv.md`](ingest-terv.md) (az adatút terve) ·
[`ais-vevo-terv.md`](ais-vevo-terv.md) (a vevőhálózat) ·
[`pozicio-modell-terv.md`](pozicio-modell-terv.md) (a pozíciómodellek) ·
[`deployment-first-run.md`](deployment-first-run.md) (a telepítés) ·
[`megvalosulas/09-uzemeltetés-es-observability.md`](megvalosulas/09-uzemeltetés-es-observability.md) (a Pi/NAS üzemeltetése) ·
[`../README.md`](../README.md) (a projekt)

> **A dokumentum leírja, hogyan jut el a nyers AIS-adat a PostgreSQL-be.**
> Nem munkanapló: a jelenlegi állapotot a kóddal és a
> [fejlesztési indexszel](megvalosulas/README.md) együtt vizsgáld.

---

## 0. A lánc egy képen

```
  bud01 (Pi)                      NAS (Artemis)                 PostgreSQL
  ┌──────────────────┐            ┌─────────────────────┐       ┌──────────────┐
  │ AIS-catcher      │  napi CSV  │ /usr/local/bin/     │       │  vessel      │
  │  └─ ais_state    │──(SSH)───→ │  nas-receive-ais.sh │       │  last_*      │
  │   (~600 sor)     │  ~0,1 MB   │  → ais-data/        │       │  vessel_i18n │
  │                  │            │  → load_state.py    │──────→│  vessel_id…  │
  └──────────────────┘            └─────────────────────┘       └──────────────┘
        │                                  ▲
        │ heti nyers SQLite (~762 MB)      │
        └──────────────────────────────────┘
```

**Két út van:**

| | A napi **CSV**-út | A heti **SQLite**-út |
|---|---|---|
| **mire való** | **a legutolsó pozíció** frissítése (a katalógus) | **a teljes archivum** (a nevek, az ENI/IMO, a hajtípus) |
| **a méret** | **~0,1 MB** (az `ais_state` exportja) | **~762 MB** (a teljes nyers DB) |
| **a gyakoriság** | **naponta** (a cron 04:17) | hetente (hétfő 04:23) |
| **a betöltő** | a `load_state.py` (a CSV-ből) | a `load_measurement.py` (a SQLite-ból) |
| **az idő** | **másodperc** | ~7 perc |

A pozíció-előzmény nincs a termékadatbázisban: a legutolsó pozíció a
`vessel.last_*` mezőiben él (lásd a [pozíciómodelleket](pozicio-modell-terv.md)).
A heti SQLite-út a teljes archivumot tartja a NAS `ais-data/` mappájában, és a
nevek, az azonosítók és a hajtípusok innen frissülnek.

---

## 1. A fogadás a Pi-n (1. lépcső)

**A szolgáltatás:** `ais-receiver.service` (systemd, a Pi-n, `Type=simple`,
`User=ais`, `Restart=on-failure`).

```
/usr/local/bin/AIS-catcher -d:0 -s 1536K -a 192K -p <ppm> -o 0 -M TD \
  -D sqlite:/var/lib/ais/ais.db STATION_ID 1 RETENTION 35 \
  NMEA ON POSITION ON STATIC ON STATE ON STATS ON
```

| Elem | Érték | Miért |
|---|---|---|
| `-D sqlite:/var/lib/ais/ais.db` | a helyi nyers adat | a Pi **soha nem ír** a termékadatbázisba |
| `RETENTION 35` | 35 nap | a nyers adat megőrzési ideje a Pi-n |
| `STATION_ID 1` | a `bud01` telephely | a `data_source`/`ais_receiver_site` táblákhoz |
| `NMEA ON` | a fizikai 6 bites üzenetek | **ebből olvassa a heti betöltő a neveket** |
| `-M TD` | a vételi időbélyeg és a dekóder-meta | a `signalpower` a DB-be nem kerül (lásd a `PI-TELEPITES.md`) |

**A DB három fontos táblája:**

| Tábla | Tartalom | Ki használja |
|---|---|---|
| `ais_message` | a nyers üzenetek (`mmsi`, `type`, `nmea`, `rxtime`) | **a heti `load_measurement.py`** |
| `ais_state` | **a vevő összesített állapota hajónként** (~600 sor) | **a napi `load_state.py`** |
| `ais_stats_hourly` | a fogadási statisztikák (üzenetszám, ppm) | a mérés elemzése |

**Az `ais_state` a kulcs:** a vevő folyamatosan frissíti (a `received_at`
percenként), tehát előállítja pontosan azt, amire a katalógusnak kell — nincs
saját kód a Pi-n.

**Ellenőrzés a Pi-n:**

```bash
systemctl is-active ais-receiver.service     # → active
sudo sqlite3 /var/lib/ais/ais.db \
  "SELECT COUNT(*) FROM ais_state;"            # → ~600
sudo journalctl -u ais-receiver -n 20        # a hibák (a dongle elvesztése stb.)
```

> **A `RTLSDR: lost device` hiba nem feltétlenül végleges:** a vevő ilyenkor
> újraindul (`Restart=on-failure`). Ha a hiba ismétlődik, az a dongle vagy az
> USB-kapcsolat hibája, nem a konfigurációé.

---

## 2. A lehúzás (2. lépcső)

**A cél:** a hajók legutolsó állapota és a nyers archivum a NAS-ra kerüljön.

**A cron (a telepítő felhasználó saját crontabja a Pi-n):**

```
17 4 * * * DB_FILE=/var/lib/ais/ais.db /usr/local/bin/ais-fetch-state.sh
23 4 * * 1 DB_FILE=/var/lib/ais/ais.db /usr/local/bin/ais-fetch-weekly.sh
```

> **A cron a felhasználó crontabjába kerül, nem a `/etc/cron.d`-be:** a Debian
> cron a `/etc/cron.d` fájljait a `run-parts` szűrővel olvassa, és a nem root
> felhasználóval megadott sor nem fut le.

**A boot utáni lehúzás:** a Pi este ki van kapcsolva, ezért a fix 04:17-es cron
nem a fő út. Az `ais-pull.service` (`Type=oneshot`, `RemainAfterExit=yes`,
`TimeoutStartSec=30min`) a boot után egyszer lefut; a vevő újraindulása nem indít
új lehúzást.

A `start_measurement.sh` a mellette lévő `ais-pull-after-boot.sh` fájlt
telepíti. Boot után ez a napi CSV-t küldi el, nem a heti SQLite-mentést.
Ha a helyi adatbázis nem áll készen vagy az átvitel sikertelen, a
`systemd` hibás futást jelez, és az utolsó siker jelzőfájlja nem frissül.

### 2.1 A napi CSV (`ais-fetch-state.sh`)

```
1. sqlite3 -csv -header "$DB_FILE" "SELECT ... FROM ais_state WHERE mmsi IS NOT NULL;"
   → a CSV a fejlécekkel (a fogadó a fejlécekből olvassa az oszlopneveket)
2. a CSV méretének ellenőrzése (a 64 B alatti üres)
3. ssh -i ~/.ssh/ais_pull_key <NAS_USER>@<NAS_HOST> < <a CSV>
```

**A CSV oszlopai (a vevő `ais_state` táblája):**

| Oszlop | Jelentés | Megjegyzés |
|---|---|---|
| `mmsi` | a hajó azonosítója | **kötelező** |
| `received_at` | a frissesség | **kötelező** (a `last_position_ts`) |
| `first_seen` | mikor láttuk először | |
| `lat`, `lon` | a pozíció (fokban) | a betöltő e7-re szorozza |
| `speed` | a sebesség | **KNOTBAN** → a betöltő m/s-re konvertálja |
| `course`, `heading`, `status` | a mozgás | |
| `shipname`, `callsign`, `shiptype`, `draught`, `destination` | a hajó adatai | |
| `to_bow`, `to_stern`, `to_port`, `to_starboard` | a méretek | |
| `imo` | a vevőben **szám, nem feltétlenül a valódi IMO** | a betöltő **csak a 7 jegyű** értéket fogadja el (a `vessel.imo` `char(7)`) |

### 2.2 A heti nyers SQLite (`ais-fetch-weekly.sh`)

```
1. sudo -n sqlite3 "$DB_FILE" ".backup '$TMP'"   → a konzisztens másolat
2. PRAGMA integrity_check a másolaton           → a sérült másolat nem indul el
3. ssh -i ~/.ssh/ais_pull_key <NAS_USER>@<NAS_HOST> < <a másolat>
```

**Ellenőrzés a Pi-n:**

```bash
systemctl status ais-pull.service --no-pager -n 20
journalctl -u ais-pull.service --no-pager -n 30
tail -5 ~/.ais-pull.log
```

---

## 3. A fogadás a NAS-on (3. lépcső)

**A fogadó:** `/usr/local/bin/nas-receive-ais.sh` (a NAS hoston, root).

**A hívás:** a Pi a `~/.ssh/ais_pull_key` kulccsal a NAS-on **csak ezt a
scriptet futtathatja** (a `~/.ssh/authorized_keys`-ben):

```
command="sudo -n /usr/local/bin/nas-receive-ais.sh",no-agent-forwarding,\
no-port-forwarding,no-pty,no-X11-forwarding ssh-ed25519 AAAA... <a Pi kulcsa>
```

> **nincs sshd shell** → a Pi a NAS-on semmit más nem futtathat.

**A fogadó két formátumot kezel** (a `command=` egy kulcsra marad):

| A formátum | A felismerés | A célfájl |
|---|---|---|
| **a nyers SQLite** | a `SQLite format 3` magic | `ais-data/ais-YYYYMMDD-HHMM.db` |
| **a hajóállapot CSV** | a fejlécek (`mmsi`, `received_at`) | `ais-data/state-YYYYMMDD-HHMM.csv` |

**A lépések:**

```
1. sudo tee "$RAW_TMP" > /dev/null      # a befolyt adat (a root nyitja meg a fájlt)
2. a fájlméret ellenőrzése              # a 64 B alatti üres elutasítva
3. a formátum felismerése              # a FÁJLBÓL (a stdin-t nem szabad olvasni!)
4. a célba mozgatás                     # sudo mv (atomi)
5. a fejlécek ellenőrzése               # csak a CSV-nál
6. az integritás ellenőrzése           # csak a SQLite-nál (PRAGMA integrity_check)
```

> **A `sudo cat > fájl` NEM működik** → **a shell nyitja meg a fájlt** (nem a
> `sudo`) → **a `tee` a helyes** (a `tee` nyitja meg, root jogosultsággal).
>
> **A formátum-ellenőrzés a FÁJLBÓL történik** (a `tee` után) → **a standard
> inputot nem szabad olvasni** → **a `head -c 16` a stdin első 16 bájtját
> elfogyasztaná** → **a `tee` csak a 17. bájttól kapna adatot** → **a fejlécek
> csonkulnának**.

> A NAS-on a `sudo -n sqlite3` szükséges a heti mentés fogadásához. A fogadó
> csak sikeres, `ok` eredményű integritás-ellenőrzés után nevezi át a fájlt.
> A napi CSV fogadásához nem kell `sqlite3`.

**A célmappa:** `/volume1/docker/hermes/data/martin/work/ais-data/` a hoston →
a konténerben `/opt/data/martin/work/ais-data/`.

> **A temp a `/volume1`-en van, NEM a `/tmp`-ben.** A `/tmp` a Synology DSM-en
> **tmpfs (RAM)** → egy megtelt tmpfs a befolyt fájlt félig írva, sérülten hagyja.

---

## 4. A betöltés a termékadatbázisba (4. lépcső)

### 4.1 A napi betöltő (a CSV-ből)

**A script:** `scripts/dev/load_state.py` (a repóban, az API image-ben).

| Argumentum | Jelentés |
|---|---|
| `--csv PATH` | a hajóállapot CSV; **a default a legutóbbi** a `/opt/data/martin/work/ais-data/`-ban |
| `--source-code CODE` | a mérési adat igazolt, **aktív** `data_source` kódja |

> **A `--source-code` opcionális, de a gyakorlatban kötelező.** Enélkül a betöltő
> figyelmeztetést ír → **az új hajók forrása és zászlója ismeretlen marad.** A
> méréshez: **`own-ais-budapest`** (a `data_source` tábla `id=1`, `active=t`).

**A futtatás (a NAS-on):**

```bash
# a napi betöltő (a legutóbbi CSV-t választja, a migrációs jogú kapcsolattal)
DUNA_ENVIRONMENT=staging /opt/duna/infra/load-state.sh
```

> **A betöltő a KONTÉNERBEN fut** (a `scripts/dev/load_state.py` a Python
> csomaggal és a `db/ddl/schema-source.md`-vel az API image-ben van) → **a
> NAS-on nincs Python környezet** → **a wrapper (`infra/load-state.sh`) a
> compose `run --rm --no-deps`-szel indít egy egyszeri konténert**, a **futó API
> konténer image-tagjével**. A CSV a `/opt/data/martin/work/ais-data/` alatt
> látszik a konténerben (a compose `ro` mountja; a hoston az `AIS_DATA_DIR` env
> írható felül).

> **A `DATABASE_URL` felülírása kötelező.** A compose `env_file`-ből jön a
> `DATABASE_URL`, de a `environment:` szekció **a `duna_public_api`
> szerepkörrel felülírja** → az nem írhatja a `vessel`/`vessel_identifier`
> táblákat. A betöltőnek a **migrációs kapcsolat** kell (a `postgres` szerepkör)
> → ezt a `MIGRATION_DATABASE_URL` adja.

**Az ütemezés (a NAS host cronja):** a `deploy.sh` telepíti a
`/etc/cron.d/duna-ops` (staging) / `/etc/cron.d/duna-ops-production`
bejegyzésbe → **a napi betöltés 05:17-kor fut** (a Pi 04:17-kor teszi a CSV-t a
NAS-ra) → **a `job_run` bejegyzés a `watchdog` A10 checkét is kiszolgálja**
(„24 óra alatt nem futott egyetlen `job_run` sem") → **a kimaradás a riasztásban
jelenik meg**.

**Amit a napi betöltő csinál:**

| Lépés | A `vessel` | Egyeb |
|---|---|---|
| a hajóvéglegesítés | ✅ létrehozza a hajót (a slug a névből, az MMSI a tartalék) | a `vessel_i18n` (a magyar név), a `vessel_identifier` (az MMSI, a hívójel, a 7 jegyű IMO) |
| a legutolsó pozíció | ✅ a `last_*` mezők és a `last_geom` | **a frissebb nyer** (a régebbi nem írja felül); **csak érvényes koordinátájú sor frissíti** (a lapos mezők és a `last_geom` együtt), a vétel (`last_ais_received_at`) a pozíciótól függetlenül frissül; a sebesség m/s-re, a koordináta e7-re konvertálva; a 60 m/s feletti sebesség, a `NaN`/`Inf` és a 360°-os `course`/`heading` eldobva |
| a hajótípus | ✅ frissíti, ha korábban ismeretlen volt | a `vessel_type_code` |
| a mezőeredet | — | a `vessel_data_origin`: a CSV statikus AIS-mezői `ais.5.*` néven (név, hívójel, típuskód, `to_bow`/`to_stern`/`to_port`/`to_starboard`, hossz, szélesség, célállomás) — **a frissebb nyer** |
| a hajótest méretei | ✅ a `length_m` / `beam_m` — **csak a még üres oszlopot** (a meglévő értéket nem írja felül) | a `to_bow` + `to_stern`, a `to_port` + `to_starboard` összege **+ az eredet-sor is** (a `vessel_data_origin` `length_m` / `beam_m` sora, `ais` eredettel) |
| a futás naplója | — | a `job_run` bejegyzés: sikeres futás `success` (`rows_in`/`rows_out`), a 0 hajós vagy hibás futás `failed` (`error_text`-tel) — a watchdog A2/A10 ezt figyeli |

> **A hibás számcella nem szakítja meg a betöltést:** a közös `to_float`/`to_int`
> (`apps/api/src/duna/services/loader_common.py`) a `NaN`, `Inf`/`-Inf` és a nem szám
> értéket `None`-ná alakítja (a mező üres marad). A `course`/`heading` felső határa
> nyílt (`< 360`), a `lat`/`lon` zárt (`-90..90`, `-180..180`).

> **A napi betöltő NEM írja:**
> - a `draught`-ot — a vevő `ais_state.draught` egysége a repóban nem igazolt (a
>   heti dekóder a nyers bitekből métert számol);
> - a nem 7 jegyű IMO-t — a vevő `ais_state.imo` mezője nem feltétlenül a valódi
>   IMO (a 9 jegyű érték az MMSI utolsó 9 számjegye), ezért a betöltő eldobja.

> **A kanonikus méretoszlopokról:** a heti és a napi betöltő **csak a még üres**
> `vessel.length_m` / `beam_m` oszlopot tölti → **a szerkesztői javítás és a CSV
> import értéke megmarad**. A belvízi 8/200/10 üzenet **konvoj**-mérete nem a
> hajó mérete → **a kanonikus oszlopot nem tölti** (a
> `ais.inland.convoy_length_m` az eredettáblába kerül). A `numeric` felső határ
> (`length_m` 9999,99; `beam_m` 999,99) feletti érték kimarad, hogy a hibás vevőadat
> ne buktassa el a betöltést.

> **A KANONIKUS MÉRET EREDETE IS RÖGZÜL (a napi betöltő):** a
> `vessel_data_origin` `length_m` / `beam_m` sora (`ais` eredettel, a saját vevő
> forráskódjával) **az érték mellett keletkezik** → **a hajóadatlap „Műszaki
> adatok" blokkja megmondja, honnan van az érték**. **Minden más írási út
> eredet-sort ír** (a szerkesztő: `editorial`; a claim: `operator_claimed`; a CSV
> import: a saját eredete) → **a mezőnél az eredet-sor hiánya egyértelmű jelzés:
> az értéket egy betöltő töltötte ki** → **a betöltő a már kitöltött érték
> eredetét is felírhatja** → **a szerkesztő döntése viszont megmarad** (ha van már
> eredet-sor a mezőhöz, a betöltő nem nyúl hozzá) → **nincs örök konfliktus**.

### 4.2 A heti betöltő (a nyers SQLite-ból)

**A script:** `scripts/dev/load_measurement.py` (a repóban, az API image-ben).

```bash
docker compose -f infra/compose/staging.yml exec \
  -e DATABASE_URL="$MIGRATION_DATABASE_URL" \
  api python scripts/dev/load_measurement.py \
    --db /srv/app/data/ais-latest.db \
    --source-code own-ais-budapest
```

> **A `--db` a KONTÉNEREN BELÜLI útvonal** (a compose `DATA_DIR:/srv/app/data`
> mount célja) → a host-oldali `DATA_DIR` migrációja (pl. a staging adat
> átmozgatása a `/volume1/docker/duna-staging/data` alá, lásd a
> [build- és üzemeltetési terv](uzemeltetes-ujratervezes.md)) után is
> `/srv/app/data/ais-latest.db` marad.

**A heti betöltő pótolja, amit a napi nem tud:**
- **a hajók nevei** (a statikus 5-ös üzenetből, NMEA-dekódolással)
- **az ENI és az IMO** (a valódi IMO a NMEA-ből jön)
- **a hajótípusok** (a `shiptype` → a `vessel_type.code` mapping)
- **a belvízi ENI-k** (a FI 10 üzenetek)

**A heti betöltő is kitölti a kanonikus méretoszlopokat** (az 5-ös, a 19-es és a
24-es üzenet hajótest-méreteiből) → **a 4.1 pont szabálya azonos**: **csak a még
üres** `length_m` / `beam_m` oszlop töltődik → **a kitöltött érték eredete is
rögzül** (a `vessel_data_origin` sora, `ais` eredettel).

**A heti betöltő a legfrissebb pozíciót is írja** (`last_position_ts`, a `last_*`
lapos mezők és a `last_geom`): a `position_stage` staging táblából egyetlen
`UPDATE ... FROM` választja hajónként a legfrissebb sort, a frissebb nyer
feltétellel. A lapos mezők és a `last_geom` ugyanabban a frissítésben mennek; a
`last_geom` típusa PostGIS `geometry` (ekkor `ST_GeomFromText`), illetve PostGIS
nélküli `text` oszlop (ekkor nyers WKT). Ez a pozíciófrissítés és a szanálás a
napi betöltővel közös (`apps/api/src/duna/services/loader_common.py`), így a két
betöltő azonos szabályt követ.

**A MERÜLÉS A HETI ÚTBÓL JÖN** → **a `draught_max_m` a STATIKUS AIS-merülés**
(a 5-ös üzenet, 0,1 m — a hajó legnagyobb merülése) → **a `draught_reference` az
`RNW`** (a Duna-hajóknál) → **a Balaton-hajóknál `unknown`** (az `ingest-terv`
9. pont 5: „a `draught` a RNW-re értendő-e? **igen** — a magyar hajóknál értelmes
(a Balatonnál nem)") → **a hajóadatlap a „Merülés" sorban megmondja, mire
vonatkozik az érték**.

> **A REFERENCIA EREDET-SORA IS RÖGZÜL** (a `vessel_data_origin`
> `draught_reference` sora, `ais` eredettel) → **a hajóadatlap a „Merülés
> referencia" soránál is megmondja, honnan van az érték**. A betöltő **csak az
> üres referenciát tölti** (`COALESCE`) → **a szerkesztői referencia megmarad**.

> **A NAPI CSV MERÜLÉSE NEM ÉRE:** a vevő `ais_state.draught` oszlopa **vegyes**
> (a statikus 0,1 m-es és a dinamikus 1 cm-es értékek is benne vannak) → **a
> jelentése nem egyértelmű** (az aktuális merülés a rakománytól függ) → **a napi
> betöltő nem írja a kanonikus `draught_max_m` mezőbe** (a nyers AIS-merülés a
> „Nyers AIS-mérések" blokkban látszik).

> **A MERÜLÉS CSAK A CLASS-A HAJÓKNÁL VAN:** a statikus merülés az 5-ös (class A)
> üzenetben van → **a class B hajók (a 19-es, a 24-es üzenet) nem küldenek
> merülést** → **azoknál a „Merülés" sor üres marad**.

> **A MERÜLÉS SZENTINELLJEI NEM ÉRTÉKEK:** a `Msg 5` merülésmezője 8 bites,
> 0,1 m lépésű → **a `0` és a `255` (25,5 m) a „nem elérhető" jelzés** (az
> ITU-R M.1371) → **a dekóder `None`-t ad mindkettőre** → **a kanonikus
> `draught_max_m` nem töltődik** → **a hajóadatlapon nincs hamis érték**.

### 4.3 A nem-hajó AIS-állomások és a torz MMSI-k kizárása

**A vevő a nem hajókat is látja** → ezek **nem kerülnek** a `vessel` táblába:

| MMSI-prefix | Mi |
|---|---|
| `99` | navigációs lámpa, bója |
| `00` | bázisállomás (a parti állomás) |
| `111` | SAR-repülő |
| `970` / `972` / `974` | AIS SART / MOB / EPIRB vészjelző |

> **A `98` NEM szerepel itt:** az a **segédeszköz a szülő hajóhoz** (kikötői
> vontató, pilóta hajója) → **az is hajó**.

**Csak a 9 jegyű, kiosztott ITU MID-del kezdődő MMSI lehet hajó:** a
`load_state.py` és a `load_measurement.py` a 9 jegyű tartományon kívüli értéket
(pl. a `00`-val kezdődő bázisállomás számként elvesztett vezető nullája után),
valamint a nem kiosztott MID-del kezdődő MMSI-t (pl. `444`, `658`, `779`, `924`
— az ITU MID-táblában nem szereplő kezdet) kizárja, így a torz nevet sugárzó
készülékek (pl. `JWKGIA FEL/3CEGNE`) nem hoznak létre hajórekordot.

**A torz MMSI-jű állapotsorok:** a vevő `ais_state` táblájában ismert hajók
adatai rossz MMSI alatt is megjelennek (tükörrekordok). A `load_state.py`
`IGNORED_STATE_MMSI` listája ezeket a sorokat kihagyja, hogy a napi betöltő ne
hozzon létre belőlük új hajót (azokra az esetekre, amikor a hibás MMSI valódi
országhoz tartozó MID-del kezdődik); **a lista bővítése kódmódosítás**. A
takarítás után a listát a napi futásokból előkerülő új tükörrekordokkal
bővíteni kell (2026-12-31-én négy új tükörrekord került fel: a `DNKDANY`
a `BOGDÁNY`, a `SZ'DLIGET` a `SZŐDLIGET`, a `PEST-JUFA` a `PEST-BUDA`, a
`243070754` a `GÖNYŰ` MMSI-je alatt; ezeket a production és a staging
adatbázisból töröltük).

**A név/azonosító konzisztencia-ellenőrzés (a napi betöltőben):** az ismeretlen
MMSI-jű sorhoz a betöltő létrehozás előtt megnézi a meglévő hajók nevét
(`vessel_i18n`, ékezet- és kis-nagybetű-független alakon) és aktív hívójel/IMO
azonosítóit (`vessel_identifier`; a `VesselIdentityIndex` a
`apps/api/src/duna/services/loader_common.py`-ban):

- ha a sor hívójele vagy 7 jegyű IMO-ja már egy létező hajóé, a sor **kimarad**
  (nem jön létre új hajó, és nem frissül pozíció és eredet sem a hamis MMSI alatt);
- ha a normalizált név egyezik egy létező hajóéval **és a sornak nincs hívójele**,
  a sor kimarad (a `GÖNYŰ` / `GONYU` is egyezik);
- ha a név egyezik, de a sor hívójele más, még nem használt hívójel, az valódi,
  másik hajó lehet (pl. két `DUNA` vagy `EUROPA`) → a hajó a `slug-mmsi`
  toldalékkal jön létre.

A kihagyott sorokról a futás végén a standard hibán `FIGYELMEZTETÉS` sor jelenik
meg (a kihagyott sorok száma és az első tíz MMSI a névvel és az okkal). A
`IGNORED_STATE_MMSI` lista továbbra is azokra a tükörrekordokra szolgál, amelyek
neve és azonosítója mással nem azonosítható.

### 4.4 Mi a hibajelzés

| Jel | Jelentés |
|---|---|
| `HIBA: a hajóállapot CSV nem létezik: <path>` | a `--csv` rossz útvonal |
| `HIBA: a DATABASE_URL nincs beállítva` | a `-e DATABASE_URL=...` kimaradt |
| `HIBA: a CSV fejléceiből hiányzik: mmsi` | a hibás CSV |
| `HIBA: az ismeretlen vagy inaktív adatforrás: <code>` | a `--source-code` rossz |
| `HIBA: a befolyt CSV fejlece hibas` (a fogadóban) | a hibás CSV a standard inputon |
| `HIBA: a befolyt DB SERULT (integrity_check: ...)` | a Pi oldali `.backup` hibás |
| `FIGYELMEZTETÉS: a sikertelen futas job_run bejegyzese nem irhato` | a hibás futás `job_run` sora sem volt írható (az eredeti kivétel újradobva) |

### 4.5 Az ellenőrzés a betöltés után

```sql
-- a hajók száma és a frissesség
SELECT count(*), count(last_position_ts), max(last_position_ts) FROM vessel;

-- a napi betöltés futott-e (a watchdog A10 checke is ezt figyeli)
SELECT job_name, started_at, status, rows_in, rows_out FROM job_run
 ORDER BY started_at DESC LIMIT 5;

-- a mezőeredet és a kanonikus méretek
SELECT count(*) FROM vessel_data_origin WHERE is_current;
SELECT count(*) FROM vessel WHERE length_m IS NOT NULL;

-- a mozgó hajók (a `moving` szűrő feltétele)
SELECT count(*) FROM vessel
 WHERE last_position_ts > now() - interval '1 day' AND last_sog_mps > 0;

-- a sebesség (m/s-ben!)
SELECT min(last_sog_mps), max(last_sog_mps), avg(last_sog_mps) FROM vessel
 WHERE last_sog_mps IS NOT NULL;

-- a nézet (a hajóadatlap ezt használja)
SELECT count(*), min(ts), max(ts) FROM vessel_last_position WHERE ts IS NOT NULL;
```

---

## 5. A tárolás és a tisztítás (5. lépcső)

**A fogadó takarítja a régi nyers fájlokat.** A NAS `nas_receive_ais.sh`
szkriptje sikeres fogadás után törli a 35 napnál régebbi `ais-*.db` és
`state-*.csv` fájlokat. A célkönyvtárat és a megőrzési időszakot a telepítő
és a NAS környezetfájljai határozzák meg.

> **A `RETENTION 35` a Pi-n** → a nyers adat 35 napig él a Pi-n → **ha a heti
> lehúzás egy hétig kimarad, a nyers adat elvész.** A lehúzás elmaradásának
> riasztására az `infra/watchdog/check-pull.sh` szolgál; a deploy hétfőn 09:00-kor
> ütemezi.

**A fejlesztési irány:** a fogadó egészítse ki a takarítást (a 35 naposnál
régebbi `ais-*.db` és `state-*.csv` törlése), vagy a NAS host cronja végezze —
lásd a [fejlesztési irányok](fejlesztesi-iranyok.md) 2.3 pontját és a
[build- és üzemeltetési terv](uzemeltetes-ujratervezes.md) 1.3/4. pontját.

---

## 6. A hibakeresés

### 6.1 A lehúzás nem érkezik meg

| Ellenőrzés | Hol |
|---|---|
| a lehúzás futott-e | a Pi cron naplója (`/var/log/syslog`) és a `~/.ais-pull.log` |
| a fogadó hibázott-e | a NAS `auth.log`-ja (`command=` korlátozás) |
| érkezett-e fájl | `ls -la /volume1/docker/hermes/data/martin/work/ais-data/` (a NAS-on) |
| a kulcs megvan-e | `ls -la ~/.ssh/ais_pull_key` (a Pi-n) |

### 6.2 A fogadó eldobja a fájlt

| A hibaüzenet | Az ok |
|---|---|
| `a befolyt adat üres vagy túl kicsi` | a lehúzás nem indult el rendesen |
| `a befolyt CSV fejlece hibas` | a hibás CSV (a `mmsi`/`received_at` hiányzik) |
| `a befolyt DB SERULT (integrity_check: ...)` | a Pi oldali `.backup` hibás |

### 6.3 A betöltés nem ír a DB-be

```bash
# a konténerben a betöltő megvan-e
docker compose -f infra/compose/staging.yml exec api \
  ls -la /app/scripts/dev/load_state.py

# a kapcsolat
docker compose -f infra/compose/staging.yml exec api \
  python -c "import os; print(os.environ.get('DATABASE_URL'))"

# a legutóbbi futás naplója
tail -50 /var/log/duna-load-state.log
```

### 6.4 A pozíciók „stale"nek látszanak

**A watchdog ezt írja** (`/var/log/duna-watchdog.log`):

```
HIBA: A pozíciófedettség 100% stale (a határ 20%) (A5)
```

**Ez azt jelenti:** a DB-ben a legfrissebb pozíció régebbi, mint a küszöb. **Két
oka lehet:**

1. **a napi betöltés nem futott** → a lehúzott CSV megvan, de nincs a DB-ben → **a
   4. lépcső hiányzik** (a `job_run` tábla és a `/var/log/duna-load-state.log`
   megmondja);
2. **a vevő leállt** → a Pi-n fut-e az `ais-receiver.service`.

---

## 7. A teljes eljárás (a napi rutin)

```bash
# --- a Pi-n: a cron automatikusan (04:17) ---
# az ellenőrzés:
systemctl is-active ais-receiver.service
ls -la ~/.ssh/ais_pull_key

# --- a NAS-on: érkezett-e új CSV ---
ls -lat /volume1/docker/hermes/data/martin/work/ais-data/ | head -3

# --- a NAS-on: a betöltés (a cron 05:17-kor futtatja) ---
cd /opt/duna
DUNA_ENVIRONMENT=staging ./infra/load-state.sh

# --- a heti nyers betöltés (kézzel, a legutóbbi ais-*.db-ből) ---
sudo cp /volume1/docker/hermes/data/martin/work/ais-data/ais-*.db \
        /srv/app/data/ais-latest.db
docker compose -f infra/compose/staging.yml exec \
  -e DATABASE_URL="$MIGRATION_DATABASE_URL" \
  api python scripts/dev/load_measurement.py \
    --db /srv/app/data/ais-latest.db \
    --source-code own-ais-budapest

# --- ellenőrzés ---
docker compose -f infra/compose/staging.yml exec postgres \
  psql -U postgres -d duna -tAc \
  "SELECT count(*), max(last_position_ts) FROM vessel;"
```

---

## 8. A fejlesztési irányok

A teljes lista a [fejlesztési irányok](fejlesztesi-iranyok.md) dokumentumban van;
az adatbetöltést érintő pontok:

1. **A `ais-data/` takarítása** — a fogadó ma nem töröl, a mappa korlátlanul nő.
2. **A `check-pull.sh` ütemezése** a NAS-on (a heti lehúzás elmaradásának
   riasztása).
3. **A torz MMSI-jű állapotsorok** tartós kezelése: a napi betöltő név/azonosító
   konzisztencia-ellenőrzése elkészült (a 4.3 pont), a többi esetet az
   `IGNORED_STATE_MMSI` lista fedi; hátra a forrásoldali tisztítás (a vevő
   `ais_state` táblája).
4. **A heti betöltés automatizálása** — ma kézzel indul a `load_measurement.py`.
5. **A `start_measurement.sh` beégetett felhasználóneve** (`User=miklos`,
   `MIKLOS_HOME=/home/miklos`).

---

## 9. A kapcsolódó fájlok

| A fájl | A szerepe |
|---|---|
| [`scripts/ais-receiver/install_ais_receiver.sh`](../scripts/ais-receiver/install_ais_receiver.sh) | a vevő telepítése a Pi-n |
| [`scripts/ais-receiver/start_measurement.sh`](../scripts/ais-receiver/start_measurement.sh) | az üzemmód + a systemd unitok + a crontab + a sudoers |
| [`scripts/ais-receiver/ais-fetch-state.sh`](../scripts/ais-receiver/ais-fetch-state.sh) | **a napi lehúzás** (a CSV export + az átvitel) |
| [`scripts/ais-receiver/ais-fetch-weekly.sh`](../scripts/ais-receiver/ais-fetch-weekly.sh) | **a heti lehúzás** (a teljes SQLite másolat + az átvitel) |
| [`scripts/ais-receiver/ais-pull-after-boot.sh`](../scripts/ais-receiver/ais-pull-after-boot.sh) | a boot utáni napi CSV-lehúzás (ezt a fájlt telepíti a `start_measurement.sh`) |
| [`scripts/ais-receiver/nas_receive_ais.sh`](../scripts/ais-receiver/nas_receive_ais.sh) | **a fogadó** (a NAS oldalán, a CSV és a SQLite) |
| [`infra/load-state.sh`](../infra/load-state.sh) | a napi betöltés wrapperje (a konténerben futtatja a betöltőt) |
| [`scripts/dev/load_state.py`](../scripts/dev/load_state.py) | **a napi betöltő** (a CSV → a PostgreSQL) |
| [`scripts/dev/load_measurement.py`](../scripts/dev/load_measurement.py) | a heti betöltő (a nyers SQLite → a PostgreSQL) |
| [`scripts/dev/preview.py`](../scripts/dev/preview.py) | a helyi lánc (a betöltővel együtt) |
| [`db/ddl/schema-source.md`](../db/ddl/schema-source.md) | a séma forrásfájlja (**a loader ezt olvassa** a hajótípushoz) |
