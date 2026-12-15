# Az első telepítés és ellenőrzés (útmutató)

**A cél:** a `vessel-tracker` R1 első **értékes** futtatása, majd a
lépcsőzetes kiadás (helyi → tesztkörnyezet → production).

**A helyzet (2026-11-30):** **a VPS, a titkok és a domain még nem
léteznek** → **az első ellenőrzés HELYBEN történik** → **a
tesztkörnyezet és a production a későbbi lépcsők** → **a repóban
minden megvan, ami a helyi próbához kell.**

> **A `07` – CI/CD-terv,,,  és a `09` – üzemeltetés-terv
>,,  a szerződések forrásai.** A repóban a `infra/` és a
> `apps/*/Dockerfile` a megvalósítás; **ez a dokumentum a sorrendet és a
> csapdákat mondja el.**

---

## 1. A három lépcső

| Lépcső | Mire való | Mikor | Hol |
|---|---|---|---|
| **a helyi ellenőrzés** | **a teljes lánc bizonyítása a saját gépeden** (a DB, a migráció, az API, a szerkesztő, a statikus oldal) | **most** | a fejlesztői gép |
| **a tesztkörnyezet (staging)** | a valódi VPS-en, a valódi image-ekkel, a heti mentéssel és a watchdogdal | **a VPS és a titkok után** | a VPS |
| **a production** | a jóváhagyott release (a `release/*` branchről) | **a `release-terv` 9. szerint** | a VPS |

**A sorrend kötelező:** **a helyi** → **a staging** → **a production**.
**Miért:** a helyi lánc a leggyorsabb visszajelzés, és a staging
ugyanazt a kódot futtatja más környezetben → **a staging hibái a
helyi ellenőrzésben már látszanak.**

---

## 2. Amit egyik szint sem csinál

| Nincs benne | Miért | Mi kell hozzá |
|---|---|---|
| **a domain és a TLS** | a `web` konténer a 80-as porton publikál; **a TLS-t a gazda reverse proxyje zárja le**  | a domain + a tanúsítvány + a proxy |
| **a tartalom és a fordítások** | a `német` fordítások a tartalomcsapaté  | a `just reference-translation-report` hiánylistája |
| **a hajós adat** | **a seedben nincs hajó**  | a mérési adat vagy a CSV-import |
| **a mentés próbája** | a drill biztonsági okból blokkolt | stagingre történő mentésátadás, elkülönített tárhely és production-monitoring kapcsolat |
| **a VPS lemezméretének tervezése** | a `09`  Q6: **a lemez mérete ismeretlen** → a 90 napos `position` TTL (~15–25 GB) tervezése **blokkoló** | a lemez mérete |

---

## 3. A helyi ellenőrzés (az első lépcső)

### 3.1 A két helyi út

| Út | Mire való | Kell |
|---|---|---|
| **A. Docker nélkül** (a `scripts/dev/preview.py`) | **a teljes lánc egy parancssal**: a PostgreSQL (a `pgserver`), a migráció, a mérési adat betöltése, az API, a statikus build, a kiszolgálás | a `uv`, a `pnpm` |
| **B. A compose-pal** (a `infra/compose/local.yml`) | **a konténeres út** (a staginghez hasonló) | a Docker + a compose v2 |

**Az A út ajánlott az első próbához:** **nincs Docker kell**, és a
`preview.py` **már megvan és működik**.

### 3.2 Az A út lépésről lépésre

```bash
cd ~/dev/vessel-tracker

# **A teljes lánc egy parancsban:** a pgserver -> a migracio ->
# **a meresi adat betoltes** -> az API (8000) -> a statikus build ->
# a kiszolgalas (8931).
uv run python scripts/dev/preview.py --public-url http://127.0.0.1:8000
```

**Amit ez indít:**

| A rész | Hol | Megjegyzés |
|---|---|---|
| a PostgreSQL | a `pgserver` (a `DATABASE_URL` nélkül) | **a `/tmp`-ben** → **a kilépéskor törlődik** |
| a migráció | a `db/migrations/` | **az `alembic upgrade head`** → **a `pg_cron` nélkül** (a stock PostgreSQL) → **a 3.6 korlátai** |
| a mérési adat | `/opt/data/martin/work/ais-data/*.db` | **ha nincs, a katalógus üres marad**  |
| az API | `http://127.0.0.1:8000` | a `duna.main:app` |
| a statikus build | az `apps/web/dist/` | **a `getStaticPaths` a buildben hívja az API-t** → **a katalógus a buildbe kerül** |
| a kiszolgálás | `http://127.0.0.1:8931` | a statikus fájlok |

**A `--public-url`** → **a böngésző által hívott API URL** → **a buildkor
a HTML-be kerül** → **a helyi ellenőrzéshez a `127.0.0.1:8000` kell**
(ne a `localhost`, mert a böngésző más originnek számítja → **a CORS**).

**A szerkesztői felület** (a `/szerkeszto/...`) → **a `preview.py`
szerkesztői DB-kapcsolatai nincsenek beállítva** → **a szerkesztő
503-at ad** → **a szerkesztő teszteléséhez a 3.5 pont kell.**

### 3.3 A B út (a compose-pal)

```bash
cd ~/dev/vessel-tracker

# **1. a DB** (a compose csak a postgres szolgaltatasat)
docker compose -f infra/compose/local.yml up -d postgres

# **2. a migracio** (a hoszton, a publikalt porton) -> **a
# `DATABASE_URL` a `127.0.0.1`-t hasznalja** (a `postgres` hosztnev a
# compose halozaton belul ltezik csak)
export DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/duna
just db-migrate

# **3. az API** (a kontenerben, a sajat halozatan)
docker compose -f infra/compose/local.yml up -d api

# **4. a frontend build** (a hoston) -> **a `build_frontend.py` a
# `DATABASE_URL`-t hasznalja** (a fenti env var!) -> **a katalogus a
# buildbe kerul**
just build-frontend

# **5. a web** (az nginx a kesz `dist/`-et szolgalja ki)
docker compose -f infra/compose/local.yml up -d web
```

> **A `just up` recept NEM jó erre a sorrendre:** a `db-migrate`-et
> **a compose elindítása előtt** futtatja → **a `DATABASE_URL` beállítva
> a migráció elbukik** (a DB még nem áll) → **a compose el sem indul**;
> **a `DATABASE_URL` nélkül a migráció kimarad** → **a séma nem lesz meg**
> → **az API konténer nem indul el**. A fenti kézi sorrend ezt megoldja:
> **a `db-migrate` a DB után**, a **`build-frontend` az API után** fut
> (a `build_frontend.py` a `DATABASE_URL` env varját használja → **a
> fenti export nélkül a `pgserver`-es ideiglenes adatbázist indítana**
> → **a build üres katalógust égetne be**).

### 3.4 A helyi ellenőrzőlista

```bash
# **a health**
curl -s http://127.0.0.1:8000/health | jq
# -> {"status":"ok","database":"ok"}

# **a katalogus** (a hullamhossz-ellenorzes: a `meta.total` a teljes
# katalogrend)
curl -s "http://127.0.0.1:8000/api/v1/vessels?area=duna&per_page=1" | jq '.meta'

# **a statikus oldal** (a build kimenete)
curl -s http://127.0.0.1:8931/hu/duna/hajok/ | head -30

# **a hajoadatlap** (a slug a fenti valaszbol)
curl -s "http://127.0.0.1:8000/api/v1/vessels?area=duna&per_page=1" | jq -r '.data[0].slug'
```

**Amit a böngészőben nézni kell:**

| Oldal | Mire |
|---|---|
| `http://127.0.0.1:8931/hu/duna/hajok/` | a katalógus betölt (a `meta.total` a buildben **bevágott** → **a build előtti állapotot mutatja**) |
| `.../en/duna/hajok/` | az angol oldal (a hajtípus-nevek már fordítottak, a `0031` óta) |
| `.../de/duna/hajok/` | a német oldal (a **hiányzó fordítások** a `07`  szerint a tartalomcsapaté) |
| egy hajóadatlap | **a forrás és a frissítés dátuma** (a F-NF-04) és a **mezőnkénti eredet** |
| a kereső | a `?q=` → a találat → **a nyelvváltás megtartja a keresést** |

### 3.5 A szerkesztő tesztelése (a DB-szerepekkel)

**A `preview.py` a szerkesztői DB-kapcsolatokat nem állítja be** → **a
szerkesztő 503-at ad** → **a teljes szerkesztői lánc teszteléséhez**:

```bash
# **a szerepek** (a `create-login-roles.sh` a.env URL-jeiből veszi a
# LOGIN neveket es a jelszavokat) -> **a pgserver eseten a psql
# kozvetlen** (a `PSQL_BIN`) -> **a `PGHOST` a socket konyvtar**
export PSQL_BIN="$(dirname "$(find ~/.venv -name psql -type f | head -1)")/psql"
export PGHOST=<a pgserver socket konyvtara>
export PGUSER=postgres
export PGDATABASE=postgres
export DUNA_ENV_FILE="$PWD/.env"   # **a helyi.env** (a.gitignore ban van)
COMPOSE_FILE=infra/compose/local.yml./infra/create-login-roles.sh
```

> **A helyi `.env`-ben a `DATABASE_URL` a hosztoldali URL**
> (`127.0.0.1`, a `pgserver` socketen) → **a compose-s belüli URL más**
> (`postgres:5432`) → **a két URL-t külön kell írni** → **a
> `create-login-roles.sh` a LOGIN neveket a hosztoldali URL-ből veszi**
> → **a név ugyanaz, a jelszó is** → **a szerep a compose-ban is jó**.

**A `.env` (a helyihez)** → **a `DATABASE_URL` a hosztoldali URL**
(→ `127.0.0.1`) → **a `POSTGRES_PASSWORD`** → **a `LOGIN_ENABLED=true`**
(a bejelentkező felülethez) → **a `CORS_ORIGINS`** (a web originje).

> **A HÁROM FELTETEL, AMI NELKUL A BEJELENTKEZES NEM MŰKÖDIK**
> (a `editor_login.py` induláskor ellenőrzi -> **a config hiba 503 ->
> **a szerkesztő nem érhető el**):
>
> 1. **A `LOGIN_ORIGINS` csak HTTPS lehet** → **a sima http-es helyi
>    kiszolgalas NEM elég** -> **a helyi próbához TLS kell** (a
>    self-signed tanúsítvány a böngészőben figyelmeztetést okoz ->
>    **a "folytatas" gombbal el kell fogadni**).
> 2. **A `LOGIN_LIMITER_SECRET` legalább 32 bájtos** (a `local` próbához
>    is kell, mert a limiter DB-alapú).
> 3. **A `LOGIN_TRUSTED_PROXY_CIDRS` explicit** (proxy nélkül az üres
>    karakterlánc).
>
> **A `log_error_verbosity=terse` a LOGIN szerepen** -> **a
> `create-login-roles.sh` beallitja** (a `PostgreSQL` alapertelmezettje
> `default` -> **a bejelentkezes-kapcsolat ellenorzese elutasitana** ->
> **a bejelentkezes 503 lenne**).

**A TLS a helyi próbához** (a self-signed tanúsítvány + a statikus
`dist/` TLS-es kiszolgalasa):

```bash
# **a tanusitvany** (a `127.0.0.1` a SAN-ja)
openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
  -keyout /tmp/vt-key.pem -out /tmp/vt-cert.pem \
  -subj "/CN=127.0.0.1" -addext "subjectAltName=IP:127.0.0.1"
# **a statikus szerver** (a `dist/` a 8931-en, TLS-en)
python - <<'PY'
import functools, http.server, pathlib, ssl, socketserver
dist = pathlib.Path("apps/web/dist")
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
class S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain("/tmp/vt-cert.pem", "/tmp/vt-key.pem")
srv = S(("127.0.0.1", 8931), functools.partial(H, directory=str(dist)))
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
srv.serve_forever
PY
```

> **A `SITE_URL` a buildkor** → **a `https://127.0.0.1:8931` kell** ->
> **a `canonical` es a `hreflang` is ezt mutatja**.

**Utána a szerkesztői lánc:**

```bash
# **az elso admin** (a bootstrap) -> **a TTY kell** (a getpass)
uv run python scripts/bootstrap_local_admin.py --email admin@example.org
# **a jelszocsere** a /szerkeszto/jelszocsere/ oldalon ->
# **a `password_change_required` jeloles miatt**
# **a bejelentkezes** a /szerkeszto/bejelentkezes/ oldalon
```

**A CSV-import** (a `POST /api/admin/v1/imports`) → **a szerkesztői
felületről** → **előbb az offline validátorral** (ugyanaz a
szabályrendszer):

```bash
uv run python scripts/validate_vessel_csv.py hajo.csv
```

> **A `validate_vessel_csv.py` nem ír a DB-be** (az offline
> elővalidátor) → **a DB-be a szerkesztői felület
> importál** → **a hibás sorok kimaradnak, a válasz felsorolja őket**.

### 3.6 A helyi korlátok (amiket a helyi próba NEM igazol)

| Nem igazolt itt | Miért | Hol igazolódik |
|---|---|---|
| **a Docker image-ek** | a gépen nincs Docker | **a CI `build` jobja** (a `build.yml` → a GHCR) |
| **a `pg_cron`** | a `pgserver` a stock PostgreSQL (nincs `pg_cron`) | **a staging** (a custom image) |
| **a `pg_stat_statements`** | ugyanígy | **a staging** (a custom image) |
| **a mentés és a drill** | a `pg_basebackup` a hoszton fut | **a staging**  |
| **a domain és a TLS** | nincs | **a staging/production** |
| **a többnyelvű tartalom** | a német hiányzik | **a tartalomcsapat** |

### 3.7 A NAS (a hálózati próba — a staging előtt)

**A NAS (a Synology DS920+) a hálózaton belül van** → **a Docker + a
compose v2 megvan rajta** → **a `pg_cron` + a PostGIS (a custom image)
futtatható** → **a `pg_basebackup` a hoszton fut** → **a mérési adat
(`/volume1/docker/hermes/data/martin/work/ais-data/`) megvan** →
**a valós katalógus is betölthető** → **a domain és a valódi
tanúsítvány NEM** → **a Caddy a saját CA-val (`tls internal`) oldja**
→ **a böngésző figyelmeztet a nem ismert CA miatt**.

> **A NAS-PRÓBA A STAGING ELŐTTI LÉPÉS** → **a staging a VPS-en a
> domainnel és a valódi tanúsítvánnyal**  → **a NAS
> a „helyi próba + a valós infrastruktúra" kombinációja**.

**A portok** (a NAS-on a `5432`, a `8000`, a `8080`, a `80` és a `443`
**foglalt** — a Pi-Hole, a Hermes, a Zigbee2MQTT és a Caddy) → **a
compose env-ekkel allithato**:

```bash
export POSTGRES_PORT=55432   # a DB (a hoszton, a 127.0.0.1-en)
export API_PORT=8001          # az API (a hoszton, a 127.0.0.1-en)
export WEB_PORT=8082          # a web (a hálózaton)
export PROXY_PORT=8443        # a Caddy (a hálózaton)
export VT_SITE_ADDRESS="https://192.168.0.207:8443"
export VT_SITE_HOST="192.168.0.207"   # **a hostnev (a port nélkül)**
```

> **A `VT_SITE_HOST` KÖTELEZŐ a NAS-próbához** → **a böngésző
> IP-címre nem küld SNI-t** (a RFC 6066 szerint az SNI névsor nem
> lehet IP-cím) → **a Caddy SNI nélkül nem tud tanúsítványt
> választani** → **a TLS kézfogás „internal error"-ral elbukik** →
> **a `default_sni` (a `Caddyfile`) a `VT_SITE_HOST` nevet használja a
> kliens által nem küldött SNI helyett** → **a staging a böngészőben
> megnyílik**. **A hostnévvel (`https://artemis:8443`) az SNI
> működik magától** → **ekkor a `VT_SITE_HOST` a domainrész**.
> **A `VT_SITE_HOST` és a `VT_SITE_ADDRESS` host-része együtt tartandó.**

**A `LOGIN_ORIGINS` és a `CORS_ORIGINS`** → **a `VT_SITE_ADDRESS` ugyanaz**
→ **a `.env`-ben** (`0600 root:root`).

**A sorrend**:

```bash
# 1. a repo + a runtime konyvtarak
sudo mkdir -p /opt/duna /srv/app/{data,backups/wal}
git clone https://github.com/VorosEgyes/vessel-tracker.git /opt/duna

# 2. a keppek (a GHCR private -> **a NAS-on helyben epulnek**)
cd /opt/duna
TAG=$(git rev-parse HEAD)
docker build -f infra/docker/postgres/Dockerfile -t "ghcr.io/vorosegyes/vessel-tracker-postgres:$TAG".
docker build -f apps/api/Dockerfile -t "ghcr.io/vorosegyes/vessel-tracker-api:$TAG".

# 3. a deploy (a **helyi** image-ekkel -> **a huzas-politika opt-in**)
export DUNA_PULL_POLICY=ignore-failures
sudo env IMAGE_TAG=$TAG./infra/deploy.sh staging --api-only

# 4. a meresi adat betoltese (a kontenerben, a loader a repoban van)
sudo cp /volume1/docker/hermes/data/martin/work/ais-data/ais-*.db /srv/app/data/ais-latest.db
docker compose -f infra/compose/staging.yml cp scripts/dev/load_measurement.py api:/app/scripts/dev/load_measurement.py
docker compose -f infra/compose/staging.yml cp db/ddl/schema-source.md api:/app/db/ddl/schema-source.md
docker compose -f infra/compose/staging.yml exec -e DATABASE_URL="$MIGRATION_DATABASE_URL" \
  api python scripts/dev/load_measurement.py --db /srv/app/data/ais-latest.db

# 5. a web image (a **build oldali cim** a kozvetlen API, a **public**
# a Caddy alatt) -> **a katalogus-ellenorzes a build oldali cimen**)
python3 scripts/ci/build_web_image.py \
  --tag "ghcr.io/vorosegyes/vessel-tracker-web:staging-$TAG" \
  --site-url "$VT_SITE_ADDRESS" --public-api-base-url "$VT_SITE_ADDRESS" \
  --build-api-base-url "http://127.0.0.1:$API_PORT"

# 6. a teljes deploy + a proxy
sudo env IMAGE_TAG=$TAG./infra/deploy.sh staging
docker compose -f infra/compose/nas-proxy.yml up -d
```

> **A `DUNA_PULL_POLICY=ignore-failures`** → **a registrybol a huzas
> elbukik** (a GHCR private, nincs PAT) → **a helyi image-ek megmaradnak**
> → **a produkciós úton az alapértelmezett (`always`) változatlan**.

> **A `DATA_VERSION` (a build cache és az adat):** a statikus build a
> **célkörnyezet DB-jéből** olvas (a `getStaticPaths` a build időben hívja az
> API-t) → **a Docker cache a kódon belül számít** → **a DB változását a
> cache nem látja** → **a `pnpm build` rétege cache-elt marad** → **a deploy
> a betöltő előtti HTML-t szolgálja ki** → **a `DATA_VERSION` build
> argumentum a cache-kulcs része** (a default az aktuális UTC idő) → **a
> build újrafut, ha az adat változik** → **a site a friss adatot mutatja**.

> **A WAL ARCHIVUMOT A DB ELDOBASA UTAN KELL URIKNI** → **az
> `archive_command` a `cmp`-pel ellenőrzi a másolatot** → **a stale
> szegmens eltérő tartalma miatt az archiválás elakadna**.

> **A KORLÁTOK A NAS-ON** (a valós VPS-en nincsenek):
>
> 1. **A Caddy TLS-e a Synology Dockerben NEM MŰKÖDIK** (a kézfogás
>    "tlsv1 alert internal error") → **a Caddy ROUTINGJA működik**
>    (a site, az API és a login oldal is 200) → **a szerkesztői
>    belépést a NAS-on API-szinten lehet ellenőrizni** (a `LOGIN_ORIGINS`
>    `Origin` fejléce) → **a valódi böngészős HTTPS-es belépés a
>    domains VPS-en igazolható**.
> 2. **A hoszt PostgreSQL kliensének a verziójának egyeznie kell a DB
>    image-ével** → **a NAS-on a DSM kliens régi** → **a `pg_basebackup`
>    "incompatible server version" hibával elbukik** → **a VPS-en a
>    kliens a DB image verziójával telepítendő**.

### 3.8 A production a NAS-on (a staging mellett)

**A production a NAS-on fut** (a staging mellett, ugyanazon a gépen) ->
**a GitHub-hosted runner nem éri el a privát LAN-címet** -> **a deploy
a LAN-on lévő gépről indul** (a `just deploy-production`) -> **a
jóváhagyás a GitHub environment reviewer marad** (a `production`
environment) -> **a LAN-on futó deploy ellenőrzi, hogy a deployolt
commit jóváhagyott release**.

**A KÖRNYEZETENKÉNT KÜLÖN ÁLLAPOT** (a staging és a production egy gépen):

| Állapot | Staging | Production |
|---|---|---|
| **a compose projekt** | `duna-staging` | `duna-production` |
| **a `.env`** | `/srv/app/.env` | `/srv/app/production.env` |
| **a DB portja** | `55432` | `55433` |
| **az API portja** | `8001` | `8002` |
| **a web portja** | `8082` | `8083` |
| **a proxy portja** | `9443` | `9446` |
| **a cron-fájl** | `/etc/cron.d/duna-ops` | `/etc/cron.d/duna-ops-production` |
| **a naplók** | `/var/log/duna-*.log` | `/var/log/duna-production-*.log` |
| **a proxy compose** | `infra/compose/nas-proxy.yml` | `infra/compose/nas-proxy-production.yml` |
| **a NAS env fájl** | `/opt/duna/nas-env.sh` | `/opt/duna/nas-production-env.sh` |
| **a mentés és az adat** | `/srv/app/backups`, `/srv/app/data` | `/volume1/docker/duna-production/{backups,data}` |

> **A KÜLÖN CRON-FÁJL KÖTELEZŐ:** a közös `/etc/cron.d/duna-ops` fájlban
> a production deploy felülírná a staging sorait -> **a staging napi
> betöltése a production DB-jébe menne** -> **a `deploy.sh` most
> környezetenként külön cron-fájlt telepít**.
>
> **A `BACKUP_DIR` A `/volume1`-EN:** a NAS gyökérpartíciója **7,9 GB**
> (a rendszerpartíció; a `docker` a `/volume1`-en van) -> **a
> production mentései és a WAL archivum a `/volume1`-en vannak** ->
> **a gyökérpartíció nem fogy el**.
>
> **A WEB IMAGE A NAS-ON ÉPÜL:** a registryben lévő web image a
> seedelt (1 hajós) DB-vel épül -> **a productionben nem futhat** ->
> **a `deploy.sh` a web image-et nem húzza**
> (`DUNA_WEB_IMAGE_SOURCE=local`) -> **a `production-<sha>` tag a
> NAS-on épül, a valós production API ellen**.

**A NAS-oldali env fájl** (`/opt/duna/nas-production-env.sh`) ->
**a staging `nas-env.sh` mintája** (a portok, a `DUNA_ENV_FILE`, a
`BACKUP_DIR`, a `DATA_DIR`, a `deploy()` függvény a `sudo env`-vel) ->
**a `deploy()` a `DUNA_WEB_IMAGE_SOURCE`-ot is átadja**.

**A SORREND** (a LAN-on lévő gépről):

```bash
# 1. a release branch a GitHubon (a main-bol indult) + a jóváhagyás
gh workflow run deploy-production.yml \
  -f release_branch=release/<nev> -f image_tag=<a release branch teljes SHA-ja>

# 2. a deploy (a NAS-on épül a web image, a migráció, a konténerek,
#    a cron, a smoke teszt, a proxy)
PRODUCTION_BRANCH=release/<nev> DEPLOY_SHA=<sha> just deploy-production

# 3. a napi betöltés (a CSV-ből) -> **a production DB először üres**
DUNA_ENVIRONMENT=production ... infra/load-state.sh
```

---


### 4.1 A VPS-en

| Kell | Miért | Ellenőrzés |
|---|---|---|
| **Docker + a compose v2** | a `docker compose` (nem a `docker-compose`) kell | `docker compose version` |
| **`curl` és `jq`** | a `infra/smoke.sh` mindkettőt használja | `curl --version && jq --version` |
| **`git`** | a deploy a cél-commitra checkoutol | `git --version` |
| **Python 3** | a DB-login URL-eket a szereplétrehozó dekódolja | `python3 --version` |
| **a PostgreSQL kliens** (`pg_basebackup`, `pg_dump`) | **a `infra/backup.sh` a HOSTON fut** (a host cronja) → **a hoszton kell lenniük** | `pg_basebackup --version` |
| **a DB elérhető a hoszton** | a `pg_basebackup` a hoszton csatlakozik → **a compose a `127.0.0.1:5432`-en publikalja** (nem publikus) | `nc -z 127.0.0.1 5432` |
| **root vagy `sudo`** | a crontab a `/etc/cron.d/duna-ops`-ba kerül  | `sudo -n true` |
| **a `/opt/duna`** (a repo checkoutja) | a deploy workflow ide `cd`-el | a deploy felhasználójának **írási joga kell legyen** (a `git checkout` miatt) |
| **a `/srv/app`** | a runtime: a `.env`, az adatok, a mentések  | `mkdir -p /srv/app/{data,backups}` |

**A lemez:** egy teszt-környezetben a `position` tábla kicsi (a mérési
adat nélkül nincs pozíció) → **a lemezméret itt nem blokkoló**. A
productionben az.

### 4.2 A GitHubban

| Beállítás | Hol | Mire |
|---|---|---|
| `DEPLOY_SSH_KEY` | **secret** | az SSH kulcs a VPS-hez (a privát kulcs a GitHubban, a publikus a VPS `~/.ssh/authorized_keys`-ében) |
| `STAGING_HOST` | **variable** | a VPS címe |
| `STAGING_USER` | **variable** | a deploy felhasználója |
| `SITE_URL` | **environment variable** a staging és production környezetben | a megfelelő webhely URL-je |
| `PUBLIC_API_BASE_URL` | **environment variable** a staging és production környezetben | az adott környezet nyilvános, buildkor is elérhető API-ja |
| `GHCR_USER` + `GHCR_TOKEN` | **a VPS-en a `/srv/app/.env`-ben** | a privát GHCR-képek húzása (a GitHub Packages alapból privát) |

> **A staging a LAN-on van** (a privát NAS-cím) -> **a GitHub-hosted
> runner nem éri el** -> **a CI staging deploy nem tud oda SSH-zni** ->
> **a deployt a `just deploy-staging` script végzi** (a LAN-on lévő
> gépről) -> **a CI a kihagyást figyelmeztetésként jelzi** (nem csendes
> zöld runként).

> **A deploy felhasználója írhat a `/opt/duna` checkoutba** (a `git fetch`
> a `.git/objects`-be ír) -> **a checkout tulajdonjoga a deploy useré** ->
> **egy root-féle `git fetch` után a deploy elbukik** ->
> `sudo chown -R <deploy_user> /opt/duna`.
>
> **A kulcs és a host a CI secretje/változója** -> **a kulcs nem a repóban
> van** -> **a nyilvános kulcsot a célgép `authorized_keys`-ébe kell
> tenni** -> **a privát kulcsot a GitHubba kell feltölteni**
> (`gh secret set DEPLOY_SSH_KEY --env staging`).

Mindkét URL kötelező; hiányukban a web build hibával leáll. A `main`
staging, a `release/*` és a verziótag production web image-et készít,
elkülönített tagekkel. A build az adott API aktuális tartalmát használja:
tartalomváltozás után új build és deploy kell. Az első buildhez az API-nak
és a hiteles adatoknak már rendelkezésre kell állniuk; ennek telepítési
és adatbetöltési folyamata még nem igazolt.

### 4.3 A DB-szerepek

**A migrációk a `postgres` NOLOGIN szerepeket hoznak létre** (a `02`
–) → **de a LOGIN szerepeket (a jelszavakkal) az üzemeltető
adja meg** → **ez a leggyakoribb elakadáspont.**

**A `deploy.sh` ezeket automatikusan létrehozza** (a
`infra/create-login-roles.sh`): **a `.env` URL-jeiből veszi a LOGIN
nevet és a jelszót** → **nincs külön jelszó-változó** → **a `.env` a
hiteles forrás**. A sorrend a deployen belül: **a migráció** (a
NOLOGIN szerepek) → **a LOGIN szerepek** (a `GRANT` a NOLOGIN szerepekre)
→ **az `up -d`**.

| A beállítás | A NOLOGIN szerep |
|---|---|
| `DATABASE_URL` | `public_api` (a weboldal olvasó kapcsolata) |
| `ANON_DATABASE_URL` | `anon` (a visszajelzés írása) |
| `ADMIN_DATABASE_URL` | `vt_session_reader` (a szerkesztői session) |
| `LOGIN_SESSION_DATABASE_URL` | `vt_login_session` |
| `LOGIN_LIMITER_DATABASE_URL` | `vt_login_limiter` |
| `PASSWORD_CHANGE_DATABASE_URL` | `vt_password_change` |
| `USER_ADMIN_DATABASE_URL` | `vt_user_admin` |
| `VESSEL_EDITOR_DATABASE_URL` | `vt_vessel_editor` |
| `TRANSLATION_EDITOR_DATABASE_URL` | `vt_translation_editor` |
| `VESSEL_IMPORT_DATABASE_URL` | `vt_vessel_import` |
| `FEEDBACK_READER_DATABASE_URL` | `vt_feedback_reader` |
| `FEEDBACK_REVIEW_DATABASE_URL` | `vt_feedback_review_caller` |
| `FEEDBACK_LIMITER_DATABASE_URL` | `vt_feedback_limiter` |
| `TRANSLATION_READER_DATABASE_URL` | `vt_translation_gap_reader` |

**Az `INHERIT` és a `NOINHERIT` különbsége** (a script automatikusan
dönt):

- a **`SET LOCAL ROLE`-lal lepo** URL-ek (a session, a szerkesztő, az
  import,...) → **a LOGIN szerep `NOINHERIT`** → **a `SET LOCAL
  ROLE` kulcsolja a jogot** (a `duna/db/session.py` mintája);
- **a `DATABASE_URL` (a `public_api`) és az `ANON_DATABASE_URL` (az
  `anon`) NEM `SET LOCAL ROLE`-lal lép** → **a LOGIN szerepnek
  `INHERIT` kell** → **a tagsági jogot örökli**.

### 4.4 A lépések

**0. A repo checkoutja**

```bash
sudo mkdir -p /opt/duna && sudo chown "$USER" /opt/duna
git clone https://github.com/VorosEgyes/vessel-tracker.git /opt/duna
cd /opt/duna && git fetch --quiet origin main && git checkout --quiet <sha>
```

**A deploy a `/opt/duna` alatt várja a repót** → **a checkout tiszta
legyen** (a `git checkout` elbukik, ha van helyi módosítás).

**1. A GitHub beállítások** → a 4.2 táblázata szerint.

**2. A `/srv/app` előkészítése**

```bash
sudo mkdir -p /srv/app/data /srv/app/backups
sudo install -m 600 -o root -g root /dev/null /srv/app/.env
sudo editor /srv/app/.env
```

A `/srv/app/backups/wal` könyvtárat külön elő kell készíteni úgy, hogy
a PostgreSQL image `postgres` felhasználója írni tudja. A deploy ezt
a szolgáltatás leállítása előtt ellenőrzi. Az archiválás ütköző vagy
hiányos fájlt nem ír felül: ilyen hibát az üzemeltetőnek kell kivizsgálnia.

A `.env`:

```ini
# a migracio (a postgres superuser) — ha hianyzik** (a migracio a `CREATE ROLE`-ok
# miatt superuser kell)
MIGRATION_DATABASE_URL=postgresql+asyncpg://postgres:<jelszo>@postgres:5432/duna
# az app (a szuk public_api LOGIN szerep) -> **a sablonban NEM a
# `postgres`!** -> **a `create-login-roles.sh` ezt a szerepet hozza
# letre** a URL-ből
DATABASE_URL=postgresql+asyncpg://duna_public_api:<jelszo>@postgres:5432/duna
# a postgres szolgaltatas jelszava (a compose)
POSTGRES_PASSWORD=<a postgres jelszo>
# a tobbi szerep (a 4.3 tabla)
ANON_DATABASE_URL=...
ADMIN_DATABASE_URL=...
# a hoszt oldali PostgreSQL kliens (a `infra/backup.sh` a host cronjan fut)
# **a `postgres` a compose halozaton belul ltezik** -> **a hoston a
# `127.0.0.1`** -> **a `pg_dump` nem ismeri a `+asyncpg` utagot**
BACKUP_DATABASE_URL=postgresql://postgres:<jelszo>@127.0.0.1:5432/duna
PGHOST=127.0.0.1
PGPORT=5432
PGUSER=postgres
PGPASSWORD=<a postgres jelszo>
# a GHCR a privat kepekhez
GHCR_USER=...
GHCR_TOKEN=...
```

**3. A build** (csak az elérhető, megfelelő adatokkal feltöltött staging
API és a 4.2 szerinti beállítások után):

```bash
gh workflow run build.yml --ref main
```

**A build után ellenőrizd a naplót:** a `SITE_URL` és a
`PUBLIC_API_BASE_URL` a `--build-arg` értékeként kell megjelennie, **a
katalógus nem lehet üres** (a build üres katalógussal elbukik).

**4. A deploy**

```bash
cd /opt/duna
sudo env IMAGE_TAG=<sha>./infra/deploy.sh staging
```

**A sorrend a scripten belül**:
`docker login` → `compose pull` → **a WAL-ellenőrzés** → `stop api` →
**a migráció** → **a DB LOGIN szerepek** → `up -d --wait` → **a crontab
telepítése** → **a smoke teszt**.

**A `stop api` a migráció előtt** (a `pg_cron` és a `pg_dump` miatt) →
**de ha a migráció elbukik, a `trap` visszainditja a korábbi API-
konténert** → **a site nem marad le**.

> **AZ ELSŐ TELEPÍTÉS KÖRKÖRE**: **a web image az
> élő cél-API-ra épül** → **az első telepítéskor nincs még API** → **a
> `compose pull` nem találja a web image-et** → **a bootstrap sorrend:**
>
> ```bash
> # 1. a DB és az API (a web image nélkül)
> sudo env IMAGE_TAG=<sha>./infra/deploy.sh staging --api-only
> # 2. a mérési adat betöltése (vagy a CSV-import) -> **a katalógus
> #    NEM lehet üres** -> **a build üres katalógussal elbukik**
> # 3. a CI építi a web image-et (a staging API már él és a katalógusa nem üres)
> gh workflow run build.yml --ref main
> # 4. a teljes deploy
> sudo env IMAGE_TAG=<sha>./infra/deploy.sh staging
> ```
>
> **A 2. lépés kimaradhatatlan:** a `build_web_image.py` a cél-API
> `meta.total` értékét ellenőrzi → **a 0 katalógus buildhiba** (nem
> figyelmeztetés) → **a zöld build üres oldalt adna**.

**5. Az első admin**

```bash
cd /opt/duna
# **A `VT_BOOTSTRAP_DATABASE_URL` a superuser** -> **a `DATABASE_URL`
# NEM elég** -> **a TTY KELL** (a script a `getpass`-szal kéri a
# jelszot) -> **a `docker compose exec` TTY-t allokal** (a `-T` NEM).
sudo docker compose --env-file /srv/app/.env -f infra/compose/staging.yml exec \
  api sh -c 'VT_BOOTSTRAP_DATABASE_URL="$MIGRATION_DATABASE_URL" exec python scripts/bootstrap_local_admin.py --email admin@example.org'
```

> **A bootstrap csak egyszer futhat:** ha már van emberi admin, a
> script **nem módosít semmit** és hibával kilép.

**6. Az ellenőrzés**

```bash
cd /opt/duna && sudo./infra/smoke.sh staging
sudo docker compose --env-file /srv/app/.env -f infra/compose/staging.yml ps
sudo docker compose --env-file /srv/app/.env -f infra/compose/staging.yml logs --tail=50 api
curl -s http://127.0.0.1:8000/health | jq         # {"status":"ok","database":"ok"}
```

---

## 5. A production — a jóváhagyott release után

**A `release-terv` 9. szerint** a release a `main`-ből induló
`release/*` branchről megy (csak bugfix) → **a productionre a `main`
nem megy közvetlenül.**

```bash
# **a release branch** a main-ből
git checkout -b release/1 main && git push origin release/1
# **a deploy** (a `deploy-production.yml` workflow, a manuális)
gh workflow run deploy-production.yml -f release_branch=release/1 -f image_tag=<release-branch-teljes-head-sha>
```

Az image SHA-jának a kiválasztott release branch HEAD-jével kell egyeznie.
Az automatizált fizikai visszaállítási próba jelenleg hibával leáll;
a watchdog A9 ezt jelzi. A PITR és a production `job_run`-ba jelentő
staginges próba nincs igazolva.

---

## 6. A gyakori csapdák

| A tünet | Az ok | A megoldás |
|---|---|---|
| `a POSTGRES_PASSWORD is required` | a compose a **helyettesítést a shell környezetből** olvassa, nem az `env_file`-ból | a `deploy.sh` a `/srv/app/.env`-ből betölti → **a fájl létezzen** |
| `permission denied for database` a migrációnál | a `DATABASE_URL` a szűk `public_api` | **a `MIGRATION_DATABASE_URL` a superuser** (a `deploy.sh` a `-e` kapcsolóval felülírja) |
| `role "vt_vessel_editor" does not exist` | a migráció még nem futott | **a `deploy.sh` először a migrációt futtatja** → **a LOGIN szerepek utána jönnek** |
| `permission denied to set role` | a LOGIN szerep nem tagja a NOLOGIN szerepnek | **a `create-login-roles.sh` adja a `GRANT`-ot** → **a `.env` URL-jének meg kell lennie** (különben a script kihagyja) |
| a régi kód fut az új image-ekkel | a workflow **nem checkoutolt** a cél-commitot | **a deploy workflow `git fetch` + `git checkout ${IMAGE_TAG}`** |
| a smoke teszt a `pg_cron`-nál bukik | a stock PostGIS image nincs `pg_cron`-nal | **a custom image kell** (a `infra/docker/postgres/Dockerfile`) → a GHCR-ból húzva |
| a `pg_stat_statements` nincs | az extension nincs a DB-ben | **nem hiba:** a watchdog figyelmeztet  |
| a web image a localhostot hívja | a `SITE_URL`/`PUBLIC_API_BASE_URL` nem volt beállítva a build előtt | **a build újrafuttatása** a beállítás után |
| a `pg_basebackup` nem tud csatlakozni | a `postgres` hosztnév a compose hálózatán belül létezik csak | **a `BACKUP_DATABASE_URL` a `127.0.0.1`-t használja** |
| a `pg_dump` elbukik a URL-en | a `postgresql+asyncpg://` a SQLAlchemy alakja, **a libpq nem ismeri** | **a `postgresql://` forma** |
| `a bootstrap_local_admin.py: nem található` a konténerben | a `scripts/` nem volt az image-ben | **a `Dockerfile` bemásolja** → **a `docker compose exec` (TTY-vel) futtatja** |
| **a `just up` a friss gépen elbukik** | a recept a `db-migrate`-et **a compose előtt** futtatja | **a 3.3 kézi sorrendje** |
| **`a 8000. port foglalt`** | egy másik preview/API fut | **a `--api-port 8001`** (a `preview.py` ezt világosan jelzi) |
| **a build üres katalógust éget be** | a `build_frontend.py` a `DATABASE_URL` nélkül a **saját pgserverét** indítja | **a `DATABASE_URL` legyen exportálva** a build előtt |
| `a staging kornyezet nincs beallitva -> a deploy kihagyva` | a `STAGING_HOST` vagy a `DEPLOY_SSH_KEY` hiányzik | **a GitHub beállításai** → **a deploy kihagyása nem hiba** |
| **a nyelvvalto/visszalepes a 80-as portra ugrik (az oldal nem nyithato meg)** | **a belső link perjel nelküli volt** -> **az nginx 301-et ad** -> **a default absolute redirect a `http://<host>/...` URL-t allitja be, A PORT NELKUL** -> **a Dockerben a web kontener a 80-on hallgat, a Caddy proxy viszont a 9443-on** -> **a browser a 80-as portra kerul, ahol nincs proxy** | **minden belső link záró perjeles** (a `catalog-navigation.ts` + a sablonok) **ÉS** `absolute_redirect off;` a `infra/docker/nginx/default.conf`-ban -> **a 301 relatív -> a host ÉS a port megmarad** -> **a `build.test.ts` regressziós tesztje minden belső linkre ellenőrzi a perjelt** |

---

## 7. A rollback

Az automatikus rollback és a visszaállítás még nem igazolt. Migrációt
visszavonni csak az érintett adatok, függőségek és mentés ellenőrzése,
valamint eldobható környezetben végzett próba után szabad.

---

## 8. Amit vissza kell adni

**A helyi ellenőrzés után:**

1. **A `curl /health`** → `{"status":"ok","database":"ok"}`.
2. **A katalógus API** → a `meta.total` → **a hajószám**.
3. **A statikus oldal** → a böngészőben → **a katalógus betölt**.
4. **A `--public-url` ellenőrzése** → a böngésző hálózatfülön **az API-t hívja** (nem a `localhost`-ot).
5. **A szerkesztő** (a 3.5 után) → a bejelentkezés, a jelszócsere, egy
   mezőjavítás, a CSV-import → **a naplóban az `audit_log`**.
6. **A maradék problémák** — a `preview.py` minden `FIGYELEM` sora.

**A staging után:**

1. **A smoke teszt kimenete** (minden lépés) → a `infra/smoke.sh` zöld.
2. **A `docker compose ps`** → mind a három szolgáltatás `running`.
3. **A nyilvános oldal** (a `SITE_URL`-en) → a katalógus betölt, és a
   böngésző **az API-t hívja**.
4. **A `/etc/cron.d/duna-ops`** → a **három** cron sor a helyén (a
   heti mentés, a heti visszaállítási próba, az óránkénti watchdog).
5. **A `git log -1` a `/opt/duna`-ban** → a deployelt sha.

---

*Ez a dokumentum a `07` – CI/CD-terv  kiegészítése. A terv a
szerződések forrása; ez a dokumentum a **végrehajtási sorrend**.*
