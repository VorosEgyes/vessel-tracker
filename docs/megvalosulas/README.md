# Fejlesztési index – Vessel Tracker

**Hatókör:** R1 – a Duna egyetlen AIS-vevője által észlelt hajók katalógusa.
A hatókör szabályai: [funkcióleírás](../funkcio-leiras.md). A kiadás
feltételei és a nyitott blokkolók: [release-terv](../release-terv.md).

> Ez a dokumentum a fejlesztés belépési pontja. **Nem munkanapló:** a
> történeti állapotok, a korábbi mérési jelentések és a régi terv-sorozat nem
> részei a repónak. Ami aktuális, az itt van; ami történeti, az nem kell.

## 1. Mi az aktuális?

- **A kód működik, a R1 nem kész.** A katalógus, a kereső, a hajóadatlap, a
  szerkesztői lánc (belépés, jelszócsere, mezőjavítás, kérelmek, konfliktusok,
  import, képfeltöltés) elkészült; a **kiadási kapu piros**, és a blokkolók
  listája a [release-terv 4. pontjában](../release-terv.md) van.
- **A tényleges API-szerződés:** a [generált OpenAPI](../api/v1/openapi.json)
  és az [API-kód](../../apps/api/src/duna/api/).
- **Az adatbázis:** a [migrációk](../../db/migrations/versions/) és a
  [séma forrásfájlja](../../db/ddl/schema-source.md), amiből a
  [schema-v1.1.sql](../../db/ddl/schema-v1.1.sql) generálódik.
- **A mérés betöltése:** a
  [load_measurement.py](../../scripts/dev/load_measurement.py) az AIS-catcher
  SQLite-ból olvas, és a hajókat név nélkül is felveszi.
- **A hajóképek betöltése:** a
  [load_photos.py](../../scripts/dev/load_photos.py) a képet a `vessel_photo`
  táblába írja, a **forrást és a felhasználási jogot** is megőrizve (a
  Commons-fájl oldalát a `source`, a licencet a `rights` oszlop tartja).

## 2. A repó térképe

| Útvonal | Mi van benne |
|---|---|
| `apps/api/src/duna/` | A FastAPI alkalmazás: `api/` (a végpontok), `db/` (az ORM), `ingest/` (a dekóler), `repositories/`, `schemas/`, `services/` (a képkezelés), `config.py`, `main.py`. |
| `apps/web/` | Az Astro statikus frontend: `src/pages/` (a route-ok), `src/lib/` (a közös logika), `src/scripts/` (a böngészőoldali működés), `src/components/`. |
| `packages/api-client/` | A generált TypeScript kliens (`src/generated.ts`) és a generátor (`scripts/generate.mjs`). |
| `db/migrations/versions/` | Az Alembic migrációk (a `0001` fagyasztott pillanatkép, a `0002`–`0037` a delták). |
| `db/ddl/` | A séma forrásfájlja (`schema-source.md`) és a belőle generált `schema-v1.1.sql`. |
| `db/tools/` | A DDL-generátor (`gen_ddl.py`) és a DDL-validátor (`validate_ddl.py`). |
| `scripts/ci/` | A kapu futtatók: `pytest_or_skip.py`, `run_integration.py`, `run_e2e.py`, `check_models.py`, `check_reversible.py`, a riportok. |
| `scripts/dev/` | A mérés betöltője és a fejlesztői segédek. |
| `scripts/ais-receiver/` | A vevő oldali eszközök (a mérés elemzése, a típus-CASE riport). |
| `infra/compose/` | A local, staging és production compose. |
| `docs/` | A hatókör, a kiadási feltételek, a vevő, az adatút, a telepítés. |
| `justfile` | A kanonikus parancsok. |

## 3. A kapuk

A `justfile` a belépési pont. A `just`, az `uv` és a `pnpm` nincs minden
gépen telepítve; ekkor a receptek egyenértékűek közvetlenül is futtathatók:

| Kapu | Közvetlenül |
|---|---|
| `just lint` | `.venv/bin/python -m ruff check . && .venv/bin/python -m ruff format --check .` |
| `just typecheck` | `.venv/bin/python -m mypy apps/api/src/duna` + `npm run typecheck` a `apps/web`-ben |
| `just test-unit` | `.venv/bin/python scripts/ci/pytest_or_skip.py apps/api/tests/unit` |
| `just test-integration` | `.venv/bin/python scripts/ci/run_integration.py apps/api/tests/integration` |
| `just ddl-validate` · `just ddl-diff` | `.venv/bin/python db/tools/validate_ddl.py --no-gis` · `... gen_ddl.py --check` |
| `just models-check` | `.venv/bin/python scripts/ci/check_models.py` |
| `just openapi-check` | `npm run generate:check` a `packages/api-client`-ben (`API_PYTHON` envval a venv pythonját kell megadni) |
| `just test-frontend` | `npm run test` az `apps/web`-ben |
| `just test-e2e` | `.venv/bin/python scripts/ci/run_e2e.py` (a `pnpm`-et igényli) |
| `just test-reversible` | `.venv/bin/python scripts/ci/check_reversible.py` (eldobható DB + `VT_ALLOW_DESTRUCTIVE_MIGRATION_TEST=1`) |
| `just check` | A fejlesztői kapu: lint, típus, tesztek, DDL, modellek, OpenAPI, kliens. |
| `just check-release` | A `check` + a teljes lefedettség, az E2E, a teljesítmény és a regresszió. |

A `just test-integration` és a `just test-regression` `DATABASE_URL` nélkül
saját, migrált, ideiglenes PostgreSQL-t indít (`pgserver`) → a kapu ilyenkor
is mérhető. A `just test-reversible` **eldobható** adatbázist és explicit
opt-int kapcsolót igényel.

## 4. A séma

- A kanonikus forrás: [`db/ddl/schema-source.md`](../../db/ddl/schema-source.md).
  Ebből generálódik a `db/ddl/schema-v1.1.sql` (`just ddl-generate`), és ezt
  olvassa a DDL-validátor, a hajótípus-CASE generátor és a mérésbetöltő is.
- A séma módosításakor: a forrásfájlt szerkeszd → `just ddl-generate` →
  `just ddl-diff` → a migráció.
- A **migrációk futása** utána módosítása tilos; a `0001` fagyasztott
  pillanatkép (a `test_migration_config.py` digest őrzi).

## 5. A mérés betöltése

**A teljes adatút** (a Pi-től a termékadatbázisig, mind az öt lépcsővel):
**[adatbetoltes-utmutato.md](../adatbetoltes-utmutato.md)**.

**A pozíciómodellek terve** (a `position` előzménytábla megszüntetése,
a legutolsó pozíció a `vessel` táblán):
**[pozicio-modell-terv.md](../pozicio-modell-terv.md)**.

```bash
# 1. a migráció (a `0035` a csomóban tárolt sebességeket m/s-re váltja)
docker compose run --rm api alembic upgrade head
# 2. a mérési SQLite betöltése a termékadatbázisba
DATABASE_URL=... .venv/bin/python scripts/dev/load_measurement.py --db <meresi.db>
```

> **A sorrend kötelező:** a `0035` migráció **a betöltő előtt** fut, különben a
> betöltő m/s-ben írt sorokat is kétszer konvertálná a migráció.

> **A betöltés nem lehet csendes:** a betöltő felismeri a mérési adatbázis
> `ais_message` táblájának vételi-idő oszlopát (`rxtime` — az AIS-catcher
> v0.71 neve, vagy `received_at`) -> **ha nincs ilyen oszlop, a betöltő hibával
> megáll** (nem figyelmeztetés, nem üres import). A betöltés után **mindig
> ellenőrizd a betöltött hajószámot**, és hogy a nem hajó AIS-állomások
> (a `992438xxx` lámpa) kimaradtak-e. A [release-terv](../release-terv.md)
> B2–B4 blokkolói erről szólnak.

## 6. A nyitott munkák

A blokkolók (a kiadást megakadályozó, futtatással igazolt hibák) listája a
[release-terv 4. pontjában](../release-terv.md) van. A nyitott kérdések
külön:

- Az **élő ingest** (MQTT → központi betöltés) nincs kész; az R1 offline
  betöltővel dolgozik. A terv: [ingest-terv](../ingest-terv.md).
- A **mentés-visszaállítás** működését igazolni kell (a képekkel együtt).
- A **Balaton-adatok** megmaradnak az adatbázisban, de nem publikálódnak; a
  hozzájuk tartozó felületek elrejtve vannak.

## 7. A munkafa és a NAS-on lévő checkout

**A NAS-on a `/opt/duna` checkoutot a `just deploy-staging` frissíti** (a
`git fetch origin main` + `git checkout <sha>` az `infra/deploy-nas.sh`
SSH-parancsában)
-> **a fejlesztés a Macen (`/Users/modmj/dev/vessel-tracker`) történik** ->
**a NAS-i checkout mindig a deployolt commiton van** -> **a `deploy.sh` a
checkoutban fut** (a crontab is ott telepítődik).

> **A checkout tulajdonjoga a deploy felhasználóé kell legyen** ->
> **egy root-féle `git fetch` után a `hermesadmin` nem tud írni a
> `.git/objects`-be** -> **a deploy elbukik** ->
> `sudo chown -R <deploy_user> /opt/duna` (a checkoutot a deploy user
> birtokolja).

**A `git` a NAS-i checkoutban nem a forrás:** a GitHub API-n át commitol
a `scripts/ci/`-ben lévő segéd -> **a commit előtt a fájloknak a
commit-forrásban kell lenniük** -> **a Mac repóból a NAS-i checkoutba
kell másolni őket** -> **a fordított irányban a javítások elvesznek.**

**A `phase*.sh`, a `nas-env.sh` és a `build-images.sh` a NAS-i
checkoutban untracked segédscript-ek** (nem a repóban) → **a `git
checkout`/`reset` nem törli őket**, de a `git status` mutatja őket.

## 8. A dokumentáció szabálya

- A repóban a **jelenlegi** állapot van: a hatókör, a kiadási feltételek, a
  vevő, az adatút, a telepítés.
- **Történeti anyag nem marad bent:** a korábbi mérési jelentések, a
  munkanaplók és a lecserélt terv-sorozat törlendő. Ha egy korábbi döntés
  kell, a git-történet a helye.
- A `docs/megvalosulas/` alatt a **fejlesztési index** van (ez a fájl) és a
  [két-agent munkafolyamat](ket-agent-munkafolyamat.md).
