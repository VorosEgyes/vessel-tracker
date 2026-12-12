# Adatbetöltés: a Pi-től a termékadatbázisba

**Verzió:** 2.0 (2026-12-06 — **a napi CSV-út**; az v1.0 a heti nyers SQLite-lehúzást írta le)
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
  │   (~600 sor)     │  65 KB     │  → ais-data/        │       │  vessel_i18n │
  │                  │            │  → load_state.py    │──────→│  vessel_id…  │
  └──────────────────┘            └─────────────────────┘       └──────────────┘
```

**Két út van:**

| | A napi **CSV**-út | A heti **SQLite**-út |
|---|---|---|
| **mire való** | **a legutolsó pozíció** frissítése (a katalógus) | **a teljes archivum** (a nevek, az ENI/IMO, a hajtípus) |
| **a méret** | **~65 KB** (a `ais_state` exportja) | **~762 MB** (a teljes nyers DB) |
| **a gyakoriság** | **naponta** (a cron 04:17) | hetente |
| **a betöltő** | a `load_state.py` (a CSV-ből) | a `load_measurement.py` (a SQLite-ból) |
| **az idő** | **0,45 másodperc** | ~7 perc |

> **A heti SQLite-út a `position` előzménytáblát töltötte** (1 488 831
> sor) → **a VPS lemezmérete kiadási blokkoló volt** → **a `0036`
> migráció után a `position` tábla megszűnt** → **a napi út csak a
> legutolsó állapotot viszi** → **a heti út a teljes archivumot tartja
> (a `ais-data/`-ban 35 napig)**, és a nevek/azonosítók innen frissülnek.

---

## 1. A fogadás a Pi-n (1. lépcső)

**A szolgáltatás:** `ais-receiver.service` (systemd, a Pi-n).

```
/usr/local/bin/AIS-catcher -d:0 -s 1536K -a 192K -p 7 -o 0 -M TD \
  -D sqlite:/var/lib/ais/ais.db STATION_ID 1 RETENTION 35 \
  NMEA ON POSITION ON STATIC ON STATE ON STATS ON
```

| Elem | Érték | Miért |
|---|---|---|
| `-D sqlite:/var/lib/ais/ais.db` | a helyi nyers adat | a Pi **soha nem ír** a termékadatbázisba |
| `RETENTION 35` | 35 nap | a 30 napos mérés + 5 nap tartalék |
| `STATION_ID 1` | a `bud01` telephely | a `data_source`/`ais_receiver_site` táblákhoz |
| `NMEA ON` | a fizikai 6 bites üzenetek | **ebből olvassa a heti betöltő a neveket** |

**A DB két fontos táblája:**

| Tábla | Tartalom | Ki használja |
|---|---|---|
| `ais_message` | a nyers üzenetek (`mmsi`, `type`, `nmea`, `rxtime`) | **a heti `load_measurement.py`** |
| `ais_state` | **a vevő összesített állapota hajónként** (~600 sor) | **a napi `load_state.py`** |

**Az `ais_state` a kulcs:** a vevő **folyamatosan frissíti** (a
`received_at` percenként) → **már most is előállítja pontos azt, amire
a katalógusnak kell** → **nincs saját kód a Pi-n**.

**Ellenőrzés a Pi-n:**

```bash
systemctl is-active ais-receiver.service     # → active
sudo sqlite3 /var/lib/ais/ais.db \
  "SELECT COUNT(*) FROM ais_state;"            # → ~600
sudo journalctl -u ais-receiver -n 20        # a hibák (a dongle elvesztése stb.)
```

> **A `RTLSDR: lost device` hiba normális jelenség** — a vevő ilyenkor
> újraindul (`Restart=on-failure`) → **a "Scheduled restart job" sor
> normális, nem hiba.**

---

## 2. A lehúzás (2. lépcső)

**A cél:** a hajók legutolsó állapotát a NAS-ra vinni.

**A cron (a `miklos` crontabja a Pi-n):**

```
17 4 * * * DB_FILE=/var/lib/ais/ais.db /usr/local/bin/ais-fetch-state.sh
```

> **A gyakoriság: NAPONTA.** A heti gyakoriság a `position`
> előzménytáblához kellett → **a `0036` utána a napi elég** (a
> katalógusnak a legutolsó pozíció kell).
>
> **A Pi folyamatosan fut** → a boot utáni `ais-pull.service` **nem
> triggerel** → **a cron az egyetlen út**.

**A lehúzás lépései** (`scripts/ais-receiver/ais-fetch-state.sh`):

```
1. sqlite3 -csv -header "$DB_FILE" "SELECT ... FROM ais_state WHERE mmsi IS NOT NULL;"
   → a CSV a fejlecekkel (a fogadó a fejlécekből olvassa az oszlopneveket)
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
| `imo` | **a vevőben SZÁM, nem a valódi IMO** | a 9 jegyű érték az MMSI utolsó 9 számjegye → **a betöltő eldobja** (a `vessel.imo` `char(7)`) |

**Ellenőrzés a Pi-n:**

```bash
systemctl status ais-pull.service --no-pager -n 20
journalctl -u ais-pull.service --no-pager -n 30
```

---

## 3. A fogadás a NAS-on (3. lépcső)

**A fogadó:** `/usr/local/bin/nas-receive-ais.sh` (a NAS hoston, root).

**A hívás:** a Pi a `~/.ssh/ais_pull_key` kulccsal a NAS-on **csak ezt
a scriptet futtathatja** (a `~/.ssh/authorized_keys`-ben):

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

> **A `sudo cat > fájl` NEM működik** → **a shell nyitja meg a
> fájlt** (nem a `sudo`) → **a `tee` a helyes** (a `tee` nyitja meg,
> root jogosultsággal).
>
> **A formátum-ellenőrzés a FÁJLBÓL történik** (a `tee` után) → **a
> standard inputot nem szabad olvasni** → **a `head -c 16` a stdin
> első 16 bájtját elfogyasztaná** → **a `tee` csak a 17. bájttól kapna
> adatot** → **a fejlécek csonkulnának**.

**A célmappa:** `/opt/data/martin/work/ais-data/` (a konténerben) →
a hoston `/volume1/docker/hermes/data/martin/work/ais-data/`.

> **A temp a `/volume1`-en van, NEM a `/tmp`-ben.** A `/tmp` a Synology
> DSM-en **tmpfs (RAM)** → 2026-12-04 reggelén a megtelt tmpfs miatt
> 16 db sérült DB keletkezett.

---

## 4. A betöltés a termékadatbázisba (4. lépcső)

### 4.1 A napi betöltő (a CSV-ből)

**A script:** `scripts/dev/load_state.py` (a repóban).

| Argumentum | Jelentés |
|---|---|
| `--csv PATH` | a hajóállapot CSV; **a default a legutóbbi** a `/opt/data/martin/work/ais-data/`-ban |
| `--source-code CODE` | a mérési adat igazolt, **aktív** `data_source` kódja |

> **A `--source-code` opcionális, de a gyakorlatban kötelező.**
> Enélkül a betöltő figyelmeztetést ír → **az új hajók forrása és
> zászlója ismeretlen marad.** A méréshez: **`own-ais-budapest`**
> (a `data_source` tábla `id=1`, `active=t`).

**A futtatás (a NAS-on):**

```bash
# a napi betöltő (a legutóbbi CSV-t választja, a migrációs jogú kapcsolattal)
/opt/duna/infra/load-state.sh
```

> **A betöltő a KONTENERBEN fut** (a `scripts/dev/load_state.py` a Python
> csomaggal és a `db/ddl/schema-source.md`-vel az API image-ben van) → **a
> NAS-on nincs Python környezet** → **a wrapper (`infra/load-state.sh`) a
> compose `run`-nal indít egy egyszeri konténert**. A CSV **a
> `/opt/data/martin/work/ais-data/` alatt látszik** a konténerben (a
> compose `ro` mountja; a hoston a NAS sajtjainak a mappája, az
> `AIS_DATA_DIR` env-vel felülírható).

> **A `DATABASE_URL` felülírása kötelező.** A compose `env_file`-ből
> jön a `DATABASE_URL`, de a `environment:` szekció **a `duna_public_api`
> szerepkörrel felülírja** → az nem írhatja a `vessel`/`vessel_identifier`
> táblákat. A betöltőnek a **migrációs kapcsolat** kell (a `postgres`
> szerepkör) → ezt a `MIGRATION_DATABASE_URL` adja.

**Az ütemezés (a NAS host cronja):** a `deploy.sh` telepíti a
`/etc/cron.d/duna-ops` bejegyzésbe → **a napi betöltés 05:17-kor fut**
(a Pi 04:17-kor teszi a CSV-t a NAS-ra) → **a `job_run` bejegyzés a
`watchdog` A10 checkét is kiszolgálja** ("24 óra alatt nem futott egyetlen
`job_run` sem") → **a kimaradás a riasztásban jelenik meg**.

**Amit a napi betöltő csinál:**

| Lépés | A `vessel` | Egyeb |
|---|---|---|
| a hajóvéglegesítés | ✅ létrehozza a hajót (a slug a névből, az MMSI a tartalék) | a `vessel_i18n` (a név), a `vessel_identifier` (a MMSI, a hívójel, az ENI, az IMO) |
| a legutolsó pozíció | ✅ a `last_*` mezők | **a frissebb nyer** (a régebbi nem írja felül) |
| a hajótípus | ✅ frissíti, ha korábban ismeretlen volt | a `vessel_type_code` |
| a mezőeredet | — | a `vessel_data_origin`: a CSV statikus AIS-mezői `ais.5.*` néven (név, hívójel, típuskód, `to_bow`/`to_stern`/`to_port`/`to_starboard`, hossz, szélesség, célállomás) — **a frissebb nyer** |
| a hajótest méretei | ✅ a `length_m` / `beam_m` — **csak a még üres oszlopot** (a meglévő értéket nem írja felül) | a `to_bow` + `to_stern`, a `to_port` + `to_starboard` összege (a heti dekóder `length_m`/`beam_m` tulajdonságával azonosan) **+ az eredet-sor is** (a `vessel_data_origin` `length_m` / `beam_m` sora, `ais` eredettel) |

> **A napi betöltő NEM írja:**
> - a `draught`-ot — a vevő `ais_state.draught` egysége a repóban nem
>   igazolt (a heti dekóder a nyers bitekből métert számol);
> - az IMO-t — a vevő `ais_state.imo` mezője nem a valódi IMO (a valódi
>   IMO a heti betöltőből jön).

> **A kanonikus méretoszlopokról:** a heti és a napi betöltő **csak a még
> üres** `vessel.length_m` / `beam_m` oszlopot tölti → **a szerkesztői
> javítás és a CSV import értéke megmarad**. A belvízi 8/200/10 üzenet
> **konvoj**-mérete nem a hajó mérete → **a kanonikus oszlopot nem tölti**
> (a `ais.inland.convoy_length_m` az eredettáblába kerül).
>
> **A KANONIKUS MÉRET EREDETE IS RÖGZÜL (a napi betöltő):** a
> `vessel_data_origin` `length_m` / `beam_m` sora (`ais` eredettel, a saját
> vevő forráskódjával) **az érték mellett keletkezik** → **a hajóadatlap
> „Műszaki adatok" blokkja megmondja, honnan van az érték** (a korábbi „Az
> adat aktuális eredete nincs megadva" helyett). **Minden más írási út
> eredet-sort ír** (a szerkesztő: `editorial`; a claim: `operator_claimed`;
> a CSV import: a saját eredete) → **a mezőnél az eredet-sor hiánya
> egyértelmű jelzés: az értéket egy betöltő töltötte ki** → **ezért a
> betöltő a már kitöltött érték eredetét is felírhatja** (a korábbi
> betöltések után is helyes lesz) → **a szerkesztő döntése viszont megmarad**
> (ha van már eredet-sor a mezőhöz, a betöltő nem nyúl hozzá) → **nincs örök
> konfliktus**.

### 4.2 A heti betöltő (a nyers SQLite-ból)

**A script:** `scripts/dev/load_measurement.py` (a repóban).

**A `0036` migráció után** a `position` előzménytábla nem létezik →
**a pozíciók a `vessel.last_*` mezőire mennek** (a `COPY` staging
táblába → az `UPDATE ... FROM`).

```bash
docker compose -f infra/compose/staging.yml exec \
  -e DATABASE_URL="$MIGRATION_DATABASE_URL" \
  api python scripts/dev/load_measurement.py \
    --db /srv/app/data/ais-latest.db \
    --source-code own-ais-budapest
```

**A heti betöltő pótolja, amit a napi nem tud:**
- **a hajók nevei** (a statikus 5-ös üzenetből, NMEA-dekódolással)
- **az ENI és az IMO** (a valódi IMO a NMEA-ből jön → **a CSV-ből nem**)
- **a hajótípusok** (a `shiptype` → a `vessel_type.code` mapping)
- **a belvízi ENI-k** (a FI 10 üzenetek)

**A heti betöltő is kitölti a kanonikus méretoszlopokat** (a 5-ös, a 19-es
és a 24-es üzenet hajótest-méreteiből) → **a 4.1 pont szabálya azonos**:
**csak a még üres** `length_m` / `beam_m` oszlop töltődik → **a kitöltött
érték eredete is rögzül** (a `vessel_data_origin` sora, `ais` eredettel) →
**a hajóadatlap megmondja, honnan van az érték**.

**A MERÜLÉS A HETI ÚTBÓL JÖN** → **a `draught_max_m` a STATIKUS AIS-merülés**
(a 5-ös üzenet, 0,1 m — a hajó legnagyobb merülése) → **a
`draught_reference` az `RNW`** (a Duna-hajóknál) → **a Balaton-hajóknál
`unknown`** (az `ingest-terv` 9. pont 5: „a `draught` a RNW-re értendő-e?
**igen** — a magyar hajóknál értelmes (a Balatonnál nem)") → **a hajóadatlap
a „Merülés" sorban megmondja, mire vonatkozik az érték**.

> **A REFERENCIA EREDET-SORA IS RÖGZÜL** (a `vessel_data_origin`
> `draught_reference` sora, `ais` eredettel) → **a hajóadatlap a
> „Merülés referencia" soránál is megmondja, honnan van az érték** → **nincs
> hamis „az adat aktuális eredete nincs megadva" állítás**. A betöltő **csak
> az üres referenciát tölti** (`COALESCE`) → **a szerkesztői referencia
> megmarad** (a szerkesztő mindig ír eredet-sort → az eredet-sor a döntés
> jelölője).

> **A NAPI CSV MERÜLÉSE NEM ERE:** a vevő `ais_state.draught` oszlopa
> **vegyes** (a statikus 0,1 m-es és a dinamikus 1 cm-es értékek is benne
> vannak → a mérésben 118 érték 1 tizedes, 33 érték 2 tizedes) → **a
> jelentése nem egyértelmű** (az aktuális merülés a rakománytól függ) →
> **a napi betöltő nem írja a kanonikus `draught_max_m` mezőbe** (a nyers
> AIS-merülés a „Nyers AIS-mérések" blokkban látszik).

> **A MERÜLÉS CSAK A CLASS-A HAJÓKNÁL VAN:** a statikus merülés az 5-ös
> (class A) üzenetben van → **a class B hajók (a 19-es, a 24-es üzenet)
> nem küldenek merülést** → **azoknál a „Merülés" sor üres marad**.

> **A MERÜLÉS SZENTINELLJEI NEM ÉRTÉKEK:** a `Msg 5` merülésmezője 8 bites,
> 0,1 m lépésű → **a `0` és a `255` (25,5 m) a „nem elérhető" jelzés**
> (az ITU-R M.1371) → **a dekóder `None`-t ad mindkettőre** → **a kanonikus
> `draught_max_m` nem töltődik** → **a hajóadatlapon nincs hamis érték**.

### 4.3 A nem-hajó AIS-állomások kizárása

**A vevő a nem hajókat is látja** → ezek **nem kerülnek** a `vessel`
táblába:

| MMSI-prefix | Mi |
|---|---|
| `99` | navigációs lámpa, bója (a mérésben 106 lámpaállomás) |
| `00` | bázisállomás (a parti állomás) |
| `111` | SAR-repülő |
| `970` / `972` / `974` | AIS SART / MOB / EPIRB vészjelző |

> **A `98` NEM szerepel itt:** az a **segédeszköz a szülő hajóhoz**
> (kikötői vontató, pilóta hajója) → **az is hajó**.

### 4.4 Mi a hibajelzés

| Jel | Jelentés |
|---|---|
| `HIBA: a hajóállapot CSV nem létezik: <path>` | a `--csv` rossz útvonal |
| `HIBA: a DATABASE_URL nincs beállítva` | a `-e DATABASE_URL=...` kimaradt |
| `HIBA: a CSV fejléceiből hiányzik: mmsi` | a hibás CSV |
| `HIBA: az ismeretlen vagy inaktív adatforrás: <code>` | a `--source-code` rossz |
| `HIBA: a befolyt CSV fejlece hibas` (a fogadóban) | a hibás CSV a standard inputon |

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

## 5. A tisztítás (5. lépcső)

**A fogadó törli a régi fájlokat** → **nincs külön cron**. A NAS-on a
`ais-data/` mappa 35 napnál régebbi fájlokat nem tartalmaz.

> **A `RETENTION 35` a Pi-n** → a nyers adat 35 napig él a Pi-n → **ha
> a lehúzás egy hétig kimarad, a nyers adat elvész.** Ezért a lehúzás
> sikeressége riasztandó (a NAS-on a fájlok dátumai alapján).

---

## 6. A hibakeresés

### 6.1 A lehúzás nem érkezik meg

| Ellenőrzés | Hol |
|---|---|
| a lehúzás futott-e | a Pi cron naplója (`/var/log/syslog`) |
| a fogadó hibázott-e | a NAS `auth.log`-ja (`command=` korlátozás) |
| érkezett-e fájl | `ls -la /opt/data/martin/work/ais-data/` (a NAS-on) |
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
```

### 6.4 A pozíciók "stale"nek látszanak

**A watchdog ezt írja** (`/var/log/duna-watchdog.log`):

```
HIBA: A pozíciófedettség 100% stale (a határ 20%) (A5)
```

**Ez azt jelenti:** a DB-ben a legfrissebb pozíció régebbi, mint a
threshold. **Két oka lehet:**

1. **a napi betöltés nem futott** → a lehúzott CSV megvan, de nincs a
   DB-ben → **a 4. lépcső hiányzik**;
2. **a vevő leállt** → a Pi-n fut-e az `ais-receiver.service`.

> **A 2026-12-06-i állapot:** a napi út működik (a legfrissebb pozíció
> a Pi aktuális adata) → **a watchdog hibája a `duna` DB-re vonatkozik,
> ahol a migráció még nem futott le.**

---

## 7. A teljes eljárás (a napi rutin)

```bash
# --- a Pi-n: a cron automatikusan (04:17) ---
# az ellenőrzés:
systemctl is-active ais-receiver.service
ls -la ~/.ssh/ais_pull_key

# --- a NAS-on: érkezett-e új CSV ---
ls -lat /opt/data/martin/work/ais-data/ | head -3

# --- a NAS-on: a betöltés ---
cd /opt/duna
sudo cp /volume1/docker/hermes/data/martin/work/ais-data/state-*.csv \
        /srv/app/data/ais-latest-state.csv
docker compose -f infra/compose/staging.yml exec \
  -e DATABASE_URL="$MIGRATION_DATABASE_URL" \
  api python scripts/dev/load_state.py \
    --csv /srv/app/data/ais-latest-state.csv \
    --source-code own-ais-budapest

# --- ellenőrzés ---
docker compose -f infra/compose/staging.yml exec postgres \
  psql -U postgres -d duna -tAc \
  "SELECT count(*), max(last_position_ts) FROM vessel;"
```

---

## 8. A nyitott pontok

| # | Kérdés | Ki | Hol |
|---|---|---|---|
| 1 | **A betöltés legyen automatikus?** (a napi lehúzás után egy cron) | Miklós | a [release-terv](release-terv.md) |
| 2 | **A betöltés írjon a `job_run` táblába?** (a watchdog A10 hibája: 24 óra alatt egyetlen futás sem) | Miklós | a `09` §5.1 |
| 3 | **A heti SQLite-út automatizálása** (a `load_measurement.py` a heti fájlon) | Miklós | a [release-terv](release-terv.md) |
| 4 | **A `position` TTL** | — | **megszűnt** (a `0036` migráció) |

---

## 9. A kapcsolódó fájlok

| A fájl | A szerepe |
|---|---|
| [`scripts/ais-receiver/install_ais_receiver.sh`](../scripts/ais-receiver/install_ais_receiver.sh) | a vevő telepítése a Pi-n |
| [`scripts/ais-receiver/start_measurement.sh`](../scripts/ais-receiver/start_measurement.sh) | a mérési üzemmód + a systemd unitok + a sudoers |
| [`scripts/ais-receiver/ais-fetch-state.sh`](../scripts/ais-receiver/ais-fetch-state.sh) | **a napi lehúzás** (a CSV export + az átvitel) |
| [`scripts/ais-receiver/nas_receive_ais.sh`](../scripts/ais-receiver/nas_receive_ais.sh) | **a fogadó** (a NAS oldalán, a CSV és a SQLite) |
| [`scripts/dev/load_state.py`](../scripts/dev/load_state.py) | **a napi betöltő** (a CSV → a PostgreSQL) |
| [`scripts/dev/load_measurement.py`](../scripts/dev/load_measurement.py) | a heti betöltő (a nyers SQLite → a PostgreSQL) |
| [`scripts/dev/preview.py`](../scripts/dev/preview.py) | a helyi lánc (a betöltővel együtt) |
| [`db/ddl/schema-source.md`](../db/ddl/schema-source.md) | a séma forrásfájlja (**a loader ezt olvassa** a hajótípushoz) |
