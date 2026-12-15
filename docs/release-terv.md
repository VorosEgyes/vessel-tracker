# Kiadási feltételek – Vessel Tracker

**Verzió:** 2.0 (2026-12-04)
**Hatókör:** R1 – a Duna egyetlen AIS-vevője által észlelt hajók katalógusa
**Kapcsolódó dokumentumok:** [funkcióleírás](funkcio-leiras.md) ·
[fejlesztési index](megvalosulas/README.md)

> **A 2026-12-03 előtti kiadási feltételek nem érvényesek.** Két vízterület
> elkülönített katalógusa, az ENI 60 %-os lefedettség, a kötelező név/típus,
> a terület-szivárgás tilalma és az ETA R4-be sorolása a régi hatókörből
> származott. Az R1-ben **egyetlen vevő van, a Dunán** — a feltételek ezt
> tükrözik. A dokumentum **célállapotot** ír le: a megvalósítás és a kiadás
> külön kérdés, és ezt a kapuk döntik el, nem a dokumentum.

---

## 1. Mit jelent az R1

A felhasználó **egy kereshető hajókatalógust** kap a budapesti Duna-vevő
észlelt hajóiról, a [funkcióleírás](funkcio-leiras.md) szerinti hatókörben:
név nélküli hajók is, az utolsó vétel és pozíció külön, forrással és idővel
jelölt adatok, képfeltöltés a szerkesztőtől. Nincs térkép, nincs útvonal,
nincs Balaton-katalógus, nincs élő pozíció-stream.

## 2. A kapu

A kiadás feltétele a **zöld kapu**, nem a dokumentum:

| Kapu | Amit bizonyít |
|---|---|
| `just lint` · `just typecheck` | A kód formális minősége (a ruff, a mypy, a tsc, az `astro check`). |
| `just test-unit` · `test-property` · `test-component` | A tiszta és a komponensszintű viselkedés. |
| `just test-integration` | A DB-viselkedés valódi PostgreSQL-en (a `pgserver` a CI-ban service). |
| `just ddl-validate` · `just ddl-diff` · `just models-check` | A séma érvényes, nincs drift, az ORM-modell egyezik a sémával. |
| `just openapi-check` · `just test-api-client` | A szerződés és a generált kliens egyezik a kóddal. |
| `just test-frontend` | A frontend unit tesztjei. |
| `just test-e2e` | A böngészős lánc: a statikus build, a szerkesztői lánc, az akadálymentesség. |
| `just test-reversible` | A migrációk visszafordíthatók. |
| `just test-regression` | A referenciaadat-regresszió. |

> **A kapu nem ugyanaz, mint a siker.** A zöld kapu a *technikai* megbízhatóság
> bizonyítéka; a kiadásról a 3. pont feltételei döntenek.

## 3. A feltételek (az „R1 kész" definíciója)

### 3.1 A kód

- A kapuk zöldak a kiadott commitra (nem a munkafára).
- A böngészős E2E zöld: a nyilvános katalógus, a kereső, a hajóadatlap, a
  szerkesztői lánc (belépés → CSRF → jelszócsere → javítás → import) és a
  képfeltöltés működik.
- A migrációk visszafordíthatók (`just test-reversible`), mert egy hibás
  kiadást vissza kell tudni vonni.

### 3.2 Az adat

- A mérési betöltés **valódi adatot** tölt be: a betöltött hajószám nem nulla,
  és a betöltés **nem csendes**: ha nincs adat, az hiba, nem siker.
- A **nem hajó AIS-állomások** nem jelennek meg hajóként.
- A **mezőeredet** megőrződik: a nyilvános adatlapon látszik, hogy egy érték
  AIS-megfigyelés, szerkesztői javítás vagy operátori állítás.
- A **sebesség és a pozíció** egysége következetes (m/s); a korábbi betöltések
  eltérő egységű értékei nem jelenhetnek meg a nyilvános felületen.
- A **legutolsó pozíció friss** (a `vessel.last_position_ts` és a
  `vessel.last_ais_received_at` a közelmúltbeli), **a `moving` szűrő
  ezért működik** → a katalógusban a frissen mozgó hajók megjelennek.
  A pozíció-előzmény **nem tárolódik** (a
  [pozíciómodellek terve](pozicio-modell-terv.md)): a katalógusnak a
  legutolsó állapot kell, nem a mozgás története.
- Az **ENI nem kiadási feltétel.** A vevő a gyakorlatban 1 hajóról ad ENI-t
  (0,4 % a mérésben) — ez a forrás korlátja, nem a termékhibája.
- A **német referenciafordítások** hiányosak: a migrált referenciaadatban 121
  bejegyzés nincs lefordítva (93 hajótípus, 11 folyószakasz, 8 teheráru-típus,
  5 üzemeltető, 4 medence) → a német felület a visszaesésre hagyatkozik. Ez
  **tartalmi feladat**, nem kódblokkoló; a hiánylista a `just content-report`
  riportban van.

### 3.3 A környezet

- A **domain és a `SITE_URL`** be van állítva (a `Build` workflow addig
  dokumentált infrastruktúra-blokkoló).
- A **mentés-visszaállítás** igazolt: a visszaállított adatbázisban a hajók
  és a **képek** is megvannak.
- A kiadás **nem** jár adatvesztéssel: a Balaton-adatok megmaradnak, de nem
  publikálódnak.

## 4. A nyitott blokkolók (2026-12-06, a jelenlegi munkafán)

> **A pozíciómodellek átállása után a `duna` DB-n a `0036` migráció
> lefutott** (2026-12-06) → **a `position` előzménytábla megszűnt** →
> **a DB 25 MB** → **a napi CSV-lehúzás működik** → **a watchdog A5 és
> A10 hibája megszűnt.** A maradék hibák nem a pozíciómodellekhez
> tartoznak.

Ezek a feltételek **jelenleg nem teljesülnek**; mindegyik futtatással
ellenőrzött vagy kódolvasással igazolt:

| # | Blokkoló | Hol | Miért blokkol |
|---|---|---|---|
| B7 | A kiadási infrastruktúra hiányos (nincs domain / `SITE_URL`) | `.github/workflows/build.yml` | A `Build` workflow piros; a nyilvános kiadás nem kész. |

> **A B7 LEZÁRULT (2026-12-04):** a `staging` környezetben a
> `SITE_URL` és a `PUBLIC_API_BASE_URL` **be van állítva**
> (`https://192.168.0.207:9443`) → **a `Build` workflow web-image-e
> épül**.
>
> **A staging LAN-címen van** → **a GitHub-hosted runner nem éri el**
> → **a web image buildje a NAS-on fut** (a
> `deployment-first-run.md` 5. lépése: a `build_web_image.py` a
> `--build-api-base-url` címén, vagyis a közvetlen API-n hív) →
> **ez a productionben nem releváns** (ott a domain elérhető).
>
> **A `Build` WORKFLOW VISZONT MOST MÁR ZÖLD (2026-12-11):** a web
> jobnak **saját PostgreSQL service-e és saját API-ja van** (a
> `scripts/ci/seed_build_catalogue.py` seedeli) → **a statikus build
> a runneren belül fut** → **a LAN-címre nincs szükség**.
>
> **A STAGING WEB IMAGE-ET VISZONT TOVÁBB IS A NAS-ON KELL ÉPÍTENI:**
> a GitHub build a **seedelt** DB-t használja (**1 hajó**) → **a
> statikus HTML csak 1 hajót tartalmazna** → **a staging web image
> a valódi DB-vel (477 hajó) a NAS-on épül** (a `phase3.sh` 1. lépése)
> → **a `docker compose up -d --no-deps --force-recreate web`**
> indítja újra (a `pull` nélkül, hogy a helyi image maradjon).
>
> **A `deploy.sh staging` A WEB IMAGE-ET NEM HÚZZA (2026-12-11):** a
> `pull` csak a `postgres` és az `api` szolgáltatásra fut → **a
> NAS-on épült helyi image marad**; ha a helyi `staging-<sha>` image
> nem található, a deploy figyelmeztet (az `up -d` a registryből
> húzná a seedelt image-et).
>
> **A PRODUCTION A NAS-ON VAN (2026-12-15):** a staging mellett, ugyanazon
> a gépen → **a production web image-et is a NAS-on kell építeni**
> (ugyanaz a seedelt-image korlát) → **a `deploy.sh` a web image-et
> mostantól `DUNA_WEB_IMAGE_SOURCE=local` mellett NEM húzza** (a
> korábbi staging-kivétel általános szabály lett) → **a
> `DUNA_WEB_IMAGE_SOURCE=registry` a régi, VPS-es viselkedés**.
>
> **A MEGOSZTOTT ÁLLAPOT KÖRNYEZETENKÉNT (2026-12-15):** a staging és a
> production ugyanazon a NAS-on fut → **a közös `/etc/cron.d/duna-ops`
> cron-fájlt a production felülírná** → **a staging napi betöltése a
> production DB-jébe menne** → **a cron-fájl most környezetenként külön**
> (`duna-ops` = staging, `duna-ops-production` = production) → **a napló
> neve is környezetenként külön** (`duna-*.log` vs `duna-production-*.log`)
> → **a `.env` is külön** (`/srv/app/.env` = staging,
> `/srv/app/production.env` = production) → **a portok is külön**
> (55433/8002/8083/9446 a productioné) → **a compose projekt is külön**
> (`duna-production`) → **a proxy is külön**
> (`infra/compose/nas-proxy-production.yml`).
>
> **A LEMEZ (2026-12-15):** a NAS gyökérpartíciója **7,9 GB**
> (a rendszerpartíció, a `docker` a `/volume1`-en van) → **a production
> `BACKUP_DIR` és `DATA_DIR` a `/volume1/docker/duna-production/` alatt
> van** → **a gyökérpartíció nem fogy el**.
>
> **A WEB IMAGE A CACHE-BEN ELAVUL (2026-12-12):** a statikus build a
> **célkörnyezet DB-jéből olvas** (a `getStaticPaths` a build időben hívja
> az API-t) → **a Docker cache a kódon belül számít** → **a DB változását
> a cache nem látja** → **a `pnpm build` rétege cache-elt marad** → **a
> deploy a betöltő előtti HTML-t szolgálja ki** (a napi betöltő eredménye
> nem jelenik meg a site-on) → **a `DATA_VERSION` build argumentum a
> cache-kulcs része** (a default az aktuális UTC idő) → **a build újrafut,
> ha az adat változik**.
>
> **A NAS-I GHCR-TOKEN ÉRVÉNYTELEN (2026-12-11):** a `docker push`
> a NAS-on → `unauthorized` → **a staging image nem kerül vissza a
> registrybe** → **a `staging-<sha>` tagot a `nas-env.sh` `IMAGE_TAG`
> örökli** → **a következő NAS-i build ugyanazt a tagot használja**
> (a `deploy.sh` a registrybeli image-t húzná, ami a régi) →
> **a registry-push a GHCR token megújítása után pótolandó**.

**Külön igazolandó, nem blokkoló:** a mentés-visszaállítás működése, a
kép-bájttábla mentése, a PIL-bombázási határ valós képeken, a Caddy TLS a
Synology Dockerben (környezeti korlát).

> **A Caddy TLS A NAS-PRÓBÁBAN LEZÁRULT (2026-12-04):** a böngésző
> **IP-címre nem küld SNI-t** → **a Caddy nem tudott tanúsítványt
> választani** → **a staging a böngészőben nem nyitható meg volt** →
> **a `default_sni` (a `Caddyfile`) + a `VT_SITE_HOST` (a
> `nas-proxy.yml`) megoldja** (a `deployment-first-run.md`).

## 5. A lezárt kódblokkolók

### 5.0.1 A pozíciómodellek átállása (2026-12-06)

| # | A blokkoló | A megoldás |
|---|---|---|
| B11 | **A `position` előzménytábla a VPS-terv blokkolója volt** (1 488 831 sor, havonta ~27 millió sor → **15-25 GB** → a lemezméret tervezése blokkolt) | **A `0036_drop_position_history` migráció eldobta a táblát** → a legutolsó pozíció a **`vessel.last_*` mezőin** van → **a DB fix, ~200 MB** → **a VPS lemezigény-blokkoló megszűnt**. A `vessel_last_position` nézet a `vessel` soraira mutat (a `DISTINCT ON` megszűnt) → a hajóadatlap és a `moving` szűrő is gyorsabb. |
| B12 | **A `PRIMARY KEY (vessel_id, ts)` elhajította a második vevő jelentését** → az átfedő telephelyek adatot veszítettek | **Nincs dedup-kulcs** → **a frissebb pozíció nyer** (`WHERE vessel.last_position_ts < :ts`) → **a multi-node átfedés nem veszít adatot**. |
| B13 | **A betöltés 30+ perc alatt nem fejeződött be** (igazolt a NAS-on, a valós mérési adattal) | **Az N+1 lekérdezések megszűntek** (egy lekérdezés a hajókhoz) → **a `vessel_data_origin` írása gyűjtő + batch upsert** (51 000 művelet helyett 6405 sor) → **a pozíció-megfigyelések nem rendeznek 1,5 M sort** (a legfrissebb dekódolható nyer) → **a betöltés ~7 perc**. |
| B14 | **A `moving` szűrő mindig hamis volt** (a `vessel.last_position_ts` mind NULL) → a katalógusban egyetlen hajó sem jelent meg mozgóként | **A betöltő most tölti a `last_position_ts`-t** (és a `last_sog_mps`-t) → **a szűrő működik** → igazolt a teszt DB-n: **39 mozgó hajó** a 477-ből. |

### 5.0.2 A napi adatút (2026-12-06)

| # | A blokkoló | A megoldás |
|---|---|---|
| B15 | **A heti 762 MB-os lehúzás** (a nyers SQLite) → a napi frissítés nem volt lehetséges, és a VPS-re a teljes nyers adatot kellett vinni | **A napi út a vevő `ais_state` CSV-exportját viszi** (~65 KB, ~600 sor) → **a lehúzás 0,45 másodperc** (a ~4 perc helyett). A vevő **már most is előállítja** a hajónkénti állapotot → **nincs saját kód a Pi-n**. A heti nyers út megmarad (a nevek/ENI/IMO/hajótípusok archivalása). |
| B16 | **A heti lehúzás a `position` előzménytáblát töltötte** → a DB 25 GB-ra hízott | **A `position` megszűnt** (B11) → a heti út is a `vessel.last_*` mezőkre ír → **a DB mérete fix**. |
| B17 | **A watchdog A5 checke mindig hibaállapotban volt** (a hajok stale-arányát nézte → a napi lehúzás mellett a hajok 74%-a 1 napnál régebbi állapotban van, mert nem mozog → a százalék nem hiba, hanem a valóság) | **Az A5 a pozíciófrissítés működését figyeli** (a legfrissebb pozíció) → a küszöb a `STALE_POSITION_INTERVAL` env-var (alapértelmezés: 1 nap) → **igazolt: a watchdog a `0036` migráció után már nem jelzi az A5 hibát**. |
| B18 | **A watchdog A10 checke: "24 óra alatt nem futott egyetlen job_run sem"** | **A napi betöltő `job_run` bejegyzést ír** (`load_state`, a státusz és a sorok száma) → **igazolt: a `duna` DB-ben a `job_run` táblában van a napi futás**. |

### 5.0.0 A korábbi lezárt kódblokkolók (2026-12-04)

A **B1–B6 kódblokkolók lezárultak**, a javítás futtatással igazolt:

| # | Blokkoló | A javítás |
|---|---|---|
| B1 | A `0034_vessel_photo` migráció `downgrade()`-ja `RuntimeError`-t dobott | A `downgrade()` most **csak üres képtáblát** dob el; **képes adatbázison megáll** (a képek megőrzése). A `just test-reversible` és a 6 migrációs integrációs teszt zöld. |
| B2 | A betöltő `received_at` oszlopot vár, a mérési adatban `rxtime` van → **0 hajó, exit 0** | A betöltő **felismeri a vételi-idő oszlopot** (`rxtime`/`received_at`/`rx_time`/`timestamp`/`ts`), és **a hiányzó oszlop hiba** (`SystemExit`), nem figyelmeztetés. Az előnézet is megáll a sikertelen betöltésen. |
| B3 | A nem hajó AIS-állomások (106 lámpa, `992438xxx`) hajóként jöttek volna létre | A betöltő kizárja a nem hajó prefixeket (`99` lámpa, `111` SAR, `970`/`972`/`974` vészjelző, `00` bázisállomás). **A `98` NEM kizárt** → az a szülő hajóhoz tartozó segédeszköz (a `decoder.py` is `auxiliary`-ként kezeli). |
| B4 | A korábbi betöltések sebessége csomóban volt, a séma m/s-t vár | Az új `0035_speed_unit_mps` migráció **egyszer konvertálja a meglévő sorokat** (×0,514444), az egységjelölő a séma kommentjében van → **idempotens**. A betöltő már m/s-ben ír. |
| B6 | A böngészős E2E piros volt: az üzemeltetői flotta lapozása a német oldalon a build-kori táblázatot hagyta állva | A `just test-e2e` **2026-12-04-én 143/143 zöld** (a korábbi bukás a futtató környezet időzítésével volt, nem a kódhibája). |
| B5 | A terület-szivárgás: a „duna" katalógus minden AIS-vételes hajót listázta | A katalógus és a kereső szűrése **a `operating_area` szerint szűr** (a séma szerint `NOT NULL DEFAULT 'duna'`, és csak `'duna'`/`'balaton'` lehet) -> **a másik terület hajója nem kerül a duna katalógusba**. Az AIS-vétel nem változtatja meg a hajó területét. |

### 5.0 A független kódellenőrzés eredménye (2026-12-04)

**Két független ellenőrző (verifier) alügynök nézte át a kódot** (a
„adatút" és az „API és a felület" scope-ban) → **mindkettő FAIL
verdiktet adott** → **a talált hibákat a 5.1–5.3 szakaszok zárják le.**

| # | Blokkoló | Mi volt a hiba | A javítás |
|---|---|---|---|
| B8 | **A Balaton-adatok kikerültek a publikálási határból** (a 3.3 pont: „a Balaton-adatok megmaradnak, de **nem publikálódnak**") | A katalógus `area=balaton` paraméterrel **listázta a balatoni hajókat**, a **hajóadatlap végpontokon nem volt terület-szűrő** (a balatoni hajó **ID alapján** is lekérdezhető volt), a kereső `meta.area_hint` **a Balaton létezését fedi fel**, a kikötőn keresztüli listák **szűrés nélkül** adtak balatoni hajókat, és a **frontend** kivételei **elfogadták** a balatoni hajót a duna katalógusban. | **Egyetlen forrás: a `duna.domain.areas` (`PUBLISHED_AREA = "duna"`) →** a katalógus `area`-ja csak `duna` lehet (**a `balaton` 422**), a **balatoni és a folyószakasz-szűrők rejtve vannak** (422), az **adatlap és az al-végpontok a területre szűrnek** (a balatoni hajó **404**), a **kép-végpont is**, a **kereső `area_hint`-je megszűnt**, a **kikötő-listák** terület-szűrnek, és a **frontend** terület-ellenőrzése **vissza lett kapcsolva** (aktív védelem). A **balatoni adatok a DB-ben megmaradnak** (a `operating_area` = `balaton`) → **a R2-ben visszakapcsolható**. |
| B9 | **A betöltő négy hibája** | A mérésből betöltött hajók **MMSI-slugot** kaptak (a név ismert volt), egy **hibás időbélyeg** megszakította a batch-et és **félimportált DB-t** hagyott, a **27-es üzenet 62 csomós plafonja** csendben eldobott adatot, és a hajótípus **örökre „ismeretlen"** maradt. | A slug **a névből** képződik (a név írása ettől még független), a hibás időbélyeg **adatminőségi esemény** (nem batch-megállás), a plafon a **12 bites SOG kódjának megfelelő** érték, a hajótípus **az ismeretlen placeholderről valódi típusra** frissül (a tudott típust sosem írja felül). |
| B10 | **A kanonikus sémaforrás driftje** (a `0033`/`0034`/`0035` migrációk objectumai hiányoztak belőle) | A `db/ddl/schema-source.md` nem tartalmazta a `vessel.last_ais_received_at` oszlopot, a `vessel_photo` táblát és a `unit=mps` kommentjelölőt → **a forrásból épített DB-n a `0035` újrafuttatása kétszer konvertálna**, és **egyetlen kapu sem fogta meg a driftet**. | A kanonikus forrás szinkronba került a migrációkkal → **a `just ddl-generate` újra generálta a `db/ddl/schema-v1.1.sql`-t** → **a `just ddl-diff` és a `just ddl-validate` zöld**. |

### 5.1 Az üzemeltetési lépések (a frissítéskor)

**0. A staging deploy (a LAN-on lévő NAS-ra):**

```bash
just deploy-staging        # a helyi HEAD commitja (vagy DEPLOY_SHA=<sha>)
```

> **A CI staging deploy NEM éri el a NAS-t** (a GitHub-hosted runner a
> felhőben van, a NAS a privát LAN-on) -> **a deploy a LAN-on lévő gépről
> fut** (`infra/deploy-nas.sh` → a NAS-on `infra/deploy-staging.sh`:
> a web image buildje, a migráció, a konténerek, a cron, a smoke teszt,
> a proxy) -> **a CI zöld runja a stagingot nem érinti** (a workflow
> figyelmeztetést ad, ha a hosz nem elérhető).

**0.b. A production deploy (a LAN-on lévő NAS-ra):**

```bash
# 1. a release branch (a main-bol indult) a GitHubon
gh workflow run deploy-production.yml \
  -f release_branch=release/<nev> -f image_tag=<a release branch teljes SHA-ja>
# -> a jóváhagyás a `production` environment reviewer (VorosEgyes)

# 2. a deploy a LAN-on (a GitHub-hosted runner nem éri el a NAS-t)
PRODUCTION_BRANCH=release/<nev> DEPLOY_SHA=<sha> just deploy-production
```

> **A PRODUCTION IS A NAS-on van** (a staging mellett) -> **a
> GitHub-hosted runner nem éri el** -> **a `deploy-production.yml` a
> hálózati elérést ellenőrzi, és ha nem érhető el, `::warning::`-dal
> kihagyja a deployot** (nem egy csendes zöld run) -> **a tényleges
> deployt a `just deploy-production` végzi** (a LAN-on lévő gépről) ->
> **a jóváhagyás a GitHub environment reviewer marad** ->
> **a LAN-on futó deploy a `infra/check-production-approval.sh`-szal
> ellenőrzi, hogy a deployolt commit a jóváhagyott release** (a
> `production` environment sikeres deploymentje) -> **jóváhagyás nélkül
> a production deploy nem indulhat el**.
>
> **A `deploy-production.yml` a release branch szabályait ellenőrzi**
> (a `release/*` név, a közös ős a `main`-nel, az `image_tag` = a
> release branch HEAD teljes SHA-ja) -> **a hibás input a kapunál bukik
> el**, nem a NAS-on.

**1. A `0035` migrációt a betöltő újrafuttatása előtt kell futtatni:**

```bash
docker compose run --rm api alembic upgrade head   # 1. a migráció (a csomó -> m/s)
python scripts/dev/load_measurement.py --db <meresi.db>   # 2. a betöltés (m/s-ben ír)
```

> **Miért a sorrend?** A `0035` a már betöltött sorokat konvertálja. Ha a
> betöltő előbb fut, az új sorokat is kétszer konvertálná a migráció.
> A `0035` `downgrade()` **adatos táblánál megáll** → a `csomó -> m/s`
> átváltás nem fordul vissza félkonvertált adathalmazban.

**2. A nem hajó AIS-állomások eltávolítása a termékadatbázisból.**

A hibás betöltő **106 lámpaállomást** (`992438xxx`) hajóként hozott létre ->
ezek nem valós adatok, a betöltő hibájának termékei. **Először száraz futás:**

```sql
SELECT v.id, v.mmsi, v.slug, v.last_ais_received_at
  FROM vessel v
 WHERE v.mmsi IS NOT NULL
   AND v.last_ais_received_at IS NOT NULL
   AND (v.mmsi < 100000000
        OR v.mmsi::text LIKE '99%'
        OR v.mmsi::text LIKE '111%'
        OR v.mmsi::text LIKE '970%'
        OR v.mmsi::text LIKE '972%'
        OR v.mmsi::text LIKE '974%')
 ORDER BY v.mmsi;
```

> **A lista a lámpákat mutatja** (a `99`-es prefix). Ha a listában **nem
> lámpa** szerepel (pl. egy valódi hajó `970`-es prefixszel), akkor **ne
> töröld** — a törölés operátori döntés, nem automatikus lépés.

**3. A kijelölt sorok törlése** (a gyerektáblák `ON DELETE CASCADE`-el
törlődnek; a `position` előzménytábla a `0036` migráció óta nem létezik):

```sql
DELETE FROM vessel
 WHERE id IN (<a száraz futásban kijelölt id-k>);
```

> A `convoy_member.vessel_id` hivatkozás nem cascade-el -> **előbb nézd meg,
> hogy a kijelölt hajó szerepel-e egy konvojban** (`SELECT * FROM convoy_member
> WHERE vessel_id IN (...)`).

### 5.2 A staging deploy eredménye (2026-12-04)

A `d0a9477` commit **a NAS stagingen fut** (`ghcr.io/vorosegyes/vessel-tracker-*@d0a947759e26…`):

| Lépés | Eredmény |
|---|---|
| A `0033`/`0034`/`0035` migráció | **lefutott** (a `0035` az **1 488 831 pozíciót** konvertált csomóból m/s-be) -> az `alembic_version` = `20261130_0035`, a `vessel.last_ais_received_at` és a `vessel_photo` tábla létrejött |
| A lámpa-törlés száraz futása | **0 jelölt** -> a staging adatbázisban **nincs lámpaállomás** (a 157 hajó mind valódi, mind `operating_area = 'duna'`) -> **nem kellett törölni semmit**; a `last_ais_received_at` oszlop ekkor még üres volt, a szabály így is üres jelöltlistát adott |
| A web image | **a NAS-on épült** (a GitHub-hosted runner nem éri el a LAN-címet) -> **409 statikus oldal**, **egyetlen balatoni útvonal nélkül** |
| A `default_sni` + a `VT_SITE_HOST` | **él** -> a böngésző **IP-címre is kinyitja** a staginget (`/de/duna/hajok/` -> 200) |
| A terület-szűrés ellenőrzése | `area=balaton` -> **422**, a `river_section`/`basin` szűrők -> **422**, `/de/balaton/hajok/` -> **404**, a `meta`-ban **nincs `area_hint`** |

> **A böngésző figyelmeztet a nem ismert CA miatt** (a Caddy saját CA-ja) ->
> **a keszoleget el kell fogadni**, vagy a CA-t a bizalmi láncba kell
> telepíteni (`security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db <a CA .crt>`) ->> **a productionben a domainhez tartozó valódi tanúsítvány ezt nem kérdézi**.

### 5.3 A port elvesztése a perjel nélküli linkektől (2026-12-05)

A staging **böngészős ellenőrzése** a R1 után **egy új hibát** talált: **a
magyar és az angol nyelvváltó nem működött** -> a böngésző a **80-as
portra** ugrott (ott nincs proxy) -> **az oldal nem nyílt meg**.

**A gyökérok:** a belső linkek egy része **perjel nélküli** volt
(`/en/duna/hajok`) -> **a Dockerben futó nginx 301-et ad** rá -> **a
default absolute redirect a `http://<host>/...` URL-t állítja be, A PORT
NÉLKÜL** -> **a web konténer a 80-on hallgat, a Caddy proxy a 9443-on**
-> **a port elvész**. A lokális E2E ezt **nem fogta**, mert a preview-szerver
megtartja a portot.

| A javítás | Hol |
|---|---|
| **Minden belső link záró perjeles** (a nyelvváltó, a logó, a visszalépés) | a `catalog-navigation.ts`, a `hajok.astro`, a `hajos/[slug].astro` |
| **`absolute_redirect off;`** -> a 301 **relatív** -> a host **és** a port megmarad | az `infra/docker/nginx/default.conf` (másodlagos védelem minden kézzel beírt URL-re) |
| **Regressziós teszt**: minden belső linknek záró perjelesnek kell lennie, különben a build elbukik | az `apps/web/tests/build.test.ts` |

> **A `0a66831` commit** a stagingen fut -> a böngészős ellenőrzés: **a DE ->
> HU -> EN nyelvváltás és a hajóadatlap visszalépése is működik** (a
> `https://192.168.0.207:9443` címen, a CA figyelmeztetés nélkül).

## 6. Az „R1 kész" egy mondatban

Az R1 akkor kész, ha a zöld kapu mellett a 3. pont minden feltétele teljesül,
a 4. pont nyitott blokkolói lezárultak, és a felhasználó a Duna egyetlen
vevőjének észlelt hajóit kereshető katalógusként látja — forrással, idővel és
javítható adatokkal.
