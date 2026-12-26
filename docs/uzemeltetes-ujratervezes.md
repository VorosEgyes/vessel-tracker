# A build- és üzemeltetési környezet újratervezése

**Állapot:** a kód- és dokumentációs változások elkészültek (2026-12-26); a
`copilot/photo-first-vessel-detail` ágon a kód (`2742f0a` óta) és a dokumentáció együtt
van, a `main` csúcsa a `5056544` (a kód a `1c4cf8e`). Az első `prune-images.sh --apply`
2026-12-26 11:13-kor lefutott (12 tag és 15 dangling image törölve; 10 tag, 0 dangling
maradt). Az automatikus staging deploy-ok: 11:30–11:52 (`f35194e` → `35cad6a`),
12:00–12:12 (`35cad6a` → `cff7967`, web build 179,3 s), 13:30–13:38 (`cff7967` →
`2e2e970`, web build 105,4 s), 14:50–14:57 (`2e2e970` → `ba8807b`, web build 107,6 s),
18:05–18:20 (`886f305` → `1c4cf8e`) és 18:25–18:49 (`1c4cf8e` → `5056544`, web build
lassabb pull miatt); a `duna-prune` cron települt. A `release.sh staging` éles próbája
12:27–12:35 között sikeresen lefutott (`cff7967`, a web build 176,4 s, az ellenőrzés
1/3 zöld); a `release.sh production` a `f35194e`-re (14:26–14:35), a `ba8807b`-re
(17:45–17:56, a web build 167,1 s, 1140 oldal) és a `1c4cf8e`-re (20:50–21:03, a web
build 220,9 s, 1140 oldal) is zölden lefutott; a rollback szimuláció a stagingen
(exit 0, majd a következő cron visszadeployolt) igazolt. A GHCR-en a takarítás
2026-12-26-án megtörtént (405 tagból 14 tag maradt: api 7, postgres 7, web 0;
`latest` nincs). A `release/nas-production` ág és a production a `1c4cf8e`-n van, a
staging a `5056544`-ön; a production deploy után a `/opt/duna` checkout a `main`-re
áll vissza (`5056544`, a `ba8807b` javítása élesben igazolva). A kiinduló állapot
mérése 2026-12-26-i; a lépések állapotát a lenti Végrehajtási állapot táblázat követi.
A mérési adatok a NAS-ról (Artemis, 192.168.0.207) származnak.
**Hatókör:** a három image (api, web, postgres), a NAS-on futó két környezet
(staging, production), az image-ek életciklusa, a tárolt adat helye és a deploy
folyamata.

**Kapcsolódó dokumentumok:**
[09 – üzemeltetés](megvalosulas/09-uzemeltetés-es-observability.md) ·
[fejlesztési irányok](fejlesztesi-iranyok.md) ·
[adatbetöltés](adatbetoltes-utmutato.md) ·
[kiadási terv](release-terv.md)

---

## Végrehajtási állapot (2026-12-26)

| # | Lépés | Állapot |
|---|---|---|
| 0 | Mérés | részben: a `build_web_image.py` időzítése beépítve; a NAS-pillanatkép megvan (1.1); a NAS web build ideje 224 s (cache-elt `pnpm install` mellett), a prune utáni első build 712,5 s; a GHCR-ellenőrzés 2026-12-26-án megtörtént (1180 verzió / 405 tag, a takarítás után 12 tag: api 6, postgres 6, a web csomagban 0 tag és 1 nem törölhető verzió); a GHCR tárolás a GitHub billing oldalán látszik, API-ból nem kérdezhető le |
| 1 | Adatmigráció | **kész** (10:33): staging adat a `/volume1/docker/duna-staging/data` alatt, az API újraindítva; a compose/script defaultok a repóban átírva (a NAS-on a 2026-12-26-i staging deployjal élnek); a `nas-env.sh`/`nas-production-env.sh` sablon a repóban (`infra/nas/`); a `/srv/app/data.old` megvan (törlés jóváhagyással) |
| 2 | API Dockerfile | **kész**: `useradd` a `COPY` előtt, `COPY --chown`, `--no-dev`; a NAS-on mérve 286 MB (406 MB helyett), a `docker history`-ben nincs `chown` réteg; a staging a 2026-12-26-i deployok óta a 286 MB-os image-en fut (`ba8807b`) |
| 3 | CI | **kész**: a `build.yml`-ben a `postgres` + `api` párhuzamos, a `web` job kivéve, a `latest` tagek elhagyva; a main build 2026-12-26-án 47 s (api 32 s, postgres 25 s; korábban 2m10s), a dokumentációs commit (`cff7967`) buildje 38 s; a release build (`release/nas-production`, `ba8807b`, run 51960709545) 39 s (api 31 s, postgres 20 s) → a release build ≤ 90 s feltétel is teljesült |
| 4 | Retenció | **kész** (kód + `--apply`): `infra/prune-images.sh`, a `duna-prune` cron a `deploy.sh`-ban; a NAS-on az első `--apply` (11:13) 12 taget és 15 dangling image-et törölt → 10 tag maradt (3 api, 1 postgres, 6 web), 0 dangling; a `duna-prune` cron a 2026-12-26-i staging deployjal települt (`/etc/cron.d/duna-prune`), az első ütemezett futás 2026-12-27 06:07; a `ba8807b`-s staging deploy után 8 dangling, a `ba8807b`-s production deploy után 10 dangling; a két production kiadás (`f35194e`, `ba8807b`) és a köztes staging deployok után 24 tag (7 api, 5 postgres, 12 web, ebből a régi `production-latest` a `f35194e`-n); a GHCR-takarítás 2026-12-26-án megtörtént: 1180 verzióból 1152 törölve, 405 tagból 14 tag maradt (api 7, postgres 7: az 5 megtartott build + a közben érkezett `1c4cf8e` és `5056544`), a web csomagban 0 tag és 1 nem törölhető verzió (több mint 5000 letöltés), `latest`/`staging-latest`/`production-latest` nincs; a `1c4cf8e`-s production deploy után 14 dangling (a vasárnapi prune törli) |
| 5 | Deploy automatizálás | **kész** (kód + NAS timer + éles próba): `infra/release.sh` + `just release-*`, `infra/rollback-nas.sh`, `infra/auto-deploy-staging.sh`; a `/etc/cron.d/duna-auto` a NAS-on telepítve; az éles auto-deploy-ok 11:30–11:52 (`f35194e` → `35cad6a`), 12:00–12:12 (`35cad6a` → `cff7967`), 13:30–13:38 (`cff7967` → `2e2e970`), 14:50–14:57 (`2e2e970` → `ba8807b`), 18:05–18:20 (`886f305` → `1c4cf8e`) és 18:25–18:49 (`1c4cf8e` → `5056544`); a `deploy-nas.sh` `flock`-kal fut; a `release.sh staging` próbája 12:27–12:35 (sikeres), a rollback szimuláció a stagingen (exit 0), a `release.sh production` a `f35194e`-re (14:26–14:35), a `ba8807b`-re (17:45–17:56) és a `1c4cf8e`-re (20:50–21:03) sikeres; a production deploy után a `/opt/duna` checkout a `main`-re áll vissza (`5056544`, élesben igazolva) |
| 6 | Dokumentáció | **kész**: ez a doksi, `09-…md`, `release-terv.md` (5–6., 9.), `deployment-first-run.md`, `adatbetoltes-utmutato.md`, `fejlesztesi-iranyok.md` 13–14. és 28–32., CHANGELOG, `infra/nas/` sablonok |

---

## 1. Kiinduló állapot (tények, 2026-12-26)

### 1.1 Build és image-ek

- **Két külön compose-projekt** egy NAS-on: `duna-staging`
  (`infra/compose/staging.yml:10`) és `duna-production`
  (`infra/compose/production.yml:3`), külön portokkal (staging: PG 55432, API 8001,
  WEB 8082, proxy 9443; production: 55433, 8002, 8083, 9446 — `nas-env.sh`,
  `nas-production-env.sh` a NAS `/opt/duna`-ban).
- **CI (`build.yml`) 3 jobot** futtat minden `main` / `release/*` pushra:
  `postgres` (build + push), `api` (build + push, `needs: [postgres]`,
  `build.yml:69-71`), `web` (saját Postgres service → migráció → seed → build-API →
  `build_web_image.py` → push, `build.yml:105-210`). A `web` job `release/*` ágon a
  `production` environment alá esik (`build.yml:108`) → jóváhagyásra vár.
- **Mért CI-idők** (`gh run view`, 2026-12-25): main build 2m10s (postgres 27s → api
  41s, web 90s); release build 4m30s, ebből a `web` job 2m21s-ot várt a `production`
  environment jóváhagyásra.
- **A NAS-on a web image helyben épül** a valós API ellen
  (`infra/deploy-staging.sh:46-52`, `infra/deploy-production.sh:68-73`,
  `scripts/ci/build_web_image.py`), a registryből csak a `postgres` és `api` jön
  (`infra/deploy.sh:200-216`; `DUNA_WEB_IMAGE_SOURCE=local`). A CI-ban pusholt web
  image (seedelt, 1 hajós DB-vel) a NAS-on nincs használva, mégis ugyanazzal a
  taggel kerül a GHCR-be (`staging-<sha>` / `production-<sha>`, `build.yml:196-204`
  vs. `deploy-staging.sh:48`).
- **Image-méretek a NAS-on** (`docker images`, 2026-12-26): API **406 MB** (5 tag, 5
  különböző image ID commitonként); web **73,8–78,7 MB** (10 tag); postgres **719 MB**
  (5 tag → **1 image ID**).
- **API-rétegek** (`docker history`): debian base 79,1 MB + python 41,6 MB +
  `postgresql-client` apt 58,5 MB + `COPY /app` 113 MB + **`RUN useradd … && chown -R
  duna:duna /app` 114 MB**. A `chown -R` a teljes `/app`-ot új rétegbe másolja
  (`apps/api/Dockerfile:69-70`) → duplikált 114 MB.
- **Web-rétegek**: nginx base 60,6 MB + `dist` 9,7 MB + conf; a node build-stage nem
  része a végső image-nek. **Postgres**: a saját rész 1,85 MB, a többi a
  `postgis/postgis:16-3.7` base.
- **NAS Docker-leltár** (`docker system df`, `docker images`, `docker ps -s`):
  - Images: 50 db, 13,51 GB, ebből **2,281 GB visszanyerhető (16%)**; **11 dangling
    image** (10 × 635–640 MB + 1 × 73,8 MB).
  - Build Cache: 74 elem, **352 MB** (0 aktív, mind visszanyerhető).
  - Local Volumes: 29 db, 1,487 GB (600 MB visszanyerhető).
  - Containers: 29 db, 15,67 GB — **ez a `hermes` konténer 14,9 GB-os írható
    rétege**, a duna-konténereké elhanyagolható (api 0 B, web 2,67 kB, postgres
    63 B, proxy 185 kB).
  - Vessel tagek: 22 db (5 API + 10 web + 5 postgres); a `latest`,
    `staging-latest`, `production-latest` tagek is élnek.
- **GHCR-oldal** (2026-12-26, a `gh` token `read:packages` + `delete:packages`
  scope-jával lekérdezve): 1180 csomagverzió és 405 tag — api 462 verzió (125
  címkézett, 337 címke nélküli gyermekmanifest), postgres 457 (188 + 269), web 261
  (87 + 174). Egy build a GitHubon 3 verziót jelent (index + amd64 manifest +
  attestation). A tárolás a GitHub billing oldalán látszik, API-ból nem kérdezhető le.

### 1.2 Deploy folyamat

- `just deploy-staging` / `just deploy-production` (`justfile:274-291`) →
  `infra/deploy-nas.sh` → SSH a NAS-ra (`~/.ssh/duna_ci_deploy`), `/opt/duna`
  checkout `git checkout --force <sha>` → `deploy-staging.sh` /
  `deploy-production.sh` → `infra/deploy.sh` (pull, WAL-ellenőrzés, `stop api`,
  migráció, login szerepek, `up -d --wait`, cron, `smoke.sh`).
- A GH `deploy-staging.yml` / `deploy-production.yml` a LAN elérhetetlensége miatt
  **kihagyja** a deployt (warning + exit 0).
- `production-release-cycle.sh` a GH workflow-kat indítja/jóváhagyja (`gh api
  pending_deployments`), majd LAN-ról deployol.
- **Release gate**: `deploy-nas.sh:74` → `infra/check-production-approval.sh`
  (sikeres `production` deployment a GitHubon); release branch kötelező
  (`deploy-nas.sh:57-68`).
- **Rollback-rés**: a `deploy-production.sh` első lépése `deploy.sh production
  --api-only` (`:51`), utána web build (`:68`), majd teljes `deploy.sh` (`:79`). Ha
  a web build elbukik, az API már új, a web régi, és nincs rollback (a
  `deploy.sh:270-284` trap csak az adott futáson belül él).

### 1.3 Adat és tárolás

- **A staging adat a NAS rendszerkötetén van** (`/dev/md0`, 7,9 GB, 2,8 GB használt,
  5,0 GB szabad): `/srv/app/data` = **940 MB** (2026-12-26: `ais-latest.db` 937 MB,
  `ais-latest-state.csv` 68 KB, `photos/` 3,1 MB). A staging `DATA_DIR=/srv/app/data`
  (`nas-env.sh`, `/etc/cron.d/duna-ops`, `staging.yml:78`), a compose default is ez.
- A production `DATA_DIR=/volume1/docker/duna-production/data` (354 MB:
  `vt_package`, `vt_photo_package.tgz` 183 MB); a `production.yml:71` default
  viszont szintén `/srv/app/data` — `nas-production-env.sh` nélkül a production is a
  rendszerkötetre mountolna.
- **`/srv/app/backups` nem létezik**; a staging `BACKUP_DIR=/volume1/docker/duna-staging/backups`
  (1,7 GB, 8 db `full-*`), a production 3,1 GB (2 db `full-*` + WAL). A
  [09 – üzemeltetés](megvalosulas/09-uzemeltetés-es-observability.md) 34. sora még a
  régi `/srv/app/backups`-ot írta (javítva).
- `/srv/app/.env` és `/srv/app/production.env` (0600 root:root, 2,7 KB) a
  rendszerköteten.
- Postgres adat: `duna-staging_duna-postgres`, `duna-production_duna-postgres`
  Docker volume (`/volume1/@docker/volumes` alatt, tehát `/volume1`-en); DB-méret:
  staging 305 MB, production 303 MB.
- **Pi-adat**: `/volume1/docker/hermes/data/martin/work/ais-data` = **7,7 GB** (7 db
  `ais-*.db` 762 MB–1,82 GB, 21 db `state-*.csv`); a legutóbbi `ais-*.db`
  2026-12-14-i, a legutóbbi CSV 2026-12-26-i. A fogadó 2026-12-26-tól törli a
  35 napnál régebbi `ais-*.db` és `state-*.csv` fájlokat (a következő sikeres
  fogadásnál lép életbe; a NAS-on 2026-12-26-án a frissített
  `/usr/local/bin/nas-receive-ais.sh` a repó változata).
- Lemez: `/volume1` 2,6 TB, 2,2 TB használt, **439 GB szabad (84%)**; `/` 36%.
- `/opt/duna` checkout **detached HEAD** `f35194e`, untracked fájlokkal
  (`nas-env.sh`, `nas-production-env.sh`, `.vt-env-body`, `deploy*.log`, `phase*.sh`,
  `missing_vessel_data.csv`, `no_photo_vessels.txt`).

---

## 2. Opciók (előny / hátrány)

### 2.1 Adat helye

| Opció | Előny | Hátrány |
|---|---|---|
| **A. Docker named volume** (`duna-staging-data`) | Docker kezeli, `/volume1/@docker` alatt van, nincs host-útvonal függés | rejtett hely, nehezebb hozzáférés/backup (docker cp, sudo), a Synology `@docker` különös |
| **B. Host bind a `/volume1/docker/duna-{staging,production}/data` alá** | látható, egyszerű, a production már így működik, a `load-state.sh`/`backup.sh` host-útvonalat vár | jogosultságok (UID 10001/999), Synology ACL |
| **C. Közös `/volume1/docker/duna-data/{staging,production}`** | egy hely, egy takarítási pont | ugyanaz a bind hátránya; plusz egy név |

### 2.2 Image-retenció

| Opció | Előny | Hátrány |
|---|---|---|
| **A. NAS-oldali script + heti cron** (saját tagek retenciója + `docker image prune -f`) | azonnali lemezfelszabadítás, nem kell GH API, a többi appot nem érinti | a GHCR-en a régi tagek megmaradnak |
| **B. GH Actions retention workflow** (`GITHUB_TOKEN`, `packages: write`) | a GHCR is takarítva | a törlés permanens; a token jogosultsága a csomagokra nem igazolt; a `latest` tag visszaállítása nem lehetséges |
| **C. Mindkettő (A + B)** | teljes életciklus | két helyen kell karbantartani |

### 2.3 Üzemeltetési hatékonyság

| Opció | Előny | Hátrány |
|---|---|---|
| **A. Dockerfile-optimalizálás** (`COPY --chown`, `useradd` a COPY előtt, `--no-dev`) | API 406 → ~292 MB, gyorsabb build, kisebb támadási felület | alacsony kockázat, de újra kell építeni/tesztelni |
| **B. CI-lánc egyszerűsítése** (`needs` bontása, web job kivétele/áthelyezése) | main build 2m10s → ~1m; a release build nem vár kétszer jóváhagyásra | a web build regressziója később (NAS deploykor) derül ki |
| **C. Build cache takarítása** | 352 MB felszabadul | a következő build lassabb lesz |

### 2.4 Deploy automatizálás

| Opció | Előny | Hátrány |
|---|---|---|
| **A. Egyparancsos `infra/release.sh` + NAS staging timer** | nincs AI a rutinhoz, reprodukálható, rollback; a staging a main után magától megy | új cron-komponens a NAS-on; a production a Mac-ről egy parancs a gate miatt |
| **B. Self-hosted runner / tunnel a NAS-on, minden GH Actions-ből** | minden a GitHubon | Synology-n runner telepítés, nagyobb támadási felület, a gate újraépítése |
| **C. Status quo** | nincs változás | AI/token igény marad, a rollback-rés megmarad |

---

## 3. Javaslat (választott út) + indoklás

### 3.1 Adat: **B** (host bind a `/volume1`-en) + a compose defaultok szigorítása

- Staging adat: `/srv/app/data` → **`/volume1/docker/duna-staging/data`**; production
  marad `/volume1/docker/duna-production/data`. Indok: a production már így működik
  (bizonyított minta), a `/volume1` a nagy kötet (439 GB szabad), a
  `load-state.sh`/`backup.sh` host-útvonalat vár, és a Synology-n a bind a szokásos.
- A `staging.yml:78` és `production.yml:71` defaultja a környezet saját
  `/volume1/docker/duna-<env>/data` útvonala legyen (a `BACKUP_DIR`/WAL default is),
  és a `deploy.sh`, `load-state.sh`, `backup.sh` defaultjai ugyanígy — így egy hiányzó
  env sem mountol a rendszerkötetre, és a watchdog/smoke is a konkrét defaulttal
  működik. A `nas-env.sh` (staging `DATA_DIR`) és a cron (`deploy.sh:123` generálja)
  átállítása; a `nas-env.sh`/`nas-production-env.sh` a NAS-on untracked — ezeket
  külön kell szerkeszteni, és a sablonjukat érdemes a repóba tenni (`infra/nas/`).
- **Migráció** (staging, rövid leállással, a 04:17-es feltöltés és 05:17-es betöltés
  között) — 2026-12-26-án elvégezve:
  1. `/volume1/docker/duna-staging/data` létrehozása + `cp -a /srv/app/data/.` oda;
  2. méret + `md5sum` ellenőrzés (az `ais-latest.db` hash egyezik);
  3. `DATA_DIR` átállítás (`nas-env.sh`, cron) + a staging API újraépítése a futó
     image tagjével (`IMAGE_TAG=f35194e… deploy docker compose -f
     infra/compose/staging.yml up -d --no-deps --wait api`) — a `nas-env.sh`
     `IMAGE_TAG`-je régi, ezért kell felülírni;
  4. ellenőrzés: a konténer mount `/volume1/docker/duna-staging/data -> /srv/app/data`,
     `health` ok, a fájl látszik a konténerben;
  5. `/srv/app/data` → `/srv/app/data.old` (nem törlés), 1 hét után jóváhagyással
     törlés.
- **Artefakt vs. adat életút szétválasztása**:
  - *Artefakt*: `/opt/duna` git checkout (detached SHA) + image-ek (GHCR + helyi web
    image) + build cache. Életciklus: deploy SHA, retenció, takarítás.
  - *Adat*: `/volume1/docker/duna-{staging,production}/{data,backups}` + Postgres
    volume-ok + `ais-data/`. Életciklus: megőrzés/backup/migráció; deploy nem írja
    felül, a checkout nem tartalmazza.
  - A `.env`-ek opcionálisan `/volume1/docker/duna-config/` alá (a rendszerkötetről
    le); a `DUNA_ENV_FILE` már paraméterezhető (`deploy.sh:34`).

### 3.2 Build-életciklus: **C** (NAS retenció + GHCR retenció), `latest` kivezetése

- **NAS retenciós szabály** (`infra/prune-images.sh`, heti cron, pl. vasárnap 04:00):
  - környezetenként az utolsó **3 SHA tag** + a **futó** konténerek image-e + a
    **postgres** 1 legutóbbi tagja marad meg (a base azonos);
  - a többi `ghcr.io/vorosegyes/vessel-tracker-{api,web,postgres}:*` tag törlése
    (`docker image rm`, csak ha nem használja konténer);
  - utána `docker image prune -f` (dangling only). **`docker image prune -a` tilos** —
    a NAS-on más appok image-ei is futnak (plex, paperless, influxdb, hermes stb.).
  - Első futtatás **dry-run** módban, a lista jóváhagyása után élesítés.
  - Várható nyereség: dangling 2,28 GB + régi API/web tagek ~0,5–0,6 GB +
    (opcionálisan) build cache 352 MB → **~2,3–3,2 GB**.
- **GHCR retenció**: csomagonként az utolsó **5 build** (a címkézett index és a
  hozzá tartozó címke nélküli gyermekmanifestek) megtartása; a `latest`,
  `staging-latest`, `production-latest` tagek **kivezetése** (a deploy SHA-t használ;
  a törlésük permanens, ezért előbb a `build.yml`-ből kivenni, utána törölni).
  Végrehajtás bővített scope-ú (`read:packages`, `delete:packages`) `gh`-val.
- A CI által pusholt web image kapjon külön taget (pl. `ci-<sha>`), vagy ne kerüljön
  a GHCR-be, hogy ne ütközzön a NAS-on épült `staging-<sha>`/`production-<sha>`
  image-taggel.
- **Megvalósítás (2026-12-26):** `infra/prune-images.sh` (dry-run alapértelmezés,
  `--apply`; `docker image rm` a felesleges tagekre, `docker image prune -f`,
  `docker builder prune -f --filter until=168h`; a `prune -a` sehol nem szerepel),
  a heti cron a `deploy.sh` `install_crontab`-jában (`/etc/cron.d/duna-prune`,
  vasárnap 06:07); a `build.yml`-ből a `latest` tagek és a `web` job kikerültek, a
  NAS web buildje már nem ad `latest` taget. A NAS-on a dry-run a valós állapot
  ellen lefutott: 12 tag és 11 dangling image a listán, törlés nélkül. A két mérési
  build (API 286 MB, web 78,6 MB) 4 újabb dangling image-et hagyott (a buildelt teszt
  image-ek és a hozzájuk tartozó köztes rétegek), így 15 dangling image lett. Az első
  `--apply` (2026-12-26 11:13) a 12 taget és a 15 dangling image-et törölte; 10 tag
  maradt (3 api, 1 postgres, 6 web), 0 dangling. A `duna-prune` cron a 2026-12-26-i
  staging deployjal települt (`/etc/cron.d/duna-prune`); az első ütemezett futás
  2026-12-27 06:07. A két staging deploy (11:30–11:52 és 12:00–12:12) után 16 tag
  (5 api, 3 postgres, 8 web) és 2 dangling van; a vasárnapi prune törli a
  felesleget. A prune a legacy builder köztes image-eit is törölte, ezért az
  utána következő web build a `pnpm install` réteget újraépítette (712,5 s a cache-elt
  224 s helyett). A GHCR-takarítás 2026-12-26-án megtörtént (a `gh` token
  `read:packages` + `delete:packages` scope-jával): 1180 verzióból 1152 törölve (api
  447, postgres 446, web 260), 405 tagból 12 tag maradt — api 6, postgres 6 (a
  megtartott 5 build: `886f305`, `ba8807b`, `2e2e970`, `cff7967`, `35cad6a`, plusz a
  közben a main-re érkezett `1c4cf8e`) —, a web csomagban 0 tag; a `latest`,
  `staging-latest`, `production-latest` eltűnt. A `f35194e` a `latest` taggel együtt
  törlődött a GHCR-ből (a NAS-on helyben megvan). A web csomagban 1 verzió maradt
  (1663453322, 2026-11-30): a GitHub nem engedi törölni (több mint 5000 letöltés,
  „Publicly visible package versions with more than 5000 downloads cannot be
  deleted”) — dokumentált kivétel.

### 3.3 Üzemeltetési hatékonyság: **A + B**, mérve

- **API Dockerfile** (`apps/api/Dockerfile`):
  - `useradd` a `COPY` elé, majd `COPY --from=builder --chown=duna:duna /app /app` és
    a többi `COPY --chown=duna:duna`; a `chown -R` törlése → **114 MB réteg eltűnik,
    406 → ~292 MB (-28%)**, a build is gyorsabb.
  - `uv sync --frozen --no-dev` a runtime image-ben (a `[dependency-groups] dev =
    [pytest]` kimarad, `pyproject.toml:51-55`).
  - A `postgresql-client` (58,5 MB) marad (az első migráció `psql`-t használ,
    `Dockerfile:27-37`); kiváltása külön, kockázatosabb feladat.
- **CI (`build.yml`)**:
  - `needs: [postgres]` levétele a postgres/api/web jobokról (párhuzamosítás) → main
    build 2m10s → ~1m.
  - A `web` job: a NAS a web image-et helyben építi, a CI-s web image nincs
    használva; javaslat: a `web` job csak `release/*` ágon fusson (vagy egyáltalán
    ne), így a release build nem vár kétszer `production` jóváhagyásra (4m30s →
    ~1m), és a gate a `deploy-production.yml` + `check-production-approval.sh`
    marad. A staging web buildet a NAS-on a deploy építi, ott derül ki a hiba.
  - A `postgres` job csak akkor buildeljen, ha a Dockerfile vagy az init scriptek
    változtak (opcionális, 27s).
- **Mérés** (a döntések alapja): a `build_web_image.py` időzítése és a `deploy.sh`
  lépéseinek időbélyege naplózva; a NAS-on a web build ideje ma nincs mérve — ez a 0.
  lépés.
- Build cache: a 352 MB nem nagy; a heti prune csak a 7 napnál régebbi cache-re
  vonatkozzon (`docker builder prune --filter until=168h`), a friss cache maradjon a
  gyors rebuildhez.
- **Megvalósítás (2026-12-26):** az `apps/api/Dockerfile`-ben `useradd` a `COPY` elé,
  `COPY --chown=duna:duna` minden másolásnál, a `chown -R /app` törölve, `uv sync
  --frozen --no-dev`; a NAS-on az új Dockerfile-lal buildelt image **286 MB**
  (406 MB helyett), a `docker history`-ben nincs 114 MB-os `chown` réteg. A
  `build.yml`-ben a `postgres` és az `api` párhuzamos, a `web` job kivéve, `latest`
  nélkül; a `build_web_image.py` időzíti a web buildet (a NAS web build ideje 224 s,
  ebből a statikus build 1130 oldal generálása 73 s).
- **Éles mérés (2026-12-26):** az első `main` push (`35cad6a`) `build.yml` futása
  47 s alatt zöld lett (api 32 s, postgres 25 s, párhuzamosan; a korábbi main build
  2m10s) → a main build ≤ 60 s feltétel teljesült; a `release/nas-production` ág
  `ba8807b` buildje (run 51960709545) 39 s (api 31 s, postgres 20 s) → a release
  build ≤ 90 s feltétel is teljesült (a jóváhagyási várakozás nélkül). A staging
  deployban a NAS web build cache-elt
  `pnpm install` mellett 224 s, a prune utáni első build 712,5 s volt (a `pnpm
  install` rétege újraépült, 1m17s; a statikus build 1129 oldal 77,6 s, az image
  78,6 MB). A dokumentációs commit (`cff7967`) `build.yml` futása 38 s alatt zöld
  lett (api 31 s, postgres 21 s). A második staging deploy (`cff7967`, változatlan
  web kóddal) web buildje 179,3 s, a `release.sh staging` próbáé 176,4 s volt (a
  statikus build 1129 oldal 72,0 s, az image 78,6 MB) — a `pnpm install` rétege
  cache-elt maradt. A harmadik staging deploy (`2e2e970`) web buildje 105,4 s, a
  negyediké (`ba8807b`) 107,6 s. A production web build a `f35194e`-nél 1141 oldal
  (Astro 63,43 s), a `ba8807b`-nél 167,1 s (1140 oldal, a statikus build 71,31 s), a
  `1c4cf8e`-nél 220,9 s (1140 oldal, a statikus build 88,21 s).

### 3.4 Deploy automatizálás: **A** — script + staging timer, a gate marad

- **`infra/release.sh <staging|production> [sha]`** (és `just release-staging` /
  `just release-production`):
  1. *Preflight*: a SHA 40 hex, a megfelelő branch-en van (`main` / `release/*`), a
     `build.yml` zöld a SHA-ra (`gh run list --workflow build.yml --commit <sha>`),
     production esetén `check-production-approval.sh` (a gate marad);
  2. *Deploy*: a jelenlegi futó API/web/postgres image-tagek mentése (rollback
     ponthoz), majd `infra/deploy-nas.sh <env>`;
  3. *Ellenőrzés*: `smoke.sh` (a deploy.sh-ban már fut) + külső ellenőrzés (site URL,
     katalógus `meta.total`, health);
  4. *Rollback*: hiba esetén a mentett tagekkel `IMAGE_TAG=… deploy.sh <env>`
     újrafuttatás; ha a migráció új és nem visszafordítható, a rollback csak kézi
     döntéssel (a séma az új marad) — ezt a script jelezze. A
     `deploy-production.sh` API-only lépés utáni web build hibáját a release.sh a
     mentett web tag visszaállításával kezeli (a jelenlegi rés pótlása).
- **Staging timer a NAS-on** (`/etc/cron.d/duna-auto`, 5 percenként): `git fetch
  origin main`; ha az új `origin/main` SHA != a deployolt SHA, és a GHCR-ben az
  `vessel-tracker-api:<sha>` manifest elérhető (a `deploy.sh` már bejelentkezik a
  GHCR-be a `.env` tokenjével), akkor `DEPLOY_SHA=<sha> bash
  infra/deploy-staging.sh`. A web image a NAS-on épül, a `release.sh` ellenőrzése itt
  is fut. Így a main → staging út AI nélkül, automatikusan működik.
- **Production**: a jóváhagyás továbbra is a GitHub `production` environment +
  `check-production-approval.sh`; a jóváhagyás után egy parancs: `just
  release-production <sha>` (a NAS-on nincs `gh` auth, ezért a gate ellenőrzése a
  Mac-en történik; a timer itt nem javasolt, vagy csak akkor, ha a NAS-on külön,
  minimális jogú token van — ez biztonsági döntés).
- A `production-release-cycle.sh` és a GH deploy workflow-k megmaradnak, de a
  `release.sh` lesz a kanonikus út; a GH workflow-k a LAN miatt továbbra is csak a
  gate-et/naplót adják.
- **Megvalósítás (2026-12-26):** `infra/release.sh` + `just release-staging` /
  `just release-production [<sha>]` (preflight → mentett tagek → deploy →
  ellenőrzés → rollback); `infra/rollback-nas.sh`; `infra/auto-deploy-staging.sh` a
  NAS `/etc/cron.d/duna-auto` cronjából (öt percenként, `flock`; a NAS-on mindkét
  fájl telepítve); a `deploy-nas.sh` ugyanazzal a `/tmp/duna-deploy.lock` záral
  fut, mint az auto-deploy, és a production deploy után (sikeres és hibás esetben
  is) a `/opt/duna` checkoutot a `main`-re állítja vissza (a staging auto-deploy és
  a `duna-prune` cron forrása). A release-gate (`check-production-approval.sh`)
  változatlan. Az `apps/api/tests/unit/test_operations_automation.py` hamis CLI-kkel
  igazolja a preflight, a rollback és az auto-deploy viselkedését.
- **Éles próba (2026-12-26):** a `main` a `35cad6a`-ra állt; a `build.yml` 47 s alatt
  zöld lett, a NAS `/etc/cron.d/duna-auto` 11:30:08-kor indította az
  `auto-deploy-staging.sh`-t (`f35194e` → `35cad6a`), és 11:52:02-kor fejezte be: a
  staging a `35cad6a`-t futtatja (API 286 MB, web 78,6 MB, postgres 719 MB), a három
  szolgáltatás egészséges, a site 200, a katalógus `meta.total` = 258; a
  `/etc/cron.d/duna-prune` települt. A 22 perces futásból a NAS web build 712,5 s
  volt (a prune utáni első, cache nélküli `pnpm install` miatt). A második
  auto-deploy 12:00:08–12:12:00 között futott (`35cad6a` → `cff7967`, 11 m 52 s, a
  web build 179,3 s), a staging mindhárom szolgáltatása egészséges maradt. A harmadik
  auto-deploy 13:30:07–13:38:34 között futott (`cff7967` → `2e2e970`, 8 m 27 s, a web
  build 105,4 s), a staging egészséges maradt. A
  `release.sh staging` éles próbája 12:27–12:35 között sikeresen lefutott: a
  preflight zöld, a futó tagek mentve (`api=cff7967`, `web=staging-cff7967`), a
  NAS-on az API-only (pull, migráció, szerepek), a web build (176,4 s), a teljes
  deploy (smoke) és a proxy után a külső ellenőrzés `1/3` próbája zöld
  (`health=1 site=200 katalógus=258`), a kiadás kész.
- **A production kiadás és a gate (2026-12-26):** a `release/nas-production` ág a
  `f35194e`-ről a `ba8807b`-re került (fast-forward, 7 commit); a release build
  (run 51960709545) 39 s alatt zöld lett (api 31 s, postgres 20 s). A
  `deploy-production.yml` a `--ref release/nas-production`-sel indult (run
  51962706883; a `--ref main` a `production` environment branch policy miatt azonnal
  elbukik): a run a `production` environment jóváhagyására várt, a jóváhagyás a
  `pending_deployments` API-val történt (deployment #8863757927, `success`), a
  workflow 40 s alatt zöld lett — a deploy lépést azonban a GitHub runnerről nem
  elérhető LAN-cím miatt figyelmeztetéssel kihagyta (a tervezett viselkedés), így a
  tényleges deploy a Macről, a `release.sh production <sha>`-val fut.
- **A production deploy-ok (2026-12-26):** a `release.sh production f35194e`
  14:26–14:35 között sikeresen lefutott (gate: jóváhagyott deployment #8850645791, a
  tagek mentve, a web build 1141 oldal, 63,43 s, az ellenőrzés `1/3` zöld:
  `health=1 site=200 katalógus=258`). A régi release ág `deploy-production.sh`-ja a
  `/opt/duna` checkoutot a `f35194e`-re állította (abban még nincs benne az
  `auto-deploy-staging.sh` és a `prune-images.sh`) → a cronok „No such file or
  directory” hibát írtak; a checkoutot kézzel visszaállítottam, a javítás (`ba8807b`)
  a `deploy-nas.sh`-ban a deploy után a `main`-re állítja vissza a checkoutot. A
  `release.sh production ba8807b` 17:45–17:56 között futott (a web build 167,1 s,
  1140 oldal, a statikus build 71,31 s, az ellenőrzés `1/3` zöld:
  `health=1 site=200 katalógus=258`), a `/opt/duna` checkout automatikusan
  visszaállt a `main`-re (`ba8807b`) — a javítás élesben igazolt; a `production-latest`
  tag nem újult meg (a `f35194e`-n marad, a pruning törli). A `1c4cf8e` (a másik
  munkafolyamat commitja, a `release/nas-production` ág a `main`-ből erre frissült)
  kiadása 20:50–21:03 között futott (a gate: deployment #8868156895, `success`; a web
  build 220,9 s, 1140 oldal, 88,21 s; az ellenőrzés `1/3` zöld: `health=1 site=200
  katalógus=258`), a `/opt/duna` checkout a `main`-re (`5056544`) állt vissza; a
  production a `1c4cf8e`-n fut.
- **A rollback szimuláció (2026-12-26, staging):** a `rollback-nas.sh staging
  cff7967… staging-cff7967…` exit 0-val lefutott („a visszaállítás kész”), az api és a
  web a `cff7967`-en egészséges, a health és a katalógus (258) zöld; a postgres a
  `2e2e970`-en maradt (a rollback csak az api- és a web image-et állítja vissza). A
  14:40-es cron a `2e2e970`-re deployolt (14:47:11 kész), a 14:50:06-os cron a
  `ba8807b`-t deployolta (14:57:43 kész, 7 m 37 s, a web build 107,6 s).

---

## 4. Fejlesztési lépések (sorrend, becslés)

| # | Lépés | Mit ad | Becslés |
|---|---|---|---|
| 0 | **Mérés**: NAS web build időzítés, `docker system df` / `images` pillanatkép, GHCR verziók ellenőrzése (token scope / UI) | kiinduló adatok, GHCR tény | 0,5 nap |
| 1 | **Adatmigráció**: staging `/srv/app/data` → `/volume1/docker/duna-staging/data`, compose defaultok, `nas-env.sh`, cron, doksik | rendszerkötet 940 MB-tal könnyebb | 0,5–1 nap |
| 2 | **API Dockerfile** optimalizálás + build + mérés (staging deploy) | 406 → ~292 MB, gyorsabb build | 0,5–1 nap |
| 3 | **CI**: `needs` bontás, web job döntés, web image tag szétválasztás, `latest` kivezetés | main build ~1m, release build ~1m | 1 nap |
| 4 | **Retenció**: `prune-images.sh` dry-run → cron; GHCR retention; build cache prune-szabály | ~2,3–3,2 GB felszabadítás | 1 nap |
| 5 | **Deploy automatizálás**: `release.sh`, `just` parancsok, NAS staging timer, rollback-erősítés | egy parancs, nincs AI | 1–2 nap |
| 6 | **Dokumentáció**: jelen doksi, `09-…md:34`, `adatbetoltes-utmutato.md`, `fejlesztesi-iranyok.md`, CHANGELOG, `nas-env` sablon a repóba | naprakész üzemeltetési leírás | 0,5 nap |

**Összesen: ~4–6 nap.** Sorrend-kényszer: 1 független; 2 → 3 → 4 (az
image-optimalizálás után érdemes a retenciós számokat rögzíteni); 5 a 4 után (a
rollback-tagek megléte miatt).

### 4.1 A lépések részletei

**0. Mérés.**
- A `scripts/ci/build_web_image.py` és a `deploy.sh` lépéseinek időzítése (a NAS-on
  a web build ideje ma nincs naplózva).
- `docker system df`, `docker images --format ...` pillanatkép a NAS-on (a jelen
  doksi 1.1 mérései megismételhetők).
- GHCR: `gh api` a csomagverziókra `read:packages` scope-pal vagy a GitHub UI-n; a
  tárolás a GitHub billing oldalán látszik.

**1. Adatmigráció.**
- `infra/compose/staging.yml:78` és `infra/compose/production.yml:71`: a default a
  környezet saját `/volume1/docker/duna-<env>/data` útvonala (a `BACKUP_DIR`/WAL
  default is); a `deploy.sh`, `load-state.sh`, `backup.sh` defaultjai ugyanígy.
- A `cp -a` + ellenőrzés + `data.old` lépések (3.1) — 2026-12-26-án elvégezve.
- A `docs/megvalosulas/09-…md:34` és a lemezigény táblázat frissítése (ez a doksi
  már a javított állapotot írja).
- Az `adatbetoltes-utmutato.md` 4.2 megjegyzése: a `--db /srv/app/data/ais-latest.db`
  a konténeren belüli útvonal (a mount célja), a host-oldali `DATA_DIR` változása
  után is ez marad.

**2. API Dockerfile.**
- `apps/api/Dockerfile`: `RUN useradd …` a `COPY` elé; a `COPY`-k
  `--chown=duna:duna`; a `chown -R` törlése; `uv sync --frozen --no-dev`.
- Építés, `docker history` ellenőrzés (nincs 114 MB-os réteg), staging deploy,
  `smoke.sh`.

**3. CI.**
- `build.yml`: a `needs: [postgres]` eltávolítása; a `web` job csak `release/*` ágon
  (vagy kivéve); a CI web image tagje `ci-<sha>` (vagy ne pusholja); a `latest`/
  `staging-latest`/`production-latest` tagek elhagyása.
- A `build.yml`-ben a web job kivétele előtt ellenőrizni kell, hogy a
  `release-terv` / `deploy-production.yml` nem támaszkodik-e a `web` job
  kimenetére (a `deploy-production.yml` a `build.yml` sikerére vár, nem a web
  jobra).

**4. Retenció.**
- `infra/prune-images.sh`: dry-run, majd éles; heti cron a NAS-on
  (`/etc/cron.d/duna-ops`-ba vagy külön fájlba; a `deploy.sh` cron-telepítése ne
  írja felül — a retenciós sort a cron sablonba kell felvenni).
- GHCR retention workflow (a token scope ellenőrzése után).
- `docker builder prune --filter until=168h` heti.

**5. Deploy automatizálás.**
- `infra/release.sh` + `justfile` receptek; a staging timer
  (`/etc/cron.d/duna-auto`) a GHCR manifest ellenőrzéssel; `flock` a deploy és a
  cron köré (a `fejlesztesi-iranyok.md` 2.3/13. pontja).
- A rollback a `deploy-production.sh` API-only + web build hibájára (a jelenlegi
  rés pótlása).

**6. Dokumentáció.**
- Ez a doksi, a `09-…md` 1. és 7.2 pontja, az `adatbetoltes-utmutato.md` 5.
  pontja, a `fejlesztesi-iranyok.md` 2.3 pontja (28–32.), a CHANGELOG, a
  `nas-env.sh`/`nas-production-env.sh` sablon a repóba (`infra/nas/`).

---

## 5. Kockázatok, visszaállítás

| Kockázat | Hatás | Mérséklés | Visszaállítás |
|---|---|---|---|
| Adatmigráció adatvesztés / félig másolt fájl | staging heti betöltő elbukik | rsync után méret+hash ellenőrzés; a Pi feltöltése és a cron közötti ablakban; a régi `/srv/app/data` `.old`-ként megmarad | `DATA_DIR` visszaállítás + `data.old` visszanevezés |
| A compose default `/srv/app/data` egy hiányzó env-nél | production a rendszerkötetre mountol | a compose és a scriptek defaultja a konkrét `/volume1/docker/duna-<env>/{data,backups}` (átírva) | compose fájl visszaállítás |
| Dockerfile-optimalizálás eltérő viselkedés (jogosultságok, user) | API nem indul / írási hiba | staging deploy + smoke; a régi tag megvan | `docker image` visszaállítás a korábbi SHA tagre (a retenció miatt megvan) |
| Retenció túl agresszív: a rollback tag törlése | rollback nem lehetséges | dry-run először; 3 tag + futó + postgres megtartása; futó konténer image-e nem törölhető | a GHCR-ből a SHA tag újrahúzható (ha még él), különben régi backup + image rebuild |
| GHCR törlés permanens (`latest` tag) | a `latest` nem állítható vissza | `latest` kivezetése előbb a `build.yml`-ből; csak SHA tagek törlése; GHCR törlés csak jóváhagyás után | új build push (a `latest` újra létrejön) |
| Staging timer hibás SHA-t deployol | staging elromlik | csak `origin/main` + GHCR manifest egyezés; a `release.sh` ellenőrzés; a watchdog/log jelez | `just release-staging <előző sha>` |
| Production API-only lépés utáni web build hiba | API új, web régi | `release.sh` előre mentett tagok + automatikus visszaállítás | mentett tagokkal `deploy.sh production` |
| `docker image prune -a` véletlen futtatása | más appok image-ei törlődnek | a scriptben csak `prune -f` (dangling) és saját címkés törlés; `-a` tiltva | más appok újrahúzása (leállás) — ezért tiltás |
| `ais-data/` 7,7 GB és nő | lemezfogyás | külön lépésként javasolt: `state-*.csv` 35 nap, `ais-*.db` 4 hét (a heti betöltő után), a `check-pull`/watchdog riasztással | törölt fájlok a Pi 35 napos retentionjéből pótolhatók |

---

## 6. Elfogadási feltételek

1. **Adat**: `/srv/app/data` és `/srv/app/backups` nem létezik (legfeljebb `.old`);
   staging és production `DATA_DIR`/`BACKUP_DIR` mind `/volume1` alatt; a staging API
   látja az `ais-latest.db`-t; a napi `load-state` zöld; a rendszerkötet használata
   < 2 GB (jelenleg 2,8 GB).
2. **Image-méret**: API image ≤ 300 MB (406 MB-ról), web ≤ 80 MB, postgres
   változatlan; a `docker history`-ben nincs 114 MB-os `chown` réteg; a main CI
   build ≤ 60 s, a release build ≤ 90 s (a jóváhagyási várakozás nélkül).
3. **Retenció**: NAS-on vessel tagek ≤ 3/környezet + postgres 1 + futó; dangling
   image = 0; `docker system df` Images reclaimable < 500 MB; build cache ≤ 500 MB;
   a heti prune cron lefut (log); GHCR-en csomagonként ≤ 5 verzió (vagy dokumentált
   kivétel), `latest` tagek nincsenek (2026-12-26-án teljesült: 405 tagból 12 maradt,
   api/postgres 6–6 SHA tag — 5 megtartott build + a közben érkezett `1c4cf8e` —, a
   web csomag 1 nem törölhető verziója dokumentált kivétel).
4. **Deploy**: `just release-staging` / `just release-production <sha>` egy
   paranccsal lefut (preflight → deploy → ellenőrzés); staging timer működik és egy
   main push után magától deployol; production csak jóváhagyott SHA-ra megy (a
   `check-production-approval.sh` változatlanul gate); szimulált hiba esetén a
   rollback visszaállítja az előző image-taget.
5. **Dokumentáció**: `09-…md` és `adatbetoltes-utmutato.md` a valós útvonalakat
   írja; a `nas-env.sh` sablon a repóban.
6. **Nem igazolt pontok a megvalósítás előtt**: GHCR verziók/tárolás (token scope
   vagy GitHub UI), NAS web build idő (mérés) — ezeket a 0. lépés tisztázza, addig
   nem építünk rájuk.

---

## 7. Nem igazolt pontok

- **GHCR**: a csomagverziók száma 2026-12-26-án lekérdezhető lett (a `gh` token
  `read:packages` + `delete:packages` scope-jával): 1180 verzió / 405 tag; a
  takarítás után 12 tag (api 6, postgres 6) és a web csomagban 1 nem törölhető verzió.
  A tárolás a GitHub billing oldalán látszik, API-ból nem kérdezhető le.
- **A NAS-on a web build ideje** (2026-12-26, mérve): 224 s (3m44s) a
  `deploy-staging.sh` buildjével azonos körülmények között (`--network=host`, a staging
  API ellen, a `pnpm install` rétege cache-elt) — ebből a statikus build 1130 oldalt
  73 s alatt generált, az image 78,6 MB. A prune utáni első build 712,5 s volt (a
  `pnpm install` rétege újraépült, 1m17s). A második staging deploy web buildje
  179,3 s, a `release.sh staging` próbáé 176,4 s volt (cache-elt `pnpm install`, a
  statikus build 1129 oldal 72 s). A korábbi CI `web` job 90 s-os mérése a seedelt
  DB-s build ideje volt, nem a NAS buildé.
- **A `Containers` 15,67 GB** a `docker system df`-ben igazolt: a `hermes` konténer
  14,9 GB-os írható rétege; a duna-konténereké elhanyagolható (`docker ps -s`, 2026-12-26).
