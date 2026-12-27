# Fejlesztési irányok és következő lépések

**Hatókör:** a `916b626` revízión indult kódreview és az azóta elvégzett javítások.
A „Javítva” jelölés kódváltozást jelent, nem éles telepítést.
**Kapcsolódó dokumentumok:** [funkcióleírás](funkcio-leiras.md) ·
[kiadási feltételek](release-terv.md) · [fejlesztési index](megvalosulas/README.md)

## 0. Hogyan használd

- Ez a dokumentum a **változtatások listája**: mi a probléma, hol van, mi a legkisebb
  javítás, és mi az elfogadási feltétel.
- A többi dokumentum a **jelenlegi állapotot** írja le. Ha egy itteni lépés elkészül, a
  hozzá tartozó dokumentumot is frissíteni kell.
- A sorrend nem véletlen: a P0 csoportba azok a hibák kerültek, amelyek adatot,
  biztonságot vagy az üzemet veszélyeztetnek.
- Minden megállapítás olvasással igazolt, `fájl:sor` hivatkozással. Ahol a review nem
  tudott futtatással igazolni, ott ez külön szerepel.

## 1. Állapotkép

- A napi adatút (Pi → CSV → NAS → `load_state` → API → statikus build) üzemel stagingen
  és productionön; a két környezet ugyanazon a NAS-on fut.
- A publikus felület egyetlen területet szolgál ki (`duna`); a keresés, a katalógus
  szűrése és lapozása, a kikötőlista és a cikkek kliensoldaliak.
- A statikus hajóadatlap a buildkori adatokból készül, és csak azokon a nyelveken jön
  létre, amelyeken a hajónak van neve; a build után felvett hajó a dinamikus
  `/hajoadatlap/?id=N` oldalra linkel.
- A review nyolc területet fedett le: API HTTP/auth, API szerkesztő, API
  domain/ingest/DB réteg, web oldalak és `lib`, infra/deploy/CI/AIS-vevő, web
  kliensoldali scriptek és stílusok, betöltők és CI-segédszkriptek, DB séma és
  migrációk. A megállapítások olvasással igazoltak; a futással nem igazolt pontokat a
  6. fejezet sorolja fel.
- A sémaforrás (`db/ddl/schema-source.md`) és a generált `db/ddl/schema-v1.1.sql`
  egyezik, a revíziós lánc `0001`→`0056` elágazásmentes, az objektumkészlet a forrás és
  a migrációk között eltérés nélkül azonos. A `position` tábla csak a migrációkban él, a
  `0036` dobta el.

## 2. P0 – azonnali (adatintegritás, biztonság, üzem)

### 2.1 Adatintegritás

1. **Javítva:** a duplikált hajórekordok kiszűrése (`IGNORED_STATE_MMSI`) a
   `916b626`-től él; az `ec9cb05` image részeként stagingen és productionön fut.

2. **Részben javítva:** a torz AIS-sorok forrásoldalon (a NAS `state-*.csv` fájljaiban)
   megmaradnak. A betöltő általánosabb védelme elkészült: csak a 9 jegyű, kiosztott ITU
   MID-del kezdődő MMSI lehet hajó (a `444`/`658`/`779`/`924` kezdetű és a rövid
   MMSI-jű sorok kimaradnak). A korábban létrejött 227 érvénytelen MMSI-jű rekordot a
   production és a staging adatbázisból töröltük (2026-12-23); a 2026-12-23-án újra
   megjelenő 14 tükörrekordot (tükör-MID) szintén töröltük, és az
   `IGNORED_STATE_MMSI` listát a 8 új MMSI-vel bővítettük. A név/azonosító
   konzisztencia-ellenőrzés és a slug-ütközés kezelése is elkészült a napi betöltőben
   (`scripts/dev/load_state.py`, `VesselIdentityIndex` a
   `apps/api/src/duna/services/loader_common.py`-ban): az ismeretlen MMSI-jű sor
   kimarad, ha a hívójele vagy a 7 jegyű IMO-ja már egy létező hajó aktív azonosítója,
   illetve ha a normalizált neve (ékezet és kis-nagybetű nélkül) egy létező hajóé és
   nincs hívójele; a valódi, azonos nevű, más (még nem használt) hívójelű hajó a
   `slug-mmsi` toldalékot kapja (tesztek: `test_state_loader.py` unit és integráció).
   Hátra: a vevő `ais_state` táblájának tisztítása (a `bud01` erről a gépről nem
   érhető el, ezért helyszíni vagy hálózati munka), valamint a 2026-12-27-én létrejött
   `243070754` tükörrekord (GÖNYŰ) rendezése a production adatbázisban (a staging
   példányát, a 1255-ös tiszta AIS-rekordot 2026-12-27-én töröltük; a production
   1254-es rekordján azóta szerkesztői tartalom van, ezért ott marad és kézi
   rendezést igényel).

3. **Javítva:** a konfliktusnál a kiválasztott forrás értéke kerül a hajómezőbe.
   Ha a kiválasztott forrás nem elérhető, a konfliktus változatlan marad.

4. **Javítva:** a `verification` szűrő a listában megjelenő, számított szintet használja.

5. **Javítva:** a `drop-position-partitions` pg_cron job a `position` tábla eldobása után
   is ütemezve maradt (`db/migrations/versions/20261127_0003_retention_schedule.sql:24-25`,
   `20261205_0036_drop_position_history.py`), hetente hibás futást adott. A
   `20261226_0047_unschedule_position_retention.py` migráció a `cron.unschedule`-pal
   törli a jobot (a `downgrade` újraütemezi); az `infra/smoke.sh` és a CI
   `container-migration` ellenőrzése a két valós jobot (`drop-raw-partitions`,
   `drop-water-level-partitions`) és a törölt job hiányát várja; a
   `test_retention_schedule.py` a 0047 migrációval együtt a két jobot ellenőrzi.

24. **Javítva:** a jóváhagyó űrlap nem állt vissza a következő kérelemre nyitáskor
    (`apps/web/src/scripts/editor-claims.ts:92-147`, `:163-178`,
    `apps/web/src/pages/szerkeszto/keresek.astro:47-80`,
    `apps/api/src/duna/services/claim_editor.py:185-197`). Az `openClaim` csak a
    `claimed_values` kulcsaihoz tartozó mezőket írta felül, a többi input és a
    `#claim-reason` mező az előző kérelem értékét tartotta meg, a `decide` pedig a
    teljes űrlapot küldte el. Így az előző kérelem értéke és indoklása átkerült az új
    kérelem hajójára `operator_claimed` eredetként — csendes adatkorrupció. Az
    `openClaim` most az elején az űrlapot `reset()`-eli és üríti a `#claim-reason`
    mezőt, majd a `claimed_values`-t köti rá; az e2e teszt két egymást követő
    kérelemmel ellenőrzi, hogy a második kérelem jóváhagyása nem tartalmazza az első
    kérelem egyetlen értékét sem (`apps/web/tests/e2e/editor-claims.e2e.ts`).

25. **Javítva:** a megosztott audit-trigger `entity_id`-ja mostantól a tábla elsődleges
    kulcsából jön (`db/migrations/versions/20261228_0050_audit_entity_id.py`,
    `db/ddl/schema-source.md`). Mind a 25 `trg_*_audit` trigger `TG_ARGV[0]`-ban
    megkapja a PK-oszlop nevét (`id`, `vessel_id`, `port_id`, `notice_id`, `event_id`,
    `article_id`, `route_id`, `content_key`, `code`), és az `audit_row_change()`
    függvény elsőként azt olvassa; csak a numerikus azonosító kerül a `bigint`
    `entity_id`-ba (a szöveges PK-jú `content_text`, `vessel_type`, `cargo_type` továbbra
    is `NULL`), a `TG_ARGV` nélküli triggerek a régi `COALESCE` sorrenddel működnek
    tovább. A `0045`-ös `SECURITY DEFINER` + `search_path` hardening és a `PUBLIC`
    EXECUTE visszavonása megmaradt. Az új integrációs teszt
    (`test_audit_entity_id.py`) a 25 trigger definíciójában ellenőrzi a PK-argumentumot,
    a `marina`/`berth`/`terminal` (port_id FK), a `vessel_cert`/`vessel_service_period`
    (vessel_id FK) és az `event` (port_id + vessel_id) `UPDATE`/`INSERT`/`DELETE`
    auditjában az `entity_id = <tábla>.id` egyezést, a `*_i18n` tábláknál a szülő
    azonosítóját, valamint a szöveges PK-jú táblák `NULL` `entity_id`-ját és a downgrade
    visszaállítását. *Elfogadás:* `UPDATE marina …` után `audit_log.entity_id = marina.id`,
    a `*_i18n` tábláknál a szülő azonosítója.

### 2.2 Biztonság

6. **Javítva:** a staging és a production compose `api` service-e már nem a teljes
   `.env`-et kapja: a `deploy.sh` `write_app_env` függvénye a
   `DUNA_APP_ENV_FILE`-ba (`/srv/app/app-staging.env` /
   `/srv/app/app-production.env`, 0600) csak az app-szintű allowlistet írja
   (`apps/api/src/duna/config.py` mezői és a watchdog futásidejű változói); a
   `MIGRATION_DATABASE_URL`, a `POSTGRES_PASSWORD`, a `BACKUP_DATABASE_URL`, a
   `PG*` és a `GHCR_*` nem kerül a konténerbe. A watchdog külön, csak-olvasó
   szerepet kapott: a `0049` migráció létrehozza a `vt_watchdog_reader`
   NOLOGIN szerepet (`job_run`, `data_quality_event`, `ais_receiver_site`,
   `vessel_last_position` SELECT, feltételes `pg_stat_statements`), a
   `WATCHDOG_DATABASE_URL` a `create-login-roles.sh`-szal létrehozott `INHERIT`
   LOGIN szerepet használja (a watchdog közvetlenül ezzel kapcsolódik, nem `SET
   ROLE`-lal; a `vt_watchdog_reader` NOLOGIN csoportszerep továbbra is `NOINHERIT`),
   és a `watchdog.py` ezt olvassa először. A script a `GRANT ... WITH INHERIT
   TRUE/FALSE`-szal a PostgreSQL 16+ tagsági opcióját (`pg_auth_members.
   inherit_option`) is beállítja: a puszta `GRANT` a tagságot a LOGIN szerep akkori
   `rolinherit` értékébe rögzíti, és a későbbi `ALTER ROLE ... INHERIT` a meglévő
   tagságot nem írja át (emiatt a watchdog `permission denied for table job_run`
   hibát kapott a NAS-on). A NAS `staging` és `production` env-fájlja megkapta a
   `WATCHDOG_DATABASE_URL`-t.

7. **Javítva:** a production jóváhagyási kapu a `deployments` lekérdezést
   szerveroldalon a SHA-ra szűri (`sha=${SHA}`), és a sikeres deployment
   statusából kinyert Actions futás (`target_url`/`log_url`) workflow-fájlját,
   commitját és eredményét is ellenőrzi: csak a
   `.github/workflows/deploy-production.yml` sikeres futása számít
   jóváhagyottnak. A `build.yml`-ből a `web` job (és vele a `production`
   environment) már a 14. pontban kikerült, így sikeres build-deployment nem
   keletkezik. A `test_nas_production_deploy.py` hamis `gh`-val ellenőrzi az
   elfogadás és az elutasítás eseteit (build-deployment, sikertelen status,
   hiányzó deployment).

8. **Javítva:** a publikus feedback-korlátozó a deployban kötelezően `shared`
   módban fut (a staging és a production compose `api` service-ének
   `environment:` bejegyzése felülírja a `.env` értékét), a `FEEDBACK_LIMITER_*`
   beállítások a `.env.example`-be és a `docs/deployment-first-run.md` 4.4
   szakaszába kerültek. A NAS `/srv/app/.env` és `/srv/app/production.env`
   fájljában a `FEEDBACK_LIMITER_TRUSTED_PROXY_CIDRS` a
   `LOGIN_TRUSTED_PROXY_CIDRS` értékét kapta (staging `192.168.128.5/32`,
   production `192.168.144.5/32`), így a limiter a valódi klienscímet látja, nem
   a Caddy konténerét.

9. **Javítva:** a jelszócsere végponton felhasználóhoz kötött próbálkozás-korlát
   fut a login limiter tábláján (`password_change` hatókör, 15 perces ablak,
   5 próbálkozás; a `0048` migráció bővíti a `login_attempt_limit` `scope`
   CHECK-jét). A limiter a `vt_login_limiter` szereppel kapcsolódik (a
   `vt_password_change` előtt ellenőrizve); a korlát elérése 429 +
   `Retry-After`, a sikertelen jelenlegi jelszó `audit_log` bejegyzést kap
   (`password_change_failed`), a sikeres csere törli a vödröt. A flow a limiter
   konfigurációja nélkül nem indul el (503).

10. **Javítva:** a feedback `vessel_id` ellenőrzése terület-szűrő nélkül futott
    (`apps/api/src/duna/api/v1/feedback.py:90`), így a nem publikált hajók létezése
    kipuhatolható volt (201 vs 404). A keresés a `operating_area == PUBLISHED_AREA`
    feltételt is alkalmazza; a `test_feedback_http_limit.py` a balatoni hajóra 404-et,
    a dunaira 201-et vár.

11. **Javítva:** a `.dockerignore` nem zárta a `.env` és a NAS env-fájlokat. Ma nem
    rétegződik be titok, de bármely jövőbeli `COPY . .` kiszivárogtatná; a `.dockerignore`
    most a `.env`, `.env.*`, `nas-env*.sh` és `nas-production-env.sh` mintákat (minden
    könyvtárban) kizárja.

### 2.3 Üzem

12. **Javítva:** a deploy rollback a korábbi image-ek mellett a sémát is visszaállítja
    (`infra/deploy.sh`, `infra/rollback-nas.sh`). A `deploy.sh` a migráció előtt és
    után is leolvassa az Alembic-revíziót; ha a séma változott, a
    `${DUNA_APP_ENV_FILE}.state` fájlba (`/srv/app/app-staging.env.state` /
    `app-production.env.state`, 0644) írja a korábbi és az új revíziót. Hiba esetén a
    `rollback` a migrációt futtató (új) image-dzsel lefuttatja az
    `alembic downgrade <korábbi revízió>`-t, míg a `rollback-nas.sh` (a `release.sh`
    utólagos ellenőrzésének hibájánál és kézi rollbacknél) a futó api konténer image-éből
    képzett taggel downgradel, majd állítja vissza a régi image-eket. Ha a downgrade
    elbukik, mindkettő figyelmeztet, és a régi image-eket akkor is visszaállítja (a DB az
    új sémán marad, kézi beavatkozás kell). Ha a séma nem változott, a
    `deploy.sh` törli az állapotfájlt. A `test_nas_production_deploy.py` a
    `rollback` függvényt és a teljes deploy-láncot hamis `docker` CLI-vel ellenőrzi
    (a downgrade a régi image visszaállítása előtt, a downgrade-hiba és a revízió-
    mentés esetei), a `test_operations_automation.py` a `rollback-nas.sh`
    séma-downgrade ágát (siker és hiba).

13. **Javítva:** az `infra/deploy-nas.sh` és az `infra/auto-deploy-staging.sh`
    ugyanazzal a kizáró `flock` záral (`/tmp/duna-deploy.lock`, `flock -x`) fut, így a
    kézi és az automatikus deploy nem futhat egyszerre. A cron feladatok mostantól
    részt vesznek a zárban: a `deploy.sh` `install_crontab`-ja a heti mentést
    (`backup.sh`), a napi betöltést (`load-state.sh`), az óránkénti watchdogot
    (`watchdog.sh`) és a heti prune-ot (`prune-images.sh`) `flock -s -w 1800
    /tmp/duna-deploy.lock` megosztott zár alatt indítja — a deploy megvárja a futó
    cron feladatot, a cron feladat pedig nem fut a deploy alatt (a `/opt/duna`
    checkout és a DB nem cserélődik alatta); a megosztott zár miatt a staging és a
    production cronja egymással párhuzamosan futhat. A staging és a production
    továbbra is ugyanazon a `/opt/duna` checkouton osztozik, de a közös zár miatt a
    checkout nem íródik át futó feladat alatt. A `test_nas_production_deploy.py` a
    cron-fájlokban ellenőrzi a megosztott zárat mind a négy feladatra.

14. **Javítva:** a `web` job kikerült a `build.yml`-ből (mindkét környezet a NAS-on
    épül), a `latest` tagek elhagyva; a hiányzó helyi web image esetén a `deploy.sh`
    `exit 1`-gyel leáll, és a `deploy-staging.sh` / `deploy-production.sh`
    `DUNA_WEB_IMAGE_SOURCE=local`-t ad. A compose `WEB_IMAGE_TAG` defaultja
    (`staging-latest`) megmaradt, mert a
    watchdog/smoke/backup compose hívásai nem adnak `WEB_IMAGE_TAG`-ot; a seedelt image
    a `deploy.sh` ellenőrzése miatt nem futhat.

15. **Részben javítva:** a visszaállíthatóság igazolása (`infra/backup.sh`,
    `infra/restore-drill.sh`, `infra/restore-drill-inner.sh`). A `backup.sh` a
    `pg_basebackup` után a `postgres` konténerben `pg_verifybackup`-val ellenőrzi a
    `backup_manifest`-et és a WAL-t (a tar-t ideiglenes könyvtárba csomagolja ki); hiba
    esetén a mentés nem kerül a hostra. A `restore-drill.sh` a legfrissebb teljes
    mentést egy eldobható postgres konténerbe tölti (`--rm`, a futó DB image-ével):
    a mentés három fájlját olvasható másolatként a drill munkakönyvtárába másolja (a
    `full-*` könyvtár `0700 root`, a konténer `postgres` felhasználója másképp nem
    olvasná), majd kicsomagol, `pg_verifybackup`-ot futtat, a szervert csak a saját
    unix socketjén
    indítja, ellenőrzi az alapvető táblákat, az `alembic_version`-t, a referencia-seedet
    (`language` ≥ 3, `vessel_type` ≥ 1) és a `vessel_last_position` nézetet, majd a
    konténert és a munkakönyvtárat törli; az eredményt a `job_run`-ba írja
    (`job_name = 'restore-drill'`, `status = success|failed`, `error_text`), hiba esetén
    nem nulla kóddal lép ki. A cron visszakerült a `deploy.sh` `install_crontab`
    sablonjába (vasárnap 04:47, a 03:17-es mentés után, a megosztott deploy-zárral,
    `/var/log/<prefix>-restore-drill.log`). A mentés opcionálisan külön kötetre is
    másol (`DUNA_OFFSITE_DIR`, 28 napos retencióval; a NAS-on
    `/volumeUSB1/usbshare/duna-offsite`, külön fizikai USB kötet, a `nas-env.sh` /
    `nas-production-env.sh`-ban beállítva). Az RPO/RTO és a visszaállítás lépései a
    `09` 2.4 pontjában dokumentálva: RPO 7 nap a heti teljes mentéssel (a napi
    betöltéssel 24 óra az AIS-adatra), a 14 napos WAL-archívummal a cél ≤ 15 perc
    (`archive_timeout=900`), de a PITR még nincs igazolva; RTO ~30 perc (a drill
    idejéből mérve). *Hátra:* a második telephelyi (távoli) másolat és a mentés
    titkosítása — az USB kötet a lemezkiesés ellen véd, de nem távoli telephely.
    *Elfogadás:* a drill zöld `job_run` sora, a `pg_verifybackup` a mentésben, az
    offsite másolat a külön köteten.

16. **Javítva:** a watchdog A9 mostantól a hiányzó sikeres próbát is jelzi
    (`infra/watchdog/watchdog.py`, `test_watchdog_restore_drill.py`). A `check()` egy
    lekérdezéssel számolja a 8 napon belüli sikertelen (`status <> 'success'`) és
    sikeres (`status = 'success'`) `restore-drill` sorokat; sikertelen sor esetén
    „N sikertelen visszaállítási próba (A9)”, sikeres sor nélkül „8 napja nem volt
    sikeres visszaállítási próba (A9)” a riasztás. A próba a 15. ponttal ütemezve van
    (vasárnap 04:47); a riasztás csatornája változatlanul a cron naplója
    (`/var/log/<prefix>-watchdog.log`) és a nem nulla kilépési kód (a 2026-12-12-i
    döntés: nincs külső csatorna). *Elfogadás:* `job_run` nélkül is riaszt az A9,
    sikeres próba után nem.

17. **Javítva:** az A3 heartbeat-nek van írója. Az új `20261229_0051` migráció
    létrehozza a `bud01` aktív telephelyet (`ais_receiver_site`, a `DUNA` vízszakaszhoz
    és az `own-ais-budapest` forráshoz kötve; a `schema-source.md` is tartalmazza). A
    napi betöltő (`scripts/dev/load_state.py`) a betöltött CSV legfrissebb
    `received_at` időbélyegéből frissíti a forráshoz tartozó aktív telephely(ek)
    `last_seen_at` mezőjét (`GREATEST`, visszafelé nem lép); ha a Pi kiesik és a CSV
    elavul, a mező nem frissül, és az A3 riaszt. A `STALE_RECEIVER_INTERVAL` 30 óra (a
    NAS `.env`-jeiben és a `docs/deployment-first-run.md` 4.4 példájában; a `deploy.sh`
    app-env allowlistje eddig is átadta). Az új integrációs teszt a valódi migrált DB-n
    ellenőrzi a `bud01` sort, a frissítést és a visszafelé nem lépést. *Elfogadás:* a
    `load_state` futása után `ais_receiver_site.last_seen_at` a CSV legfrissebb ideje, a
    watchdog A3 a 30 óránál régebbi értékre riaszt.

18. **Javítva:** a fogadó SQLite-mentést csak sikeres integritás-ellenőrzés után
    tesz elérhetővé a betöltőnek.

19. **Javítva:** a telepítő a mellette lévő boot segédszkriptet telepíti.
    Mindkét telepítési mód a napi state CSV-t küldi boot után.

20. **Javítva:** a `nas_receive_ais.sh` sikeres fogadás után törli a `DEST_DIR`-ben
    a 35 napnál régebbi `ais-*.db` és `state-*.csv` fájlokat (`sudo find` a saját
    mintákra, csak direkt a mappában, szabályos fájlokra; a friss fájlok és a más
    mintájú fájlok érintetlenek). A teszt (`test_nas_receive_ais.py`) a 40 napos
    fájlok törlését, a 2 naposak és az idegen fájl megtartását ellenőrzi. A NAS-on a
    frissített fogadó a `/usr/local/bin/nas-receive-ais.sh`-ba került; a
    2026-12-26-i fájlok még mind a 35 napos ablakban vannak, az első törlés a
    következő fogadásnál az ablakon kívülre kerülő fájlokra fut.

21. **Javítva:** a `start_measurement.sh` beégette a `miklos` felhasználót
    (`scripts/ais-receiver/start_measurement.sh:251,355`): a `User=miklos` és a
    `MIKLOS_HOME=/home/miklos` miatt a script csak ezzel a felhasználóval volt
    telepíthető. A lehúzást futtató felhasználó most a `PULL_USER` (alapból a
    `SUDO_USER`, vagy `miklos`) — az `ais-pull.service` `User=`, a sudoers-szabály és a
    log útvonal (`PULL_HOME`) ebből képződik; az `ais-pull-after-boot.sh` a saját
    home-ját az `id -un`-ból oldja fel.

22. **Javítva:** a telepítő írja a napi és a heti cronbejegyzést; nincs külön elavult sablon.

23. **Javítva:** a napi lehúzás CSV-átvitelként jelenik meg a naplóban.

26. **Javítva:** a teljesítménymérés tesztadatai a `vessel` utolsó pozíciót tároló
    oszlopaiba kerülnek, nem a megszűnt `position` táblába. A katalógusteszt
    hajónévre keres a nem támogatott célállomás-keresés helyett.

27. **Javítva:** a `0036` migráció downgrade-je a `0035`-ös `position` sémát
    állítja vissza (`db/migrations/versions/20261205_0036_drop_position_history.py`):
    a `0001` snapshot `position` definícióját (particionálás `PARTITION BY RANGE (ts)`,
    a havi `position_p20261101` és a `position_default` partíció, a hét névvel
    ellátott CHECK, a `nav_status` és a `source_kind` inline CHECK, a négy FK, a
    `(vessel_id, ts)` elsődleges kulcs, a `geometry(Point,4326)`/`text` dinamikus
    típus), a `0035`-ös `sog_mps` oszlopkommentet, a `position` és a partíciók
    grantjeit (admin, etl, api_client, public_api; az `editor` a `position`-ról,
    a partíciókról pedig a `public_api` és az `editor` visszavonva), valamint a
    `vessel_last_position` nézetet a `position` előzménytáblára (egy `source_kind`
    oszloppal, admin/admin_api/public_api granttel). Az új integrációs teszt
    (`test_drop_position_history_migration.py`) a `0035`-ig migrált sémát
    összehasonlítja a `0036` downgrade utáni sémával (oszlopok, megkötések,
    indexek, partíciók, grantek, kommentek, nézetdefiníció), és ellenőrzi a
    partícióválasztást, a CHECK-eket és a nézetet. *Elfogadás:* a `0036`
    downgrade utáni `\d+ position` megegyezik a `0035`-ig migrált sémával.

28. **Részben javítva:** a staging adat a NAS rendszerkötetén volt (`/srv/app/data`,
    940 MB; `infra/compose/staging.yml:78`, `production.yml:71`, `infra/deploy.sh:36`;
    a `/dev/md0` 7,9 GB). 2026-12-26-án a `/srv/app/data` átkerült a
    `/volume1/docker/duna-staging/data` alá (md5 egyezés; a `/srv/app/data.old`
    megmaradt), a staging API az új mounttal fut, a `nas-env.sh` és a cron `DATA_DIR`
    átállítva. A compose és a scriptek defaultjai a repóban a konkrét
    `/volume1/docker/duna-<env>/{data,backups}` útvonalra változtak (a NAS-on a
    2026-12-26-i staging deployjal élnek); a `nas-env.sh` és a
    `nas-production-env.sh` sablonja a
    repóban van (`infra/nas/`). Hátra: a `/srv/app/data.old` törlése a megfigyelési idő
    után (jóváhagyással). *Elfogadás:* a staging adat a `/volume1`-en,
    a rendszerkötet < 2 GB (a `data.old` törlése után), a napi betöltés zöld —
    [terv](uzemeltetes-ujratervezes.md) 3.1/4.

29. **Részben javítva:** a NAS-on 22 vessel-tracker tag (5 API, 10 web, 5 postgres —
    utóbbiak egy image ID-re) és 11 dangling image volt; a `docker system df`
    2,281 GB visszanyerhetőt mutatott, a build cache 352 MB. 2026-12-26-án elkészült
    az `infra/prune-images.sh` (dry-run alapértelmezés, `--apply`; a futó konténerek
    image-ei + környezetenként a legutóbbi 3 SHA tag + a postgres legutóbbi 1 tagja
    marad; utána `docker image prune -f` és `docker builder prune -f --filter
    until=168h`; a `prune -a` tilos), a heti `duna-prune` cron a `deploy.sh`
    `install_crontab` sablonjában, a `build.yml`-ből a `web` job és a `latest` tagek
    kikerültek, a NAS web buildje már nem ad `latest` taget. A NAS-on a dry-run
    lefutott (12 tag és 11 dangling image a listán), majd az első `--apply`
    2026-12-26 11:13-kor 12 taget és 15 dangling image-et törölt: 10 tag maradt
    (3 api, 1 postgres, 6 web), 0 dangling. A `duna-prune` cron a 2026-12-26-i staging
    deployjal települt (`/etc/cron.d/duna-prune`); az első ütemezett futás 2026-12-27
    06:07. A GHCR-takarítás 2026-12-26-án megtörtént (a `gh` token `read:packages` +
    `delete:packages` scope-jával): 1180 verzióból 1152 törölve (api 447, postgres 446,
    web 260), 405 tagból 12 tag maradt — api 6, postgres 6 (az 5 megtartott build:
    `886f305`, `ba8807b`, `2e2e970`, `cff7967`, `35cad6a`, plusz a közben érkezett
    `1c4cf8e`), a web csomagban 0 tag; a `latest`, `staging-latest`, `production-latest`
    eltűnt. A web csomagban 1 verzió maradt (1663453322): a GitHub nem engedi törölni
    (több mint 5000 letöltés) — dokumentált kivétel. Nyitott: a vasárnapi prune futás
    és a `docker system df` (a NAS-on beragad) helyett a `docker images`-lista
    ellenőrzése. *Elfogadás:* ≤ 3
    tag/környezet, 0 dangling, reclaimable < 500 MB —
    [terv](uzemeltetes-ujratervezes.md) 3.2.

30. **Javítva:** az `apps/api/Dockerfile`-ben a `useradd` a `COPY` elé került, minden
    másolás `COPY --chown=duna:duna`, a `chown -R /app` törölve, az `uv sync --frozen
    --no-dev` (a dev dependency-group kimarad). A NAS-on az új Dockerfile-lal mért image
    **286 MB** (406 MB helyett), a `docker history`-ben nincs 114 MB-os `chown` réteg; a
    staging a 2026-12-26-i deploy óta a 286 MB-os image-en fut (`35cad6a`).
    *Elfogadás:* API image ≤ 300 MB, a smoke zöld —
    [terv](uzemeltetes-ujratervezes.md) 3.3.

31. **Részben javítva:** a `build.yml`-ben a `postgres` és az `api` párhuzamosan
    buildel (a `needs: [postgres]` levéve), a `web` job kikerült (a web image a
    NAS-on épül, a 14. pont szerint), a `latest` tagek elhagyva (csak SHA tag), és a
    `production` environment is kikerült a `build.yml`-ből (a jóváhagyás kizárólag a
    `deploy-production.yml`-é). A módosítás előtti mérés: main build 2m10s, release
    build 4m30s (2m21s jóváhagyási várakozás). A 2026-12-26-i `main` pushra
    (`35cad6a`) a main build 47 s alatt zöld lett (api 32 s, postgres 25 s,
    párhuzamosan), a dokumentációs commit (`cff7967`) buildje 38 s (api 31 s,
    postgres 21 s), így a main build ≤ 60 s teljesült; a `release/nas-production` ág
    `ba8807b` release buildje (run 51960709545) 39 s (api 31 s, postgres 20 s) → a
    release build ≤ 90 s feltétel is teljesült (a jóváhagyási várakozás nélkül). A
    release-gate (a `deploy-production.yml` + `check-production-approval.sh`)
    változatlan — [terv](uzemeltetes-ujratervezes.md) 3.3.

32. **Javítva:** elkészült az `infra/release.sh` + a `just release-staging` /
    `just release-production [<sha>]` (preflight: a SHA a `main`-en / `release/*`
    ágon, a `build.yml` zöld futása, production esetén a
    `check-production-approval.sh`; a futó image tagek mentése; a
    `infra/deploy-nas.sh`; külső ellenőrzés: site URL, katalógus `meta.total`,
    health; hiba esetén az `infra/rollback-nas.sh` a mentett tagokkal), az
    `infra/auto-deploy-staging.sh` (staging timer: `origin/main` + GHCR manifest,
    `flock`) és a `deploy-nas.sh` közös zára (`/tmp/duna-deploy.lock`); a
    production deploy után a `deploy-nas.sh` a `/opt/duna` checkoutot a `main`-re
    állítja vissza. A NAS-on a `/etc/cron.d/duna-auto` és az
    `infra/auto-deploy-staging.sh` telepítve (a `main`
    == a futó SHA mellett nem deployol). A `deploy-production.sh` API-only + web
    build hibáját a `release.sh` rollbackje kezeli. Az első éles auto-deploy
    2026-12-26 11:30–11:52 között lefutott (`f35194e` → `35cad6a`), a staging
    egészséges (API 286 MB, web 78,6 MB, katalógus 258 hajó), a
    `/etc/cron.d/duna-prune` települt. A második auto-deploy 12:00–12:12 között
    (`35cad6a` → `cff7967`, web build 179,3 s), a `release.sh staging` éles próbája
    12:27–12:35 között sikeresen lefutott (preflight, tagek mentése, deploy, külső
    ellenőrzés 1/3; web build 176,4 s). A rollback szimuláció a stagingen exit 0-val
    lefutott (az api és a web a `cff7967`-en, a postgres a `2e2e970`-en maradt, a
    health és a katalógus zöld; a következő cron a `2e2e970`-re, majd a `ba8807b`-re
    deployolt). A `release/nas-production` ág a `ba8807b`-n (a `f35194e`-ről
    fast-forward, 7 commit), a release build 39 s; a `deploy-production.yml`
    (`--ref release/nas-production`, run 51962706883) a `production` environment
    jóváhagyása után (deployment #8863757927, `success`) 40 s alatt zöld lett, a
    deploy lépést azonban a LAN elérhetetlensége miatt figyelmeztetéssel kihagyja. A
    `release.sh production` a `f35194e`-re (14:26–14:35) és a `ba8807b`-re
    (17:45–17:56) sikeresen lefutott (ellenőrzés 1/3: `health=1 site=200
    katalógus=258`), a `ba8807b` deploy után a `/opt/duna` checkout automatikusan
    visszaállt a `main`-re. A `release/nas-production` ág ezután a `1c4cf8e`-re
    frissült; a `1c4cf8e` production kiadása 20:50–21:03 között futott (deployment
    #8868156895, `success`; web build 220,9 s, 1140 oldal; ellenőrzés 1/3), a
    `/opt/duna` checkout a `main`-re (`5056544`) állt vissza; a production a
    `1c4cf8e`-n, a staging a `5056544`-ön fut. *Elfogadás:* egy parancs, szimulált hiba
    után a korábbi image visszaáll, a gate (`check-production-approval.sh`) változatlan —
    [terv](uzemeltetes-ujratervezes.md) 3.4.

## 3. P1 – rövid táv (helyesség és használhatóság)

### 3.1 Szerkesztő

- **Javítva:** optimista zárás a `PATCH /vessels/{id}`-en. A `VesselEditingView` új
  `updated_at` mezőt kap (`apps/api/src/duna/schemas/vessel.py:325-329`), a `PATCH`
  teste a `VesselFieldUpdate.expected_updated_at` mezőben várja vissza
  (`apps/api/src/duna/api/editor_vessels.py:127`), a `patch_vessel_fields` a hajósort
  `SELECT ... FOR UPDATE`-dal olvassa, és eltérő `updated_at` esetén `"conflict"`-ot ad
  (`apps/api/src/duna/services/vessel_editor.py:286`), amiből a végpont 409
  `Vessel was modified by another editor` válasz lesz (`editor_vessels.py:268`). A
  `vt_vessel_editor` szerep megkapta a `SELECT (updated_at)` jogot
  (`db/migrations/versions/20261230_0054_vessel_updated_at_grant.py`). A kliens
  (`apps/web/src/scripts/editor-vessel-sheet.ts`) csak a módosult mezőket küldi
  (`computeChanges`), és a betöltéskori `updated_at`-et küldi `expected_updated_at`-ként;
  a 409-et üzenettel jelzi. Teszt: `test_an_outdated_edit_is_rejected_with_conflict`
  (`apps/api/tests/integration/test_vessel_editor.py`). *Elfogadás:* elavult adatlap
  mentése 409, a másik szerkesztő friss adatai megmaradnak.
- **Javítva:** a konfliktusdöntés csak a ténylegesen jelen lévő originök közül választ: a
  nem létező origin `InvalidFieldValueError` (422) a `decide_conflict`-ben
  (`apps/api/src/duna/services/vessel_editor.py:906`). A „mindkettő" döntés az új
  `vessel_conflict_resolution` táblába upsert-ol
  (`db/migrations/versions/20261230_0052_vessel_conflict_resolution.py`), és
  `conflict_decision`/`both` auditot ír; a `vessel_data_origin_conflicts` nézet kizárja
  a mezőt, amíg a feloldás `resolved_at >= max(observed_at)` (újabb aktív eredet
  újranyitja), a nem-both döntés pedig törli a feloldást. Teszt:
  `test_both_values_stay_current` és a hiányzó origin 422-es esete
  (`apps/api/tests/integration/test_vessel_editor.py`).
- **Javítva:** a CSV-import `skipped` értéke a validáción elesett sorokat is számolja
  (`max(records - written, 0)`, `apps/api/src/duna/services/csv_import.py:90`); a névhez
  (`name.hu`) is készül origin- és ütközéskezelés (`csv_import.py:237`), és az ütközés a
  konfliktuslistában jelenik meg; az üzemeltető-keresés a `legal_name`-re egyértelmű
  találatot kér: nincs → `unknown_operator`, több → `ambiguous_operator`
  (`csv_import.py:81,140`). A `vt_vessel_editor` megkapta az `operator.id` és `port.id`
  SELECT jogot (`20261230_0054_vessel_updated_at_grant.py`). Tesztek:
  `test_an_ambiguous_operator_skips_the_row`,
  `test_the_name_origin_surfaces_a_conflict_with_an_existing_origin`
  (`apps/api/tests/integration/test_vessel_import.py`).
- **Javítva:** numerikus validáció: a `_normalize_numeric`
  (`apps/api/src/duna/services/vessel_editor.py:218`) a `[0-9]+(?:\.[0-9]+)?` alakot
  fogadja el (alsó korlát, negatív és kitevős alak tiltva), legfeljebb két tizedesre,
  `Decimal` + `InvalidOperation` esetén `InvalidFieldValueError` (422), `is_finite()`
  és `NUMERIC_MAXIMA` ellenőrzéssel; a nem létező `operator_id`/`home_port_id` a
  `validate_relation_references` (`vessel_editor.py:247`) miatt 422 (nem 503). Teszt:
  `test_invalid_numeric_forms_and_unknown_relations_are_rejected`.
- **Javítva:** a `PATCH /vessels/{id}/i18n` `name: null` kérése meglévő fordításnál 422
  (`apps/api/src/duna/services/vessel_editor.py:564`), és nem írja felül az origin
  snapshotot. Teszt: `test_clearing_the_name_of_an_existing_translation_is_rejected`.
- **Javítva:** a `GET /vessels/{id}` `fields` térképe tartalmazza az `operator_id` és a
  `home_port_id` értékeket (`vessel_editor.py:642-655,718`). Teszt: a szerkesztői
  integrációs teszt a `fields`-ben ellenőrzi mindkettőt.
- **Javítva:** a claim jóváhagyása és elutasítása kitölti a `handled_by`-t
  (`apps/api/src/duna/services/claim_editor.py:226,276`); a zárolt SELECT után a nem
  `new` státusz `"already_handled"` → 409 (`claim_editor.py:185,232,292`), nem 404. A
  `vt_vessel_editor` megkapta a `feedback.handled_by` UPDATE jogot
  (`db/migrations/versions/20261230_0053_feedback_handled_by_grant.py`). A kliens a
  409-et külön üzenettel jelzi. Teszt: `test_a_handled_claim_is_reported_as_a_conflict`
  (`apps/api/tests/integration/test_claim_editor.py`).
- **Javítva:** a `content_text` fordítás: az `update_translation(..., demote=False)`
  (`apps/api/src/duna/services/translation_editor.py:67`) a publikált fordítás írását
  `"published_locked"` → 409 válasszal zárja, hacsak a kérés nem tartalmaz
  `demote: true`-t; minden írás `reviewed_by = NULL`-lal történik (`:124`). A
  `publish_translation` csak `review` státuszból publikál (`:155,192`), különben
  `"not_reviewable"` → 409. Az `editor_translations.py` a `TranslationText.demote`
  mezőt kapja és dokumentálja a 409-et. Tesztek:
  `test_only_a_translation_in_review_can_be_published`,
  `test_a_published_translation_needs_explicit_demotion`
  (`apps/api/tests/integration/test_translation_editor.py`).
- **Javítva:** egységes `entity_id` a tanúsítvány-auditnál: az `add_vessel_certificate`
  `INSERT ... RETURNING id`-val rögzíti a tanúsítvány azonosítóját
  (`apps/api/src/duna/services/vessel_editor.py:739`), ugyanúgy, mint a törlés; a
  tesztek mindkettőnél a tanúsítvány `id`-jét várják.
- **Javítva:** a nyilvános `claimed_values` kulcsai: a `FeedbackCreate` validátor elveti
  az ismeretlen kulcsot (422, `apps/api/src/duna/schemas/vessel.py:401`), a
  `_decode_claimed` csak a `CLAIM_VALUE_FIELDS` kulcsokat tartja meg
  (`claim_editor.py:322`), a kliens (`apps/web/src/scripts/editor-claims.ts`) pedig csak
  a `VALUE_FIELDS` kulcsokat prefill-ezi és listázza. Teszt:
  `apps/api/tests/unit/test_feedback_schema.py`.
- **Javítva:** a publikált `content_text` fordítás mentése nem minősül csendben vissza:
  a 8. pont szerinti `demote` nélkül 409 `Published translation requires explicit
  demotion`, `demote: true` mellett `reviewed_by = NULL`-lal ír. A review által
  hivatkozott `apps/web/src/scripts/editor-translations.ts` a későbbi refaktorokkal
  megszűnt; a `szerkeszto/forditasok.astro` a `VesselSheetPage mode="missing"`-t
  mountolja, a hajófordítást (`vessel_i18n`) pedig a `PATCH /vessels/{id}/i18n` kezeli
  (5. pont), ahol nincs publikált állapot.
- **Javítva:** a szerkesztői műveletek nem futnak elavult kijelölésre: az
  `editor-claims.ts` `decide()` a token-kérés előtt rögzíti a kérelem azonosítóját és a
  beküldendő adatokat, majd a token és a válasz után csak akkor folytatja, ha még
  ugyanaz a kérelem van nyitva (`current?.id === claimId`); az `openClaim()` eldobja a
  lassú választ, ha közben másik kérelem nyílt meg. A 409-et külön üzenet jelzi. A
  hajószerkesztő `save()`-e (`apps/web/src/scripts/editor-vessel-sheet.ts:1054`) már így
  jár el (a `readEditorSession` után `if (editing?.id !== vesselId) return;`). E2E teszt:
  `a claim opened while the token loads does not receive the old decision`
  (`apps/web/tests/e2e/editor-claims.e2e.ts`).
- **Új:** üzemeltető-karbantartó szerkesztői menüpont (`/szerkeszto/uzemeltetok/`, a
  munkafelület „Üzemeltetők karbantartása” kártyája): a szerkesztő listázhatja,
  keresheti és módosíthatja az üzemeltetők törzsadatait (`legal_name`, `country_code`,
  `website`, `founded`) és a nyelvi szövegeiket (`operator_i18n.display_name`,
  `description`). A DB-írás a külön `vt_operator_editor` NOLOGIN szerepen fut
  (`db/migrations/versions/20261231_0057_operator_editor_role.py`,
  `OPERATOR_EDITOR_DATABASE_URL` / `duna_operator_editor` LOGIN szerep), az API
  (`GET /api/admin/v1/operators`, `GET/PATCH /api/admin/v1/operators/{id}`,
  `apps/api/src/duna/api/editor_operators.py`,
  `apps/api/src/duna/services/operator_editor.py`) szerkesztői munkamenetet és CSRF-et
  kér; az `operator` változásokat a `trg_operator_audit` trigger, az `operator_i18n`
  sorokat kézi `audit_log` bejegyzés naplózza. Tesztek:
  `apps/api/tests/integration/test_operator_editor.py` (API) és
  `apps/web/tests/e2e/editor-operators.e2e.ts` (web).
- **Új:** a szerkesztői felület jelzi a bejelentkezett fiókot: a
  `GET /api/admin/v1/csrf` válasz `email` és `role` mezőt is ad
  (`apps/api/src/duna/api/auth.py` `EditorCsrfToken`, `EditorIdentity`), a
  `vt_session_reader` SELECT jogot kapott az `app_user.email` oszlopra
  (`db/migrations/versions/20261231_0058_session_reader_email.py`,
  `db/ddl/schema-source.md`, `schema-v1.1.sql`). A közös szerkesztői fejléc
  (`apps/web/src/components/EditorHeader.astro`,
  `apps/web/src/scripts/editor-session-header.ts`) minden szerkesztői oldalon
  (a munkafelülettől a hajóadatlap-szerkesztőig) a bejelentkezett e-mail-címet és
  szerepet mutatja, a „Bejelentkezés” linket pedig csak kijelentkezett (401-es)
  állapotban jeleníti meg; a korábbi statikus „Bejelentkezés” linkek és a
  munkafelület `#dashboard-login` eleme elkerültek. Tesztek:
  `apps/api/tests/integration/test_editor_session.py`,
  `apps/web/tests/e2e/editor-dashboard.e2e.ts`,
  `apps/web/tests/e2e/editor-operators.e2e.ts`.
- **Javítva:** az üzemeltetők karbantartása felület (`/szerkeszto/uzemeltetok/`)
  felhasználóbarátabb: kétoszlopos munkaterület (mobilon egymás alatt), magyar
  országnevek és zászló a listában és az országválasztóban, nyelvi fülek
  (magyar/angol/német) hiány- és módosításjelzéssel, mentetlen módosítás kijelzése,
  a Mentés és a Mégse csak módosításkor aktív, megerősítés másik üzemeltetőre
  váltáskor és `beforeunload` védelem, kliensoldali validáció mezőnkénti
  hibaüzenettel és fókuszálással, leírás karakter-számláló, a keresés törlése
  gomb. Teszt: `apps/web/tests/e2e/editor-operators.e2e.ts`.

### 3.2 Publikus felület

- **Javítva:** a cikkek szekció elérhető: a cikkek lista `noindex`-e lekerült, a
  `<head>` canonical és `hreflang` alternates linkeket kapott
  (`apps/web/src/pages/[lang]/cikkek/index.astro`), a sitemap pedig tartalmazza a
  `/{lang}/cikkek/` oldalakat (`apps/web/src/lib/sitemap.ts`). A katalógus oldal
  intrójában lévő „Cikkek · Üzemeltetők” linkek 2026-12-27-én, a felhasználó kérésére
  elkerültek a `hajok.astro`-ból (a build teszt kifejezetten a linkek hiányát
  ellenőrzi a katalógus oldalon). Teszt: a build teszt a cikkek oldal
  canonical/hreflang linkjeit, a katalógus linkjeinek hiányát és a sitemap-bejegyzést
  ellenőrzi.
- **Javítva:** az üzemeltetői lista és a flottaoldal befelé mutató linket kapott: a
  hajóadatlap üzemeltetőlinkje (`vesselOperatorLink`, `apps/web/src/lib/vessel.ts`)
  innentől a flottaoldalra (`operatorFleetPath`) mutat; a lista és a flottaoldal
  `noindex`-e lekerült, canonical és `hreflang` alternates került a `<head>`-be
  (`uzemeltetok/index.astro`, `uzemeltetok/[id].astro`), és a sitemap tartalmazza a
  `/{lang}/uzemeltetok/` lista- és flottaoldalakat (nyelvenként, ahol elérhetők). A
  katalógus oldal intrójából az üzemeltető listára mutató link 2026-12-27-én elkerült.
  Teszt: build teszt (operátor link, canonical/hreflang, sitemap).
- **Javítva:** a kezdőlap `SearchAction` JSON-LD-je és a többnyelvű kezdőlap mondatai már
  nincsenek a repóban: az `apps/web/src/pages/index.astro` 301-gyel a `/hu/duna/hajok/`-ra
  irányít (`f35194e` óta), a `SearchAction` JSON-LD és a `lang` attribútumos mondatok is
  eltávolításra kerültek. A pont az `index.astro` jelenlegi állapotában nem értelmezhető.
- **Javítva:** saját 404 oldal: új `apps/web/src/pages/404.astro` (`dist/404.html`,
  magyar szöveggel, katalógus- és kereséslinkkel, `noindex`-szel), és az nginx
  `error_page 404 /404.html` + `location = /404.html` (`internal`, `no-cache`) az
  `infra/docker/nginx/default.conf`-ban; a 404 státusz megmarad. Teszt: a build teszt a
  `404.html` tartalmát és linkjeit ellenőrzi.
- **Javítva:** akadálymentesség: a keresés táblázat fejlécei `scope="col"`-t kaptak
  (`apps/web/src/pages/[lang]/[area]/kereses.astro`); a többnyelvű kezdőlap mondatainak
  `lang` attribútuma a kezdőlap 301-es átirányítása miatt nem értelmezhető (lásd a
  `SearchAction` pontot).
- **Javítva:** a `SearchBar` `area` propja használatban van: az űrlap actionje
  `/${lang}/${area}/kereses/`, az alapértelmezett `area` a `duna`
  (`apps/web/src/components/SearchBar.astro`); a `[lang]/kereses.astro` `{lang}`-gal
  (duna), a `[lang]/[area]/kereses.astro` `{lang} {area}`-val hívja.
- **Javítva:** az élő hajóadatlap a buildkori állapotot `data-live-state` attribútumban
  kapja (`apps/web/src/pages/[lang]/hajos/[slug].astro`, `vesselLiveState` a
  `apps/web/src/lib/vessel.ts`-ben); a `vessel-live.ts` a válasz állapotkulcsát a
  snapshot-tal (majd az előző válasszal) veti össze, és csak a változott részeket írja a
  DOM-ba (pozíció, vétel, hely, pozíciós sorok, nyers AIS-mérések, képek). Ha a válasz
  azonos a buildkorival, a DOM érintetlen marad. Tesztek:
  `leaves the DOM untouched when the live response matches the build snapshot`,
  `updates only the changed part of the DOM` (`apps/web/tests/vessel-live.test.ts`).

### 3.3 API

- **Javítva:** egységes hibaformátum az 500-ason is: a `report_unexpected_error`
  (`apps/api/src/duna/main.py`) `application/problem+json` választ ad (`type`, `title`,
  `status`, `detail`, `instance`) a kivétel szövegének kiadása nélkül. A CORS-fejléceket
  a `_cors_error_headers` pótolja (a `ServerErrorMiddleware` kívül fut a
  `CORSMiddleware`-en): engedélyezett `Origin` esetén `Access-Control-Allow-Origin` és
  `Access-Control-Allow-Credentials: true`, minden `Origin`-nál `Vary: Origin`; a
  szerkesztői útvonal `Vary: Cookie`-ja `Cookie, Origin`-re egészül ki, a cikk-útvonal
  `Cache-Control: no-store`-ja megmarad. Teszt: `apps/api/tests/unit/test_api_errors.py`.
- **Javítva:** az OpenAPI hiányzó válaszai és cookie-s security sémája: a
  `vt_session` süti `EditorSession` `apiKey` (cookie) security scheme-ként jelenik meg
  (`editor_session_cookie`, `apps/api/src/duna/api/auth.py`), a `Security(...)`
  függőségek miatt minden szerkesztői végpont `security: [{"EditorSession": []}]`-t kap
  (a bejelentkezés nem), és a cookie-paraméter kikerül a paraméterlistából. Dokumentált
  hibaválaszok: a bejelentkezés `401/403/413/422/429/503`, a `csrf` `401/503`, a
  szerkesztői visszajelzés lista és részlet `401/403/503` (+`404`), a nyilvános
  `POST /api/v1/feedback` `404/413/429/503` (a `ProblemDetail` sémával,
  `apps/api/src/duna/schemas/common.py`, `apps/api/src/duna/api/problems.py`), a
  `/health` `503`-at. Az `openapi.json` és a generált kliens újragenerálva. Teszt:
  `apps/api/tests/unit/test_openapi_contract.py`.
- **Javítva:** az üres opcionális kapcsolat- és titokérték `None`: a `Settings`
  `EMPTY_AS_NONE_FIELDS` mezőit egy `mode="before"` validátor alakítja `None`-ná
  (`apps/api/src/duna/config.py`); a `feedback_limiter_trusted_proxy_cidrs` és a
  `login_trusted_proxy_cidrs` kimarad, mert ott az üres string érvényes konfiguráció
  (nincs megbízható proxy). A `lifespan` az `anon`, az `admin` és a `feedback_reader`
  engine létrehozását külön `try/except (ValueError, ArgumentError)` alá vonja, hibánál
  naplóz és a factory `None` marad (a végpont 503-at ad) ahelyett, hogy az API el sem
  indulna. Teszt: `apps/api/tests/unit/test_settings.py`.
- **Javítva:** minden bigint path- és query-paraméter felső korlátot kapott: a közös
  `MAX_INT64` (`apps/api/src/duna/domain/limits.py`) a `PageNumber`/`PageSize` mellett a
  hajó (`id`, `photo_id`), az `operator`, a kikötő (`id`), a zsilip (`id`) és a
  `waterway_id` paraméterekre is (`apps/api/src/duna/api/v1/vessel.py`,
  `reference.py`, `pagination.py`); a `FeedbackCreate.vessel_id` test-mező is
  `le=MAX_INT64` (`apps/api/src/duna/schemas/vessel.py`). Teszt:
  `test_openapi_contract.py::test_bigint_parameters_have_an_upper_bound`,
  `test_feedback_schema.py`.
- **Javítva:** a nyilvános visszajelzés kérésméret-korlátja `32 KiB`
  (`FEEDBACK_MAX_BODY_BYTES`), a `FeedbackBodyLimitMiddleware`
  (`apps/api/src/duna/main.py`) a `Content-Length`-et előre ellenőrzi, a streamben
  számolja a bájtokat, és 413 `application/problem+json` választ ad (a CORS-middleware
  belsejében, így a CORS-fejlécek is ott vannak). A `claimed_values` validátor elveti a
  nem véges (`NaN`/`Infinity`) és a `±1e9`-nél nagyobb számokat, valamint a
  100 karakternél hosszabb szöveget (`MAX_CLAIMED_VALUE_LENGTH`,
  `MAX_CLAIMED_NUMBER`, `apps/api/src/duna/schemas/vessel.py`). Tesztek:
  `apps/api/tests/unit/test_feedback_body_limit.py`, `test_feedback_schema.py`.
- **Javítva:** egységes, kisbetű-normalizáló `lang` típus
  (`apps/api/src/duna/api/params.py`): a `LanguageCode` a validáció előtt levágja és
  kisbetűsíti a kódot, majd kétbetűs kisbetűs kódot vár (`^[a-z]{2}$`); a `Language`,
  a `LanguagePath` és a `SupportedLanguage` (cikkek: `hu|en|de`) ezt használja. Minden
  publikus és szerkesztői végpont (hajó, kereső, tartalom, referencia, cikkek,
  fordításszerkesztő path és a hajófordítás törzse) ezt a típust kapta. Az
  `expressions.py` minden nyelvi kifejezése ugyanazt a `language_order` láncot használja
  (kért → `en` → `hu` → bármely más elérhető fordítás), a leírás/típus/kategória
  egyedi `lang IN (lang, en, hu)` szűrői eltűntek, így a név/üzemeltető/kikötő és a
  többi mező viselkedése azonos. Teszt: `test_language_params.py`; a meglévő
  hajó/referencia/cikk tesztek változatlanul zöldek.
- **Javítva:** a `/health` egyszeri, timeoutos engine-nel dolgozik
  (`apps/api/src/duna/db/session.py`: `_health_engine_for`, `HEALTH_TIMEOUT_SECONDS = 2`,
  `connect_timeout` és `statement_timeout`), hiba esetén nem 500-at dob, hanem
  `{"status": "unavailable", "database": "unavailable"}`-t ad, amit a végpont 503-mal és
  JSON-törzzsel fordít le (`HealthStatus`, `apps/api/src/duna/main.py`). Teszt:
  `apps/api/tests/unit/test_health.py`.
- **Javítva:** a hajó al-erőforrásai valóban lapoznak: az `aliases`, `ownership`,
  `certificates`, `identifiers`, `data-origin` végpontok `page`/`per_page` paramétert
  kapnak (`PageNumber`/`PageSize` + `validate_page_offset`), a közös
  `paginate` (`apps/api/src/duna/api/v1/pagination.py`) vágja az oldalt és valódi
  `PageMeta`-t ad (`total`, `page`, `per_page`, `has_more`). Teszt: a meglévő
  al-erőforrás tesztek + `test_openapi_contract.py`.
- **Javítva:** az API image CMD-je `--no-proxy-headers`-t kapott
  (`apps/api/Dockerfile`), így a `uvicorn` nem írja át a kliens címét a proxy-fejlécek
  alapján, az a socket peer marad. Teszt:
  `test_api_image_contents.py::test_the_api_command_keeps_the_socket_peer_as_the_client_address`.

### 3.4 Adatmodell

- A `VesselOwnership` elsődleges kulcsa a modellben is `(vessel_id, valid_from)` legyen
  (`apps/api/src/duna/db/models.py:370-375`); a `check_models` egészüljön ki
  PK-összevetéssel.
- **Javítva:** a `VesselOwnership` elsődleges kulcsa `(vessel_id, valid_from)`, az
  `operator_id` csak idegen kulcs (`apps/api/src/duna/db/models.py`). A
  `scripts/ci/check_models.py` a `pg_index`-ből olvasott DB-PK-kat is összeveti a
  modellek `primary_key` oszlopaival (`db_schema()`, `model_primary_keys()`), és
  eltérésnél hibával leáll. Tesztek: `test_primary_key_drift_fails`,
  `test_model_primary_keys_are_compared_by_column_set`
  (`apps/api/tests/unit/test_check_models.py`).
- Az `AppUser.password_change_required`, valamint a `Port.created_at`, `updated_at` és
  `geom` oszlopok felvétele a modellekbe (`apps/api/src/duna/db/models.py:473-503`).
- **Javítva:** az `AppUser` megkapta a `password_change_required` mezőt, a `Port` pedig a
  `created_at`, `updated_at` és `geom` oszlopot; utóbbi a saját `Geometry`
  `UserDefinedType`-tal `geometry(Point,4326)` típusú
  (`apps/api/src/duna/db/models.py`). Tesztek:
  `test_model_columns_include_db_only_columns`, `test_geometry_type_renders_postgis_spec`.
- A `position` bejegyzés kikerül a `PARTITIONED_TABLES` nyilvántartásból
  (`apps/api/src/duna/ingest/partitions.py:11-14`).
- **Javítva:** a `PARTITIONED_TABLES` már nem tartalmazza a `position`-t (a tábla a
  `0036` migrációval megszűnt): csak az `ais_message_raw` (`received_at`) és a
  `water_level` (`ts`) partícióit tartja nyilván
  (`apps/api/src/duna/ingest/partitions.py`); a `test_partitions.py` a nyilvántartást és
  a `position` elutasítását is rögzíti.

### 3.5 Betöltők és CI-segédszkriptek

- A heti `last_geom` UPDATE mindig 0 sort érint; a heti betöltő sosem ír `last_geom`-ot, a
  napi igen.
- **Javítva:** a heti `load_positions` a lapos mezőket és a `last_geom`-ot egyetlen
  `UPDATE ... FROM`-ben írja (`update_last_positions_from_stage` a közös
  `apps/api/src/duna/services/loader_common.py`-ban), a külön, mindig 0 sort érintő
  UPDATE elmaradt. A `last_geom` típusát a `last_geom_is_geometry` (`to_regclass('vessel')`
  + `pg_attribute`/`format_type`) dönti el: PostGIS `geometry` esetén
  `ST_GeomFromText(:wkt, 4326)`, PostGIS nélküli `text` oszlopnál nyers WKT. Teszt:
  `test_positions_stream_and_replay_transactionally`
  (`apps/api/tests/integration/test_measurement_quality.py`), amely a legfrissebb
  pozíció `last_geom`-ját is ellenőrzi.
- A pozíció nélküli vagy rossz koordinátájú frissebb sor kitörli a lapos
  pozícióértékeket, a `last_geom`-ot viszont nem.
- **Javítva:** a napi betöltő csak érvényes `lat_e7`/`lon_e7` esetén hívja az
  `update_last_position`-t, és a vétel frissessége (`last_ais_received_at`) a pozíciótól
  függetlenül, `GREATEST`-tel frissül (`update_last_reception`); így a frissebb, rossz
  koordinátájú sor nem törli a korábbi pozíciót, és a lapos mezők a `last_geom`-mal
  együtt mennek. A heti betöltő ugyanazt a szabályt használja. Teszt:
  `test_a_fresh_invalid_position_keeps_the_stored_position`
  (`apps/api/tests/integration/test_state_loader.py`).
- A `course`/`heading` 360.0 érvényesnek számít a heti betöltőben, de a DB `CHECK`
  `< 360`, így egy érték az egész heti pozíció-tranzakciót elbuktatja.
- **Javítva:** mindkét betöltő a közös `sanitize_number(..., inclusive_max=False)`-t
  használja a `course`/`heading` mezőkre (a `load_measurement.py` `_sanitize`-je vékony
  delegáló), így a 360.0 → `None`, a DB `CHECK` nem bukhat el. Teszt:
  `test_positions_drop_the_invalid_course_and_heading_values`
  (`apps/api/tests/integration/test_measurement_quality.py`), valamint
  `test_sanitize_number_rejects_the_upper_bound_for_angles`
  (`apps/api/tests/unit/test_state_loader.py`).
- A `job_run` mindig `success`, hibás vagy üres futásnál nincs sor, így a watchdog A2 soha
  nem riaszt a `load_state`-re.
- **Javítva:** a `load_state` minden futása ír `job_run` sort (`_record_job_run`):
  sikeres futás `success` (`rows_in`/`rows_out`), a 0 hajót betöltő futás `failed`
  (`No vessels were loaded from the CSV`), a kivétellel vagy `SystemExit`-tel megszakadt
  futás külön tranzakcióban `failed` (`error_text` a hiba típusával és üzenetével), majd
  az eredeti kivétel újradobva. Teszt: `test_the_state_loader_records_the_job_run`
  (`apps/api/tests/integration/test_state_loader.py`).
- A `to_int` NaN/Inf bemenetre kivételt dob, így egy hibás CSV-cella megszakítja a teljes
  napi betöltést.
- **Javítva:** a közös `to_float` és `to_int` a nem véges (NaN/Inf/túlcsorduló) és nem
  szám értéket `None`-ná alakítja, nem dob kivételt; mindkét betöltő ezt használja.
  Tesztek: `test_to_int_rejects_the_non_finite_values`,
  `test_to_float_rejects_the_non_finite_values` (`apps/api/tests/unit/test_state_loader.py`).
- A betöltő-logika duplikált, és a két példány már elcsúszott.
- **Javítva:** a közös segédek az `apps/api/src/duna/services/loader_common.py`-ba kerültek
  (numerikus szanálás, MMSI-szűrő, hajótípus-seed, `vessel_slug`/`sort_name`,
  megfigyelés- és méretgyűjtés/flush, pozíciófrissítés); a `scripts/dev/load_state.py` és
  a `scripts/dev/load_measurement.py` innen importál, a helyi duplikátumok törölve, a régi
  belső függvénynevek vékony delegáló wrapperek maradtak. A modul mypy stricthez típusozott.
- A `seed_build_catalogue.py` nem idempotens: a `vessel` beszúrás a `slug` egyedi kulcson
  ütközik újrafuttatáskor.
- **Javítva:** a `scripts/ci/seed_build_catalogue.py` minden lépése select-or-insert +
  `ON CONFLICT DO NOTHING` (operator, `operator_i18n`, vessel `slug` szerint,
  `vessel_i18n`, `vessel_identifier`), a záró pozíció-UPDATE a `slug` alapján fut;
  újrafuttatva nem duplikál és nem ütközik. Teszt: `test_the_build_catalogue_seed_is_idempotent`
  (`apps/api/tests/integration/test_seed_build_catalogue.py`).

### 3.6 DB séma, migrációk és DDL-eszközök

- Részben végrehajtott migráció: a `0001` DDL külön `psql` autocommit folyamatban fut,
  miközben az Alembic verziófrissítés és a `0002`+ migrációk az `env.py` egyetlen
  tranzakciójában vannak (`db/migrations/env.py:73-76`,
  `db/migrations/versions/20241124_0001_initial_schema.py:48-55`, `:267`). Ha egy későbbi
  migráció elbukik, a `0001` sémája commitolva marad, az `alembic_version` visszagördül,
  az újrafuttatás pedig „already exists" hibát ad; a `db/migrations/README` csak a
  részben végrehajtott `0001`-et ismeri el. *Lépés:* `transaction_per_migration=True`,
  vagy a `0001` fusson egyetlen tranzakcióban; a README rögzítse a
  `stamp 20241124_0001` utáni újrafuttatást.
- **Javítva:** a `db/migrations/env.py` `run_migrations_online()`-ja
  `transaction_per_migration=True`-szel fut (minden revízió a saját tranzakciójában
  commitol), a `0001` `_run_sql()`-ja pedig `psql --single-transaction`-nel futtatja a
  pillanatképet (a leírásban nincs explicit `BEGIN`/`COMMIT` és `CONCURRENTLY`, a
  digest változatlan), így egy hiba nem hagy részben alkalmazott `0001` sémát. A
  `db/migrations/README` a legutolsó revíziót (`0056`) és a
  `alembic stamp 20241124_0001` utáni újrafuttatást is rögzíti.
- A `schema-source.md` seedje elmarad a migrációk által létrehozott referenciadatoktól
  (`db/ddl/schema-source.md:2915-2929`, `:3035-3129`, `:2751-2790`, `:2835-2870` vs.
  `db/migrations/versions/20261220_0043_vessel_categories.py:286,289,320,323` és a `0031`
  angol sorai). A forrásból olvasó eszközök (`scripts/dev/load_state.py:428`,
  `scripts/dev/load_measurement.py`, `scripts/ais-receiver/make_type_case.py:27`) szűkebb
  készletet látnak, mint egy migrált DB. *Lépés:* a seed szinkronizálása a `0031`/`0043`
  végállapotával, vagy a seed kivétele a generált DDL-ből.
- **Javítva:** a `db/ddl/schema-source.md` seedje a migrációk (`0031`, `0038`, `0043`,
  `0046`) végállapotát tartalmazza: a `waterway_i18n`, `river_section_i18n`, `basin_i18n`,
  `cargo_type_i18n`, `operator`, `operator_i18n`, `vessel_category_i18n` és a
  `vessel_type_i18n` (a hu blokk után új en és de blokk) sorai megegyeznek a migrált
  DB-vel (a 19 referenciatábla összevetve), a `db/ddl/schema-v1.1.sql` újragenerálva. A
  `vessel_type_i18n` en/de blokkjai külön `INSERT`-ek, így a `make_type_case.py` és a
  `load_type_seed()` változatlanul működnek.
- A `gen_ddl.py` komment-érzékeny, a blokk-kinyerés néma kihagyásra képes, a `--check` és
  a `--stdout` együtt nem ellenőriz (`db/tools/gen_ddl.py:70-78`, `:118-127`, `:54-56`;
  `db/tools/validate_ddl.py:85-87`; `.github/workflows/ci.yml:180`). A `schema-source.md`
  `sql` kódblokkjain belüli komment a generált kimenet része, tehát a sémaforrás
  kommentjeinek szerkesztése megváltoztatja a `schema-v1.1.sql`-t, és elbuktatja a
  `gen_ddl.py --check`-et és a CI `git diff --exit-code` lépését, amíg a
  `just ddl-generate` nem fut. A regex csak a kisbetűs `sql` nyelvcímkét és az azt követő
  sortörést fogadja el határolóként, így elírt címke vagy CRLF esetén a blokk csendben
  kimarad; a `--stdout` ág a `--check` elé lép. *Lépés:* a `--stdout` csak `--check`
  nélkül lépjen vissza, a regex fogadja el a kis/nagybetűt és a záró szóközt, mindkét
  eszköz assertálja a blokkok számát (44), a `:54-55` elavult komment törlése.
- **Javítva:** a `gen_ddl.py` és a `validate_ddl.py` közös blokk-kivonása
  (`SQL_BLOCK_COUNT = 44`, `SQL_BLOCK_RE`): a nyelvcímke kis/nagybetűt és záró szóközt is
  elfogad, a sorvég `\r\n` lehet, és mindkét eszköz hibával leáll, ha a blokkok száma
  eltér (`extract_blocks()`). A `gen_ddl.py --check` és `--stdout` kölcsönösen kizáró
  argparse csoportban van (együtt exit 2), az elavult `0002`/`0003`-as állapotleíró
  komment törölve. Tesztek: `apps/api/tests/unit/test_ddl_tools.py`.
- A `validate_ddl.py` csak a `schema-source`-t validálja, a CI-ban mindig `--no-gis`
  módban (`db/tools/validate_ddl.py:236-243`, `justfile:89-91`), így a migrációk által
  épített séma, a `geometry(Point,4326)`/SRID és a GIST/GIN indexek soha nem
  validálódnak. *Lépés:* `--from-migrations` mód, vagy külön GIS-es CI lépés.
- **Javítva:** a `validate_ddl.py` új `--from-migrations` módja a `DATABASE_URL`
  (opcionális `host`/`port` query paraméterrel) által jelölt migrált DB-t ellenőrzi a
  forráshoz: megköveteli a PostGIS extensiont, a `public` táblák geometria-oszlopait
  típussal és 4326-os SRID-del összeveti (a DB-ben lévő, a forrásban nem szereplő
  geometria-oszlop is hiba), ellenőrzi a GIST-indexeket (metódus és oszlop) és a GIN
  trgm indexeket, valamint a nézeteket. A CI `test` jobjában a PostGIS-os service-en a
  `just ddl-validate-gis` futtatja (`justfile`, `.github/workflows/ci.yml`). Tesztek:
  `test_ddl_tools.py` (a valódi PostGIS-os DB-n a CI futás igazolja).
- A `check_models.py` a defaultokon túl a típust, a nullabilitást, a kulcsokat, a DB-only
  táblákat és a nézeteket sem ellenőrzi (`scripts/ci/check_models.py:104-112`,
  `:136-162`, `:150-152`; a `:150-152` hibaüzenet fordított). Konkrét kihagyott eltérés:
  az `apps/api/src/duna/db/views.py:39` a `river_km`-t `Numeric(8,2)`-ként deklarálja, a
  nézet `numeric(8,3)`. *Lépés:* a `model_tables()` adja vissza a `(típus, nullable)`
  párt és a PK oszlopokat, az összevetés iteráljon a DB kulcsain is. A 3.4 pont
  PK-összevetése ennek a része.
- **Javítva:** a `scripts/ci/check_models.py` teljes kétirányú ellenőrzés: a `pg_class`/
  `pg_attribute`-ból olvasott relációk (táblák és nézetek, `format_type` típussal és
  `attnotnull`-lal) a `models.py` + `views.py` `Base.metadata`-jával szemben. Ellenőrzi a
  reláció létezését, a modell- és a DB-oszlopok kétirányú egyezését (a DB-only oszlop
  hiba, a hibaüzenet iránya is javítva), a normalizált típus egyezését (a PostGIS nélküli
  DB `text` oszlopa elfogadott a `geometry(...)` modellnél, PostGIS-os DB-ben pontos
  típus és SRID), a nullabilitást és az elsődleges kulcsot (csak tábláknál; a nézeteken
  nincs PK- és nullabilitás-ellenőrzés). A DB-only relációk nem hibák, az összegző sor
  számolja őket. A `db/views.py` `vessel_last_position` nézete megkapta a hiányzó
  `geom`, `shoreline_km`, `age` oszlopot és a `river_km` `Numeric(8,3)`-at, a `Vessel`
  modell a `last_geom` és `last_river_km` oszlopot. Tesztek:
  `apps/api/tests/unit/test_check_models.py`; a migrált DB-n:
  `23 tabla, 2 nezet, 198 oszlop, 23 elsodleges kulcs; 54 DB-only relacio`.

## 4. P2 – középtáv (célszerűség, karbantarthatóság, tartalom)

- **Holt kód és halott erőforrások.** A bekötetlen ingest és raw-store modulok
  (`apps/api/src/duna/ingest/raw_store.py`, `partitions.py`, `ingest/models.py`, a
  `decoder.py` nem használt függvényei, a `services/origin_service.py`, a
  `domain/verification.py` `compute_verification_level` és a
  `services/vessel_service.py` `upsert_vessel_name`) vagy bekötendők a betöltőbe, vagy
  törlendők. A weben körülbelül 55 halott i18n kulcs, halott CSS és a nem importált
  `FieldOrigins.astro` komponens törlendő
  (`apps/web/src/lib/catalog.ts:141-183`, `apps/web/src/lib/vessel.ts:116-118`,
  `apps/web/src/styles/catalog.css:107-125`).
- **Javítva:** a nem bekötött modulok törölve (`ingest/raw_store.py`,
  `ingest/partitions.py`, `ingest/models.py`, `ingest/dedup.py`,
  `services/origin_service.py`, `domain/verification.py`) a hozzájuk tartozó
  unit/integrációs/property tesztekkel, és a `vessel_service.py` `upsert_vessel_name`
  függvénye is; a `decoder.py`-ból a `PositionReport`/`AidToNavigationReport`/
  `MessageHeader` és a hozzájuk tartozó `decode_*` függvények kerültek ki (a P3 élő
  ingest újraépíti őket). A weben 55 halott i18n kulcs törlődött
  (`messages` 23, `vesselMessages` 31, `searchMessages` 1), a nem importált
  `FieldOrigins.astro` komponens, valamint a halott `.area-tabs` CSS-szabályok
  (`apps/web/src/styles/catalog.css`). A dekóder új tesztje:
  `test_a_nem_5_os_payload_hibat_dob` (`apps/api/tests/unit/test_decoder.py`).
- **Duplikált jogosultság-ellenőrző SQL** közös helperbe
  (`apps/api/src/duna/services/feedback_review.py:40-143`).
- **Javítva:** a közös feltételek a `duna.db.role_guard` modulba kerültek
  (`restricted_role_pair_sql`, `relation_privilege_guard_sql`,
  `role_dependency_guard_sql`), és a `feedback_review.py`, `feedback_limit.py`,
  `editor_translations.py` valamint az `editor_login.py`
  `require_login_connection` használja őket; a saját, szerepkör-specifikus
  ellenőrzések (függvény-ACL, `current_user`, engedélyezett tábla) maradtak. A
  `feedback_limit` alapellenőrzése ezzel a `feedback_review`-éval azonos lett
  (`current_user = 'vt_feedback_limiter'`, DB/séma `CREATE` tiltás, `pg_shdepend`
  ellenőrzés). Teszt: `apps/api/tests/unit/test_role_guard.py`; a szerepkörös
  integrációs tesztek zöldek.
- **A lifespan** táblázatvezérelt helperre (`apps/api/src/duna/main.py:126`).
- **Javítva:** a hat URL-es szerepkör (`translation_reader`, `feedback_review`,
  `user_admin`, `vessel_editor`, `translation_editor`, `vessel_import`) a
  `_RoleEngineSpec` táblázatból (`_role_engine_specs()` + `_setup_role_engine`) indul: a
  beállítás neve, az engine factory, az `app.state` attribútum, a napló- és
  hibaüzenetek, valamint az ütköző URL-ek listája egy helyen van. Az `anon`, `admin` és
  `feedback_reader` rövid blokk maradt (nincs URL-ellenőrzésük), a `password_change` a
  login limiterrel és a `PasswordChangeFlow`-val külön, a megosztott feedback limiter
  pedig szintén külön blokk (saját mód/secret/proxy ellenőrzéssel). Az engine-ek közös
  listán gyűlnek és fordított sorrendben disponse-olódnak, az `app.state` attribútumok
  neve és értéke változatlan. Tesztek: `apps/api/tests/unit/test_lifespan.py`.
- **A build felesleges kérései.** A teljes katalógus kétszer kérődik le
  (`apps/web/src/lib/vessel.ts:804-825`, `apps/web/src/lib/sitemap.ts:36`).
- **Javítva:** a `listAllVessels` a build alatt a `(baseUrl, area)` kulcsra
  promise-t cache-el (`vesselListSnapshots`, `apps/web/src/lib/vessel.ts`), így a
  katalógusoldal és a `sitemap.ts` ugyanazt a letöltést használja (a saját
  `fetcher`-t adó hívás nem cache-el). Teszt:
  `shares one catalogue download between build snapshots`
  (`apps/web/tests/catalog.test.ts`).
- **Rendezés és lapozás.** A `sort=name` a `sort_name` oszlopra fusson, ne korrelált
  subqueryre (`apps/api/src/duna/repositories/vessel_repo.py:299-317`); a wildcard `q`
  ág térjen át keyset-lapozásra (`:378-397`).
- **Javítva:** a rendezési kulcsok a `_vessel_sort_expressions` helperben vannak; a
  `sort=name` a `vessel.sort_name` oszlopra rendez (`vessel_area_sort_name_idx`), nem a
  korrelált `vessel_display_name` subqueryre. Minden rendezés `NULLS LAST` utolsó
  kulcsú, a wildcard `q` ág pedig a `(has_name, rendezett érték, id)` kulcsra épülő
  `_keyset_after` feltétellel lapoz 100 soros adagokban, SQL `OFFSET` nélkül
  (`build_vessel_query(..., with_sort_keys=True)`). Tesztek:
  `test_catalog_name_sort_uses_the_sort_name_column`,
  `test_literal_search_limits_only_verified_matches`,
  `test_catalogue_wildcards_are_literal_with_filters_and_paging`
  (`apps/api/tests/unit/test_vessel_queries.py`).
- **Dekóder.** A holt `text_payload` levágás és a `decode_static` típusellenőrzés
  (`apps/api/src/duna/ingest/decoder.py:447`).
- **Javítva:** a `decode_static` közvetlenül a payloadot adja vissza (a
  `fill_bits // 6` mindig 0 volt, a levágás holt kód volt), és a 6 bites üzenettípus
  ellenőrzése (`bits_to_int(bits, 0, 6) != 5`) kivételt dob, ha nem 5-ös AIS-üzenet
  érkezik. A levágott és a hibás típusú payload tesztje:
  `apps/api/tests/unit/test_decoder.py`.
- **Dedup.** A `received_at` normalizálása a hash pontosságára
  (`apps/api/src/duna/ingest/dedup.py:20-23`).
- **Javítva:** a nem bekötött és a törölt `ingest/dedup.py`-val a normalizálás is
  megszűnt; a nyers `ais_message_raw` írás a P3 élő ingesttel együtt épül újra (a
  séma oldali `ais_message_raw_hash_uniq` kérdését lásd a DB séma pontnál).
- **Kikötő oldal.** Az elavult „célkikötő" szöveg és a holt ág törlése
  (`apps/web/src/lib/ports.ts:83-84`, `apps/web/src/scripts/port-connections.ts:138`).
- **Javítva:** a kikötőoldal üzemeltetői figyelmeztetése a „honos kikötő" alapján
  fogalmaz (a „célkikötő" szó kikerült a magyar, angol és német szövegből is), a holt
  `destinationRelation` kulcs és a `port-connections.ts`ben a nem létező
  „destination" relációra mutató ág törölve (az API kizárólag `home` relációt ad).
- **Tesztek.** A forrásszöveget ellenőrző tesztek helyett viselkedést vizsgáló tesztek
  (`apps/api/tests/unit/test_nas_production_deploy.py`, `test_crontab_environment.py`,
  `test_web_image_build.py`); a `test_web_image_build.py` a `build.yml` és a NAS
  deploy szerződését ellenőrzi.
- **Javítva:** a deploy-tesztek a valódi scripteket futtatják hamis
  `docker`/`curl`/`ssh`/`gh`/`deploy` CLI-kkel és a hívásnaplót vizsgálják: a közös
  segédek az `apps/api/tests/unit/deploy_support.py`-ban vannak (`run_deploy_sh`,
  `run_environment_script`, `run_nas_deploy`, `install_crontab`, `extract_function`).
  A `test_crontab_environment.py` az `install_crontab` függvényt és a `watchdog.sh`-t
  futtatja mindkét környezetre, a `test_nas_production_deploy.py` a production deploy
  lépéseit (a helyi web image buildje, a WAL-könyvtár tulajdonjoga, a proxy-projekt,
  a jóváhagyási kapu, az SSH előtti értékellenőrzés, a `main` checkout visszaállítása
  hibánál, a katalógus betöltése üres állapotban), a `test_web_image_build.py` pedig a
  build workflow és a NAS deploy scriptek szerződését (`yaml.safe_load`-dal, tag- és
  `latest`-ellenőrzéssel). A három fájl együtt 56 tesztet futtat. A
  `scripts/ci/run_integration.py` `main()` a futás végén visszaállítja a
  `DATABASE_URL`-t, így a környezet nélküli gépen sem szivárog a telepített
  teszt-URL a későbbi tesztekbe.
- **Dokumentáció és kód kapcsolata.** A kód kommentjei dokumentum-fejezetszámokra
  hivatkoznak; a működő horgokat (`funkcio-leiras` §1 és §3.1, `release-terv` §3.3,
  `ingest-terv` 9. pont 5., `ais-vevo-terv` 4.2 / 5.2 / 5.3 / 10.,
  `adatbetoltes-utmutato` 4. pontja) meg kell tartani, a hibás hivatkozásokat
  (`release-terv` §3.5, §9, §11 és „5. pontja" az `infra/smoke.sh`, `infra/deploy.sh`,
  `infra/deploy-nas.sh`, `infra/deploy-staging.sh`, `infra/deploy-production.sh` és a
  `docs/megvalosulas/09-…` fájlokban) pedig a kommentekben kell javítani.
- **Javítva:** a kód kommentjeiben lévő fejezet- és pontszám-hivatkozások
  ellenőrzése megtörtént: a `funkcio-leiras` §1 és §3.1, a `release-terv` §3.3,
  §3.5, §5, §9 és §11, az `ingest-terv` 9. pont 5., az `ais-vevo-terv` 4.2, 5.2,
  5.3 és 10., valamint az `adatbetoltes-utmutato` 4. pontja mind létező és
  tartalmilag egyező hivatkozás, ezért a kommenteken javítani nem kellett. A
  `02`-re hivatkozó kommentek egy külső dokumentumra mutatnak, azok nem részei a
  repónak.
- **Tartalom.** A német referenciafordítások hiánya (`just content-report`), valamint a
  hajóknál hiányzó üzemeltető, honos kikötő és lobogó adatok.
- **Javítva:** a hiányzó német referenciafordítások pótlása a
  `20261231_0056_reference_german_translations.py` migrációval és a séma seedjével:
  `river_section_i18n` 11, `basin_i18n` 4, `cargo_type_i18n` 8 és
  `operator_i18n` 5 német sor (a meglévő sorokat `ON CONFLICT DO NOTHING` nem írja
  felül), a `basin.*` tartalmi kulcsokhoz mindhárom nyelven `published`
  `content_text` sor (a szerző és a lektor a rendszeraktor), valamint a `basin.*`
  kulcsok leírásának elgépelései javítva. A referenciabaseline a pótolt sorokkal
  frissült (`basin_i18n` 12, `cargo_type_i18n` 24, `river_section_i18n` 33). Tesztek:
  `apps/api/tests/integration/test_reference_german_translations.py`;
  `test_reference_baseline.py`. A hajószintű üzemeltető, honos kikötő és lobogó
  adat nem kódból pótolható: szerkesztői adatfelvételt igényel, a hiánylistát a
  `scripts/ci/report_missing_vessel_data.py` adja; a lobogó megjelenítése a
  `flag_country_code`, végső soron a MID-ből számított `mmsi_country_code`
  (`apps/api/src/duna/domain/mmsi.py`, `apps/web/src/lib/vessel.ts:454`) alapján már
  működik.
- **Web kliensoldali scriptek és stílusok – kisebb hibák.** A `/vessel-paths.json`
  minden szűrésnél újra letöltődik (`apps/web/src/scripts/catalog.ts:227-238`,
  `apps/web/src/scripts/operator-fleet.ts:143-149`,
  `apps/web/src/scripts/port-connections.ts:89-99`,
  `infra/docker/nginx/default.conf:60-62`); a `csrfToken()` és az `ORIGIN_LABELS` 6–7
  helyen duplikált (`apps/web/src/scripts/editor-vessels.ts:228-239`,
  `apps/web/src/lib/editor-session.ts:20-37`); a cikkoldal érvénytelen `page`
  paraméterre zsákutcába fut (`apps/web/src/scripts/articles.ts:80-84,273,331-336`); a
  konfliktus-döntés sikerüzenete felülírja a lista frissítésének hibáját
  (`apps/web/src/scripts/editor-conflicts.ts:45-53,102-103,168-170`); ütköző
  `.detail-panel h2/h3` szabályok (`apps/web/src/styles/catalog.css:259-265` és
  `:754-765`); lapozáskor nincs fókusz-visszaállítás, és a `#feedback` elrejtődik
  (`apps/web/src/scripts/catalog.ts:189-190,240-246,264-272`); felesleges `parseQuery`
  hívás (`apps/web/src/scripts/catalog.ts:194,226`).
- **Javítva:** a `/vessel-paths.json` oldalbetöltésenként egyszer töltődik le: a
  `fetchBuiltVesselPaths` promise-t cache-el (`apps/web/src/lib/port-vessel-links.ts`,
  hiba esetén nullázza), így a katalógus, az üzemeltetői flotta és a kikötőoldal
  ugyanazt használja; a nginx `no-cache` fejléce marad (a manifest a build
  verziójával változik). A CSRF-token és az `ORIGIN_LABELS` egy helyen van:
  `readCsrfToken` és `editorOriginLabel` (`apps/web/src/lib/editor-session.ts`),
  ezt használja az `editor-claims.ts`, `editor-conflicts.ts`, `editor-feedback.ts` és
  `editor-import.ts`. A cikkoldal az érvénytelen `page` paraméterre (és a többszörös
  `page`-re) törli az eredményt, elrejti a lapozást és a három nyelvű
  `invalidPage`/`resetPage` üzenettel egy első oldalra vivő gombot mutat; a `retry`
  szövege újrapróbálásnál a `retry` kulcsból jön. A konfliktus-döntés csak sikeres
  lista-frissítés után írja ki a „rögzítve” üzenetet (`loadConflicts(): Promise<boolean>`).
  A duplikált `.detail-panel h2/h3` szabályok a `catalog.css`-ből törölve. Lapozáskor
  és rendezéskor a fókusz a táblázatra (`tabindex="-1"`, frissített sr-only
  `caption`-nel) kerül, hiba esetén a retry gombra vagy a `#feedback` elemre
  (`tabindex="-1"`); a katalógus a `parseQuery`-t egyszer hívja (`fetchCatalogQuery`).
  Tesztek: `apps/web/tests/catalog.test.ts`, `port-vessel-links.test.ts`,
  `e2e/catalog.e2e.ts`.
- **Betöltők és CI-segédszkriptek – kisebb hibák.** A `load_photos.py` egy hibás
  manifest-sor miatt megállítja a feltöltést (`scripts/dev/load_photos.py:59-78`); a
  `preview.py` sikertelen build után a régi `dist/`-et szolgálja ki
  (`scripts/ci/preview.py:201-218`); a napi MMSI-szűrő nem ellenőrzi a 9 jegyű tartományt
  (`scripts/dev/load_state.py:97-102`, a heti igen:
  `scripts/dev/load_measurement.py:391-393`); a heti betöltő többször végigfut a teljes
  üzenettáblán, a `--limit` pedig rendezetlen
  (`scripts/dev/load_measurement.py:1007-1012,1316-1319,1482-1500,1837-1838`).
- **Javítva:** a `load_photos.py` a hibás manifest-sort hibával kihagyja és
  számolja, a feltöltés a többi képpel folytatódik; a `preview.py` hiányzó `pnpm`
  esetén és sikertelen build után `SystemExit`-tel leáll (a régi `dist/` nem
  szolgálható ki, a tudatos kihagyás a `--no-build`). A napi MMSI-szűrő a közös
  `is_vessel_mmsi`-t használja (9 jegyű tartomány + ITU MID), ez a P1 3.5-ben készült
  el. A heti betöltő a legfrissebb család-jelöltet SQLite `ROW_NUMBER()` ablakkal
  választja ki (nem fut végig Pythonban a teljes üzenettáblán), a hibás legfrissebb
  jelölt után a `_previous_position_message` a család következő régebbi üzenetét
  próbálja, a `load_positions` pedig `ORDER BY m.id DESC`-t kapott a `--limit` elé.
  Tesztek: `test_load_photos.py`, `test_measurement_frames.py`, valamint a
  `test_measurement_quality.py` meglévő pozíció-megfigyelés tesztje (a hibás
  legfrissebb üzenet visszaesését is ellenőrzi).
- **DB séma és migrációk – kisebb hibák.** A `check_reversible.py` kapuja csak a `public`
  BASE TABLE-eket számolja, a `downgrade base` pedig szerepköröket és extensionöket hagy
  hátra (`scripts/ci/check_reversible.py:31-39`, `:98-126`,
  `db/migrations/versions/20241124_0001_initial_schema.py:283-297`); az azonosító-szinkron
  triggerek `UPDATE OF` listája szűk, és a `vessel` BEFORE UPDATE trigger üres
  eredménynél nullázza a lapos `mmsi`/`eni`/`imo` oszlopokat
  (`db/ddl/schema-source.md:1845-1866`, `:1899-1906`, `:1908-1911`); a `port`, `notice`,
  `article`, `content_text` táblák `updated_at` oszlopához nincs `set_updated_at` trigger
  (`db/ddl/schema-source.md:1395-1405`); hiányoznak az FK-indexek a `terminal(port_id)`,
  `event(port_id, vessel_id)`, `vessel_alias(vessel_id)`, `lock(port_id)`,
  `notice(notice_type)`, `article(category_id)`, `convoy(lead_vessel_id)` oszlopokon
  (`db/ddl/schema-source.md`, tábladefiníciók); az `ais_message_raw_hash_uniq` egyediségi
  index a definíciója szerint nem tud deduplikálni, mert a hash és az index is tartalmazza
  a `received_at`-et (`db/ddl/schema-source.md:875-876`,
  `apps/api/src/duna/ingest/dedup.py:10-30`); a `0026` downgrade visszavonja a `0022`
  által adott oszlopszintű `SELECT (id)`-t
  (`db/migrations/versions/20261130_0026_vessel_conflicts.py:29-31`).
- **Javítva:** a `20261231_0055_schema_fixes.py` migráció: a
  `trg_vessel_sync_identifiers` a `vessel_identifier` minden UPDATE-jére fut, a
  `sync_vessel_from_identifiers` csak nem-NULL értéket ír a lapos
  `mmsi`/`eni`/`imo`/`callsign` oszlopba (üres eredmény nem nulláz), a `port`,
  `notice`, `article` és `content_text` tábla megkapta a `set_updated_at` triggert,
  elkészült a 7 hiányzó FK-index (`terminal_port_idx`, `lock_port_idx`,
  `vessel_alias_vessel_idx`, `convoy_lead_vessel_idx`, `notice_type_idx`,
  `event_port_vessel_idx`, `article_category_idx`), és eldobtuk az
  `ais_message_raw_hash_uniq` egyediségi indexet (a partíciós kulcsot tartalmazó
  index nem deduplikál; a valódi dedup a P3 élő ingest feladata). A `0001` downgrade a
  migrációk által létrehozott szerepköröket is eldobja (a még függő objektumok
  esetén figyelmeztetéssel), a `0026` downgrade nem vonja vissza a `0022`-es
  `SELECT (id)` grantot, a `0032` downgrade pedig a rendszeraktor törlése előtt
  NULL-ra állítja az őt hivatkozó `audit_log.actor_id`-t (a `0056` seedelt
  `content_text` sorai audit-naplót írnak). A `check_reversible.py` a migráció előtti, a migráció
  utáni, a downgrade utáni (elvárt: kezdeti állapot + `alembic_version`) és az
  újramigráció utáni teljes állapotot hasonlítja (táblák, nézetek, sequence-ök,
  szerepkörök, extensionök, sémák). A sémaforrás és a generált `schema-v1.1.sql`
  frissült, a `validate_ddl.py` smoke a seedelt rendszer-usert `ON CONFLICT`-tal
  kezeli. Tesztek: `apps/api/tests/integration/test_schema_fixes.py`,
  `apps/api/tests/unit/test_check_reversible.py`; a lokális migrációs ciklus és a
  `check_models.py`, `gen_ddl.py --check`, `validate_ddl.py --no-gis` zöld.

## 5. P3 – hosszú táv (funkcionális irányok)

- **Publikus kiadás.** Domain, TLS és `SITE_URL` a productionhöz; ma a staging és a
  production LAN-címen érhető el.
- **Élő ingest.** A napi CSV-lehúzás helyett folyamatos betöltés; a nyers
  `ais_message_raw` írás és a partíció-bootstrap bekötése ennek előfeltétele.
- **Több vevő.** Az `ais_receiver_site` tábla és az A3 heartbeat a sémában van, de nincs
  írója; a második vevő a `position` tábla megszűnése óta konfliktusmentesen
  illeszthető, mert a frissebb pozíció nyer.
- **Navigáció és keresés.** A szekciók (cikkek, üzemeltetők, hajótípusok, zsilipek,
  szakaszok) egységes navigációja; a keresés kiterjesztése az azonosítókra és a
  kikötőkre, ha a felirat megtartja az ígéretet.
- **Szerkesztői visszavonás.** Ma nincs undo: az `editorial` origin felülíródik, a fotó
  felülírása és törlése visszafordíthatatlan.

## 6. Futással nem igazolt pontok

A megállapítások olvasásból származnak. A következőket egyik review sem tudta futással
igazolni, ezért a javítás előtt ellenőrizni kell őket:

- **DB séma és migrációk.** A triggerek, nézetek és migrációk viselkedése futó Postgres
  nélkül nem volt kipróbálható; a `0001` downgrade `DROP SCHEMA public CASCADE`-je
  elbukhat, ha az `unaccent`/`pg_trgm` extension a `public` sémába települt (hipotézis).
  A `gen_ddl.py --check`, a `validate_ddl.py`, a `check_models.py`, a
  `check_reversible.py` és az Alembic-lánc nem futott; a generált
  `db/ddl/schema-v1.1.sql` egyezését a review az `extract_ddl` újraimplementálásával
  igazolta. Az éles DB állapota (a `cron.job` tartalma, az azonosító nélküli `vessel`
  sorok, a `0034`/`0035`/`0039`/`0041`/`0042` adat-guardjai) ismeretlen, és a `0022`
  grantsorai sem lettek újra ellenőrizve.
- **Betöltők.** A `load_state.py` és a `load_measurement.py` nem futott valódi CSV-vel;
  a `job_run`, a `last_geom` és a `CHECK < 360` következményei olvasásból következnek.
- **Web.** A kliensoldali scriptek nem futottak böngészőben; az űrlap-állapot átvitele és
  a `claimed_values` kulcsok befecskendezése olvasásból igazolt.
- **A sémaforrás kommentjei.** A `gen_ddl.py --check` komment-érzékeny (3.6 pont), ezért
  a `db/ddl/schema-source.md` kommentjeinek szerkesztése a generált fájl frissítésével
  jár.

## 7. Ellenőrzési lista a lépésekhez

- Adatbázist érintő lépés: az érintett integrációs tesztek, `just models-check`,
  `just ddl-validate`, `just ddl-diff`.
- API-t érintő lépés: `just lint`, `just typecheck`, `just test-unit`,
  `just openapi-check` (a szerződés változásakor `pnpm api:generate`).
- Webet érintő lépés: `just lint-frontend`, `just typecheck`, `just test-frontend`,
  `just test-e2e`.
- Deploy előtt: `just check` a kiadott commitra, staging deploy, smoke, majd production
  (GitHub `production` environment jóváhagyás).
