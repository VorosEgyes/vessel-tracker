# Fejlesztési irányok és következő lépések

**Hatókör:** a repó jelenlegi állapota (`release/nas-production`, `916b626`) és a rajta
végzett kódreview megállapításai.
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
  egyezik, a revíziós lánc `0001`→`0043` elágazásmentes, az objektumkészlet a forrás és
  a migrációk között eltérés nélkül azonos. A `position` tábla csak a migrációkban él, a
  `0036` dobta el.

## 2. P0 – azonnali (adatintegritás, biztonság, üzem)

### 2.1 Adatintegritás

1. **A duplikált hajórekordok visszatérnek a következő napi betöltéssel.** A
   `scripts/dev/load_state.py` `IGNORED_STATE_MMSI` szűrése csak az új API image-ben
   él, a `916b626` nincs deployolva. *Lépés:* `just deploy-staging`, majd production
   (GitHub `production` environment jóváhagyás szükséges). *Elfogadás:* a következő
   `load_state` futás után nem jön létre új, torz MMSI-jű hajórekord.

2. **A torz AIS-sorok forrásoldalon megmaradnak.** A NAS-on tárolt `state-*.csv` fájlok
   mind tartalmazzák a hibás MMSI-kat, és az ignore-lista nem véd az új torz azonosító
   ellen. *Lépés:* a vevő `ais_state` táblájának tisztítása (a `bud01` erről a gépről
   nem érhető el, ezért helyszíni vagy hálózati munka), és a betöltőben általánosabb
   védelem: azonosító-prefix szabály, név/azonosító konzisztencia-ellenőrzés, a
   slug-ütközés kezelése.

3. **A konfliktusdöntés nem írja vissza a nyertes értéket**
   (`apps/api/src/duna/services/vessel_editor.py:682-714`). Az „AIS nyer" döntés után a
   `vessel` mező változatlan marad, miközben az eredet-nyilvántartás és a publikus
   adatlap mást mutat, a konfliktus pedig eltűnik a listából. *Lépés:* az `ais` ágban
   is írjuk a `value_snapshot`-ot a `vessel` mezőbe, a meglévő `operator_claimed`
   mintával. *Elfogadás:* a konfliktus-teszt a publikus értéket is ellenőrzi.

4. **A `verification` szűrő a tárolt, nem a számított szintre szűr**
   (`apps/api/src/duna/repositories/vessel_repo.py:204-207`). A lista és az adatlap a
   `vessel_verification` nézet számított értékét adja, a szűrő a
   `vessel.verification_level` oszlopot kéri, amit csak beszúráskor állítanak be.
   *Lépés:* a szűrőt a nézet kifejezésére kötni, vagy a tárolt értéket íráskor
   karbantartani. *Elfogadás:* a `verification=ais_identified` szűrő pontosan azokat a
   hajókat adja, akiknek a badge is `ais_identified`.

5. **A `drop-position-partitions` pg_cron job a `position` tábla eldobása után is
   ütemezve marad** (`db/migrations/versions/20261127_0003_retention_schedule.sql:24-25`,
   `20261205_0036_drop_position_history.py`). Hetente hibás futást ad, miközben a friss
   DDL csak két jobot ütemez (`db/ddl/schema-source.md:1828-1838`), és az
   `infra/smoke.sh:71-72` valamint a `test_retention_schedule.py` hármat vár. *Lépés:*
   migráció a `cron.unschedule`-ra, a smoke és a teszt igazítása a két valós jobhoz.

24. **A jóváhagyó űrlap nem áll vissza a következő kérelemre nyitáskor**
    (`apps/web/src/scripts/editor-claims.ts:92-147`, `:163-178`,
    `apps/web/src/pages/szerkeszto/keresek.astro:47-80`,
    `apps/api/src/duna/services/claim_editor.py:185-197`). Az `openClaim` csak a
    `claimed_values` kulcsaihoz tartozó mezőket írja felül, a többi input és a
    `#claim-reason` mező az előző kérelem értékét tartja meg, a `decide` pedig a teljes
    űrlapot küldi el. Így az előző kérelem értéke és indoklása átkerül az új kérelem
    hajójára `operator_claimed` eredetként — csendes adatkorrupció. Az e2e teszt egyetlen
    kérelmet használ (`apps/web/tests/e2e/editor-claims.e2e.ts:97-151`), ezért nem fogja
    meg. *Lépés:* az `openClaim` elején az űrlap `reset()`-je és a `#claim-reason`
    ürítése, majd a `claimed_values` rákötése; az e2e teszt egészüljön ki két egymást
    követő kérelemmel. *Elfogadás:* a második kérelem jóváhagyása nem tartalmazza az első
    kérelem egyetlen értékét sem.

25. **A megosztott audit-trigger `entity_id`-ja a FK-t előbbre veszi, mint a PK-t**
    (`db/ddl/schema-source.md:1588-1595`, a 25 trigger `:1604-1707`; ugyanez a
    `db/migrations/versions/20241124_0001_initial_schema.sql:1456-1463`). A `COALESCE`
    sorrend `vessel_id` → `port_id` → `id`, és egyik trigger sem ad át `TG_ARGV`-ot, így
    a 25 auditált táblából hat rossz `entity_id`-t kap (`vessel_cert`,
    `vessel_service_period`, `event`, `marina`, `berth`, `terminal` — az `event` nem
    determinisztikus), hét pedig `NULL`-t (`notice_i18n`, `event_i18n`, `article_i18n`,
    `route_i18n`, `content_text`, `vessel_type`, `cargo_type`). A függvény kommentje
    (`:1584-1587`) csak a `vessel_i18n`/`port_i18n` esetet nevezi meg. A 3.1 pont
    tanúsítvány-audit hibája ugyanennek a tünetnek az alkalmazásoldali párja; itt a
    megosztott trigger a gyökér. *Lépés:* a trigger kapja `TG_ARGV`-ban a PK-oszlop
    nevét (`id`, `vessel_id`/`port_id`, `content_key`, `code`), és az legyen a `COALESCE`
    első tagja; új revízió a 25 triggerre. *Elfogadás:* `UPDATE marina …` után
    `audit_log.entity_id = marina.id`, a `*_i18n` tábláknál a szülő azonosítója.

### 2.2 Biztonság

6. **A nyilvános API-konténer környezetében ott a DB superuser jelszó**
   (`infra/compose/staging.yml:68-69`, `infra/compose/production.yml:71-72`). Az `api`
   service a teljes `.env`-et kapja, benne a `MIGRATION_DATABASE_URL`, a
   `POSTGRES_PASSWORD` és a `GHCR_TOKEN`. *Lépés:* kettébontott env (app-env és
   deploy-env), vagy explicit `environment:` allowlist az `api`-nál; a watchdog kapjon
   külön, csak-olvasó kapcsolatot.

7. **A production jóváhagyási kapu nem a deploy jóváhagyását igazolja**
   (`infra/check-production-approval.sh:30-49`, `.github/workflows/build.yml:108`,
   `.github/workflows/deploy-production.yml:122-127`). A `build.yml` `web` jobja
   `environment: production`-t kap, így bármely sikeres futása létrehozza a sikeres
   deployment rekordot ugyanarra a SHA-ra; a `deploy-production.yml` pedig
   `::warning::` + `exit 0` mellett zöld marad, ha a NAS nem érhető el. *Lépés:* a kapu
   a deployment `task`/workflow mezőjét is ellenőrizze, a `build.yml`-ből kerüljön ki a
   `production` environment, és a lekérdezés szűrjön SHA-ra.

8. **A publikus feedback-korlátozó proxy mögött egyetlen vödörbe sorol mindenkit**
   (`apps/api/src/duna/api/v1/feedback.py:55`). A `request.client.host` a Caddy
   konténer IP-je, így a hatodik kéréstől minden látogató 429-et kap. *Lépés:*
   `FEEDBACK_LIMITER_MODE=shared` kötelező a deployban, vagy a `login_client_ip`
   használata a local ágban is; a beállítás kerüljön be a `.env.example`-be és a
   telepítési dokumentumba.

9. **A jelszócsere végponton nincs próbálkozás-korlát**
   (`apps/api/src/duna/api/auth.py:215`). Lopott session mellett a jelenlegi jelszó
   korlátlanul találgatható. *Lépés:* a login limiterhez hasonló, felhasználóhoz kötött
   számláló, auditálva.

10. **A feedback `vessel_id` ellenőrzése terület-szűrő nélkül fut**
    (`apps/api/src/duna/api/v1/feedback.py:90`), így a nem publikált hajók létezése
    kipuhatolható (201 vs 404). *Lépés:* `operating_area == PUBLISHED_AREA` feltétel.

11. **A `.dockerignore` nem zárja a `.env` és a `nas-env*.sh` fájlokat.** Ma nem
    rétegződik be titok, de bármely jövőbeli `COPY . .` kiszivárogtatná. *Lépés:* a
    minták felvétele.

### 2.3 Üzem

12. **A deploy rollback nem működik** (`infra/deploy.sh:245-253,286-299`). A smoke teszt
    hibája esetén semmi nem áll vissza, a hibás verzió marad élesben; migrációhibánál
    nincs downgrade. *Lépés:* a deploy elején mentsük az előző image taget, a rollback a
    korábbi taggel indítsa újra az `api` és a `web` szolgáltatást, migrációhibánál pedig
    fusson downgrade vagy backup-visszaállítás.

13. **A staging és a production ugyanazon a `/opt/duna` checkouton osztozik, lock
    nélkül** (`infra/deploy-nas.sh:112-114`). Az egyik deploy átállíthatja a fákat,
    miközben a másik környezet cronja az előző commit szkriptjeit olvassa. *Lépés:*
    környezetenként külön checkout, vagy `flock` a deploy és a cron köré.

14. **A CI seedelt (hamis adatú) web image-et publikál `staging-latest` /
    `production-latest` címkével, és a deploy visszaesési útjai ezt húzhatják le**
    (`.github/workflows/build.yml:186-204`, `infra/deploy.sh:200-213`,
    `infra/deploy-staging.sh:55`, `infra/deploy.sh:29`). A normál NAS-út helyben épít,
    de hiányzó helyi image esetén a `deploy.sh` csak figyelmeztet, majd a compose a
    registry seedelt image-ét húzza; a `DUNA_WEB_IMAGE_SOURCE` a stagingen nincs
    kényszerítve. *Lépés:* a `web` job kikerül a `build.yml`-ből (mindkét környezet a
    NAS-on épül), a hiányzó helyi image `exit 1` legyen, a compose-ban a `WEB_IMAGE_TAG`
    kötelező (`${WEB_IMAGE_TAG:?}`), a staging deploy is írja elő a `local` forrást.

15. **A visszaállíthatóság nincs igazolva** (`infra/restore-drill.sh:1-4`,
    `infra/backup.sh:118-172`). A drill stub, a cronja ki van kommentelve, a backup nem
    futtat `pg_verifybackup`-ot, a mentés titkosítás nélkül, ugyanazon a gépen tárolódik.
    *Lépés:* valódi drill eldobható konténerbe (`pg_verifybackup` + restore + séma- és
    sor-ellenőrzés) `job_run` bejegyzéssel; a drill cron visszakapcsolása; dokumentált
    RPO/RTO és offsite másolat.

16. **A watchdog óránként hibát jelent a letiltott drill miatt, és nincs riasztási
    csatorna** (`infra/watchdog/watchdog.py:192,249-256`). A `RESTORE_DRILL_BLOCKED`
    minden futásnál exit 1-et ad, a kimenet csak a cron naplójába kerül. *Lépés:* az
    ismert, letiltott állapot külön, napi egyszeri sorként jelenjen meg; a valódi
    hibákhoz legyen értesítési út (cron `MAILTO` vagy külső uptime-check).

17. **Az A3 vevő-heartbeat ellenőrzésnek nincs írója**
    (`infra/watchdog/watchdog.py:96-106`). Az `ais_receiver_site.last_seen_at` oszlopot
    semmi nem írja, így a check vagy örökké riaszt, vagy semmit nem ellenőriz. *Lépés:*
    a betöltő írja a sikeres pull után, vagy az A3 kerüljön ki, amíg nincs író.

18. **Az AIS fogadó integritás-ellenőrzése kihagyható**
    (`scripts/ais-receiver/nas_receive_ais.sh:99-107`). Ha a `sqlite3` nincs a PATH-on,
    az `integrity_check` elmarad, és a fájl mégis éles névre kerül. *Lépés:* fail-closed,
    ha az eszköz hiányzik, vagy abszolút útvonal használata.

19. **A boot utáni lehúzás két példánya eltér**
    (`scripts/ais-receiver/ais-pull-after-boot.sh:29` vs.
    `scripts/ais-receiver/start_measurement.sh:343-378`). A kanonikus fájl a heti,
    762 MB-os SQLite lehúzást hívja, a telepített beágyazott példány a napi state CSV-t.
    *Lépés:* a `start_measurement.sh` a kanonikus fájlt telepítse, és az hívja a state
    scriptet.

20. **A NAS `ais-data/` mappája korlátlanul nő**
    (`scripts/ais-receiver/nas_receive_ais.sh:57-141`). A fogadó nem töröl régi fájlt,
    így a heti ~762 MB-os nyers másolatok és a napi CSV-k felhalmozódnak. *Lépés:* a
    fogadó egészítse ki a takarítást (a 35 naposnál régebbi `ais-*.db` és `state-*.csv`
    törlése), vagy a NAS host cronja végezze.

21. **A `start_measurement.sh` beégeti a `miklos` felhasználót**
    (`scripts/ais-receiver/start_measurement.sh:251,355`). A `User=miklos` és a
    `MIKLOS_HOME=/home/miklos` miatt a script csak ezzel a felhasználóval telepíthető,
    és a sudoers-szabály is erre hivatkozik. *Lépés:* a felhasználónév paraméterezése
    (a `USER_NAME` változó már létezik), a unit és a log útvonal ebből képződjön.

22. **Az `ais-fetch.cron` sablon nem illeszthető a felhasználói crontabba**
    (`scripts/ais-receiver/ais-fetch.cron:10`). A sor tartalmazza a `miklos`
    felhasználó-mezőt (ami csak a `/etc/cron.d`-ben érvényes), és hiányzik a napi state
    sor; a telepített crontabot a `start_measurement.sh` írja. *Lépés:* a sablon vagy
    törlendő, vagy a `start_measurement.sh` generálja belőle a két sort.

23. **A napi lehúzás „heti" üzenetet ír** (`scripts/ais-receiver/ais-fetch-state.sh:90`).
    A sikeres napi CSV-átvitel is `a heti lemezhuzas kesz` szöveget ír, ami a naplóban és
    a hibakeresésben félrevezető. *Lépés:* az üzenet cseréje a napi state CSV-re.

26. **A perf-seed az eldobott `position` táblába ír, ezért a teljesítménytesztek és a
    kiadási kapu elbukik** (`scripts/ci/run_perf_api.py:158-174`; a táblát a
    `db/migrations/versions/20261205_0036_drop_position_history.py:226-230` dobta el).
    A `just test-perf`, `test-perf-api`, `test-perf-moving` (`justfile:166-176`), a CI
    `performance` job (`.github/workflows/ci.yml:365`) és a `just check-release`
    (`justfile:268`) ezen az úton fut, tehát a kiadási kapu jelenleg nem teljesíthető.
    *Lépés:* a seed a `position` helyett a `vessel` lapos pozíció-oszlopait töltse
    (`last_position_ts`, `last_sog_mps`, `last_river_km`; a `river_section_id` helyett a
    `home_river_section_id`), és ne hivatkozzon a `position` táblára. *Elfogadás:* a
    `just check-release` zöld a `position` tábla nélküli sémán.

27. **A `0036` downgrade nem állítja vissza a `0036` előtti `position` sémát**
    (`db/migrations/versions/20261205_0036_drop_position_history.py:236-272`, a
    `POSITION_COLUMNS` `:49-70`, a `CREATE TABLE` `:252-261`; az eredeti definíció:
    `db/migrations/versions/20241124_0001_initial_schema.sql:710-789`). A visszaállított
    táblából hiányzik a `PARTITION BY RANGE (ts)`, a havi és a `DEFAULT` partíció, a hét
    `CHECK` megkötés, a négy FK és a grants, a típusok pedig eltérnek (`nav_status
    integer` a `text` + CHECK helyett, `ais_accuracy_m numeric(5,1)` a `numeric(6,1)`
    helyett). A `0035`-re visszaléptetett DB így nem egyezik egy `0035`-ig migrált DB-vel,
    és a partíciós függvények hibára futnak rajta. *Lépés:* a downgrade a `0001` snapshot
    `position` definícióját hozza létre (particionálás, partíciók, CHECK-ek, FK-k,
    indexek, grants), vagy hivatkozzon közös SQL-konstansra. *Elfogadás:* a `0036`
    downgrade utáni `\d+ position` megegyezik a `0035`-ig migrált sémával.

## 3. P1 – rövid táv (helyesség és használhatóság)

### 3.1 Szerkesztő

- Optimista zárás a `PATCH /vessels/{id}`-en (409), és a kliens csak a módosult mezőket
  küldje (`apps/api/src/duna/api/editor_vessels.py:92-111`,
  `apps/web/src/scripts/editor-vessels.ts:502-510`). Ma a később mentő szerkesztő
  csendben felülírja a másik friss adatait.
- A konfliktusdöntés csak a ténylegesen jelen lévő originök közül engedjen választani
  (`apps/api/src/duna/services/vessel_editor.py:680-694`); a „mindkettő" döntés írjon
  auditot, és ne maradjon a listában feloldatlanként (`:678-681`).
- CSV-import: a `skipped` számolja a validáción elesett sorokat is
  (`apps/api/src/duna/services/csv_import.py:56-86`); a névhez is készüljön
  origin- és ütközéskezelés (`:172-179`); az üzemeltető-keresés legyen egyértelmű
  (`:116-123`, a `operator.legal_name` nem egyedi).
- Numerikus validáció: alsó korlát, legfeljebb két tizedes, kitevős alak tiltása, a
  `decimal.InvalidOperation` elkapása 422-ként
  (`apps/api/src/duna/services/vessel_editor.py:124-137`); a nem létező
  `operator_id`/`home_port_id` 422 legyen 503 helyett (`:138-146`).
- A `PATCH /vessels/{id}/i18n` `name: null` kérése meglévő fordításnál 422 legyen, és ne
  írja felül az origin snapshotot (`:304-309`).
- A `GET /vessels/{id}` `fields` térképe tartalmazza az `operator_id` és a `home_port_id`
  értékeket (`:391-395`).
- Claim: `handled_by` kitöltése, a párhuzamos ág 409 legyen 404 helyett
  (`apps/api/src/duna/services/claim_editor.py:218-227`).
- Fordítás: demotáláskor `reviewed_by = NULL`; a publikálás csak `review` státuszból
  (`apps/api/src/duna/services/translation_editor.py:104-120`).
- Egységes `entity_id` a tanúsítvány-auditnál
  (`apps/api/src/duna/services/vessel_editor.py:536-547`).
- A nyilvános `claimed_values` kulcsai ellenőrzés nélkül kerülnek CSS-szelektorba és a
  `#claim-reason` mezőbe (`apps/web/src/scripts/editor-claims.ts:118-124`,
  `apps/web/src/pages/szerkeszto/keresek.astro:76`,
  `apps/api/src/duna/schemas/vessel.py:349-355`,
  `apps/api/src/duna/services/claim_editor.py:86-133,293-302`): egy névtelen beküldő
  meg tudja akadályozni a kérelem megnyitását. *Lépés:* a kliens csak a `VALUE_FIELDS`
  kulcsokat fogadja el, az API pedig elveti a nem ismert kulcsokat.
- Publikált fordítás mentése a szerkesztőben csendben piszkozatra minősíti vissza
  (`apps/web/src/scripts/editor-translations.ts:229,268-271`,
  `apps/web/src/pages/szerkeszto/forditasok.astro:56-59`,
  `db/migrations/versions/20261129_0020_translation_gap_boundary.py:114-119`,
  `apps/api/src/duna/services/translation_editor.py:104-120`,
  `apps/api/src/duna/api/editor_translations.py:192-193`,
  `apps/api/src/duna/services/content_service.py:8`). *Lépés:* a mentés őrizze meg a
  `published` státuszt, vagy a felület kérjen explicit demotálást.
- A szerkesztői műveletek elavult kijelölésre futnak az `await csrfToken()` után
  (`apps/web/src/scripts/editor-claims.ts:93,150-166,184-203`,
  `apps/web/src/scripts/editor-translations.ts:199-238,252-275,301-320`,
  `apps/web/src/scripts/editor-vessels.ts:502-520,541-567,590-612,636-649`; a helyes
  minta a `removePhoto` `:361-391`). *Lépés:* a kijelölést a token után olvassuk újra,
  vagy a token-kérést hozzuk a művelet elejére.
- A hajószerkesztő panelje nem törli az előző hajó állapotát
  (`apps/web/src/scripts/editor-vessels.ts:267-310`, `:503`, `:542-583`, `:149-158`),
  így a név és a leírás a rossz hajóra menthető. *Lépés:* a panel megnyitásakor a teljes
  űrlap újratöltése a kiválasztott hajó adataiból.

### 3.2 Publikus felület

- A cikkek szekció legyen elérhető: fejléc- vagy katalóguslink, és felvétel a sitemapbe
  (`apps/web/src/pages/[lang]/cikkek/index.astro:22`, `apps/web/src/lib/sitemap.ts:175-193`).
- Az üzemeltetői lista és a flottaoldal kapjon befelé mutató linket és sitemap-bejegyzést
  (`apps/web/src/pages/[lang]/uzemeltetok/[id].astro:66`).
- A katalógus keresőmezője ne ígérjen UN/LOCODE-keresést, ha az API nem azt keres
  (`apps/web/src/lib/catalog.ts:128-129` vs.
  `apps/api/src/duna/repositories/vessel_repo.py:234-279`).
- A kezdőlap `SearchAction` JSON-LD-je kapjon konkrét, záró perjeles, `area=duna`-s
  targetet (`apps/web/src/pages/index.astro:14-20`).
- Saját 404 oldal (`src/pages/404.astro` és nginx `error_page`), hogy a törölt hajó és
  az elütött slug ne zsákutca legyen (`infra/docker/nginx/default.conf:69`).
- Akadálymentesség: `scope="col"` a találati táblázat fejléceire, `lang` attribútum a
  többnyelvű kezdőlap mondataira
  (`apps/web/src/pages/[lang]/[area]/kereses.astro:103-105`, `apps/web/src/pages/index.astro:52`).
- Német javítás: a `passengers` kulcs „Fahrgastkapazität" legyen
  (`apps/web/src/lib/vessel.ts:357`).
- A `SearchBar` `area` propja vagy legyen használatban, vagy kerüljön ki
  (`apps/web/src/components/SearchBar.astro:5-10`).
- Az élő hajóadatlap minden megtekintéskor feltétel nélkül újrakéri a teljes adatlapot és
  újraépíti a DOM-ot (`apps/web/src/scripts/vessel-live.ts:98-101,102-195`,
  `apps/web/src/pages/[lang]/hajos/[slug].astro:479`). *Lépés:* a frissítés csak
  változáskor fusson, és a DOM-ot csak a változott csomópontokban frissítse.

### 3.3 API

- Egységes hibaformátum (problem+json) és CORS-fejléc az 500-ason is
  (`apps/api/src/duna/main.py:409`).
- OpenAPI: a hiányzó válaszok (401/403/413/422/429/503) és a cookie-s security scheme
  (`apps/api/src/duna/api/v1/feedback.py:84`).
- Az üres opcionális URL-értékek `None`-ná alakítása a `Settings`-ben, és az
  engine-létrehozás try/except alá vonása (`apps/api/src/duna/main.py:110`,
  `apps/api/src/duna/config.py:39-52`). Ma egy üres `ADMIN_DATABASE_URL=` mellett az API
  el sem indul.
- A path- és query-paraméterek felső korlátja (int64) minden bigint paraméterre
  (`apps/api/src/duna/api/v1/vessel.py:123`).
- A feedback kérés méretkorlátja és a `claimed_values` véges-érték validációja
  (`apps/api/src/duna/schemas/vessel.py:340`).
- Egységes, kisbetű-normalizáló `lang` típus és egységes fallback-lánc
  (`apps/api/src/duna/repositories/expressions.py:20,36-47`).
- `/health`: egyszeri, timeoutos engine és 503-as JSON hiba
  (`apps/api/src/duna/db/session.py:310`).
- Az al-erőforrás végpontok vagy lapozzanak valóban, vagy ne adjanak `Page` burkot
  (`apps/api/src/duna/api/v1/vessel.py:216`).
- A `--no-proxy-headers` felvétele az API image CMD-jébe
  (`apps/api/Dockerfile:77`), hogy a kliens IP-je a socket peer maradjon.

### 3.4 Adatmodell

- A `VesselOwnership` elsődleges kulcsa a modellben is `(vessel_id, valid_from)` legyen
  (`apps/api/src/duna/db/models.py:370-375`); a `check_models` egészüljön ki
  PK-összevetéssel.
- Az `AppUser.password_change_required`, valamint a `Port.created_at`, `updated_at` és
  `geom` oszlopok felvétele a modellekbe (`apps/api/src/duna/db/models.py:473-503`).
- A `position` bejegyzés kikerül a `PARTITIONED_TABLES` nyilvántartásból
  (`apps/api/src/duna/ingest/partitions.py:11-14`).

### 3.5 Betöltők és CI-segédszkriptek

- A heti `last_geom` UPDATE mindig 0 sort érint
  (`scripts/dev/load_measurement.py:1989-2006`; a feltétel a `:1952-1981` frissítés után
  már hamis), így a heti betöltő sosem ír `last_geom`-ot, a napi igen
  (`scripts/dev/load_state.py:726-740`). *Lépés:* a feltétel átrendezése vagy a
  `last_geom` külön írása.
- A pozíció nélküli vagy rossz koordinátájú frissebb sor kitörli a lapos
  pozícióértékeket (`last_lat_e7`, `last_lon_e7`, `last_sog_mps`, `last_cog_deg`,
  `last_heading_deg`), a `last_geom`-ot viszont nem (`scripts/dev/load_state.py:683-740`;
  a heti ezt a sort kihagyja: `scripts/dev/load_measurement.py:1888-1890`). *Lépés:* a
  két betöltő azonos szabályt kövessen.
- A `course`/`heading` 360.0 érvényesnek számít, de a DB `CHECK` `< 360`
  (`scripts/dev/load_measurement.py:1913-1914`, `_sanitize` `:2011-2028`,
  `db/ddl/schema-source.md:1044-1047`), így egy érték az egész heti pozíció-tranzakciót
  elbuktatja; a napi helyesen `< 360`-at használ (`scripts/dev/load_state.py:676-678`).
  *Lépés:* a heti betöltő is `< 360` feltételt használjon.
- A `job_run` mindig `success`, hibás vagy üres futásnál nincs sor
  (`scripts/dev/load_state.py:786-795`, `:473-481`, `:764`), így a watchdog A2 soha nem
  riaszt a `load_state`-re. *Lépés:* a futás eredménye kerüljön a `job_run` sorba, és a
  hibás futás is írjon sort.
- A `to_int` NaN/Inf bemenetre kivételt dob (`scripts/dev/load_state.py:149-160`), így
  egy hibás CSV-cella megszakítja a teljes napi betöltést. *Lépés:* a nem konvertálható
  érték legyen `None`, ne kivétel.
- A betöltő-logika duplikált, és a két példány már elcsúszott
  (`scripts/dev/load_state.py:234-399` vs.
  `scripts/dev/load_measurement.py:77-93,232-287,588-786`). *Lépés:* a közös részek
  (sor-feldolgozás, szanálás, pozíciófrissítés) kerüljenek egy közös modulba.
- A `pytest_or_skip.py` nem létező útvonalra és pytest exit 5-re is 0-val tér vissza
  (`scripts/ci/pytest_or_skip.py:104-125`), a `just test-component` pedig ma is ezen az
  úton fut (`justfile:147-148`). *Lépés:* nem létező útvonalra és exit 5-re a szkript
  adjon nem nulla exitet.
- A `seed_build_catalogue.py` nem idempotens: a `vessel` beszúrás a `slug` egyedi
  kulcson ütközik újrafuttatáskor (`scripts/ci/seed_build_catalogue.py:63-102`).
  *Lépés:* `ON CONFLICT (slug) DO NOTHING`, vagy a meglévő sor frissítése.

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
- A `schema-source.md` seedje elmarad a migrációk által létrehozott referenciadatoktól
  (`db/ddl/schema-source.md:2915-2929`, `:3035-3129`, `:2751-2790`, `:2835-2870` vs.
  `db/migrations/versions/20261220_0043_vessel_categories.py:286,289,320,323` és a `0031`
  angol sorai). A forrásból olvasó eszközök (`scripts/dev/load_state.py:428`,
  `scripts/dev/load_measurement.py`, `scripts/ais-receiver/make_type_case.py:27`) szűkebb
  készletet látnak, mint egy migrált DB. *Lépés:* a seed szinkronizálása a `0031`/`0043`
  végállapotával, vagy a seed kivétele a generált DDL-ből.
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
- A `validate_ddl.py` csak a `schema-source`-t validálja, a CI-ban mindig `--no-gis`
  módban (`db/tools/validate_ddl.py:236-243`, `justfile:89-91`), így a migrációk által
  épített séma, a `geometry(Point,4326)`/SRID és a GIST/GIN indexek soha nem
  validálódnak. *Lépés:* `--from-migrations` mód, vagy külön GIS-es CI lépés.
- A `check_models.py` a defaultokon túl a típust, a nullabilitást, a kulcsokat, a DB-only
  táblákat és a nézeteket sem ellenőrzi (`scripts/ci/check_models.py:104-112`,
  `:136-162`, `:150-152`; a `:150-152` hibaüzenet fordított). Konkrét kihagyott eltérés:
  az `apps/api/src/duna/db/views.py:39` a `river_km`-t `Numeric(8,2)`-ként deklarálja, a
  nézet `numeric(8,3)`. *Lépés:* a `model_tables()` adja vissza a `(típus, nullable)`
  párt és a PK oszlopokat, az összevetés iteráljon a DB kulcsain is. A 3.4 pont
  PK-összevetése ennek a része.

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
- **Duplikált jogosultság-ellenőrző SQL** közös helperbe
  (`apps/api/src/duna/services/feedback_review.py:40-143`).
- **A lifespan** táblázatvezérelt helperre (`apps/api/src/duna/main.py:126`).
- **A build felesleges kérései.** Az `aliases` és `certificates` választ az adatlap
  eldobja, a teljes katalógus kétszer kérődik le
  (`apps/web/src/lib/vessel.ts:733-746`, `apps/web/src/lib/sitemap.ts:36`).
- **Rendezés és lapozás.** A `sort=name` a `sort_name` oszlopra fusson, ne korrelált
  subqueryre (`apps/api/src/duna/repositories/vessel_repo.py:299-317`); a wildcard `q`
  ág térjen át keyset-lapozásra (`:378-397`).
- **Dekóder.** A holt `text_payload` levágás és a `decode_static` típusellenőrzés
  (`apps/api/src/duna/ingest/decoder.py:447`).
- **Dedup.** A `received_at` normalizálása a hash pontosságára
  (`apps/api/src/duna/ingest/dedup.py:20-23`).
- **Kikötő oldal.** Az elavult „célkikötő" szöveg és a holt ág törlése
  (`apps/web/src/lib/ports.ts:83-84`, `apps/web/src/scripts/port-connections.ts:138`).
- **Dinamikus adatlap.** A `destination_*` eredet-mezők kiszűrése a forráslistából
  (`apps/web/src/scripts/dynamic-vessel.ts:204-216`).
- **Tesztek.** A forrásszöveget ellenőrző tesztek helyett viselkedést vizsgáló tesztek
  (`apps/api/tests/unit/test_nas_production_deploy.py`, `test_crontab_environment.py`,
  `test_web_image_build.py`); a seedelt image publikálását rögzítő elvárás felülírása.
- **Dokumentáció és kód kapcsolata.** A kód kommentjei dokumentum-fejezetszámokra
  hivatkoznak; a működő horgokat (`funkcio-leiras` §1 és §3.1, `release-terv` §3.3,
  `ingest-terv` 9. pont 5., `ais-vevo-terv` 4.2 / 5.2 / 5.3 / 10.,
  `adatbetoltes-utmutato` 4. pontja) meg kell tartani, a hibás hivatkozásokat
  (`release-terv` §3.5, §9, §11 és „5. pontja" az `infra/smoke.sh`, `infra/deploy.sh`,
  `infra/deploy-nas.sh`, `infra/deploy-staging.sh`, `infra/deploy-production.sh` és a
  `docs/megvalosulas/09-…` fájlokban) pedig a kommentekben kell javítani.
- **Tartalom.** A német referenciafordítások hiánya (`just content-report`), valamint a
  hajóknál hiányzó üzemeltető, honos kikötő és lobogó adatok.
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
- **Betöltők és CI-segédszkriptek – kisebb hibák.** A `load_photos.py` egy hibás
  manifest-sor miatt megállítja a feltöltést (`scripts/dev/load_photos.py:59-78`); a
  `preview.py` sikertelen build után a régi `dist/`-et szolgálja ki
  (`scripts/ci/preview.py:201-218`); a napi MMSI-szűrő nem ellenőrzi a 9 jegyű tartományt
  (`scripts/dev/load_state.py:97-102`, a heti igen:
  `scripts/dev/load_measurement.py:391-393`); a heti betöltő többször végigfut a teljes
  üzenettáblán, a `--limit` pedig rendezetlen
  (`scripts/dev/load_measurement.py:1007-1012,1316-1319,1482-1500,1837-1838`).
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
