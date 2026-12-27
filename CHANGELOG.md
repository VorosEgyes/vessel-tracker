# CHANGELOG

A Vessel Tracker projekt (a Duna és Balaton AIS-alapú hajókövetése) változásnaplója.

## [UNRELEASED] — 2026-12-26

### Hozzáadva (added)

- **`infra/restore-drill.sh` + `infra/restore-drill-inner.sh` + `20261229_0051`** — a
  valódi heti visszaállítási próba: a legfrissebb teljes mentés eldobható postgres
  konténerbe töltése (`pg_verifybackup` + séma- és sor-ellenőrzés), a `job_run`
  eredmény (`restore-drill`), a cron visszakapcsolása (vasárnap 04:47) és a `bud01`
  `ais_receiver_site` sor a watchdog A3 heartbeathez (`load_state` frissíti a
  `last_seen_at`-et a CSV legfrissebb `received_at`-jéből). A mentés opcionálisan
  külön kötetre másol (`DUNA_OFFSITE_DIR`, a NAS-on a USB kötet).
- **`infra/prune-images.sh`** — a vessel-tracker image-ek életciklus-takarítása a
  NAS-on: dry-run alapértelmezés, `--apply` kapcsolóval; a futó konténerek image-ei,
  környezetenként a legutóbbi 3 SHA tag és a postgres legutóbbi 1 tagja marad meg,
  utána `docker image prune -f` (csak dangling) és `docker builder prune -f --filter
  until=168h`; a `docker image prune -a` tilos. A heti futtatás a `duna-prune` cron a
  `deploy.sh` `install_crontab`-jában (vasárnap 06:07).
- **`infra/release.sh`** — a staging/production kiadás egy paranccsal (preflight: a
  SHA a `main`-en / `release/*` ágon, a `build.yml` zöld futása, production esetén a
  `check-production-approval.sh`; a futó image tagek mentése; deploy; külső
  ellenőrzés: site URL, katalógus `meta.total`, health); hiba esetén az
  `infra/rollback-nas.sh` állítja vissza a mentett image-eket. `just
  release-staging [<sha>]` / `just release-production [<sha>]`.
- **`infra/rollback-nas.sh`** — az előző api/web image-ek visszaállítása a NAS-on (a
  deploy által rögzített séma-változás esetén a korábbi Alembic-revízióra
  downgradel; ha a downgrade elbukik, jelzi, és a DB az új sémán marad).
- **`infra/auto-deploy-staging.sh`** — a `main` → staging automatikus deploy a NAS
  `/etc/cron.d/duna-auto` cronjából (öt percenként, `flock`): csak az `origin/main`,
  a `vessel-tracker-api:<sha>` GHCR manifest után; hiba esetén rollback, és a hibás
  SHA-t a `main` következő változásáig nem próbálja újra.
- **`infra/nas/nas-env.sh`, `infra/nas/nas-production-env.sh`** — a NAS-on untracked
  környezetfájlok sablonja a repóban (titkok nélkül).
- **`apps/api/tests/unit/test_operations_automation.py`** — hamis CLI-kkel igazolt
  tesztek a retencióra, a `duna-prune` cronra, a rollbackre, az auto-deployra és a
  `release.sh` preflight/deploy/rollback láncára.

### Megváltozott (changed)

- **A staging adat a `/volume1`-re került (2026-12-26 10:33):** a `/srv/app/data`
  (940 MB) → `/volume1/docker/duna-staging/data` (md5 egyezés), a staging API az új
  mounttal fut; a `/srv/app/data.old` a megfigyelési idő végéig megmarad. A compose
  fájlok, a `deploy.sh`, a `load-state.sh` és a `backup.sh` defaultjai a konkrét
  `/volume1/docker/duna-<env>/{data,backups}` útvonalakra változtak.
- **Az API image (`apps/api/Dockerfile`):** `useradd` a `COPY` előtt, `COPY
  --chown=duna:duna`, a `chown -R /app` törölve, `uv sync --frozen --no-dev` → az
  image a NAS-on mérve 286 MB (406 MB helyett), a `docker history`-ben nincs `chown`
  réteg.
- **A CI build (`.github/workflows/build.yml`):** a `postgres` és az `api`
  párhuzamosan buildel (a `needs: [postgres]` levéve), a `web` job kikerült (a web
  image a NAS-on, a valós API ellen épül), a `latest` tagek elhagyva (csak SHA tag),
  és a `production` environment kikerült a `build.yml`-ből (a jóváhagyás a
  `deploy-production.yml`-é marad).
- **A NAS web buildje** (`deploy-staging.sh`, `deploy-production.sh`) már nem ad
  `staging-latest` / `production-latest` taget; a `deploy.sh` a hiányzó helyi web
  image-et hibaként kezeli (nem húz seedelt registry image-et), a staging és a
  production `DUNA_WEB_IMAGE_SOURCE=local`.
- **A NAS image-takarítás lefutott (2026-12-26 11:13):** az
  `infra/prune-images.sh --apply` 12 régi taget és 15 dangling image-et törölt; a futó
  image-ek, a környezetenkénti legutóbbi 3 SHA tag és a postgres 1 tagja maradt (10 tag,
  0 dangling). A `duna-prune` cron a 2026-12-26-i staging deployjal települt
  (`/etc/cron.d/duna-prune`).
- **Az első automatikus staging deploy (2026-12-26 11:30–11:52):** a `main` a
  `35cad6a`-ra állt (a `build.yml` 47 s alatt zöld: api 32 s, postgres 25 s
  párhuzamosan; korábban 2m10s). A NAS `/etc/cron.d/duna-auto` cronja a `f35194e` →
  `35cad6a` deployt futtatta (API-only, migráció, web build a NAS-on, teljes deploy);
  a staging a `35cad6a`-t futtatja (API 286 MB, web 78,6 MB, postgres 719 MB), a
  `/etc/cron.d/duna-prune` települt. A prune utáni első web build 712,5 s volt (a
  `pnpm install` rétege újraépült), a `pnpm` 1129 oldalt 77,6 s alatt generált.
- **A második automatikus staging deploy (2026-12-26 12:00–12:12) és a `release.sh`
  staging próba (12:27–12:35):** a `main` a `cff7967`-re állt (a `build.yml` 38 s
  alatt zöld: api 31 s, postgres 21 s), a NAS cronja a `35cad6a` → `cff7967` deployt
  futtatta (11 m 52 s, a web build 179,3 s, cache-elt). A `release.sh staging` éles
  próbája: preflight, a futó tagek mentése (`api=cff7967`, `web=staging-cff7967`),
  a NAS-on az API-only, a web build (176,4 s), a teljes deploy és a proxy, majd a
  külső ellenőrzés `1/3` (health=1 site=200 katalógus=258) → a kiadás kész.
- **A harmadik staging auto-deploy és a production kiadások (2026-12-26):** a `main`
  a `2e2e970`-re állt, a NAS cronja 13:30:07–13:38:34 között deployolt (`cff7967` →
  `2e2e970`, 8 m 27 s, a web build 105,4 s). A `release/nas-production` ág a
  `f35194e`-ről a `ba8807b`-re került (fast-forward, 7 commit), a release build
  (run 51960709545) 39 s (api 31 s, postgres 20 s). A `deploy-production.yml`
  (`--ref release/nas-production`, run 51962706883) a `production` environment
  jóváhagyása után (deployment #8863757927, `success`) 40 s alatt zöld lett, a deploy
  lépést azonban a LAN elérhetetlensége miatt figyelmeztetéssel kihagyta. A
  `release.sh production f35194e` 14:26–14:35 között (web build 1141 oldal, 63,43 s),
  a `release.sh production ba8807b` 17:45–17:56 között (web build 167,1 s, 1140 oldal,
  71,31 s) futott, mindkettő ellenőrzése `1/3` zöld (health=1 site=200 katalógus=258);
  a `ba8807b` deploy után a `/opt/duna` checkout automatikusan visszaállt a `main`-re
  (a javítás élesben igazolva), a `production-latest` tag a `f35194e`-n maradt. A
  rollback szimuláció a stagingen exit 0-val lefutott (api+web a `cff7967`-en, a
  postgres a `2e2e970`-en), majd a következő cronok a `2e2e970`-re (14:47:11) és a
  `ba8807b`-re (14:57:43, 7 m 37 s, web build 107,6 s) deployoltak.
- **A GHCR-takarítás (2026-12-26):** a `gh` token `read:packages` +
  `delete:packages` scope-jával a GitHub Packages API-ról lekérdezve 1180
  csomagverzió / 405 tag volt (api 462/126, postgres 457/189, web 261/90); törölve
  1152 verzió (api 447, postgres 446, web 260). Maradt 12 tag: api 6 és postgres 6
  (`35cad6a`, `cff7967`, `2e2e970`, `ba8807b`, `886f305`, valamint a közben a main-re
  érkezett `1c4cf8e`), a web csomagban 0 tag; a `latest`, `staging-latest`,
  `production-latest` tagek megszűntek. A web csomagban 1 verzió maradt
  (1663453322): a GitHub nem engedi törölni (több mint 5000 letöltés) — dokumentált
  kivétel.
- **A `1c4cf8e` production kiadása és a két esti staging auto-deploy (2026-12-26):**
  a párhuzamos munkafolyamat `1c4cf8e` commitja („A regresszios baseline es a
  CI-t blokkolo unit tesztek javitasa”) a `main`-re és a `release/nas-production`-ra
  is felkerült (a build zöld, run 51986772098). A staging auto-deploy 18:05–18:20
  között `886f305` → `1c4cf8e`, majd 18:25–18:49 között `1c4cf8e` → `5056544`
  (24 m 37 s, a lassú api pull miatt, hiba nélkül). A `deploy-production.yml`
  (`--ref release/nas-production`, run 51999648082) a `production` environment
  jóváhagyása után (deployment #8868156895, `success`) zöld lett; a
  `check-production-approval.sh 1c4cf8e…` exit 0; a `release.sh production 1c4cf8e…`
  20:50–21:03 között futott (web build 220,9 s, 1140 oldal, a statikus build 88,21 s;
  ellenőrzés 1/3: `health=1 site=200 katalógus=258`), a `/opt/duna` checkout a
  `main`-re (`5056544`) állt vissza; a production a `1c4cf8e`-n fut, a staging a
  `5056544`-ön. A NAS-on 34 tag és 14 dangling image van; a GHCR-en a két esti build
  után 14 tag (api 7, postgres 7: az 5 megtartott build + `1c4cf8e` + `5056544`), a
  web csomagban 0 tag.
- **`deploy-nas.sh`** — a kézi és az automatikus deploy közös `flock` zárat
  (`/tmp/duna-deploy.lock`) használ.
- **`scripts/ci/build_web_image.py`** — időzíti és kiírja a web image build idejét.

### Dokumentálva (documented)

- **A build- és üzemeltetési környezet újratervezésének terve és végrehajtási
  állapota:** [docs/uzemeltetes-ujratervezes.md](docs/uzemeltetes-ujratervezes.md) — a
  jelenlegi állapot mérése (image-méretek, rétegek, tagek, adat-helyek), az opciók, a
  választott út, a megtett lépések és a nyitott (jóváhagyásra váró) pontok. A NAS
  web build ideje 224 s (3m44s, ebből 1130 oldal generálása 73 s, az image 78,6 MB).
- **A 09 – üzemeltetés pontosítása:** a staging mentés a
  `/volume1/docker/duna-staging/backups` alatt van, a staging adat a
  `/volume1/docker/duna-staging/data` alatt; a cron tábla a heti `duna-prune` sort és
  a staging auto-deploy timert is tartalmazza; az `ais-data/` mérete 7,7 GB.
- **A kiadási terv 5–6. és 9. fejezete:** a kanonikus út a `just release-staging` /
  `just release-production [<sha>]` (`infra/release.sh`), a staging auto-deploy timer,
  a `postgres`/`api` SHA tagjei (nincs `latest`), a web image a NAS-on
  `staging-<sha>` / `production-<sha>` taggel.
- **Az első telepítés útmutatója:** a `/volume1/docker/duna-staging/{data,backups}`
  adatutak, a NAS-on épülő web image bootstrapja (`build_web_image.py`), a
  `just release-staging` / `just release-production <sha>` út, a `duna-prune` és a
  `duna-auto` cron, valamint a fejlesztési irányok 13–14. pontjának frissítése.
- **A fejlesztési irányok 2.3 pontja:** a 13–14. és 28–32. pontok a megtett
  lépésekkel frissítve (lock, web image, adat, retenció, API image, CI, deploy
  automatizálás).

### Javítva (fixed)

- **A napi betöltő név/azonosító konzisztencia-ellenőrzése (2. pont).** A
  `load_state.py` ismeretlen MMSI-jű sorához létrehozás előtt megnézi a meglévő
  hajók nevét és aktív hívójel/IMO azonosítóit (`VesselIdentityIndex` a
  `loader_common.py`-ban): ha a hívójel vagy az IMO már egy létező hajóé, illetve
  ha a normalizált név egyezik és nincs hívójel, a sor kimarad (a futás végén
  figyelmeztetéssel); a valódi, azonos nevű, más hívójelű hajó továbbra is a
  `slug-mmsi` toldalékkal jön létre. A teszteket a `test_state_loader.py` (unit és
  integráció) fedi.
- **A visszaállíthatóság próbája (15–17. pont).** A `backup.sh` a
  `pg_basebackup` után a konténerben `pg_verifybackup`-val ellenőrzi a
  `backup_manifest`-et és a WAL-t; a `restore-drill.sh` a legfrissebb
  teljes mentést eldobható konténerbe tölti, ellenőrzi az alapvető
  táblákat, az `alembic_version`-t és a referencia-seedet, és az
  eredményt a `job_run`-ba (`restore-drill`) írja. A watchdog A9 a
  sikertelen próbán kívül a 8 napja hiányzó sikeres próbát is jelzi. Az
  új `20261229_0051` migráció létrehozza a `bud01` `ais_receiver_site`
  sort, a napi betöltő a CSV legfrissebb `received_at`-jéből frissíti a
  `last_seen_at`-et; a `STALE_RECEIVER_INTERVAL` 30 óra.
- **A cron feladatok részt vesznek a deploy zárában.** A `deploy.sh`
  `install_crontab`-ja a heti mentést, a napi betöltést, a watchdogot és a
  heti prune-ot `flock -s -w 1800 /tmp/duna-deploy.lock` megosztott zár alatt
  indítja, a deploy-ok (`deploy-nas.sh`, `auto-deploy-staging.sh`) kizáró
  zárával szemben; a cron feladat így nem fut a deploy közben (a `/opt/duna`
  checkout és a DB nem cserélődik alatta), a deploy pedig megvárja a futót
  (a fejlesztési irányok 13. pontja).
- **A deploy rollback a sémát is visszaállítja.** A `deploy.sh` a migráció
  előtt és után leolvassa az Alembic-revíziót, és ha a séma változott, a
  `${DUNA_APP_ENV_FILE}.state` fájlba (`/srv/app/app-<env>.env.state`, 0644)
  írja a korábbi és az új revíziót. Hiba esetén a `rollback` az új image-dzsel
  `alembic downgrade <korábbi revízió>`-t futtat a régi image-ek visszaállítása
  előtt; a `rollback-nas.sh` (a `release.sh` utólagos ellenőrzésének hibájánál
  és kézi rollbacknél) a futó api image tagjével downgradel. Ha a downgrade
  elbukik, figyelmeztet, és a régi image-eket akkor is visszaállítja (a DB az
  új sémán marad). Ha a séma nem változott, az állapotfájl törlődik (a
  fejlesztési irányok 12. pontja).
- **Az audit-trigger `entity_id`-ja a tábla elsődleges kulcsából jön.** A 25
  `trg_*_audit` trigger `TG_ARGV[0]`-ban megkapja a PK-oszlop nevét, és az
  `audit_row_change()` függvény elsőként azt olvassa (a `0050` migráció); a
  `marina`, `berth`, `terminal`, `vessel_cert`, `vessel_service_period`, `event`
  már a saját `id`-jét naplózza az FK helyett, a `*_i18n` táblák a szülő
  azonosítóját, a szöveges PK-jú táblák `entity_id`-ja `NULL` marad. A
  `0045`-ös `SECURITY DEFINER` + `search_path` hardening megmarad; az
  integrációs teszt (`test_audit_entity_id.py`) a 25 triggert és a valós
  audit-sorokat is ellenőrzi (a fejlesztési irányok 25. pontja).
- **A `0036` downgrade visszaállítja a `0035`-ös `position` sémát.** A
  `20261205_0036_drop_position_history.py` downgrade-je a `0001` snapshot
  `position` definícióját hozza létre: `PARTITION BY RANGE (ts)`, a havi
  `position_p20261101` és a `position_default` partíció, a hét névvel ellátott
  CHECK, a `nav_status`/`source_kind` CHECK, a négy FK, a `(vessel_id, ts)` PK,
  a dinamikus `geometry(Point,4326)`/`text` típus, a `0035`-ös `sog_mps`
  oszlopkomment és a grantsorok (admin, etl, api_client, public_api; az
  `editor` nélkül); a `vessel_last_position` nézet újra a `position`-ra mutat
  (admin/admin_api/public_api). Az új integrációs teszt
  (`test_drop_position_history_migration.py`) a `0035`-ig migrált és a
  downgrade utáni sémát hasonlítja össze (a fejlesztési irányok 27. pontja).
- **A NAS AIS-fogadója takarít.** A `nas_receive_ais.sh` sikeres fogadás után
  törli a 35 napnál régebbi `ais-*.db` és `state-*.csv` fájlokat a `DEST_DIR`-ben;
  a NAS-on a `/usr/local/bin/nas-receive-ais.sh` a frissített változat
  (a fejlesztési irányok 20. pontja).
- **Az API konténer nem kapja meg a DB superuser jelszavát.** A `deploy.sh`
  `write_app_env` függvénye a `DUNA_APP_ENV_FILE`-ba (`/srv/app/app-staging.env` /
  `/srv/app/app-production.env`) csak az app-szintű allowlistet írja; a
  `MIGRATION_DATABASE_URL`, a `POSTGRES_PASSWORD` és a `GHCR_TOKEN` kimarad. A
  watchdog külön, csak-olvasó kapcsolatot kapott (`WATCHDOG_DATABASE_URL` →
  `vt_watchdog_reader`, a `0049` migráció), a NAS env-fájljai tartalmazzák
  (a fejlesztési irányok 6. pontja).
- **A production jóváhagyási kapu a deploy jóváhagyását igazolja.** A
  `check-production-approval.sh` a `deployments` lekérdezést szerveroldalon a
  SHA-ra szűri, és a sikeres deployment statusából kinyert Actions futás
  workflow-fájlját, commitját és eredményét is ellenőrzi: csak a
  `.github/workflows/deploy-production.yml` sikeres futása számít jóváhagyottnak,
  a korábbi `build.yml`-deployment nem (a fejlesztési irányok 7. pontja).
- **A publikus feedback-korlátozó a deployban `shared` módban fut.** A staging
  és a production compose `api` service `environment:` bejegyzése felülírja a
  `.env` módját; a `FEEDBACK_LIMITER_*` beállítások a `.env.example`-be és a
  telepítési dokumentumba kerültek. A NAS `.env` és `production.env`
  `FEEDBACK_LIMITER_TRUSTED_PROXY_CIDRS` értéke a `LOGIN_TRUSTED_PROXY_CIDRS`
  értékét kapta, így a limiter a valódi klienscímet látja (8. pont).
- **A jelszócsere végponton próbálkozás-korlát van.** A `password_change`
  hatókör a `login_attempt_limit` táblában (15 perces ablak, 5 próbálkozás; a
  `0048` migráció bővíti a `scope` CHECK-et), a `vt_login_limiter` szereppel; a
  korlát elérése 429 + `Retry-After`, a sikertelen jelenlegi jelszó audit
  bejegyzést kap, a sikeres csere törli a vödröt (9. pont).
- **A kérelem-jóváhagyó űrlap tiszta lappal indul.** Az `openClaim` az elején
  `reset()`-eli a jóváhagyó űrlapot és üríti az indoklást, majd a kérelem
  `claimed_values`-ét köti rá — a korábbi kérelem értékei és indoklása nem kerülnek át
  az új kérelem hajójára `operator_claimed` eredetként (a fejlesztési irányok 24.
  pontja). Az e2e teszt két egymást követő kérelemmel ellenőrzi, hogy a második
  kérelem jóváhagyása nem tartalmazza az első kérelem értékeit.
- **A `drop-position-partitions` pg_cron job törlése (a `0047` migráció).** A `0036`
  után a `position` táblára hivatkozó job ütemezve maradt és hetente hibás futást
  adott; a migráció a `cron.unschedule`-pal törli (a downgrade újraütemezi), a smoke
  és a CI `container-migration` ellenőrzése a két valós jobot és a törölt job hiányát
  várja, a `test_retention_schedule.py` a 0047-tel együtt a két jobot ellenőrzi.
- **A publikus feedback `vessel_id`-je csak a publikált terület hajója lehet.** A
  `POST /api/v1/feedback` a `operating_area == PUBLISHED_AREA` feltételt is vizsgálja,
  így a nem publikált hajók létezése nem kipuhatolható (404).
- **A `.dockerignore` kizárja a titkokat.** A `.env`, `.env.*`, `nas-env*.sh` és
  `nas-production-env.sh` fájlok nem kerülhetnek a build kontextusba.
- **Az AIS-vevő telepítője nem égeti be a `miklos` felhasználót.** A
  `start_measurement.sh` a `PULL_USER`-ből (alapból `SUDO_USER`, vagy `miklos`)
  képzi az `ais-pull.service` `User=`-jét és a sudoers-szabályt; az
  `ais-pull-after-boot.sh` a home-ját az `id -un`-ból oldja fel.
- **Angol és német nyelvi átvizsgálás.** A felületi szótárak (`apps/web/src/lib`):
  `call sign`, `manoeuvre`, „ETA-Angaben", „Balaton-Bezug", „laut AIS",
  „Kategorienfilter", „Es sind keine Schleusen verzeichnet.", a „Suche nach
  Schiffsnamen" és „Geben Sie Schiffsnamen … an" ragozás, a kikötő-lista angol
  szórendje; az AIS-mezőcímkék német kötőjelezése (`Klasse-A-…`, `Typ-18-…`,
  `Binnen-AIS-Verbandslänge`, …). A build- és e2e-tesztek elvárásai frissítve.
- **Referencia-fordítások javítása az adatbázisban (a `0046` migráció).** Az angol
  hajótípus-nevek (`pusher pushing …`), a `river cruise ship`, a `law enforcement
  vessel`, a német `schnelles Tagesausflugsschiff` és `Strafverfolgungsboot`, a
  rakománytípusok, a medence- és vízterület-nevek ékezetei, a `Unbekannt oder
  Sonstiges`, valamint az első öt üzemeltető neve; a javítás a production és a
  staging adatbázison is lefutott.

## [UNRELEASED] — 2026-12-24

### Hozzáadt (added)

- **Fotó-központú hajóadatlap.** A `copilot/photo-first-vessel-detail` ág
  (`0d6fb3b`) egységesítése: a statikus és a dinamikus adatlap közös felépítést
  és megjelenítő segédfüggvényeket használ.
  - **Hero:** bal oldalon a hajónév mellett a zászló (az ország nevével), a
    kategória és az állapot, az üzemeltető, valamint az aktív azonosítók
    (`dl`, típus és érték); jobb oldalon a fő kép és legfeljebb két
    galériakép, kép nélkül az egész blokk elrejtve (a monogramos helyőrző
    megszűnt); alatta a kulcsadatok sávja (épült, hossz, befogadó képesség
    vagy szélesség, merülés).
  - **Hajótörténet:** a hajó leírása bekezdésekre bontva; a `VesselDetail` új
    `description` mezője a `vessel_i18n` leírásából, nyelvi visszaeséssel
    (`lang → en → hu`) érkezik. A szerkesztőben a leírás felső korlátja
    500-ról 1200 karakterre nőtt (a név 500 marad), és a névvel együtt, a
    kiválasztott nyelven menthető.
  - **Műszaki adatok:** három csoportban (Méretek, Hajtás és kapacitás, Építés
    és besorolás), összecsukható részletek nélkül.
  - **Azonosítók:** a `VesselDetail.identifiers` csak az aktív
    (`valid_to IS NULL`) `vessel_identifier` sorokat adja vissza; a hero a
    típust és az értéket mutatja, az érvényesség és a forrás nem látszik.
  - **AIS-panel:** az AIS-vétel ideje, a pozíció ideje, a hely és a
    pozícióadatok; a `positionSpeedNote` és az AIS-mérési megjegyzés
    megszűnt. A dinamikus nézetben a nyers AIS-mérések összecsukható
    (`<details>`) blokkba kerültek, a nem AIS „Adatforrások" lista megszűnt.
- **A hajóadatlap buildje csak a részletes végpontot kéri.** A `fetchVessel`
  az `aliases` és a `certificates` külön lekérését megszüntette; az adatlap
  minden adata a `GET /api/v1/vessels/{id}?lang=` válaszból jön.

### Javítva (fixed)

- **A hajószerkesztő név- és leírásszerkesztése.** A `saveNames` csak a
  módosult mezőt küldi, a nyelvet a kérés törzsében, a CSRF-tokent
  fejlécben; a panel megnyitásakor az előző hajó állapota törlődik, és az
  elavult mentés (`vesselId` + `editorRequestId` őr) nem ír a rossz hajóra.
- **A hajószerkesztő mező- és engedélymentése a kiválasztott hajóra megy.**
  A `saveFields`, az `addCertificate` és a `removeCertificate` a CSRF-token
  kérése **előtt** rögzíti a kiválasztott hajót, és a válasz után csak akkor
  frissíti a panelt, ha a kiválasztás nem változott — ha a felhasználó a
  token-kérés alatt másik hajót nyit meg, a módosítás a eredeti hajót érinti,
  nem az újat (a `removePhoto` mintája); a `saveNames` ezt már az
  `editorRequestId` őrrel végzi.
- **Német felirat:** a `passengers` kulcs „Fahrgastkapazität".
- **E2E seed:** a böngészős teszthajó MMSI-je és hívójele a kanonikus
  `vessel_identifier` táblába is bekerül (a lapos `vessel` oszlopokat a
  trigger ebből szinkronizálja), a teszt elvárása a nemzeti lajstromszámmal
  együtt négy aktív azonosítót ellenőriz.

## [UNRELEASED] — 2026-12-23

### Javítva (fixed)

- **A katalógus „Frissítés" rendezése a látható AIS-frissítés szerint.**
  A felhasználó észrevétele (2026-12-23): „Frissitésre rendezés nem
  működik." A `sort=updated_at` eddig a `vessel.updated_at` oszlopra
  rendezett, amelyet a napi betöltő gyakorlatilag minden hajónál
  ugyanarra a napra állít → mostantól a `last_ais_received_at` (az „AIS
  frissítés" oszlop) szerint rendez, az AIS-adat nélküli hajók mindkét
  irányban a végére kerülnek (`NULLS LAST`).
- **Az MMSI országkódja és zászlója a katalógusban és az adatlapon.**
  A felhasználó kérése (2026-12-23): „Az MMSI tartalmazza az ország
  kódot, vedd fel az adatlapra és az üzemeltető oszlop után az
  országnak megfelelő zászló jelenjen meg." Az API a `vessel.mmsi`-ből
  az ITU MID-táblából számolja az ISO 3166-1 alpha-2 országkódot (az új
  `mmsi_country_code` mező a listaelemen és az adatlapon) → a katalógus
  új „Ország" oszlopa az üzemeltető után a zászlót mutatja (ismeretlen
  MID esetén „Nincs adat"), az adatlapon az MMSI mellett a zászló és az
  országnév jelenik meg.
- **Feliratok a katalógusban.** Az „Utolsó AIS adat dátuma" felirat
  „AIS frissítés" (en: „AIS update", de: „AIS-Aktualisierung"); a
  keresőmező felirata a tényleges működést írja le: „Keresés hajónévre
  vagy pontos azonosítóra (MMSI, ENI, IMO, hívójel)" (en/de ugyanígy),
  a nem létező célkikötő-UN/LOCODE keresés említése nélkül. A
  `build_vessel_query` docstringje is a tényleges keresést írja.
- **A betöltők nem hoznak létre hajót érvénytelen MMSI-ből.** A felhasználó
  észrevétele (2026-12-23): „JWKGIA FEL/3CEGNE ez nem tűnik hajónévnek." Az
  ilyen torz nevű rekord nem kiosztott MID-del kezdődő MMSI-ből (444)
  származott. A `load_state.py` és a `load_measurement.py` mostantól csak a
  9 jegyű, az ITU MID-táblában szereplő MID-del kezdődő MMSI-t tekinti
  hajónak: a nem kiosztott MID (pl. 444, 658, 779, 924) és a rövid MMSI
  kimarad. A korábban létrejött 227 érvénytelen MMSI-jű rekordot a
  production és a staging adatbázisból töröltük, és a statikus webet
  mindkét környezetben újraépítettük (2026-12-23).
- **A tükörrekordok (tükör-MID) takarítása és védelme.** A felhasználó
  észrevétele (2026-12-23): „Megint megjelentek duplikátumok és gyanus
  hajók." A vevő napi `state-*.csv`-jében ismert hajók adatai rossz, de
  kiosztott MID-del kezdődő MMSI alatt is megjelennek (tükörrekordok); a
  betöltő csak MMSI alapján illeszt, ezért ezekből új `ais_partial` hajót
  hozott létre. A `load_state.py` `IGNORED_STATE_MMSI` listáját a 2026-12-23-án
  talált 8 új tükör-MMSI-vel bővítettük (IP, BUDAPEST, GONDOLA, BOGDANY,
  O9OR, RENATE, BAKONY, TALTNC); a 14 gyanús rekordot a production és a
  staging adatbázisból töröltük, a statikus webet mindkét környezetben
  újraépítettük. A `916b626`-ban már szereplő 6 MMSI azért tért vissza, mert
  a `916b626` production deployja (2026-12-20) elbukott, és a 2026-12-21
  04:17 UTC-i napi betöltés még a régi kóddal futott.

## [UNRELEASED] — 2026-12-12

### Hozzáadt (added)

- **A hajóadatlap hero-ja: az azonosítók a hajónév mellé, a műszaki
  adatok új sorrenddel és új tartalommal.** A felhasználó kérése
  (2026-12-13): „Ne jelenjen meg a felületen fressness figyelmeztetés, A
  Név környékére kerüljön be az ENI, MMSI, Hívójel ezek érvényességére,
  forrására vonatkozó adatot nem kell megjeleníteni. A műszaki adatok
  közé kerüljön be teljesítmény = ide jön a motor pl 2x1544 LE, Befogadó
  képesség = ide jön az utaslétszám ha értelmezhető pl 190 fő. Épült =
  évszám pl 1985, Üzemeltető: cégnév, pl Viking River Cruises AG.
  Sorrend ez legyen: Épült, üzemeltető, teljesítmény, hossz, szélesség,
  merülés, befogadó képesség".
  - **a frissességi figyelmeztetés kiesik** → **a badge (az „Az eltárolt
    szint eltér") minden felületről megszűnt** (a hajóadatlapról, a
    katalóguslistából, az üzemeltetői flotta listából és az üzemeltetői
    oldalról) → **a bizonyossági szint maga megmarad** → **a
    `verification_source` mező az API-ban megmarad** (a szerkesztő és a
    riportok használják), **a felület nem mutatja**;
  - **az azonosítók a hajónév mellé** → **a hero-ban a típus, az érték és
    az érvényesség** (a `valid_from`/`valid_to` alapján, a nyitott
    véggel a „…") → **a forrásuk nem látszik** → **a „Nyilvántartott
    azonosítók" panel MEGSZŰNT** (egy adat, egy hely) → **a sorrend: az
    ENI, az MMSI, a hívójel, az IMO, majd a többi**;
  - **a műszaki adatok új sorrendje** → **Épült, Üzemeltető (a cégnév),
    Teljesítmény, Hossz, Szélesség, Merülés, Befogadó képesség** → **a
    többi műszaki mező (a bruttó űrtartalom, a hordképesség, a TEU, a
    balatoni kiegészítők) a 7 után marad** → **az üzemeltető neve a
    „Üzemeltető és út" panelből a műszaki panelba került**;
  - **a motor leírása** → **az új `vessel.engine_description` oszlop**
    (szabad szöveg, a pl. „2x1544 LE") → **a `0040` migráció** (a `0001`
    fagyasztott) → **a szám a `power_kw` marad** (a szűrésre), **a
    megjelenítés a szöveg, ha van, egyébként a kW** → **a szerkesztőben
    új mező** (a „Motor leírása");
  - **a befogadó képesség** → **az utaslétszám a mértékegységgel** (a pl.
    „190 fő"; a mértékegység a nyelvvel változik) → **az üres érték
    kiesik**, mint a többi sor;
  - **a dinamikus nézet** (`/{lang}/hajoadatlap/?id=N`) **ugyanazt a
    műszaki sorrendet építi** → **a teljesítmény itt is a motor leírása,
    a befogadó képesség itt is a mértékegységgel**;
  - **a tesztek** → **az új `engine_description` migrációs teszt** (a
    `0040` upgrade és downgrade), **a szerkesztői integrációs teszt**
    (a motor leírása beírható, az eredete rögzül), **a web unit teszt**
    (az érvényesség és az azonosító-sorrend), **a build teszt** (a hero
    azonosító-lista, a műszaki sorrend, a badge hiánya) és **az E2E teszt**
    (a hero, a sorrend, a badge hiánya a böngészőben).

- **A képgaléria: hajónként három kép (egy fő kép + két galéria kép), a
  képekre kattintva lapozással nézhető.** A felhasználó kérése (2026-12-13):
  „van egy fő kép, de legyen meg két galériaképként a fő oldalon;
  képekre kattintva új ablakban lapozással nézhető a 3 kép".
  - **a séma** → **a `vessel_photo` a `0039` migrációban átalakul** →
    **a sajt `id` a primary key** (a `vessel_id` csak az összekötés) →
    **a `position` (1-3) a hely** → **a `(vessel_id, position)` egyedi** →
    **legfeljebb három kép hajónként** → **a meglévő képek a fő kép
    helyére kerülnek** (a `position` 1) → **a kanonikus sémaforrás
    (`db/ddl/schema-source.md`) és a generált DDL egyezik**;
  - **a publikus API** → **a `VesselDetail.photos` lista** (a pozíció
    szerint rendezve) a `photo` helyett → **a kép tartalma a
    `GET /api/v1/vessels/{id}/photos/{photo_id}` végpontról jön** (a kép
    a saját azonosítójával kérdeződik le) → **a képnek a hajóhoz kell
    tartoznia**;
  - **a szerkesztő** → **a három képhely** (a fő kép, a két galéria
    helye) → **a feltöltés a kiválasztott helyet foglalja el**
    (`PUT /api/admin/v1/vessels/{id}/photos/{position}`) → **a törlés
    helyenként** (`DELETE .../photos/{position}`) → **a helyek listája
    mutatja, mi van betöltve**;
  - **a nyilvános oldal** → **a hero-ban a fő kép** (a pozíció 1) →
    **a fő oldalon a két galéria bélyegképe** → **a képekre kattintva a
    kép-néző megnyílik** (a natív `<dialog>`) → **a három kép lapozással
    nézhető** (a gombokkal és a nyílbillentyűkkel) → **a forrás link**, a
    felhasználási jog a képalatt → **a bélyegkép gombjának neve van**
    (a kép dekoratív, a gomb nevezi meg);
  - **a dinamikus nézet** (`/{lang}/hajoadatlap/?id=N`) **ugyanazt a
    hero-t és galériát mutatja** → **az élő frissítő a galériát is
    újrarajzolja** → **a galéria-lista akkor is létrejön, ha a lapot
    még galéria nélkül építettük** (a szerkesztőben utólag feltöltött
    kép nem vár a következő buildre).

### Megváltozott (changed)

- **A hajóadatlap egyszerűsítése: az üres blokkok kiesnek, a források
  egy helyen vannak.** A felhasználó visszajelzése (2026-12-13): „a
  hajóadatlap még mindig nem végig gondolt". **A staging adatokon
  mérve (655 hajó): egy sincs üzemeltetővel, honos kikötővel vagy
  lobogóval, és csak 188 hajónak van hossza** → **a lap a „Nincs
  adat" falat mutatta** (a böngészőben mérve a `SIRONA` és a `CORVIN`
  adatlapján egyaránt **19 „Nincs adat"** és **10 blokk** volt).
  - **a hero meta-listája** → **csak a lényeges tények** (a bizonyosság
    és a frissesség) → **a „Szerep: önjáró" és a „Személyhajó-engedély:
    nincs" sor csak a defaultot ismételte** → **a két sor csak akkor
    jelenik meg, ha értékes (nem önjáró / tanúsított)** → **a „Hajó
    törzsadatának módosítása" címke helyett „Utolsó módosítás"**;
  - **az üres blokkok kiesnek** → **a műszaki rácsban csak a kitöltött
    csempék** (a 9-ből 3) → **a „Üzemeltető és út" panel csak akkor
    látszik, ha van benne adat** → **a pozícióban az „Utolsó ismert
    hely" sor csak akkor látszik, ha van hely** → **a „További
    hajóadatok" alatt az üres panelek (az engedélyek, a hajtörténet)
    kiesnek**;
  - **az üres sorok kiesnek a nyilvántartott azonosítókban is** → **a
    forrás és az érvényesség kezdete sora csak akkor látszik, ha van
    adat** → **a „Nincs lezárva" érték megmarad** (az érvényes
    lezáratlanság is adat);
  - **a források egy helyen** → **a csempékben egy soros forrásjelölő**
    („AIS · 2026. dec. 12. 3:16 UTC") → **a részletes forráslista (a
    forrás szerinti érték, a forrás neve, a megfigyelés ideje, a
    megbízhatóság) a „További hajóadatok" → „A mezők forrásai"
    panelben** → **a korábbi „További mezők forrásai" és „A bevezető
    adatok forrásai" panel összevonódott** → **a mezőnevek helyett a
    lap címkéje látszik** (a nyers `name.hu` helyett „Hajónév", az `eni`
    helyett „ENI");
  - **a pozíció sora(i) egységes sorok** → **a `dt`/`dd` párok a többi
    panellel azonos elrendezésben** (a címke balra, az érték jobbra) →
    **a pozíciópanel fele akkora, mint volt** → **a hiányzó pozícióadat
    (a haladási irány, a forrástípus) sora kiesik**;
  - **a fotó forrása link** → **a nyers Commons-URL helyett a leíró szöveg
    (a `href` a link)**;
  - **a dinamikus nézet** (`/{lang}/hajoadatlap/`) **ugyanazokat a
    szabályokat követi** (az üres sorok kiesnek, a forrás link).
  - **a mért eredmény** (a böngészőben, a `SIRONA` és a `CORVIN`
    adatlapján): **a „Nincs adat" 19 → 0**, **a blokkok 10 → 6**, **a
    hero meta-eleme 4 → 2**, **a dt sor (a nyers AIS-mérések nélkül)
    33 → 17**, **a forráspanel 2 → 1**.

- **A hajótípus magyar neve: „szállodahajó" (a „Cruzehajó" helyett).** A
  döntés (2026-12-12, a felhasználó): **a `ERI_8443` magyar neve
  „szállodahajó"** → **a `ERI_8447` („vitorlázó Cruzehajó") a „vitorlázó
  szállodahajó"** lett → **a lista egységes**. A „cruzehajó" a napi járatú
  turisztikai hajókat jelenti, a magyar folyami közlekedésben a szállással
  közlekedő utashajó a „szállodahajó" (a szomszédos `ERI_8440` a seedben
  már így nevezi: „személyhajó, komp, vöröskeresztes hajó").
  - **a kanonikus sémaforrás** (`db/ddl/schema-source.md`) → **a generált
    DDL** (`just ddl-generate`) → **a `ddl-diff` kapu zöld**;
  - **az új `0038` migráció** a már létező adatbázisokon átírja a két
    magyar nevet (a `0001` fagyasztott) → **a `downgrade` a régi neveket
    állítja vissza**;
  - **a vevő riport scriptje** (`scripts/ais-receiver/report_vessels.sh`) is
    az új nevet használja;
  - **az angol fordítás változatlan** (a `0031`: „cruise ship") → **a
    nemzetközi szakszó a helyes az angol felületen**;
  - **a referencia-baseline újraírva** (a `vessel_type_i18n` checksumja
    változik) → **a regressziós kapu zöld**.

- **A staging deploy útja: `just deploy-staging`** (a LAN-on lévő
  NAS-ra). **A CI staging deploy nem éri el a NAS-t** (a GitHub-hosted
  runner a felhőben van, a NAS a privát LAN-on) → **a zöld CI-run nem
  deployolt** (a `DEPLOY_HOST`/`DEPLOY_SSH_KEY` env-ek üresek voltak) →
  **a workflow most ellenőrzi az elérést, és figyelmeztetésként jelzi
  a kihagyást** (nem csendes zöld run) → **a deployt az
  `infra/deploy-nas.sh` → `infra/deploy-staging.sh` lánc végzi**
  (a web image buildje a NAS-on, a migráció, a konténerek, a cron, a
  smoke teszt, a proxy) → **a `DEPLOY_SSH_KEY` secret és a
  `STAGING_HOST`/`STAGING_USER` variable a GitHubban a jövőbeli
  LAN-hozzáférésű runnerhez kész.**
- **A watchdog riasztása a naplóra vált (a Telegram-riasztás megszűnt).**
  A felhasználó döntése (2026-12-12): a riasztáshoz **nem kell
  Telegram-bot** → **a `notify()` funkció és a `httpx` függőség kikerült
  a `watchdog.py`-ból** → **a csatorna a `stderr`** (a cron naplója) +
  a nem nulla kilépési kód → **a `TELEGRAM_BOT_TOKEN` /
  `TELEGRAM_CHAT_ID` env-ek és a `.env.example` bejegyzései is
  megszűntek** → **a watchdognak nincs titokigénye** (a korábbi
  „a riasztás nem megy ki" nyitott pont lezárt).

### Javítva (fixed)

- **A statikus AIS-merülés szentinelje nem jelenik meg értékként.** A
  `Msg 5` 8 bites, 0,1 m lépésű merülésmezőjében **a `0` és a `255`
  (25,5 m) a „nem elérhető" jelzés** (az ITU-R M.1371) → **a dekóder a
  255-öt valódi 25,5 m-es merülésként kezelte** → **a hajóadatlapon hamis
  érték jelent meg** (a mérésben egy hajó: a 26 m hosszú `PANNONIA`
  25,50 m-es merüléssel) → **a dekóder most `None`-t ad mindkét
  szentinellre** → **a kanonikus `draught_max_m` ilyen hajónál nem
  töltődik**. Új unit teszt.

- **A hajó saját merülésének az eredete is látszik a hajóadatlapon.**
  A heti betöltő a statikus AIS-merülésből tölti a `draught_max_m`-t
  (`85285b5`), de **a `draught_reference` mezőnek nem volt eredet-sora** →
  **a hajóadatlap a „Merülés referencia" soránál hamis „az adat aktuális
  eredete nincs megadva" állítást mutatta** (a 159 Duna-hajó mindegyikén).
  - **a heti betöltő most a `draught_reference` eredet-sorát is írja**
    (`ais` eredettel, a saját vevő forráskódjával) → **a hivatkozás és a
    merülés ugyanazt a forrást mutatja**;
  - **a betöltő csak az üres referenciát tölti** (`COALESCE`) → **a
    szerkesztői referencia megmarad** (a szerkesztő mindig ír eredet-sort →
    az eredet-sor a döntés jelölője) → **nincs örök konfliktus**;
  - **az újrafuttatás is a helyes állapotot hozza létre** (a korábban
    kitöltött, de eredet-sor nélküli referenciák is megkapják az eredet-sorát)
    → **a staging 159 hajója is rendben lesz a következő heti futás után**.
  - **3 új integrációs teszt** (a referencia eredet-sora, a szerkesztői
    referencia megmaradása, az újrafuttatás).

- **A napi CSV-betöltő a NAS-on ütemezve.** A Pi 04:17-kor felteszi a
  `state-*.csv`-t a NAS-ra, de **a betöltőnek nem volt cron bejegyzése**
  → a `job_run` táblában **egyetlen** `load_state` futás volt
  (2026-12-06) → a staging **6 napos** pozíciókat szolgált (a „mozgó
  hajó" szűrő 0 találatot adott).
  - **ÚJ `infra/load-state.sh`** (a hoston fut) → **a betöltő a
    konténerben fut** (a NAS-on nincs Python környezet) → **a compose
    `run`** egy egyszeri konténert indít a **migrációs** jogú
    kapcsolattal (a `MIGRATION_DATABASE_URL`) → **a legutóbbi
    `state-*.csv`-t választja**;
  - **a compose `ro` mountja** a CSV-mappához
    (`/opt/data/martin/work/ais-data/` — a betöltő default útja);
  - **az API image-be a betöltők** (`scripts/dev/`) és a
    `db/ddl/schema-source.md` (a hajótípus-mapping);
  - **a `deploy.sh` telepíti a cron bejegyzést** (05:17, naponta) →
    **a `watchdog` A10 checke** („24 óra alatt nem futott egyetlen
    `job_run` sem") **innen lesz valódi riasztás**.
  - **a wrapper maga keresi a `docker` binárist** (a cron PATH-je nem
    tartalmazza a Synology ContainerManager mappáját) -> **a hiba a
    betöltés elején kiderül**, nem csendben.
  - **a betöltő `--no-deps` flaggel fut** -> **a compose NEM indítja el
    és nem hozza újra a postgres-t** (a port- vagy env-eltérés nem
    állíthatja le a staginget) -> **a cron sor a futó konténerekkel
    azonos envet ad át** (a portok, a `DATA_DIR`, a `BACKUP_DIR`).
- **A kanonikus `vessel.length_m` / `beam_m` kitöltődik az AIS-ből.** A
  hajóadatlap „Műszaki adatok" blokkja minden hajónál üres volt (a
  staging DB-ben **0 / 477** hajónak volt hossza) -> **a napi és a heti
  betöltő is kitölti a még üres kanonikus oszlopot** a hajótest méreteiből
  (a napi úton a CSV `to_bow`/`to_stern`/`to_port`/`to_starboard`
  oszlopaiból, a heti úton az 5-ös, a 19-es és a 24-es AIS-üzenetből).
  - **A meglévő értéket semmi nem írja felül** (`WHERE ... IS NULL`) ->
    a szerkesztői javítás és a CSV import elsőbbséget kap;
  - **a belvízi 8/200/10 üzenet konvoj-mérete nem a hajó mérete** ->
    a kanonikus oszlopot nem tölti (a `ais.inland.convoy_length_m` az
    eredettáblába kerül);
  - **a hibás, határon túli érték kimarad** (a `numeric(6,2)` /
    `numeric(5,2)` túlcsordulás nem buktatja el a betöltést);
  - **a kitöltött érték eredete is rögzül** (a `vessel_data_origin`
    `length_m` / `beam_m` sora) -> **a hajóadatlap megmondja, honnan van
    az érték** (a „Az adat aktuális eredete nincs megadva" helyett) ->
    **minden más írási út (a szerkesztő, a claim, a CSV import) ír
    eredet-sort** -> **a mezőnél az eredet-sor hiánya egyértelmű jelzés:
    a betöltő töltötte ki** -> **a betöltő a már kitöltött érték eredetét
    is felírja** (a korábbi betöltések után is helyes lesz) -> **a
    szerkesztő döntése megmarad** (a meglévő eredet-sort nem érinti) ->
    **nincs örök konfliktus**.
- **A napi betöltő (`load_state.py`) írja a mezőeredetet.** A docstring 3.
  pontja eddig ígérte, de a `vessel_data_origin` táblába semmi nem került
  (a staging DB-ben **0 / 477** hajónak volt eredete) → **a CSV statikus
  AIS-mezői most `ais.5.*` néven bekerülnek** (név, hívójel, típuskód,
  `to_bow`/`to_stern`/`to_port`/`to_starboard`, hossz, szélesség,
  célállomás), a heti betöltő mintájára (**a frissebb nyer**) → a
  hajóadatlap „Nyers AIS-mérések" blokkja a napi úton is megtelik.
  - **A `draught` és a CSV IMO-ja nem kerül be** (a vevő `ais_state.draught`
    egysége a repóban nem igazolt, az `ais_state.imo` pedig nem a valódi IMO).
- **A napi betöltő eddig eldobta a CSV méret- és célállomás-oszlopait**
  (`to_bow`, `to_stern`, `to_port`, `to_starboard`, `destination`) → a vevő
  által előállított adat most hasznosul.
- **A hajó saját merülése megjelenik az adatlapon.** A „Merülés" sor
  üres volt (a `draught_max_m` mezőt egyik betöltő sem töltötte) ->
  **a heti betöltő a STATIKUS AIS-merülésből tölti** (a 5-ös üzenet,
  0,1 m) -> **a `draught_reference` az `RNW`** (a Duna-hajóknál; a
  Balatonnál `unknown` — az `ingest-terv` 9. pont 5) -> **a hajóadatlap
  megmondja, mire vonatkozik a merülés** -> **az eredet is rögzül** (a
  `vessel_data_origin` `draught_max_m` sora).
  - **a napi CSV merülése nem kerül ide**: a vevő `ais_state.draught`
    oszlopa **vegyes** (a statikus 0,1 m-es és a dinamikus 1 cm-es
    értékek is benne vannak) -> **a jelentése nem egyértelmű** ->
    **a kanonikus mezőt csak a heti út tölti**;
  - **a heti út a kanonikus méretek eredetét is rögzíti** (a `length_m` /
    `beam_m` / `draught_max_m` sora) -> **a szerkesztő döntése megmarad**
    -> **nincs örök konfliktus**;
  - **új integrációs tesztek** (a merülés kitöltődik RNW-referenciával; a
    Balaton-hajó `unknown` referenciát kap; a méretek eredete rögzül).
- **Új tesztek védik a viselkedést:** a `_ais_static_origins` és a
  kanonikus méret-kinyerés egységtesztje (unit), a `vessel_data_origin`-ba
  írás integrációs tesztje (valódi PostgreSQL-en, az újrafuttatás
  duplikációja nélkül), a heti betöltő kanonikus kitöltésének
  integrációs tesztje (a meglévő érték megmaradása is).
- **A web image buildje a Docker cache-ben elavult.** A statikus build a
  **célkörnyezet DB-jéből olvas** (a `getStaticPaths` a build időben hívja az
  API-t) → **a Docker cache a kódon belül számít** → **a DB változását a
  cache nem látja** → **a `pnpm build` rétege cache-elt marad** → **a deploy
  a napi betöltő előtti HTML-t szolgálja ki** (a stagingen az AGNES
  adatlapja „Nincs adat"-ot írt a hosszra és a szélességre, holott az API
  `32.00` / `7.00` értéket adott; a törzsadat időbélyege a build idejéből
  származott).
  - **a `DATA_VERSION` build argumentum** (a default az aktuális UTC idő) →
    **a cache-kulcs része** (a Dockerfile `ENV`-jében) → **a build újrafut,
    ha az adat változik**;
  - **a `build_web_image.py` új `--data-version` opciója** → **a hívó
    rögzítheti** (a reprodukálható build);
  - **új unit tesztek** (a build argumentum a parancsban, a Dockerfile
    `ENV`-je a cache-kulcsban).

## [UNRELEASED] — 2026-12-11

### Javítva (fixed)

- **A dokumentáció és a kód ellentmondásai megszűntek** (a 2026-12-11-i
  áttekintés után):
  - a `release-terv` 5.1 pontja **a `position` táblára hivatkozott** (a
    `0036` migráció óta nem létezik) → a törlési lépés csak a `vessel`
    sorokat törli;
  - a `release-terv` 3.2 pontjában a pozíciómodellek linkje **egy
    könyvtárral feljebb** mutatott (`../pozicio-modell-terv.md`);
  - a fejlesztési index a migrációkat **`0002`–`0035`**-ig sorolta, a
    repóban `0036` és `0037` is van;
  - a hajóadatlap-terv 4. panelje **a céladatot** (célállomás, célkikötő,
    ETA) még „változatlan"-ként írta le, holott a 2026-12-08-i döntés
    kivette az adatlapról.

### Megváltozott (changed)

- **A katalógus oldal halott importjai kikerültek** (`hajok.astro`): az
  `articleMessages`, `sectionMessages`, `vesselTypeMessages`,
  `operatorMessages` és `lockMessages` import a gyorslinkek eltávolítása
  óta nem volt használva.
- **A `catalog.css` halott szabálya megszűnt** (`.quick-links a`), és a
  kommentje sem hivatkozik többé a nyomtatási szabályra.
- **A hajóadatlap „Nyers AIS-mérések" blokkja nem mutat céladatot** (a
  2026-12-11-i döntés): a jelentett célállomás és az ETA mezői
  (`ais.5.destination`, `ais.5.eta_*`) kiszűrve a statikus és a dinamikus
  nézetből is → **az adat a DB-ben megmarad** (a betöltő változatlan), és a
  dinamikus nézet forráslistája sem listáz `destination` /
  `destination_eta` / `destination_port_id` eredetet. A build-teszt
  fixture-je nyers AIS céladatot is tartalmaz, és ellenőrzi, hogy az nem
  jelenik meg.
- **A `deploy.sh staging` a web image-et nem húzza** → a NAS-on épült
  valódi (477 hajós) image marad, a CI által publikált seedelt (1 hajós)
  `staging-<sha>` image nem kerül az éles stagingre; ha a helyi image nem
  található, a deploy figyelmeztet.

## [UNRELEASED] — 2026-12-07

### Megváltozott (changed)

- **A hajóadatlap egyszerűsült: nincs nyomtatás, nincs kép-feltöltés,
  nincs céladat** (a 2026-12-08-i kérés):
  - **a nyomtatás gomb és a `@media print` CSS megszűnt** (a gomb,
    a `window.print()` hívás, a `beforeprint`/`afterprint` logika és
    a nyomtatási stílusok is);
  - **a Célállomás, a Célkikötő és a Várható érkezés kikerült az
    adatlapról** (a statikus és a dinamikus nézetből egyaránt) →
    **a forrásaik sem jelennek meg a „További mezők forrásai"
    blokkban**;
  - **a képfeltöltés a nyilvános adatlapon nem volt** (a feltöltés a
    szerkesztő alatt van) → **nem kellett eltávolítani**, csak a
    meglévő kép megjelenítése maradt.
- **Az „AIS-forrású méret konvojméretet is jelenthet." felirat a
  technikai panel elejére került, egyszer** → **eddig minden méretmező
  (Hossz, Szélesség, Merülés) alatt ismétlődött** → **a felirat a
  méretekhez tartozik, de nem kell háromszor**.


- **A katalógus oldalon nincsenek többé a gyorslinkek** (a „Fedezd fel a
  vízi utak hajóit" blokk: Cikkek, Hajótípusok, Üzemeltetők, Zsilipek,
  Dunai folyószakaszok) → **a katalógus oldal a hajók listája után
  ér véget**; ezek az oldalak a sitemapből és a saját oldalukról
  érhetők el (a `hajok.astro` + a `catalog.css` + a 4 e2e-teszt
  igazodott).

- **A hajóadatlap egyszerűsült: a duplikált adatok megszűntek**
  (`0037_canonical_identifiers` migráció). A staging DB (477 hajó)
  **igazolta a duplikációt**:
  - a lapos `vessel.callsign` **0 / 477** kitöltve, miközben a
    `vessel_identifier` táblában **171** hívójel van;
  - a lapos `vessel.eni` **0 / 477** kitöltve;
  - a lapos `vessel.imo` és `vessel.mmsi` **duplikálta** a táblát
    (**0 eltérés**);
  - a `last_ais_received_at` és a `last_position_ts` **477/477 egyforma**
    (0 mp különbség) → **két sor, egy adat**;
  - a `location_parts` üres volt, pedig a koordináták megvannak.
  - **a gyökérok:** a szinkronizáló trigger **csak az `is_primary=true`
    sorokat** vette → **a hívójel (`is_primary=false`) soha nem
    jutott a lapos oszlopba** → **a lapos oszlop halott volt**.
  - **a javítás:** a trigger most **a hívójelet is beírja** → **a DB
    garantálja a konzisztenciát** → **a loadernek nem kell a lapos
    oszlopokat kezelnie**.
  - **a `vessel_identifier` tábla a kanonikus** → a `VesselDetail`
    API-ból **kikerülnek** a lapos `mmsi`/`eni`/`imo`/`callsign`
    mezők → **a hajóadatlap az `/identifiers` végpontból olvas** →
    **egy adat, egy hely a képernyőn**.
  - **a `vessel.eni` oszlop MARAD** (a statikus import és a minőségi
    riport olvassa) → **csak a felület változott**, az adatbázis
    struktúrája nem.
  - **a kereső és a katalógus-szűrő a táblából olvas** → **a
    hívójelre keresés most működik** (eddig soha nem talált).
- **A katalógus a nevetelen hajókat a lista VÉGÉRE teszi**:
  a rendezés a `sort_name` oszlopra számított → **a nevetelen
  hajók `sort_name`-je üres string** → **az üres string az ABC elején
  van** → **a katalógus 50 eleme mind „MMSI xxxxx" nevet mutatott**
  (az igazi nevek a 2-3. oldalra kerültek).
  - **a rendezés kulcsa most a „van neve?" flag** → **a nevetelen
    hajók (a „MMSI xxxxx" fallback) a nevszerinti sorrend UTÁN
    kerülnek** → **a lista elején az igazi nevek vannak**;
  - **a rendezés a megjelenített névre számít** (a
    `vessel_display_name` fallbackje) → **a nevetelen hajók az
    MMSI-jük szerint sorrendben vannak**;
  - **az adatbázis változatlan és jó**: a staging DB (477 hajó)
    **176-nak van igazi neve**, **301-nek nincs** (az AIS-üzenetükben
    nem volt név → valós AIS-adat), a **121 „VIRTUAL…” sor** (a vevő
    hibajelentései) a loader szűrője helyesen kizárta.
- **A hajóadatlap paneljei rendbe álltak**:
  - **a „Szerosítók" és az „Utolsó ismert hely" panel KIESIK** → **egy
    pozícióblokk** (a pozíció ideje, a hely, a koordináták, a sebesség,
    az irány);
  - **a „Műszaki adatok" egy blokk** → **a tárolt érték a kanonikus**,
    **a nyers AIS-mérés eltérésként jelölődik**;
  - **a nyers AIS-mérések** (az `ais.5.*`, `ais.19.*`, `ais.24.*`) a
    „További hajóadatok" alá kerülnek → **nem tűnnek el**;
  - **a forrás-figyelmeztetések** a bevezető blokkból a „További"
    alá kerülnek → **a cím alatt már nincs öt „az adat aktuális
    eredete nincs megadva" sor**.
  - **a hatás:** a h2 blokkok 11 → 5, a dt sorok 37 → ~22.

## [UNRELEASED] — 2026-12-06

### Megváltozott (changed)

- **A pozíció előzménytábla megszűnt** (a `0036_drop_position_history`
  migráció). A katalógusnak a hajók **legutolsó** pozíciója kell, nem a
  mozgásuk története: a hatókörben nincs térkép és nincs útvonaltervezés,
  és minden `position`-t használó lekérdezés a legújabb sort kérte (a
  `vessel_last_position` nézet, a `moving` szűrő, a hajóadatlap).
  A legutolsó állapot most a **`vessel` táblán** van (a `last_position_ts`,
  a `last_lat_e7`, a `last_lon_e7`, a `last_sog_mps`, a `last_cog_deg`,
  a `last_heading_deg`, a `last_nav_status`, a `last_geom`).
  - **a három költség, amit a megtartás okozott:** a tábla 1 488 831 sor
    volt, havonta ~27 millió sorral nőtt → **a VPS lemezmérete kiadási
    blokkoló lett**; a `PRIMARY KEY (vessel_id, ts)` **elhajította a
    második vevő másodpercenkénti jelentését** → az átfedő telephelyek
    adatot veszítettek; a `DISTINCT ON` nézet minden katalógus-lekérdezést
    egy partíción át húzott.
  - **a `vessel_last_position` nézet** a `vessel` soraira mutat → **a
    `DISTINCT ON` megszűnik** → a hajóadatlap és a `moving` szűrő is
    gyorsabb.
- **A napi adatút a CSV-ra váltott** (`scripts/ais-receiver/ais-fetch-state.sh`).
  A heti 762 MB-os nyers SQLite-lehúzás helyett a vevő **`ais_state`
  táblájának CSV-exportja** megy át (~65 KB, ~600 sor) → **a lehúzás
  0,45 másodperc** (a ~4 perc helyett). A vevő (az AIS-catcher) **már
  most is előállítja** a hajónkénti összesített állapotot → **nincs
  saját kód a Pi-n**.
  - a fogadó (`nas_receive_ais.sh`) **mindkét formátumot kezeli**
    (a `command=` korlátozás egy kulcsra marad) → a formátumot a
    befolyt adatból dönti el;
  - az új betöltő: **`scripts/dev/load_state.py`** (a CSV → a PostgreSQL).
  - a **heti nyers SQLite-út megmarad** (a `load_measurement.py`) → a
    hajók **neveit**, az **ENI/IMO** azonosítókat és a **hajótípusokat**
    ez adja (a CSV-ből a valódi IMO nem jöhet).
  - a cron gyakorisága: heti (`17 4 * * 1`) → **naponta** (`17 4 * * *`).

### Javítva (fixed)

- **A betöltő N+1 lekérdezései** (a `scripts/dev/load_measurement.py`).
  A statikus és a pozíciós megfigyelések **minden AIS-üzenetre** külön
  `SELECT id FROM vessel WHERE mmsi = :mmsi` lekérdezést futtattak →
  **a betöltés 30+ perc alatt nem fejeződött be** (igazolt a NAS-on, a
  valós mérési adattal). Most: egy lekérdezés a hajókhoz (`_vessel_id_map`)
  → **a betöltés ~7 perc**.
- **A `vessel_data_origin` írása minden üzenetre** → most egy gyűjtő
  dictbe kerül, és a tranzakció végén **egy batch upsert** megy (51 000
  DB-művelet helyett 6405 sor).
- **A pozíció-megfigyelések 1 492 000 sort rendeztek Pythonban**
  (egy `create_function` a rendezési kulcsra) → most **a legfrissebb
  dekódolható üzenet** nyer családonként → **a dekódolás a ~1700
  legfrissebb üzenetre korlátozódik**.
- **A `latest_ids` a `MAX(id)` szerint választott** → **a beérkezési
  sorrend nem azonos a vételi idővel** → **a hibás utolsó üzenet
  „nyelhette el" a jó adatot** → most a **legfrissebb dekódolható**
  üzenet nyer.
- **A gyűjtő modul-szintű volt** → egy másik betöltés adatai is
  beleíródtak → **`ForeignKeyViolation`** → most a `load_measurement`
  **lokális változója**.
- **A `vessel.id` `GENERATED ALWAYS AS IDENTITY`** → az `INSERT INTO
  vessel (id, ...)` elbukott → a pozíció-upsert most **`UPDATE ... FROM`**.
- **A `ST_MakePoint` a PostGIS nélküli környezetben elbukott** → a pont
  most **WKT szövegen** kerül a DB-be (a `geometry` oszlop elfogadja, a
  `text` oszlop eltárolja) → **a betöltés PostGIS nélkül is fut**.
- **A napi betöltő nem töltötte a pontot** (`scripts/dev/load_state.py`) →
  a `vessel.last_geom` üres maradt. A pont most **külön `UPDATE`-ben**
  kerül be: a `geometry` oszlop (PostGIS mellett) a `ST_GeomFromText`-tel,
  a `text` oszlop (PostGIS nélkül) a nyers WKT-vel fogadja → **a `CASE`
  ágai (`text` vs `geometry`) nem egyeztethetők** → **a `pg_typeof` egy
  lekérdezésben, a betöltés elején** dönt a kettő között. A
  `frissebb nyer` feltétel a pontra is érvényes.
- **A `0036` migráció `downgrade()`-je** a `position` táblát `geometry`
  típussal hozta létre → **PostGIS nélkül elbukott** → most a `0001`
  mintája szerint **feltételesen `text`** → **a visszafordítás minden
  környezetben fut**. A `downgrade` a nézetet **a `last_geom` törlése
  előtt** dobja el (a nézet nem hivatkozhat nem létező oszlopra).

- **A watchdog A5 checke a pozíciófrissítés működését figyeli**
  (`infra/watchdog/watchdog.py`) -> **a hajok stale-aránya helyett a
  LEGFRISSEBB pozíciót** nézi -> **a napi CSV-lehúzás mellett a hajok
  74%-a 1 napnál régebbi állapotban van** (nem mozog) -> **a százalék nem
  hiba volt, hanem a valóság** -> **a watchdog MINDIG hibaállapotban
  volt** (igazolt: "100% stale" a `0036` migráció után is). A küszöb a
  `STALE_POSITION_INTERVAL` env-var (alapértelmezés: **1 nap** -> a napi
  lehúzás gyakorisága; az R2-ben az élő MQTT-nél 1 perc).
- **A napi betöltő `job_run` bejegyzést ír** (`scripts/dev/load_state.py`)
  -> **a watchdog A10 checke ("24 óra alatt nem futott egyetlen job_run
  sem") megszűnik** -> **a napi betöltés a rendszer egyetlen rendszeres
  munkája** -> **a futása a `job_run` táblában rögzül**.

- **A `0036` migráció `vessel_last_position` nézete hiányos volt** ->
  a séma-forrásban bővítettük (a `lat_e7`, a `lon_e7`, a `cog_deg`, a
  `heading_deg`, a `nav_status`), de **a migráció Python-fájljában a
  `LAST_POSITION_VIEW` a régi, rövidebb definíció volt** -> **a DB-be a
  hiányos nézet került** -> **a hajóadatlap 500-as hibát adott**
  (`column "source_kind" does not exist` a `vessel_detail_repo.py`-ban).
  **A `just ddl-validate` ezt NEM fogta meg** (a `schema-source.md`-t
  validálja, nem a migrációt) -> **a migráció nézete most egyezik a
  séma-forrással**.
- **A katalóguslista nem mutatta a legutolsó pozíciót** ->
  a `vessel_list_item` nem töltötte a `last_position_ts`-t (a séma
  mezője mindig `None` volt) -> **a `0036` utána a `vessel` táblán van**
  -> **a select és a leképezés is kitölti**.

### Új (added)

- **`scripts/dev/load_state.py`** — a napi betöltő (a hajóállapot CSV →
  a `vessel` tábla): a hajóvéglegesítés, a legutolsó pozíció (a
  **frissebb nyer**), a név/hívójel/ENI/IMO azonosítók. A sebesség a
  vevő **knotban** érkezik → **m/s-re konvertálva** (a `1852/3600` arány,
  a `0035` migrációval azonos).
- **`scripts/ais-receiver/ais-fetch-state.sh`** — a napi lehúzás (a CSV
  export + az átvitel).
- **`scripts/ci/run_models_check.py`** — a `models-check` futtatása egy
  ideiglenes `pgserver`-rel (a `run_integration.py` mintája).
- **`docs/adatbetoltes-utmutato.md`** — az adatátvitel öt lépcsője (v2.0,
  a napi CSV-úttal).
- **`docs/pozicio-modell-terv.md`** — a pozíciómodellek átállása és a
  mögötte álló indoklás.

## [2026-12-04] — a crash-loop és a sérült fájlok javítása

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
