# Fejlesztési index – Vessel Tracker

**Hatókör:** R1 – a Duna egyetlen AIS-vevője által észlelt hajók katalógusa.
A hatókör szabályai: [funkcióleírás](../funkcio-leiras.md). A kiadás feltételei és a
deploy menete: [release-terv](../release-terv.md). A nyitott hibák és a következő
lépések: [fejlesztési irányok](../fejlesztesi-iranyok.md).

> Ez a dokumentum a fejlesztés belépési pontja, és a jelenlegi állapotot írja le.
> Történeti anyag (mérési jelentés, munkanapló, lecserélt terv) nem része a repónak.

## 1. Mi az aktuális?

- **A termék:** a katalógus, a kereső, a hajóadatlap, a szerkesztői lánc (belépés,
  jelszócsere, mezőjavítás, kérelmek, konfliktusok, import, képfeltöltés) és a
  nyilvános API.
- **A tényleges API-szerződés:** a [generált OpenAPI](../api/v1/openapi.json) és az
  [API-kód](../../apps/api/src/duna/api/).
- **Az adatbázis:** a [migrációk](../../db/migrations/versions/) és a
  [séma forrásfájlja](../../db/ddl/schema-source.md), amiből a
  [schema-v1.1.sql](../../db/ddl/schema-v1.1.sql) generálódik.
- **A tervezett önkéntes vevőhálózat:** a
  [közösségi AIS-hálózat terve](../ais-kozossegi-halozat-terv.md). A `0059`
  migráció az adatmodell alapját adja, nem működő node-regisztrációt vagy ingestet.
- **A napi betöltés:** a [load_state.py](../../scripts/dev/load_state.py) a vevő
  hajónkénti állapotát (CSV) írja az adatbázisba; a
  [load_measurement.py](../../scripts/dev/load_measurement.py) a korábbi SQLite-mérési
  pillanatképekből tölt (fejlesztői/backfill eszköz). A közös segédek (szanálás, MMSI-szűrő, megfigyelés- és méretgyűjtés,
  pozíciófrissítés) az
  [apps/api/src/duna/services/loader_common.py](../../apps/api/src/duna/services/loader_common.py)-ban
  vannak.
- **A hajóképek betöltése:** a [load_photos.py](../../scripts/dev/load_photos.py) a
  képet a `vessel_photo` táblába írja, a forrást és a felhasználási jogot is megőrizve
  (a Commons-fájl oldalát a `source`, a licencet a `rights` oszlop tartja).

## 2. A repó térképe

| Útvonal | Mi van benne |
|---|---|
| `apps/api/src/duna/` | A FastAPI alkalmazás: `api/` (a végpontok), `db/` (az ORM és a sessionök), `ingest/` (a dekóder), `repositories/`, `schemas/`, `services/`, `domain/`, `config.py`, `main.py`. |
| `apps/web/` | Az Astro statikus frontend: `src/pages/` (a route-ok), `src/lib/` (a közös logika és az i18n szótárak), `src/scripts/` (a böngészőoldali működés), `src/components/`, `src/styles/`. |
| `packages/api-client/` | A generált TypeScript kliens (`src/generated.ts`) és a generátor (`scripts/generate.mjs`). |
| `db/migrations/versions/` | Az Alembic migrációk (a `0001` fagyasztott pillanatkép, a `0002`–`0059` a delták). |
| `db/ddl/` | A séma forrásfájlja (`schema-source.md`) és a belőle generált `schema-v1.1.sql`. |
| `db/tools/` | A DDL-generátor (`gen_ddl.py`) és a DDL-validátor (`validate_ddl.py`). |
| `scripts/ci/` | A kapu futtatók (`pytest_or_skip.py`, `run_integration.py`, `run_e2e.py`, `check_models.py`, `check_reversible.py`), a build segédek és a riportok. |
| `scripts/dev/` | A betöltők és a fejlesztői segédek. |
| `scripts/ais-receiver/` | A vevő oldali eszközök (a telepítés, a lehúzás, a fogadás, a mérés elemzése). |
| `infra/` | A compose fájlok, a deploy szkriptek, a mentés, a smoke teszt és a watchdog. |
| `docs/` | A hatókör, a kiadás, a vevő, az adatút, a telepítés, a fejlesztési irányok. |
| `justfile` | A kanonikus parancsok. |

## 3. A kapuk

A `justfile` a belépési pont. A `just`, az `uv` és a `pnpm` nincs minden gépen
telepítve; ekkor a receptek egyenértékűek közvetlenül is futtathatók:

| Kapu | Közvetlenül |
|---|---|
| `just lint` | `.venv/bin/python -m ruff check . && .venv/bin/python -m ruff format --check .` |
| `just lint-frontend` | `pnpm lint && pnpm format:check` |
| `just typecheck` | `.venv/bin/python -m mypy apps/api/src/duna` + `pnpm typecheck` |
| `just test-unit` | `.venv/bin/python -m pytest apps/api/tests/unit` |
| `just test-property` | `.venv/bin/python -m pytest apps/api/tests/property` |
| `just test-integration` | `.venv/bin/python scripts/ci/run_integration.py apps/api/tests/integration` |
| `just ddl-validate` · `just ddl-diff` | `.venv/bin/python db/tools/validate_ddl.py --no-gis` · `... gen_ddl.py --check` |
| `just ddl-validate-gis` | `.venv/bin/python db/tools/validate_ddl.py --from-migrations` (PostGIS-os, migrált `DATABASE_URL`) |
| `just models-check` | `.venv/bin/python scripts/ci/check_models.py` |
| `just openapi-check` | `pnpm api:check` (az `API_PYTHON` envval a venv pythonját kell megadni) |
| `just test-frontend` | `pnpm --filter ./apps/web test` |
| `just test-e2e` | `.venv/bin/python scripts/ci/run_e2e.py` (a `pnpm`-et igényli) |
| `just test-reversible` | `.venv/bin/python scripts/ci/check_reversible.py` (eldobható DB + `VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST=1`) |
| `just check` | A fejlesztői kapu: lint, típus, tesztek, DDL, modellek, OpenAPI, kliens. |
| `just check-release` | A `check` + a teljes lefedettség, az E2E, a teljesítmény és a regresszió. |

A `just test-integration` és a `just test-regression` `DATABASE_URL` nélkül saját,
migrált, ideiglenes PostgreSQL-t indít (`pgserver`), így a kapu ilyenkor is mérhető.
A `just models-check` ugyanígy ideiglenes adatbázist használ, ha nincs `DATABASE_URL`.
A `just test-reversible` **eldobható** adatbázist és explicit opt-int kapcsolót igényel.

## 4. A séma

- A kanonikus forrás: [`db/ddl/schema-source.md`](../../db/ddl/schema-source.md). Ebből
  generálódik a `db/ddl/schema-v1.1.sql` (`just ddl-generate`), és ezt olvassa a
  DDL-validátor, a hajótípus-CASE generátor és a betöltő is.
- A séma módosításakor: a forrásfájlt szerkeszd → `just ddl-generate` →
  `just ddl-diff` → a migráció.
- A **migrációk futása utáni módosítása tilos**; a `0001` fagyasztott pillanatkép (a
  `test_migration_config.py` digest őrzi).
- A `check_models` a `models.py` és a `views.py` minden relációját ellenőrzi a migrált
  DB-vel szemben: a reláció létezését, a kétirányú oszlop-egyezést, a normalizált
  típust (`format_type`), a nullabilitást (tábláknál) és az elsődleges kulcsot
  (tábláknál). A nézeteken nincs PK- és nullabilitás-ellenőrzés, a DB-only relációk
  nem hibák (az összegző sor számolja őket); a PostGIS nélküli DB `text` geometria-
  oszlopa elfogadott a modell `geometry(...)` típusánál.
- A migrált DB GIS-részeit (geometria-oszlopok típussal és SRID-del, GIST/GIN indexek,
  nézetek) a CI-ban a `just ddl-validate-gis` (`validate_ddl.py --from-migrations`)
  ellenőrzi a PostGIS-os service-en; a `--no-gis` validáció csak a forrást építi fel.

## 5. Az adatút és a betöltés

**A teljes adatút** (a Pi-től a termékadatbázisig, mind az öt lépcsővel):
**[adatbetoltes-utmutato.md](../adatbetoltes-utmutato.md)**.

**A pozíciomodell** (a legutolsó pozíció a `vessel` táblán, pozíció-előzmény nélkül):
**[pozicio-modell-terv.md](../pozicio-modell-terv.md)**.

```bash
# a napi állapot betöltése (a NAS cron futtatja, a legfrissebb state CSV-ből)
DATABASE_URL=... .venv/bin/python scripts/dev/load_state.py --csv <state.csv>
# a korábbi SQLite-mérési pillanatkép betöltése (backfill)
DATABASE_URL=... .venv/bin/python scripts/dev/load_measurement.py --db <meresi.db>
```

> **A betöltés nem lehet csendes:** a betöltő felismeri a mérési adatbázis
> `ais_message` táblájának vételi-idő oszlopát (`rxtime` — az AIS-catcher v0.71 neve,
> vagy `received_at`); ha nincs ilyen oszlop, a betöltő hibával megáll. A betöltés után
> **mindig ellenőrizd a betöltött hajószámot**, és hogy a nem hajó AIS-állomások
> (a `992438xxx` lámpa) kimaradtak-e.

## 6. Az üzem és a NAS-on lévő checkout

- **A NAS-on a `/opt/duna` checkoutot a deploy frissíti** (`git fetch origin <branch>` +
  `git checkout --force <SHA>` az `infra/deploy-nas.sh` SSH-parancsában). A fejlesztés
  a Macen történik, a NAS-i checkout mindig a deployolt commiton van, és a `deploy.sh`
  a checkoutban fut.
- **A staging és a production ugyanazon a checkouton osztozik**, ezért a két deploy és
  a cron feladatok ugyanazt a könyvtárat olvassák; a párhuzamos futás kockázatát a
  [fejlesztési irányok](../fejlesztesi-iranyok.md) 2.3 pontja írja le.
- **A checkout tulajdonjoga a deploy felhasználóé kell legyen:** egy root-féle
  `git fetch` után a `hermesadmin` nem tud írni a `.git/objects`-be, és a deploy
  elbukik (`sudo chown -R <deploy_user> /opt/duna`).
- **A `git` a NAS-i checkoutban nem a forrás:** a NAS-on lévő untracked segédscriptek
  (`phase*.sh`, `nas-env.sh`, `build-images.sh`) nem részei a repónak; a `git
  checkout`/`reset` nem törli őket, de a `git status` mutatja őket.
- **A build- és üzemeltetési környezet újratervezésének terve:**
  [uzemeltetes-ujratervezes.md](../uzemeltetes-ujratervezes.md) — a jelenlegi állapot
  mérése, az image-életciklus, az adat helye és a deploy automatizálás lépései.

## 7. A dokumentáció szabálya

- A repóban a **jelenlegi** állapot van: a hatókör, a kiadási feltételek, a vevő, az
  adatút, a telepítés és a nyitott fejlesztési irányok.
- Korábbi futások, pillanatfelvételek és deployment-részletek nem részei a
  dokumentációnak.
- A kód kommentjei dokumentum-fejezetszámokra hivatkoznak, ezért a hivatkozott
  szakaszok számozását és tartalmát meg kell tartani; a hibás hivatkozásokat a
  [fejlesztési irányok](../fejlesztesi-iranyok.md) 4. pontja sorolja fel.
