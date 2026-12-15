# A vessel-tracker kanonikus parancsai
#
# A `justfile` a belépési pont: a CI
#
# A parancsok a CI-hoz és a teszt-stratégiához igazítva
#

set shell := ["bash", "-euo", "pipefail", "-c"]

# a Python interpreter (a venv-ből) — a `uv run` biztosítja, hogy a
UV := "uv run"

# a compose fájlok 
COMPOSE_LOCAL := "infra/compose/local.yml"
COMPOSE_STAGING := "infra/compose/staging.yml"
COMPOSE_PRODUCTION := "infra/compose/production.yml"

# a DDL referencia fájl 
DDL_REF := "db/ddl/schema-v1.1.sql"

# a coverage küszöb 
COVERAGE_MIN := "85"
# **Az alkalmazasreteg (a db/ api/ repositories/ schemas/) kuszobe**
# (a rétegenkénti kapu)
COVERAGE_APP_MIN := "70"

# a teszt-útvonalak 
TESTS := "apps/api/tests"

# A KÖRNYEZET

# a helyi fejlesztői környezet előkészítése
setup:
    uv sync --extra dev
    # a `uv sync --extra dev` a dev-eszkozoket is telepiti (a pytest, a
    # ruff, a mypy, a pgserver) -> a `just ddl-validate` is fut
    if [ -f pnpm-workspace.yaml ]; then pnpm install; else echo "a frontend meg nincs a repoban -> a pnpm install kihagyva"; fi
    @echo "a venv kesz"
    @echo "  a DDL-validacio: just ddl-validate"
    @echo "  a teljes minosegi kapu: just check"

# a compose indítása a build nélkül + a hot-reload
dev:
    if [ -f {{COMPOSE_LOCAL}} ]; then docker compose -f {{COMPOSE_LOCAL}} up; else echo "a compose fajl meg nincs a repoban -> a dev kihagyva"; fi

# a teljes compose (a DB migrációval)
up: db-migrate
    if [ -f {{COMPOSE_LOCAL}} ]; then docker compose -f {{COMPOSE_LOCAL}} up --build; else echo "a compose fajl meg nincs a repoban -> az up kihagyva"; fi

# a compose leállítása (a volume-okkal)
down:
    if [ -f {{COMPOSE_LOCAL}} ]; then docker compose -f {{COMPOSE_LOCAL}} down -v; else echo "a compose fajl meg nincs a repoban -> a down kihagyva"; fi


# az Alembic migrációk futtatása
db-migrate:
    # **A lepes KIHAGYASA, nem hiba**  ha nincs
    # `alembic.ini` (az alkalmazaskod meg nincs a repoban) vagy nincs
    # `DATABASE_URL` (a CI-ben a PostgreSQL service adja).
    if [ ! -f alembic.ini ]; then echo "az alembic.ini nincs a repoban -> a db-migrate kihagyva"; elif [ -z "${DATABASE_URL:-}" ]; then echo "a DATABASE_URL nincs beallitva -> a db-migrate kihagyva"; else {{UV}} alembic upgrade head; fi

# a migracio VISSZAFORDITASA (a
# visszafordithatosag) -> a `just test-reversible` tesztje
db-migrate-down:
    if [ ! -f alembic.ini ]; then echo "az alembic.ini nincs a repoban -> a db-migrate-down kihagyva"; elif [ -z "${DATABASE_URL:-}" ]; then echo "a DATABASE_URL nincs beallitva -> a db-migrate-down kihagyva"; else {{UV}} alembic downgrade base; fi

# a referenciaadat-seed 
db-seed:
    # **A referenciaadat-seed a MIGRACIOBAN van** (a
    # `schema-v1.1.sql` tartalmazza az `INSERT`-eket -> **a `just
    # db-migrate` betolti**) -> **a `duna.db.seed` modul NEM letezik**
    # -> **a receptacle a migracio utan felesleges**.
    #
    # **A HAJOK** (a `vessel` + a `vessel_i18n`) **nincsenek a
    # seedben** -> **azok az AIS-ingestbol jonnek** (a 04) -> **a
    # seed nem is tolt be hajot**.
    @echo "a referenciaadat-seed a migraciora beepult  -> a db-seed nem futtatando"

# a DB újra (a down -v + up + migrate + seed)
# a DB ujra (a down -v + up + migrate + seed)
db-reset: down up
    # **A referenciaadat-seed a MIGRACIOBAN van**  -> **a
    # `up` (a `db-migrate`) betolti** -> **a seed kulon lepes nem
    # kell** (a `duna.db.seed` modul nem letezik).
    @echo "az adatbazis ujraindult (a migracio a `up` reszeben betolti a referenciaadatot)"

#
# a DDL-validacio: a DDL futtatasa egy elo PostgreSQL-en + a fustteszt
ddl-validate:
    {{UV}} python db/tools/validate_ddl.py --no-gis
    # a fustteszt MINDIG fut (a `--keep` csak a schema megtartasa)

# a séma-drift ellenőrzése : a generált DDLnek meg kell
ddl-diff:
    # **A `db/ddl/` a TERVBOL generálodik**  -> a `--check`
    # a driftet ellenorzi, a `git diff --exit-code` a CI-ban a kapu.
    # A `pg_dump` a *rendeli* DB-vel mukodo masolat lenne (a CI-ban
    # nincs migrate-elt DB) -> a terv a kanonikus forras.
    # **A `--check` a kapu**: a generalt fajl == a tervbol szarmazo DDL
    # -> a drift (a terv valtozott, de a fajl nem) elbukik.
    {{UV}} python db/tools/gen_ddl.py --check
    # **A `git diff --exit-code` a CI-BAN, KULON LEPESKENT fut** (a
    # `ci.yml`-ben) -> ott a munkafa == a commit -> a fajlnek a
    # commitban kell lennie. **LOKALISAN nem futtatjuk**: a munkafaban
    # a friss generalt fajl mindig elter a commitolt verziotol ->
    # a `git diff` minden `just check`-et elbukna, pedig nincs drift.
    @echo "a sema-drift ellenorzes kesz (a --check); a CI-ban a git diff --exit-code is fut"

# a `db/ddl/` ujrageneralasa  — **a terv modositasakor KOTELEZO**
ddl-generate:
    {{UV}} python db/tools/gen_ddl.py

# A MINŐSÉGI KAPU (a lint + a típusellenőrzés)

# a Python lint (a ruff)
lint:
    {{UV}} ruff check .
    # **A `ruff format` a MARKDOWN fajlok kodblokkjait is atirja** ->
    # a dokumentaciok kodmintai nem valtozhatnak -> **csak a Python
    # fajlokon** ellenorzzuk a formatot (a `apps/`, a `db/`, a
    # `scripts/`).
    {{UV}} ruff format --check .

# a frontend lint (az eslint + a prettier)
lint-frontend:
    # A frontend meg nem ltezik a repoban (a pnpm-workspace.yaml a
    # frontend-alkalmazas resze) -> a lepes KIHAGYASA, nem hiba
    # (a frontend a saját image-ből épül)
    if [ -f pnpm-workspace.yaml ]; then pnpm lint && pnpm format:check; else echo "a frontend meg nincs a repoban -> a lint-frontend kihagyva"; fi

# a típusellenőrzés (a mypy + a tsc)
typecheck:
    if [ -d apps/api/src/duna ]; then {{UV}} mypy apps/api/src/duna; else echo "az alkalmazaskod meg nincs a repoban -> a mypy kihagyva"; fi
    if [ -f pnpm-workspace.yaml ]; then pnpm typecheck; else echo "a frontend meg nincs a repoban -> a pnpm typecheck kihagyva"; fi

# A TESZTEK 

# a unit tesztek (a tiszta függvények)
test-unit:
    {{UV}} python scripts/ci/pytest_or_skip.py {{TESTS}}/unit

# a property tesztek (a hypothesis round-trip)
test-property:
    {{UV}} python scripts/ci/pytest_or_skip.py {{TESTS}}/property

# a komponens tesztek (a service-ek a DB-vel)
test-component:
    {{UV}} python scripts/ci/pytest_or_skip.py {{TESTS}}/component

# az integrációs tesztek (a testcontainers + a PostGIS)
test-integration:
    # **Az alkalmazasreteg coverage-kapuja**  ->
    # **a `db/`, az `api/`, a `repositories/`, a `schemas/`** ->
    # **a `DATABASE_URL` nelkul a `run_integration.py` egy IDEIGLENES
    # `pgserver`-t indit** (a dev-fugosegek kozott van) ->
    # **a tesztek mindig futnak** -> **a gate MINDIG merhető** ->
    # **a CI-ben a `DATABASE_URL` a PostgreSQL service-bol jon** ->
    # **a service-en fut az is.**
    {{UV}} python scripts/ci/run_integration.py {{TESTS}}/integration --cov=duna.db --cov=duna.api --cov=duna.repositories --cov=duna.schemas --cov=duna.config --cov=duna.main --cov-report=term-missing --cov-fail-under={{COVERAGE_APP_MIN}}

# az e2e tesztek (a playwright)
test-e2e:
    {{UV}} python scripts/ci/run_e2e.py

# izolált böngészős és API-teljesítménykapu (F-NF-01–03)
test-perf:
    {{UV}} python scripts/ci/run_perf_api.py --browser

# izolált API-diagnosztika; nem helyettesíti a böngészős release-kaput
test-perf-api:
    {{UV}} python scripts/ci/run_perf_api.py

# külön mozgásszűrős API-diagnosztika; nem release-kapu
test-perf-moving:
    {{UV}} python scripts/ci/run_perf_api.py --moving

# az adat-regresszió  -> **a `DATABASE_URL` nelkul a
# runner sajat, migralt PostgreSQL-t indit** -> **a kapu mindig ervenyes**
test-regression:
    {{UV}} python scripts/ci/run_integration.py {{TESTS}}/regression

# az API-tesztek (a testcontainers DB-vel)
test-api:
    {{UV}} python scripts/ci/pytest_or_skip.py {{TESTS}}/api

# a frontend tesztek (a Vitest)
test-frontend:
    if [ -f apps/web/package.json ]; then pnpm --filter ./apps/web test; else echo "a frontend meg nincs a repoban -> a test-frontend kihagyva"; fi

test-api-client:
    pnpm --filter @vessel-tracker/api-client test

# a teljes tesztkészlet a coverage flaggel (a küszöb: 85%)
test:
    # A pytest hibakodjai: a 5 (nem gyujtott teszt) a wrapperben
    # elnyelodik -> a 3 (belső hiba) ES az 1 (teszthiba) atmegy
    #
    # **A MERHETO RESZ** ("a `just test` -> 98% (a
    # 85%-os kuszoben)") -> **a `domain/` es az `ingest/`** ->
    # **az alkalmazasreteg (`db/`, `api/`, `repositories/`,
    # `schemas/`) NEM a unit tesztekbol van merve** ->
    # **az az INTEGRACIOS tesztek** (a `just test-integration`) ->
    # **a TELJES `duna` 85% a RELEASE-KAPU** (a `just test-app`,
    # a `just check-release`).
    {{UV}} python scripts/ci/pytest_or_skip.py {{TESTS}}/unit {{TESTS}}/property {{TESTS}}/component --cov=duna.domain --cov=duna.ingest --cov-report=term-missing --cov-fail-under={{COVERAGE_MIN}}

# **A TELJES `duna` 85%-os kuszobe** (a release-kapu) ->
# **a `just check-release` futtatja** -> **a `just check` (a
# fejlesztoi kapu) NEM** -> **a mostani allapotban az alkalmazas
# meg nincs kész -> a release-kapu meg nem teljesitheto** ->
# **a `just test-app` a `check-release` resze.** Adatbazis nelkul
# ideiglenes, migralt PostgreSQL-t indit, nem hagyja ki az integraciot.
test-app:
    paths=({{TESTS}}/unit {{TESTS}}/property {{TESTS}}/integration); if [ -d {{TESTS}}/component ]; then paths+=({{TESTS}}/component); fi; {{UV}} python scripts/ci/run_integration.py "${paths[@]}" --cov=duna --cov-report=term-missing --cov-fail-under={{COVERAGE_MIN}}

# a domain réteg 90%-os küszöbe  — a kiemelt modulok
# (a domain/ es az ingest/) szigorubb hatart kapnak, mint a teljes
# projekt (85%)
test-domain:
    {{UV}} python scripts/ci/pytest_or_skip.py {{TESTS}}/unit --cov=duna.domain --cov-report=term-missing --cov-fail-under=90

# az ingest réteg 90%-os küszöbe  — az AIS parser
# (a 04) a legbitebb kód -> a legmagasabb küszöb
test-ingest:
    # **A `run_integration.py`** (a `pgserver` + a migracio, ha nincs
    # `DATABASE_URL`) -> **az ingest modulok DB-resze is merheto**
    # (a `partitions.py` a `position` particiokat hozza) ->
    # **a gate MINDIG ervenyes** .
    {{UV}} python scripts/ci/run_integration.py {{TESTS}}/unit {{TESTS}}/property {{TESTS}}/integration/test_partitions.py {{TESTS}}/integration/test_ingest_raw_store.py --cov=duna.ingest --cov-report=term-missing --cov-fail-under=90

# a migráció-visszafordíthatóság 
# **A MODELLEK ELLENORZESE**  -> **a `db/models.py` a
# `02` DDL ORM-reprezentacioja** -> **a kezi modellek elcsuszasat a
# CI elkapja** -> **a DB-bol olvasunk** (nem a fajlbol) -> **a
# migracio utáni valos allapotot ellenorizzuk**
models-check:
    {{UV}} python scripts/ci/check_models.py

# a nem publikalt vagy hianyzo forditasok listaja (JSON)
content-report:
    {{UV}} python scripts/ci/report_content_translations.py

vessel-quality-report:
    {{UV}} python scripts/ci/report_vessel_quality.py

reference-translation-report:
    {{UV}} python scripts/ci/report_reference_translations.py

# A referenciaadat baseline (a regressziós kapuhoz) -> **a --write a
# jelenlegi keszletet rogziti** -> **a `just test-regression` ellenorzi**
reference-baseline:
    {{UV}} python scripts/ci/report_reference_baseline.py --write

test-reversible:
    # **a migracio VISSZAFORDITATOSAGA**  ->
    # a `db-migrate` -> a `db-migrate-down` -> a `db-migrate` ciklus,
    # **a tabla szamanak ellenorzesevel**
    {{UV}} python scripts/ci/check_reversible.py

# A KAPUK

# a teljes minőségi kapu egy parancsban 
check: lint lint-frontend typecheck test-unit test-property test-component \
       test-domain test-ingest test-integration ddl-validate ddl-diff \
       models-check openapi-check test-api-client

# a release teljes kapuja 
check-release: check test-app test-e2e test-perf test-regression

# A BUILD

# a Docker image-ek buildje
build:
    if [ -f apps/api/Dockerfile ]; then docker build -f apps/api/Dockerfile -t duna-api:local .; else echo "az API Dockerfile meg nincs a repoban -> kihagyva"; fi
    # **A web image-nek a KATALOGUS kell** (a `getStaticPaths` a build
    # idejeben hívja az API-t, ) -> **a sima `docker build`
    # elbukna** -> **a `build_web_image.py` elindít egy ideiglenes
    # PostgreSQL-t és egy API-t** -> **a `--network=host` miatt a
    # builder eléri** (Linux-only).
    if [ -f apps/web/Dockerfile ]; then {{UV}} python scripts/ci/build_web_image.py --tag duna-web:local; else echo "a web Dockerfile meg nincs a repoban -> kihagyva"; fi

# a frontend statikus build 
build-frontend:
    # **A statikus build a VALÓDI API-t hívja** (a
    # `getStaticPaths` betölti a katalógust) -> **a buildhez futnia
    # kell egy API-nak** -> **a `build_frontend.py` a `pgserver`-t
    # indítja + a migrációt futtatja + az `uvicorn`-t elindítja** ->
    # **a `API_BASE_URL` a build kornyezeti valtozoja** .
    #
    # **A `DATABASE_URL` megadva** (a CI-ben a PostgreSQL service) ->
    # **azt hasznalja** -> **a service-en fut az is.**
    if [ -f apps/web/package.json ]; then {{UV}} python scripts/ci/build_frontend.py; else echo "a frontend meg nincs a repoban -> a build-frontend kihagyva"; fi

# az OpenAPI export 
openapi:
    pnpm api:generate

openapi-check:
    pnpm api:check

# A SZINTENKÉNTI MINŐSÉGI KAPUK 

# a hajótípus-név lista ellenőrzése: a report_vessels.sh CASE listája
check-type-case:
    {{UV}} python scripts/ais-receiver/make_type_case.py --check

# a staging deploy a NAS-ra (a LAN-on lévő hoszton)
#
# **A CI NEM ÉRI EL A NAS-T** (a GitHub-hosted runner a felhőben van, a
# NAS a privát LAN-on) -> **a deploy innen fut** -> **a hálózati
# függőség nyíltan dokumentált**.
#
# **A DEPLOYOLANDÓ COMMIT** -> **a default a helyi HEAD** ->
# `DEPLOY_SHA=<sha> just deploy-staging` a régebbi commitra.
deploy-staging:
    bash infra/deploy-nas.sh staging

# a production deploy a NAS-ra (a LAN-on lévő hoszton)
#
# **A CI NEM ÉRI EL A NAS-T** -> **a deploy innen fut** -> **a jóváhagyás
# a GitHub environment reviewer marad** (a `production` environment) ->
# **a deploy a jóváhagyott release branch commitját ellenőrzi** (a
# `infra/check-production-approval.sh`).
#
# **A RELEASE BRANCH** -> **a default a helyi repo release branchje, ami
# tartalmazza a deployolt commitot** -> **a `PRODUCTION_BRANCH`
# felülírhatja**.
#
# **A DEPLOYOLANDÓ COMMIT** -> **a default a helyi HEAD** ->
# `DEPLOY_SHA=<sha> just deploy-production`.
deploy-production:
    bash infra/deploy-nas.sh production
