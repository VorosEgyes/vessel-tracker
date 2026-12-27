# Üzemeltetés és observability

**Kapcsolódó dokumentumok:**
[`../../README.md`](../../README.md) (a projekt) ·
[`../../CHANGELOG.md`](../../CHANGELOG.md) (a változások) ·
[`../../db/ddl/schema-source.md`](../../db/ddl/schema-source.md) (a séma forrásfájlja) ·
[`../ingest-terv.md`](../ingest-terv.md) (az adatút) ·
[`../ais-vevo-terv.md`](../ais-vevo-terv.md) (a vevőhálózat) ·
[`../release-terv.md`](../release-terv.md) (a kiadás) ·
[`../deployment-first-run.md`](../deployment-first-run.md) (a telepítés) ·
[`../adatbetoltes-utmutato.md`](../adatbetoltes-utmutato.md) (a betöltés) ·
[`../fejlesztesi-iranyok.md`](../fejlesztesi-iranyok.md) (a nyitott hibák)

> **A dokumentum a jelenlegi üzemeltetési állapotot írja le.** Ahol egy
> komponens még nincs megvalósítva vagy igazolva, azt a szöveg kimondja; a
> tényleges állapotot a kód, a telepített cron és a naplók adják.

---

## 1. Az üzemeltetési modell

**Egy gép, két környezet.** A staging és a production ugyanazon a NAS-on
(Synology DS920+) fut, két külön compose-projektben (`duna-staging`,
`duna-production`), külön `.env`-vel, portokkal, cron-fájllal és naplókkal. A
deploy a LAN-on lévő gépről indul, mert a GitHub-hosted runner nem éri el a
privát címet.

| | **Staging** | **Production** |
|---|---|---|
| **a compose projekt** | `duna-staging` | `duna-production` |
| **a `.env`** | `/srv/app/.env` | `/srv/app/production.env` |
| **a cron-fájl** | `/etc/cron.d/duna-ops` | `/etc/cron.d/duna-ops-production` |
| **a naplók** | `/var/log/duna-*.log` | `/var/log/duna-production-*.log` |
| **a mentés és az adat** | `/volume1/docker/duna-staging/{backups,data}` | `/volume1/docker/duna-production/{backups,data}` |

> **A staging adat 2026-12-26-án a `/volume1`-re került:** a korábbi `/srv/app/data`
> (940 MB, `ais-latest.db` 937 MB) átmozgatva a `/volume1/docker/duna-staging/data`
> alá, a staging API az új mounttal fut; a `/srv/app/data.old` a megfigyelési idő
> végéig megmarad. A `/srv/app/backups` nem létezik. A részletek a
> [build- és üzemeltetési terv](../uzemeltetes-ujratervezes.md) 3.1 és 4. pontjában.

**A két környezet szerepe:** a **production** a mérvadó adat helye — a javított
adatoknak ott kell lenniük, a production adatai irányadók; a **staging** a
funkciófejlesztés helye, ahol az adatok pontossága nem elsődleges. A stagingen
tesztelt (minden) funkció ezután kerül át a productionbe (a
[kiadási terv](../release-terv.md) 3.6 és 7. pontja).

**Az üzemeltető:** egy ember + a watchdog. A riasztás csatornája a **napló**
(`stderr` → a cron naplója) és a nem nulla kilépési kód; nincs külső
riasztási csatorna.

**A nyers adat útja:** a `bud01` vevő (Pi) → napi CSV és heti nyers SQLite a
NAS-ra → a `load_state.py` (napi) és a `load_measurement.py` (heti) a
PostgreSQL-be. A Pi soha nem ír a termékadatbázisba.

**A cron (a `deploy.sh` telepíti):**

| Mikor | Mi | A napló |
|---|---|---|
| vasárnap 03:17 | `infra/backup.sh` | `/var/log/<prefix>-backup.log` |
| vasárnap 04:47 | `infra/restore-drill.sh` | `/var/log/<prefix>-restore-drill.log` |
| naponta 05:17 | `infra/load-state.sh` | `/var/log/<prefix>-load-state.log` |
| óránként :23 | `infra/watchdog/watchdog.sh` | `/var/log/<prefix>-watchdog.log` |
| vasárnap 06:07 | `infra/prune-images.sh --apply` (a közös `/etc/cron.d/duna-prune`-ból) | `/var/log/duna-prune.log` |

A `check-pull.sh` **nincs ütemezve**. A cron-feladatok megosztott (`flock -s`)
zárat tartanak a `/tmp/duna-deploy.lock` fájlon, a deploy (`flock -x`) alatt nem
futnak.

**A host-szintű image-retenció** (`infra/prune-images.sh`, a közös
`/etc/cron.d/duna-prune` fájlból, vasárnap 06:07, `--apply` kapcsolóval; a
`deploy.sh` telepíti mindkét környezet deployjánál): a vessel-tracker image-ek
közül a futó konténerek image-ei, környezetenként a legutóbbi 3 SHA tag és a
postgres legutóbbi 1 tagja marad meg; utána `docker image prune -f` (csak a
dangling image-ek) és `docker builder prune -f --filter until=168h`. A
`docker image prune -a` tilos (a NAS-on más appok image-ei is futnak). A script
`--apply` nélkül dry-run (a törlés nélküli lista); az első kézi `--apply`
2026-12-26-án lefutott: 12 tag és 15 dangling image törölve, 10 tag (3 api, 1
postgres, 6 web) és 0 dangling maradt. A cron a 2026-12-26-i staging deployjal
települt (`/etc/cron.d/duna-prune`); az első ütemezett futás 2026-12-27 06:07. A
GHCR-en 2026-12-26-án a takarítás megtörtént: 405 tagból 12 maradt (api 6,
postgres 6 SHA tag, web 0 tag), a `latest` / `staging-latest` / `production-latest`
tagek törölve; a web csomagban 1 verzió nem törölhető (több mint 5000 letöltés). A
részletek a [build- és üzemeltetési terv](../uzemeltetes-ujratervezes.md) 3.2
pontjában.

**A staging automatikus deploy** a `/etc/cron.d/duna-auto` fájlból fut
(`infra/auto-deploy-staging.sh`, öt percenként, `hermesadmin`): az `origin/main`
SHA-ját akkor deployolja, ha a `vessel-tracker-api:<sha>` manifest már a GHCR-ben
van; a deploy a `deploy-staging.sh`-t futtatja, hiba esetén az
`infra/rollback-nas.sh` visszaállítja az előző image-eket (és a `deploy.sh` állapotfájlja
alapján a korábbi séma-revízióra downgradel), és a hibás SHA-t a
`main` következő változásáig nem próbálja újra. A productiont nem érinti. Az éles
futások 2026-12-26-án: 11:30–11:52 (`f35194e` → `35cad6a`), 12:00–12:12 (`35cad6a` →
`cff7967`), 13:30–13:38 (`cff7967` → `2e2e970`), 14:50–14:57 (`2e2e970` → `ba8807b`),
18:05–18:20 (`886f305` → `1c4cf8e`) és 18:25–18:49 (`1c4cf8e` → `5056544`); a staging
a `5056544`-et futtatja (API 286 MB, web 78,6 MB). A `release.sh staging` próbája
12:27–12:35 között, a `release.sh production` a `f35194e`-re (14:26–14:35), a
`ba8807b`-re (17:45–17:56) és a `1c4cf8e`-re (20:50–21:03) sikeresen lefutott; a
production a `1c4cf8e`-t futtatja, a `release/nas-production` ág a `1c4cf8e`-n van (a
`main` csúcsa a `5056544`). A `deploy-production.yml` a `--ref release/nas-production`-sel
indítandó (a `--ref main` a `production` environment branch policy miatt elbukik); a
gate jóváhagyása a `production` environment revieweré (a workflow a deployt a LAN
elérhetetlensége miatt figyelmeztetéssel kihagyja). A kézi kiadás a Macről: `just
release-staging` / `just release-production <sha>` (`infra/release.sh`).

---

## 2. A mentés és a visszaállítás

### 2.1 A mentés (`infra/backup.sh`)

| A szempont | A megoldás |
|---|---|
| **A teljes mentés** | hetente `pg_basebackup` (tar + gzip, `--wal-method=stream`) |
| **A séma külön** | `pg_dump --schema-only --no-owner --no-privileges` |
| **A mentés integritása** | `pg_verifybackup` a konténerben a `backup_manifest` ellen (a tar kicsomagolva) |
| **A WAL-archívum** | `archive_mode = on` + az `archive_command` a tárolóba (`archive_timeout = 900`) |
| **A PITR-ablak** | a WAL-szegmensek 14 napig élnek |
| **A takarítás** | a 28 naposnál régebbi `full-*` és `schema-*.sql` törlődik (a helyi és az offsite köteten is) |
| **Az offsite másolat** | `DUNA_OFFSITE_DIR` alá, a mentés után (a NAS-on `/volumeUSB1/usbshare/duna-offsite`, külön USB kötet) |

**A mentés a DB image saját kliensével, a `postgres` konténerben fut** (a NAS
DSM kliensével a `pg_basebackup` „incompatible server version" hibával elbukott),
a unix socketen csatlakozik, majd a `compose cp` a hostra másolja.

**A kimenet:** `full-<STAMP>/base.tar.gz`, `full-<STAMP>/pg_wal.tar.gz`,
`full-<STAMP>/backup_manifest` és `schema-<STAMP>.sql`.

**A védelmek:**
- a `pg_basebackup` után a konténerben a `pg_verifybackup` ellenőrzi a
  `backup_manifest`-et és a WAL-t (a `base.tar.gz`-t és a `pg_wal.tar.gz`-t
  ideiglenes könyvtárba csomagolja ki, majd törli); hiba esetén a mentés nem
  kerül a hostra;
- a `trap` a kilépéskor törli a részleges `full-<STAMP>` könyvtárat, hogy egy
  félig kész mentés ne nézzen érvényesnek;
- a kötelező fájlok meglétét a script ellenőrzi (`base.tar.gz`, `pg_wal.tar.gz`,
  `backup_manifest`);
- a séma-mentés vagy az offsite másolat hibája nem törölheti a valid helyi teljes
  mentést (az offsite hiba nem nulla kilépési kóddal jelzett).

### 2.2 A visszaállítási próba (`infra/restore-drill.sh`)

A heti próba a legfrissebb **teljes** mentést (`full-<STAMP>`, a három kötelező
fájllal) egy **eldobható** `postgres` konténerbe tölti (`--rm`, a futó postgres
konténer image-ével, a mentés fájljainak olvasható másolata a munkakönyvtárban, csak
olvashatóan csatolva). A konténerbeli
`infra/restore-drill-inner.sh`:
1. kicsomagolja a `base.tar.gz`-t és a `pg_wal.tar.gz`-t egy ideiglenes
   adatkönyvtárba;
2. `pg_verifybackup`-ot futtat a `backup_manifest` ellen;
3. a szervert a visszaállított adatkönyvtárból, csak a saját unix socketjén
   indítja (a konténer nem publikál portot);
4. ellenőrzi az alapvető táblákat (`vessel`, `vessel_i18n`, `vessel_identifier`,
   `alembic_version`, `job_run`, `data_source`, `ais_receiver_site`), az
   `alembic_version` nem üres voltát, a referencia-seedet (`language` ≥ 3,
   `vessel_type` ≥ 1) és a `vessel_last_position` nézetet;
5. a szervert leállítja és a konténer megszűnik; a munkakönyvtár a `trap`-ben
   törlődik.

**Az eredmény a környezet saját `job_run` táblájába kerül** (`job_name =
'restore-drill'`, `started_at`, `ended_at`, `status = 'success' | 'failed'`,
`error_text`), a `postgres` konténer `psql`-jével. Hiba esetén a script nem
nulla kóddal lép ki (a napló a cron logja). A cron vasárnap 04:47-kor fut, a
03:17-es mentés után. A production/staging adatbázisát a próba nem érinti.

A watchdog **A9** a 8 napon belüli sikertelen (`status <> 'success'`) próbára
és a 8 napon belüli sikeres próba hiányára is riaszt — a riasztás akkor sem
marad el, ha a próba egyáltalán nem futott le.

### 2.3 A visszaállítás katasztrófája esetén

```
1. a compose leállítása
2. a legutóbbi teljes mentés visszatöltése
3. a WAL-visszajátszás a PITR-pontig:
   restore_command = 'cp <BACKUP_DIR>/wal/%f %p'
4. a 'SELECT pg_wal_replay_resume()'
5. a migráció (az app verziója a DB-verzióval együtt)
6. a smoke teszt
```

> **A PITR nincs igazolva:** a 2.2 próba a teljes mentés visszaállítását
> igazolja, a WAL-visszajátszást (a PITR-t) nem; a PITR lánc éles próbája még
> hátra van.

### 2.4 RPO/RTO és offsite másolat

| A mutató | Az érték | Az alap |
|---|---|---|
| **RPO (AIS-adat)** | ≤ 24 óra | a napi CSV-betöltés; a nyers adat a Pi-n 35 napig megőrződik, a heti SQLite másolat a NAS `ais-data/` mappájában |
| **RPO (szerkesztői/adatbázis)** | ≤ 7 nap a heti teljes mentéssel; a cél ≤ 15 perc a 14 napos WAL-archívummal (`archive_timeout = 900`) | a heti `full-*` mentés visszaállítható; a WAL-visszajátszás (PITR) a 2.3 lánc szerint, még nincs igazolva |
| **RTO** | ~30 perc (a szolgáltatás leállítása, a teljes mentés visszaállítása, a WAL-visszajátszás, a migráció és a smoke teszt) | a heti drill a `job_run` `started_at`/`ended_at` mezőjéből méri a visszaállítás és az ellenőrzés idejét; a valós helyreállítás ideje ezzel egy nagyságrendben van |

**Az offsite másolat:** a `backup.sh` a sikeres mentés után a `DUNA_OFFSITE_DIR`
alá (`<környezet>/full-<STAMP>` és `schema-<STAMP>.sql`) másolja a mentést,
ugyanazzal a 28 napos retencióval; ha a cél nem érhető el, a helyi mentés
megvan, de a script nem nulla kóddal lép ki. A NAS-on a
`DUNA_OFFSITE_DIR=/volumeUSB1/usbshare/duna-offsite` (külön fizikai USB kötet).
Ez a lemezkiesés ellen véd, de nem távoli telephely: a második telephelyi másolat
és a mentés titkosítása üzemeltetői döntés (a jelenlegi mentés titkosítatlan).

---

## 3. A monitorozás

### 3.1 A watchdog ellenőrzései

A `infra/watchdog/watchdog.py` az **API konténerben** fut (a host cronja a
`watchdog.sh`-val indítja, `docker compose exec -T api python
infra/watchdog/watchdog.py`). A DB-kapcsolata külön, csak-olvasó: a
`WATCHDOG_DATABASE_URL` egy `INHERIT` LOGIN szerep, a `vt_watchdog_reader` NOLOGIN
szerep tagja (`job_run`, `data_quality_event`, `ais_receiver_site`,
`vessel_last_position` SELECT); a `create-login-roles.sh` a `GRANT ... WITH INHERIT
TRUE/FALSE`-szal a tagsági `inherit_option`-t is beállítja (PostgreSQL 16+; a
puszta `GRANT` utáni `ALTER ROLE ... INHERIT` a meglévő tagságot nem írja át); a
superuser `MIGRATION_DATABASE_URL` nincs az API konténerben (a 6. pont). Ha a `WATCHDOG_DATABASE_URL` nincs beállítva, a script visszaesik a
`MIGRATION_DATABASE_URL`-re, majd a `DATABASE_URL`-re. A következő
ellenőrzéseket végezheti:

| # | Az ellenőrzés | A lekérdezés | A határ |
|---|---|---|---|
| **A2** | a feldolgozás hibás | `job_run` `status IN ('failed','partial')` az elmúlt 24 órában | > 0 |
| **A3** | a vevő nem adott heartbeatot | `ais_receiver_site` `status = 'active'` és (`last_seen_at IS NULL` vagy régebbi, mint a `STALE_RECEIVER_INTERVAL`) | > 0 |
| **A4** | a nyitott `critical` esemény | `data_quality_event` `severity = 'critical'` és `resolved_at IS NULL` | > 0 |
| **A5** | a pozíciófrissítés elmaradt | `vessel_last_position`: a legfrissebb pozíció | régebbi, mint a `STALE_POSITION_INTERVAL` (alapból 1 nap) |
| **A6** | egy reláció nagyobb 5 GB-nál | `pg_class` + `pg_total_relation_size` | > 0 |
| **A7** | a lekérdezési latencia | `pg_stat_statements` `mean_exec_time > 100` és `calls > 10` | > 0 |
| **A8** | a lemez megtelt | `os.statvfs` a DB könyvtárára | > 85% |
| **A9** | a visszaállítási próba sikertelen vagy hiányzik | `job_run` `job_name = 'restore-drill'`, 8 napon belül: `status <> 'success'` > 0 **vagy** sikeres sor nincs | sikertelen > 0 vagy sikeres = 0 |
| **A10** | a `job_run` 24 óra alatt nem futott | `job_run` `started_at > now() - interval '24 hours'` | = 0 |

**Az A3 be van állítva** (`STALE_RECEIVER_INTERVAL=30 hours` a NAS
`.env`-jeiben): az `ais_receiver_site.last_seen_at` mezőt a napi betöltő
(`scripts/dev/load_state.py`) írja a betöltött CSV legfrissebb `received_at`-jéből
a forráshoz tartozó aktív telephelyre (`bud01`, a `20261229_0051` migráció óta);
ha a Pi kiesik és a CSV elavul, a mező nem frissül és az A3 riaszt. A watchdog
addig nem futtatja az A3-at, amíg a `STALE_RECEIVER_INTERVAL` üres.

**Az A1 (a heti lehúzás elmaradt) nem a watchdog része:** a
`infra/watchdog/check-pull.sh` a NAS-on ellenőrizné a legutóbbi `ais-*.db`
korát (a határ 7 nap), de **nincs ütemezve**.

### 3.2 A vevő oldali metrikák (a Pi-n)

| A metrika | A forrás | A határ |
|---|---|---|
| **a vevő él-e** | az `ais_stats_hourly` (`msg`, `vessels`) | **az üres óra = a vevő leállt** |
| **a PPM** | az `ais_stats_hourly.ppm` | a **\|ppm\| > 8** → a kristály driftelt (a kalibráció elcsúszott) |
| **a jelerősség** | az `ais_stats_hourly.level_min`/`level_max` | **a v0.71-ben 0** → ez a metrika nem használható |
| **az üzenetszám** | az `ais_stats_hourly.msg` | **a napi 0 üzenet** → a vevő leállt |
| **a heti lehúzás** | a NAS `ais-data/` fájlok dátuma | nincs fájl, vagy a legutóbbi legalább 7 napos |

> **A jelerősség a DB-ben 0:** az AIS-catcher v0.71 a `TAG.level` értéket a
> JSON-stream útvonalon nem adja át a `DatabaseOutput`-nak. A jelerősség helyett
> a lefedettség és a `msg/hajó` arány a döntő — lásd az
> [`ais-vevo-terv.md`](../ais-vevo-terv.md) 5. fejezetét.

### 3.3 Az alkalmazás oldali metrikák

- a **p95** a mérőszám (nem az átlag);
- a `pg_stat_statements` a lekérdezésekhez (a `mean_exec_time` a watchdog A7
  határa);
- a kérésszintű időzítés a `apps/api/src/duna/middleware.py`-ban történik: a
  `duration_ms` és a `request_id` a strukturált naplóba kerül, és a
  `X-Request-ID` fejléc visszaadódik.

**A `pg_stat_statements` extension** a custom postgres image-ben van; ha az
extension nem létezik a DB-ben, a watchdog A7 ága figyelmeztet, de ez nem hiba.

---

## 4. A riasztás

### 4.1 A csatorna

**A csatorna a napló.** A watchdog a `stderr`-re ír (a cron naplója), és a
kilépési kód is látszik. Nincs Telegram, nincs `httpx`, nincs külső hívás,
nincs titokigény.

**A watchdog egy kis, önálló script** — nem az alkalmazás része (az alkalmazás
hibája ne riasztás-ügyelet legyen).

### 4.2 A riasztások listája

| # | A riasztás | A határ | A sürgősség | A kód |
|---|---|---|---|---|
| A1 | a heti lehúzás elmaradt | nincs fájl, vagy a legutóbbi legalább 7 napos | **kritikus** | `check-pull.sh` (**nincs ütemezve**) |
| A2 | a feldolgozás hibás | `job_run.status` = `failed`/`partial` | kritikus | `check()` — a `job_run` |
| A3 | a vevő nem ad heartbeatot | `STALE_RECEIVER_INTERVAL` (a NAS-on 30 óra; üres: kikapcsolva) | kritikus | `check()` — az `ais_receiver_site` (a `load_state` írja a `last_seen_at`-et) |
| A4 | a nyitott `critical` esemény | > 0 | magas | `check()` — a `data_quality_event` |
| A5 | a pozíciófrissítés elmaradt | a legfrissebb pozíció is régebbi a beállított határnál | magas | `check()` — a `vessel_last_position` |
| A6 | egy reláció > 5 GB | — | közepes | `check()` — a `pg_class` |
| A7 | a `pg_stat_statements` latencia | a `mean_exec_time` > 100 ms | közepes | `check()` — a `pg_stat_statements` |
| A8 | a lemez megtelt | > 85% | közepes | `check()` — a `disk_usage_percent()` |
| A9 | a visszaállítási próba sikertelen vagy 8 napja nem volt sikeres | a `job_run` `restore-drill` ≠ `success` vagy nincs sikeres sor | kritikus | `check()` — a `job_run` (a heti próba a `restore-drill.sh`) |
| A10 | a `job_run` 24 óra alatt nem futott | — | magas | `check()` — a `job_run` |

**A napi betöltés a `job_run` táblába ír** (`load_state.py`), ezért az A10 a
betöltés kimaradását is jelzi. A heti `load_measurement.py` kézzel indul, így az
A10 önmagában nem bizonyítja a heti betöltés megtörténtét.

### 4.3 A lehúzás ellenőrzése a NAS-on

```bash
bash infra/watchdog/check-pull.sh
```

> **A `command=` korlátozás miatt** a Pi a NAS-on **csak** a lehúzást
> futtathatja → **az ellenőrzés a NAS-on a `hermesadmin` userrel fut**.
> **A script jelenleg nincs a crontabban.**

---

## 5. A naplózás

### 5.1 A strukturált formátum

- a `request_id` a `X-Request-ID` headerrel;
- az `5xx` hibák **fix szöveggel** a kliensnek, **a részlet a naplóba**;
- a `logger.exception` a teljes kivételt rögzíti (a stack trace).

**A formátum: JSON a sorban.**

```json
{"ts": "<ISO-8601 UTC>", "level": "info", "event": "request",
 "path": "/api/v1/vessels", "status": 200, "duration_ms": 34.2,
 "request_id": "a1b2c3d4"}
```

### 5.2 A szintek és a retenció

| A szint | Mi kerül bele | A retenció |
|---|---|---|
| `DEBUG` | a query-k, a dekódolás részletei | **a developmentben** (a productionben nincs) |
| `INFO` | a kérések, a job-ok, a partíció-létrehozás | **30 nap** (a `docker logs` / a cron naplói) |
| `WARNING` | a degradált működés (a lassú query, a retry) | 30 nap |
| `ERROR` | a kezelt hibák (a `data_quality_event`-tel párhuzamosan) | 30 nap |
| `CRITICAL` | a kezeletlen hibák | 30 nap |

**A naplófájlok:** `/var/log/duna-{backup,load-state,watchdog}.log` (staging)
és `/var/log/duna-production-*.log` (production). A rotáció és a retenció
üzemeltetői feladat.

### 5.3 A Pi oldali napló

```bash
journalctl -u ais-receiver -f --since "1 hour ago"
journalctl -u ais-pull.service --no-pager -n 30
tail -5 ~/.ais-pull.log
```

> **A `-o 0` (quiet) miatt a vevő nem írja ki minden üzenetet** — a nyers NMEA a
> DB-ben van → **a napló tiszta, és a `journalctl` nem nő a hónapok során**.

---

## 6. A vevőhálózat üzemeltetése

### 6.1 A Pi oldal

| A feladat | A gyakoriság |
|---|---|
| az SD-kártya cseréje (a wear) | **évente** |
| a `rtl_test -p` újrakalibráció (a PPM driftel) | **félévente** |
| az antenna ellenőrzése | évente |
| a Wi-Fi jelszó rotációja | évente |
| a `~/.ais-pull` mappa takarítása | a heti lehúzás után |

### 6.2 A NAS oldal

| A feladat | A gyakoriság |
|---|---|
| **az `ais-data/` fájlok törlése** (a heti ~762 MB-os másolatok) | **hetente** — a fogadó nem töröl, a takarítás kézi |
| **a vessel-tracker image-ek retenciója** (`infra/prune-images.sh --apply`) | hetente (vasárnap 06:07, `/etc/cron.d/duna-prune`) |
| a fogadó script (`/usr/local/bin/nas-receive-ais.sh`) ellenőrzése | a Pi cseréjénél |
| a `command=` kulcs rotációja | évente |

### 6.3 Az új site hozzáadása (a 3 site bővítésekor)

```
1. a repóból: az install_pi_os.sh + a make_cloudinit.sh (a site
   paramétereivel: a hostname, a Wi-Fi, a station_id)
2. a Pi-n: az install_ais_receiver.sh + a start_measurement.sh
3. a NAS-on: a Pi kulcsának hozzáadása (a command= korlátozással)
4. a központi DB-ben: az ais_receiver_site sor (a site_id, a
   station_id, a kód, a név, a lat/lon)
5. a docs/ais-vevo-terv.md frissítése a site adataival
```

> **A `station_id` a lánc kulcsa**: a `ais_message.station_id` → az
> `ais_receiver_site` → **a vevő azonosítható**. A `last_seen_at` mezőt a napi
> betöltő írja a forráshoz tartozó aktív telephelyre; az új site-nál a
> `data_source` és az `ais_receiver_site` sor felvétele szükséges (a `bud01`
> mintája szerint, a `20261229_0051` migrációban).

---

## 7. A skálázás és a korlátok

### 7.1 A nagy táblák

**A `position` előzménytábla nem létezik:** a legutolsó pozíció a `vessel.last_*`
mezőiben él, a `vessel_last_position` nézet ebből olvas. A termékadatbázis
legnagyobb táblái így:

| A tábla | A megőrzés | A becsült méret |
|---|---|---|
| `ais_message_raw` | **14 nap** (heti `pg_cron` törlés) | a nyers AIS-üzenetek — **a betöltés ma nem ír bele** |
| `water_level` | **90 nap** | a vízállás-mérések |
| `vessel`, `vessel_i18n`, `vessel_identifier`, `vessel_data_origin` | nincs törlés | a katalógus (néhány ezer sor) |

> **Az `ais_message_raw` írása nincs bekötve:** a partíciós tábla és a
> 14 napos `pg_cron` törlés a sémában megvan, de író modul nincs (a P2 holt
> kód törlésekor a `partitions.py`, a `raw_store.py` és a `dedup.py` is
> megszűnt) — a betöltők nem írnak bele, a részletek az
> [`ingest-terv.md`](../ingest-terv.md)-ben. A 14 napos megőrzési job így egy
> üres táblán fut.

### 7.2 A lemezigény

| A tétel | A becsült méret |
|---|---|
| az élő DB | a katalógus + a `job_run` + az `audit_log` (néhány száz MB) |
| **a heti mentés** (`pg_basebackup`, tömörítve) | a DB méretével arányos |
| **a WAL-archívum** (a PITR-hez, 14 nap) | a DB méretével arányos |
| **a NAS `ais-data/`** | 7,7 GB a NAS-on (2026-12-26: 7 db `ais-*.db`, 21 db `state-*.csv`); a heti ~762 MB-os nyers másolatok — **nincs takarítás** |
| **a `restore_test` DB** (a drill, ha bevezetjük) | a teljes mentés mérete → **a staging lemezén** |

**A skálázási trigger:** a heti mentés idejére **duplán kell hely** (a DB + a
mentés + a WAL-archívum együtt).

### 7.3 A mikor kell skálázni

| A jel | A küszöb | A lépés |
|---|---|---|
| a `p95` a katalógusoldalon | > 800 ms | a `pool_size` növelése **vagy** a read-replica |
| a `pool_size` kimerül | a `pool_timeout` | a `pgbouncer` |
| a lemez | > 85% | a tárhely bővítése |
| **a heti mentés idejére van hely** | a DB + a mentés + a WAL-archívum együtt | a tárhely bővítése **vagy** a mentés idejének áthelyezése |
| a NAS `ais-data/` | a heti másolatok felhalmozódnak | a takarítás bevezetése (a fogadóban vagy cronban) |
| az `ais_message_raw` bekapcsolása után | a 14 napos ablak mérete | a partíció-stratégia felülvizsgálata |

### 7.4 A vevőhálózat kapacitása

A `bud01` mérése alapján egy site ~37 000 üzenetet fogad óránként, és a heti
nyers SQLite ~762 MB. **Három site (F1) esetén** a heti lehúzás ~1,8 GB, az éves
NAS-igény takarítás nélkül ~90 GB. A heti feldolgozás site-onként szekvenciálisan
indítandó, nem egyszerre.

---

## 8. Az incidenskezelés

### 8.1 A gyakori forgatókönyvek

| # | A forgatókönyv | A tünet | A teendő | A helyreállás |
|---|---|---|---|---|
| **I1** | **a vevő leállt** (a Pi áram/SD/Wi-Fi) | az `ais_stats_hourly` üres órái, a heti lehúzás régebbi fájllal, a napi CSV elmarad | a Pi újraindítása, a Wi-Fi/SD ellenőrzése | **a nyers adat a leállás pillanatáig megvan** → nincs adatvesztés, csak késés |
| **I2** | **a feldolgozás megállt** (a `job_run` `failed`) | a `vessel.last_position_ts` nem frissül, a watchdog A2/A10 riaszt | a `job_run.error_text` megnézése, a betöltő újrafuttatása | **a betöltés idempotens** (a frissebb megfigyelés nyer) → **újrafuttatható** |
| **I3** | **a DB megsérült** | a `psql` nem csatlakozik | a 2.3 visszaállítás szerint | **a PITR** a 14 napos ablakban (**nem igazolt**) |

### 8.2 A „visszaállítás semleges állapotból" forgatókönyv

**A legrosszabb eset: a DB és a nyers adat is elveszett.**

```
1. a legutóbbi teljes mentés visszatöltése (a 2.3)
2. a WAL-visszajátszás a PITR-pontig
3. a migráció
4. a NAS-on lévő nyers fájlok újrafeldolgozása (a betöltés idempotens)
5. a smoke teszt
```

> **A 4. lépés a dedup miatt lehetséges** — a feldolgozás újrafuttatható a nyers
> fájlokból. **Ez a teljes adatvesztés elleni védelem**, feltéve, hogy a
> `ais-data/` archívum megvan (a takarítás hiánya itt előny).

### 8.3 Az incidensnapló

**Minden incidens** a `job_run`-ba (a `job_name = 'incident'` sor) → **a
`status`**, az `error_text` és a `started_at`/`ended_at`. A havi összesítés a
10. fejezet metrikáinak része.

---

## 9. A nyitott kérdések és a fejlesztési irányok

A teljes lista a [fejlesztési irányok](../fejlesztesi-iranyok.md)
dokumentumban van; az üzemeltetést érintő pontok:

| # | Kérdés | A jelenlegi állapot |
|---|---|---|
| 1 | **A visszaállítási próba** | javítva: a heti `restore-drill.sh` eldobható konténerbe tölti a legfrissebb teljes mentést (`pg_verifybackup` + séma- és sor-ellenőrzés) és a `job_run`-ba írja (2.2) |
| 2 | **A vevő heartbeatja** | javítva: a `20261229_0051` migráció `bud01` sora és a `load_state` frissíti a `last_seen_at`-et; a `STALE_RECEIVER_INTERVAL` 30 óra (A3) |
| 3 | **A heti lehúzás riasztása** | a `check-pull.sh` nincs ütemezve (A1) |
| 4 | **A mentés integritása** | javítva: a `backup.sh` a konténerben `pg_verifybackup`-val ellenőriz; a heti drill a visszaállítást is igazolja |
| 5 | **A `pg_cron` `drop-position-partitions` job** | javítva: a `0047` migráció törli (a `0036` után egy már eldobott táblára hivatkozott); a friss DDL csak két jobot definiál |
| 6 | **A NAS `ais-data/` takarítása** | javítva: a `nas_receive_ais.sh` a sikeres fogadás után törli a 35 napnál régebbi `ais-*.db` és `state-*.csv` fájlokat (a 20. pont) |
| 7 | **Az `ais_message_raw` írása** | a séma megvan, író modul nincs (a P2-ben a partíció- és nyers tároló modulok törlődtek), a betöltők nem írnak bele |
| 8 | **A riasztási csatorna** | a napló + a kilépési kód; nincs külső csatorna (a döntés: a napló elég) |
| 9 | **A naplórotáció** | üzemeltetői feladat, nincs a repóban |
| 10 | **A Sentry bevezetése** | nincs; a `CRITICAL` szintű hibák a naplóban maradnak |

---

## 10. A release-enkénti metrikák

A [release-terv](../release-terv.md) 11. fejezete szerinti metrikák és a
forrásuk:

| A metrika | A forrás | A küszöb |
|---|---|---|
| a fordítások átnézettsége | a `content_text` riport (`just content-report`) | 100% |
| az ENI-azonosítás aránya | a mérési riport | a mérés adata; a kézi import |
| a lefedettség | a földrajzi korridor-riport (`report_range.py`) | ≥ 50% (az F1) |
| **a flake-ek száma** | a CI összesítője (a `@pytest.mark.flaky`) | **a release előtt: 0 új flake** |
| az ENI-duplikátumok száma | a mérési query | 0 (a `vessel_identifier_active_uniq`) |
| a p95 a katalógusoldalon | az alkalmazás-monitorozás | < 800 ms |
| a `job_run` sikertelen futásai | a watchdog A2 | 0 |
