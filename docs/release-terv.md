# Kiadási feltételek

**Hatókör:** R1 – a Duna egyetlen AIS-vevője által észlelt hajók katalógusa
**Kapcsolódó dokumentumok:** [funkcióleírás](funkcio-leiras.md) ·
[fejlesztési index](megvalosulas/README.md) ·
[fejlesztési irányok](fejlesztesi-iranyok.md)

> Ez a dokumentum a kiadás feltételeit és a deploy menetét írja le. A nyitott hibák és
> a következő lépések a [fejlesztési irányok](fejlesztesi-iranyok.md) dokumentumban
> vannak.

## 1. Mit jelent az R1

A felhasználó **egy kereshető hajókatalógust** kap a budapesti Duna-vevő észlelt
hajóiról, a [funkcióleírás](funkcio-leiras.md) szerinti hatókörben: név nélküli hajók
is, az utolsó pozíció külön, forrással és idővel jelölt adatok, képfeltöltés a
szerkesztőtől. Nincs térkép, nincs útvonal, nincs Balaton-katalógus, nincs élő
pozíció-stream.

## 2. A kapu

A kiadás feltétele a **zöld kapu**, nem a dokumentum. A teljes fejlesztői kapu a
[fejlesztési index 3. pontjában](megvalosulas/README.md#3-a-kapuk) van felsorolva; a
release-kapu ennél több:

| Kapu | Amit bizonyít |
|---|---|
| `just check` | A formális minőség: lint, típus, unit és property tesztek, integráció, DDL, modellek, OpenAPI, kliens. |
| `just test-app` | A teljes `duna` csomag lefedettsége a release-küszöbön. |
| `just test-e2e` | A böngészős lánc: a statikus build, a katalógus, a kereső, az adatlap, a szerkesztői lánc, az akadálymentesség. |
| `just test-perf` | A böngészős és API-teljesítménykapu. |
| `just test-regression` | A referenciaadat-regresszió. |
| `just test-reversible` | A migrációk visszafordíthatók. |

> **A kapu nem ugyanaz, mint a siker.** A zöld kapu a technikai megbízhatóság
> bizonyítéka; a kiadásról a 3. pont feltételei döntenek.

## 3. A feltételek (az „R1 kész" definíciója)

### 3.1 A kód

- A kapuk zöldek a **kiadott commitra** (nem a munkafára).
- A böngészős E2E zöld: a nyilvános katalógus, a kereső, a hajóadatlap, a szerkesztői
  lánc (belépés → CSRF → jelszócsere → javítás → import) és a képfeltöltés működik.
- A migrációk visszafordíthatók (`just test-reversible`), mert egy hibás kiadást vissza
  kell tudni vonni.

### 3.2 Az adat

- A betöltés **valódi adatot** tölt be: a betöltött hajószám nem nulla, és a betöltés
  **nem csendes** — ha nincs adat, az hiba, nem siker.
- A **nem hajó AIS-állomások** nem jelennek meg hajóként.
- A **mezőeredet** megőrződik: a nyilvános adatlapon látszik, hogy egy érték
  AIS-megfigyelés, szerkesztői javítás vagy operátori állítás.
- A **sebesség és a pozíció** egysége következetes (m/s).
- A **legutolsó pozíció friss**, és a `moving` szűrő ezért működik. A
  pozíció-előzmény nem tárolódik ([pozíciomodell](pozicio-modell-terv.md)).
- Az **ENI nem kiadási feltétel**: a vevő a gyakorlatban kevés hajóról ad ENI-t, ez a
  forrás korlátja, nem a termék hibája.
- A **német referenciafordítások** hiányosak; ez tartalmi feladat, nem kódblokkoló. A
  hiánylista a `just content-report` riportban van.

### 3.3 A környezet

- A **Balaton-adatok megmaradnak, de nem publikálódnak**: a kiadás nem jár adatvesztéssel.
- A **mentés-visszaállítás** igazolt: a visszaállított adatbázisban a hajók és a képek
  is megvannak. Ez ma nem teljesül (lásd a 8. pontot).
- A **domain és a `SITE_URL`** be van állítva. A staging és a production jelenleg
  LAN-címen érhető el, ezért a nyilvános kiadás feltétele nem teljesül.

### 3.4 A szerkesztői lánc

A szerkesztői felület a kiadás része: belépés, CSRF-védelem, kötelező jelszócsere,
mezőjavítás auditálva, konfliktuskezelés, CSV-import, képfeltöltés és -törlés,
visszajelzések és adatigények elbírálása. A láncot a `just test-e2e` fedi.

### 3.5 A katalógus nem üres

A kiadás feltétele, hogy a katalógus ne legyen üres: a `infra/smoke.sh` a deploy után
lekérdezi a katalógust, és ha az üres, a kiadás feltétele nem teljesül. Ugyanez a
feltétel a web image buildjénél is ellenőrzött: üres vagy elérhetetlen katalógusnál a
build elbukik.

### 3.6 A két környezet szerepe

- **A production a mérvadó adat helye:** a javított (szerkesztői/ellenőrzött) adatoknak
  a productionben kell lenniük, a production adatai az irányadók.
- **A staging a funkciófejlesztés helye:** ott az adatok pontossága nem elsődleges
  szempont; a staging a funkciók kipróbálására és tesztelésére szolgál.
- **A kiadás útja:** ha a stagingen minden funkció tesztelt, akkor megy át minden
  funkció a productionbe (a 7. pont jóváhagyási kapuján keresztül).

## 4. A nyitott kérdések

A kiadást blokkoló hibák, a biztonsági és üzemeltetési kockázatok, valamint a
fejlesztési irányok a [fejlesztési irányok](fejlesztesi-iranyok.md) dokumentumban
vannak, súlyosság szerint rendezve.

## 5. A deploy és a hálózati függőség

**A GitHub-hosted runner nem éri el a NAS-t** (a runner a felhőben van, a NAS a privát
LAN-on), ezért a deploy a LAN-on lévő gépről fut:

```bash
just release-staging                       # preflight → deploy → ellenőrzés → rollback
just release-production [<sha>]            # a jóváhagyott release commitja
```

Az `infra/release.sh` a kanonikus út: preflight (a SHA a `main`-en vagy
`release/*` ágon van; a `build.yml` zöld futása a SHA-ra; production esetén a
`check-production-approval.sh`), a jelenleg futó image tagek mentése, a
`infra/deploy-nas.sh` (SSH, `/opt/duna` checkout), majd külső ellenőrzés (site URL,
katalógus `meta.total`, health a NAS loopbackjén); hiba esetén a mentett tagekkel az
`infra/rollback-nas.sh` állítja vissza az image-eket (és a `deploy.sh` állapotfájlja
alapján a korábbi Alembic-revízióra downgradel, ha a deploy migrált). A `just deploy-staging` /
`just deploy-production` (a `deploy-nas.sh` közvetlen hívása) megmarad; a
`deploy-nas.sh` a kézi és az automatikus deploy közös zárat (`flock
/tmp/duna-deploy.lock`) használja, és a production deploy után a `/opt/duna`
checkoutot a `main`-re állítja vissza (a staging auto-deploy és a `duna-prune`
cron forrása).

**A staging automatikus deploy:** a NAS-on a `/etc/cron.d/duna-auto` öt percenként
futtatja az `infra/auto-deploy-staging.sh`-t: ha a `main` új SHA-ja különbözik a futó
staging API image tagjétől, és a `vessel-tracker-api:<sha>` manifest elérhető a
GHCR-ben, akkor a checkoutot a cél SHA-ra állítja és lefuttatja a
`deploy-staging.sh`-t; hiba esetén az `infra/rollback-nas.sh` visszaállítja az előző
image-eket, és a hibás SHA-t a `main` következő változásáig nem próbálja újra. A
`main` és a `release/*` építését a `build.yml` végzi (`postgres` + `api`, SHA tagen,
párhuzamosan); a web image a NAS-on épül.

A GitHub `deploy-staging.yml` és `deploy-production.yml` workflow-k a hálózati elérést
ellenőrzik, és ha a NAS nem érhető el, figyelmeztetéssel, zöld státusszal lépnek ki —
a CI zöld futása tehát önmagában nem jelenti, hogy a deploy megtörtént. A
`deploy-production.yml` a `release/nas-production` refről indítandó (a `--ref main` a
`production` environment branch policy miatt azonnal elbukik); a `production`
environment jóváhagyása után a workflow zölden lefut, de a deploy lépést a LAN
elérhetetlensége miatt figyelmeztetéssel kihagyja, ezért a tényleges deploy a LAN-on
`release.sh production <sha>`. A `build.yml`-ben nincs `web` job és nincs
`production` environment (a jóváhagyás kizárólag a `deploy-production.yml`-é).

## 6. A staging deploy

1. A NAS-on lévő `nas-env.sh` (a sablonja a repóban: `infra/nas/nas-env.sh`) és az
   `IMAGE_TAG=<sha>`.
2. `deploy.sh staging --api-only`: az image-ek húzása, a WAL-könyvtár előkészítése, a
   postgres indítása, a migráció, a login-szerepek, az API újraindítása, a crontab
   telepítése, a smoke teszt.
3. A web image **helyben** épül a valós API ellen, `staging-<sha>` címkével (a
   `staging-latest` kivezetve; a `--latest-tag` nincs átadva).
4. `deploy.sh staging` (`DUNA_WEB_IMAGE_SOURCE=local`): a teljes stack újraindítása.
5. A `nas-proxy.yml` indítása.

## 7. A production jóváhagyás

- A production a `release/*` ágról deployol.
- A GitHub `production` environment jóváhagyása a kiadott SHA-hoz kötött, és csak a
  beépített böngészőből, a `VorosEgyes` fiókkal adható meg; kézi `success` státusz
  beírása tilos.
- A LAN-on futó deploy a `infra/check-production-approval.sh <SHA>` szkripttel
  ellenőrzi, hogy a deployolt commithoz tartozik-e sikeres `production` environment
  deployment; jóváhagyás nélkül a production deploy nem indulhat el.
- A production deploy a katalógus nem üres voltát is ellenőrzi, és szükség esetén
  lefuttatja a napi betöltést.

## 8. A mentés és a visszaállítás

- A heti mentés (`infra/backup.sh`) a postgres konténerben futó `pg_basebackup`
  (tar+gzip, streamelt WAL), majd egy séma-mentés; a `pg_basebackup` után a konténerben
  a `pg_verifybackup` ellenőrzi a `backup_manifest`-et és a WAL-t; a megőrzés 28 nap a
  teljes mentésre és a sémára, 14 nap a WAL-ra. A mentés a `DUNA_OFFSITE_DIR` alá
  (a NAS-on a külön USB kötetre, `/volumeUSB1/usbshare/duna-offsite`) is másolódik.
- A `restore-drill.sh` hetenként (vasárnap 04:47) egy eldobható postgres konténerbe
  tölti a legfrissebb teljes mentést, `pg_verifybackup`-val és séma-/sor-ellenőrzéssel
  validálja, és az eredményt a `job_run`-ba (`restore-drill`) írja; a watchdog A9 a
  sikertelen vagy 8 napja hiányzó sikeres próbára riaszt.
- A mentés titkosítatlan; a távoli (második telephelyi) másolat és a titkosítás
  üzemeltetői döntés. Az RPO/RTO a
  [üzemeltetési dokumentum](megvalosulas/09-uzemeltetés-es-observability.md) 2.4
  pontjában van.

## 9. A kiadott commit, az image-címkék és a release ág

- Az `api` és a `postgres` image a CI-ben készül, kizárólag SHA taggel:
  `ghcr.io/vorosegyes/vessel-tracker-{postgres,api}:<git-sha>`. `latest` tag nincs
  (a `build.yml` nem publikál `latest` címkét).
- A **web image a NAS-on** épül, a valós API ellen (`scripts/ci/build_web_image.py`),
  `staging-<sha>` (main) és `production-<sha>` (`release/*`) címkével. A `build.yml`-ben
  nincs `web` job; a `staging-latest` / `production-latest` címkék kivezetve. A
  `deploy.sh` hiányzó helyi web image esetén hibával leáll, nem húz registry image-et
  (`DUNA_WEB_IMAGE_SOURCE=local` a stagingen és a productionön is).
- A **production a `release/*` ágról megy**, a deployolt commit a release ág HEAD-je.
  A `release/nas-production` ág a `main`-ből fast-forwarddal frissül (2026-12-26:
  `f35194e` → `ba8807b` → `1c4cf8e`); a `ba8807b`-s production deploy óta új
  `production-latest` tag nem keletkezik (a régi a `f35194e`-n marad, a pruning
  törli). A production 2026-12-26 óta a `1c4cf8e`-n fut, a `main` csúcsa a `5056544`.
- A kiadás mindig a SHA-hoz kötött címkét használja: a `release.sh` a cél SHA-ból
  képzi a taget, a rollbackhez pedig a futó image tagjét menti. A compose `IMAGE_TAG`
  defaultja (`latest`) deployra nem használható, mert `latest` tag nem készül.
- A régi `:latest` / `*-latest` címkék a NAS-on a `infra/prune-images.sh` hatókörébe
  tartoznak (a `--apply` törli őket); a GHCR-en lévő régi verziók törlése
  2026-12-26-án megtörtént: 405 tagból 12 maradt (api 6, postgres 6 SHA tag, web 0
  tag), a `latest` / `staging-latest` / `production-latest` tagek törölve; a web
  csomagban 1 verzió nem törölhető (több mint 5000 letöltés) — dokumentált kivétel.

## 10. A dokumentáció és a kiadás

A kiadás része a dokumentáció: a dokumentumok a jelenlegi állapotot írják le, és a
kód kommentjei dokumentum-fejezetszámokra hivatkoznak. A hivatkozott szakaszok
számozását és tartalmát meg kell tartani; a hibás hivatkozásokat a
[fejlesztési irányok](fejlesztesi-iranyok.md) 4. pontja sorolja fel.

## 11. A release-enkénti metrikák

Minden kiadáshoz rögzíteni kell:

- a katalógus hajószámát és a terület szerinti megoszlást,
- a napi betöltés eredményét (`job_run` státusz és sorszám),
- a kapu eredményét (melyik kapu futott le, mennyi ideig),
- a build idejét és a generált statikus oldalak számát,
- a watchdog által jelzett hibák számát a kiadás előtti és utáni napon.

Ezek összegyűjtése ma kézi; az automatikus rögzítés a
[fejlesztési irányok](fejlesztesi-iranyok.md) 2.3 pontjához kapcsolódik.
