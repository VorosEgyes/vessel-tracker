# A vessel-tracker kanonikus parancsai
#
# Fejlesztői, CI- és kiadási feladatok.
#

set shell := ["bash", "-euo", "pipefail", "-c"]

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
    pnpm install
    @echo "a venv kesz"
    @echo "  a DDL-validacio: just ddl-validate"
    @echo "  a teljes minosegi kapu: just check"

# a compose indítása a build nélkül + a hot-reload
dev:
    docker compose -f {{COMPOSE_LOCAL}} up

# a teljes compose (a DB migrációval)
up: db-migrate
    docker compose -f {{COMPOSE_LOCAL}} up --build

# a compose leállítása (a volume-okkal)
down:
    docker compose -f {{COMPOSE_LOCAL}} down -v


# az Alembic migrációk futtatása
db-migrate:
    if [ -z "${DATABASE_URL:-}" ]; then echo "a DATABASE_URL nincs beallitva -> a db-migrate kihagyva"; else {{UV}} alembic upgrade head; fi

# a migracio VISSZAFORDITASA (a
# visszafordithatosag) -> a `just test-reversible` tesztje
db-migrate-down:
    if [ -z "${DATABASE_URL:-}" ]; then echo "a DATABASE_URL nincs beallitva -> a db-migrate-down kihagyva"; else {{UV}} alembic downgrade base; fi

# A helyi DB újraépítése. A referenciaadatokat a migráció tölti be.
db-reset: down up

#
# a DDL-validacio: a DDL futtatasa egy elo PostgreSQL-en + a fustteszt
ddl-validate:
    {{UV}} python db/tools/validate_ddl.py --no-gis
    # a fustteszt MINDIG fut (a `--keep` csak a schema megtartasa)

# a MIGRALT DB GIS-reszeinek ellenorzese (PostGIS-os DB, DATABASE_URL kell)
# a CI-ban a PostGIS service-en fut; lokalisan PostGIS-os DB nelkul nem
ddl-validate-gis:
    {{UV}} python db/tools/validate_ddl.py --from-migrations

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
    pnpm lint && pnpm format:check

# a típusellenőrzés (a mypy + a tsc)
typecheck:
    {{UV}} mypy apps/api/src/duna
    pnpm typecheck

# A TESZTEK 

# a unit tesztek (a tiszta függvények)
test-unit:
    {{UV}} python -m pytest {{TESTS}}/unit

# a property tesztek (a hypothesis round-trip)
test-property:
    {{UV}} python -m pytest {{TESTS}}/property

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

# a frontend tesztek (a Vitest)
test-frontend:
    pnpm --filter ./apps/web test

test-api-client:
    pnpm --filter @vessel-tracker/api-client test

# a teljes tesztkészlet a coverage flaggel (a küszöb: 85%)
test:
    # **A MERHETO RESZ** ("a `just test` -> 98% (a
    # 85%-os kuszoben)") -> **a `domain/` es az `ingest/`** ->
    # **az alkalmazasreteg (`db/`, `api/`, `repositories/`,
    # `schemas/`) NEM a unit tesztekbol van merve** ->
    # **az az INTEGRACIOS tesztek** (a `just test-integration`) ->
    # **a TELJES `duna` 85% a RELEASE-KAPU** (a `just test-app`,
    # a `just check-release`).
    {{UV}} python -m pytest {{TESTS}}/unit {{TESTS}}/property --cov=duna.domain --cov=duna.ingest --cov-report=term-missing --cov-fail-under={{COVERAGE_MIN}}

# **A TELJES `duna` 85%-os kuszobe** (a release-kapu) ->
# **a `just check-release` futtatja** -> **a `just check` (a
# fejlesztoi kapu) NEM** -> **a mostani allapotban az alkalmazas
# meg nincs kész -> a release-kapu meg nem teljesitheto** ->
# **a `just test-app` a `check-release` resze.** Adatbazis nelkul
# ideiglenes, migralt PostgreSQL-t indit, nem hagyja ki az integraciot.
test-app:
    {{UV}} python scripts/ci/run_integration.py {{TESTS}}/unit {{TESTS}}/property {{TESTS}}/integration --cov=duna --cov-report=term-missing --cov-fail-under={{COVERAGE_MIN}}

# a domain réteg 90%-os küszöbe  — a kiemelt modulok
# (a domain/ es az ingest/) szigorubb hatart kapnak, mint a teljes
# projekt (85%)
test-domain:
    {{UV}} python -m pytest {{TESTS}}/unit --cov=duna.domain --cov-report=term-missing --cov-fail-under=90

# az ingest réteg 90%-os küszöbe  — az AIS parser
# (a 04) a legbitebb kód -> a legmagasabb küszöb
test-ingest:
    # A partíciós és nyersüzenet-tesztekhez a runner migrált adatbázist indít, ha nincs DATABASE_URL.
    {{UV}} python scripts/ci/run_integration.py {{TESTS}}/unit {{TESTS}}/property {{TESTS}}/integration/test_partitions.py {{TESTS}}/integration/test_ingest_raw_store.py --cov=duna.ingest --cov-report=term-missing --cov-fail-under=90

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
check: lint lint-frontend typecheck test-unit test-property \
       test-domain test-ingest test-integration ddl-validate ddl-diff \
       models-check openapi-check test-api-client

# a release teljes kapuja 
check-release: check test-app test-e2e test-perf test-regression

# A BUILD

# a Docker image-ek buildje
build:
    docker build -f apps/api/Dockerfile -t duna-api:local .
    # **A web image-nek a KATALOGUS kell** (a `getStaticPaths` a build
    # idejeben hívja az API-t, ) -> **a sima `docker build`
    # elbukna** -> **a `build_web_image.py` elindít egy ideiglenes
    # PostgreSQL-t és egy API-t** -> **a `--network=host` miatt a
    # builder eléri** (Linux-only).
    {{UV}} python scripts/ci/build_web_image.py --tag duna-web:local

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
    {{UV}} python scripts/ci/build_frontend.py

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

# a staging kiadás egy paranccsal (preflight -> deploy -> ellenőrzés -> rollback)
#
# **A KANONIKUS ÚT** -> a `infra/release.sh` a build.yml zöld futását
# ellenőrzi a SHA-ra, menti a futó image tageket, deployol, majd kívülről
# is ellenőriz (site URL, katalógus, health); hiba esetén visszaállítja a
# mentett image-eket (az `infra/rollback-nas.sh`-val).
#
# `just release-staging [<sha>]` — a default a helyi HEAD.
release-staging sha="":
    bash infra/release.sh staging {{sha}}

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

# a production kiadás egy paranccsal (preflight -> deploy -> ellenőrzés -> rollback)
#
# **A GATE VÁLTOZATLAN** -> a `check-production-approval.sh` a release.sh
# preflightjában is fut (és a `deploy-nas.sh`-ban is) -> csak jóváhagyott
# (sikeres `production` deployment) SHA-ra mehet.
#
# `just release-production <sha>` — a release branch commitja.
release-production sha="":
    bash infra/release.sh production {{sha}}
