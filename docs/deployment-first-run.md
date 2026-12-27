# Az első telepítés és ellenőrzés (útmutató)

**A cél:** a `vessel-tracker` első **értékes** futtatása, majd a lépcsőzetes kiadás
(helyi → NAS staging → NAS production).

**A jelenlegi helyzet:** a staging és a production **ugyanazon a NAS-on**
(Synology DS920+) fut, két külön compose-projektben. A GitHub-hosted runner nem
éri el a privát LAN-címet, ezért **a deployt a LAN-on lévő gépről kell indítani**
(`just release-staging`, `just release-production <sha>`; a `just deploy-staging` /
`just deploy-production` a `deploy-nas.sh` közvetlen hívása); a `production` GitHub
environment jóváhagyása ettől függetlenül megmarad.

> **A szerződések forrásai:** az `infra/` és az `apps/*/Dockerfile` a
> megvalósítás; **ez a dokumentum a sorrendet és a csapdákat mondja el.** A
> kiadás feltételei a [release-terv](release-terv.md)-ben, a nyitott hibák a
> [fejlesztési irányok](fejlesztesi-iranyok.md)-ban vannak.

---

## 1. A három lépcső

| Lépcső | Mire való | Hol |
|---|---|---|
| **a helyi ellenőrzés** | **a teljes lánc bizonyítása a saját gépeden** (a DB, a migráció, az API, a szerkesztő, a statikus oldal) | a fejlesztői gép |
| **a tesztkörnyezet (staging)** | a valódi image-ekkel, a heti mentéssel, a napi betöltéssel és a watchdogdal | a NAS (`duna-staging` projekt) |
| **a production** | a jóváhagyott release (a `release/*` branchről) | a NAS (`duna-production` projekt) |

**A sorrend kötelező:** **a helyi** → **a staging** → **a production**.
**Miért:** a helyi lánc a leggyorsabb visszajelzés, és a staging ugyanazt a kódot
futtatja más környezetben → **a staging hibái a helyi ellenőrzésben már látszanak.**

---

## 2. Amit egyik szint sem csinál

| Nincs benne | Miért | Mi kell hozzá |
|---|---|---|
| **a domain és a valódi tanúsítvány** | a NAS-on nincs domain: a Caddy a **saját CA-jával** (`tls internal`) oldja meg → a böngésző figyelmeztet | a domain + a tanúsítvány (az üzemeltető adja) |
| **a tartalom és a fordítások** | a német fordítások a tartalomcsapaté | a `just reference-translation-report` hiánylistája |
| **a hajós adat** | **a seedben nincs hajó** | a mérési adat betöltése vagy a CSV-import |
| **a távoli (telephelyi) mentésmásolat és a titkosítás** | a mentés a NAS külön USB kötetére másol (`DUNA_OFFSITE_DIR`), a távoli másolat és a titkosítás nem | az üzemeltető döntése (külső cél, kulcskezelés) |
| **a lemeztervezés** | a nyers AIS-archívum (`ais_message_raw`, 14 nap) és a heti mentések együtt terhelik a lemezt | a lemez mérete és a takarítási szabály |

---

## 3. A helyi ellenőrzés (az első lépcső)

### 3.1 A két helyi út

| Út | Mire való | Kell |
|---|---|---|
| **A. Docker nélkül** (a `scripts/dev/preview.py`) | **a teljes lánc egy paranccsal**: a PostgreSQL (a `pgserver`), a migráció, a mérési adat betöltése, az API, a statikus build, a kiszolgálás | a `uv`, a `pnpm` |
| **B. A compose-pal** (a `infra/compose/local.yml`) | **a konténeres út** (a staginghez hasonló) | a Docker + a compose v2 |

**Az A út ajánlott az első próbához:** **nincs Docker kell**, és a `preview.py`
már megvan és működik.

### 3.2 Az A út lépésről lépésre

```bash
cd ~/dev/vessel-tracker

# A teljes lánc egy parancsban: a pgserver -> a migráció ->
# a mérési adat betöltés -> az API (8000) -> a statikus build ->
# a kiszolgálás (8931).
uv run python scripts/dev/preview.py --public-url http://127.0.0.1:8000
```

**Amit ez indít:**

| A rész | Hol | Megjegyzés |
|---|---|---|
| a PostgreSQL | a `pgserver` (a `DATABASE_URL` nélkül) | **a `/tmp`-ben** → **a kilépéskor törlődik** |
| a migráció | a `db/migrations/` | **az `alembic upgrade head`** → **a `pg_cron` nélkül** (a stock PostgreSQL) → **a 3.6 korlátai** |
| a mérési adat | `/opt/data/martin/work/ais-data/*.db` | **ha nincs, a katalógus üres marad** |
| az API | `http://127.0.0.1:8000` | a `duna.main:app` |
| a statikus build | az `apps/web/dist/` | **a `getStaticPaths` a buildben hívja az API-t** → **a katalógus a buildbe kerül** |
| a kiszolgálás | `http://127.0.0.1:8931` | a statikus fájlok |

**A `--public-url`** → **a böngésző által hívott API URL** → **a buildkor a
HTML-be kerül** → **a helyi ellenőrzéshez a `127.0.0.1:8000` kell** (ne a
`localhost`, mert a böngésző más originnek számítja → **a CORS**).

**A szerkesztői felület** (a `/szerkeszto/...`) → **a `preview.py` szerkesztői
DB-kapcsolatai nincsenek beállítva** → **a szerkesztő 503-at ad** → **a szerkesztő
teszteléséhez a 3.5 pont kell.**

### 3.3 A B út (a compose-pal)

```bash
cd ~/dev/vessel-tracker

# 1. a DB (a compose csak a postgres szolgáltatását)
docker compose -f infra/compose/local.yml up -d postgres

# 2. a migráció (a hoszton, a publikált porton) -> a `DATABASE_URL`
#    a `127.0.0.1`-t használja (a `postgres` hosztnév a compose hálózatán
#    belül létezik csak)
export DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/duna
just db-migrate

# 3. az API (a konténerben, a saját hálózatán)
docker compose -f infra/compose/local.yml up -d api

# 4. a frontend build (a hoszton) -> a `build_frontend.py` a
#    `DATABASE_URL`-t használja (a fenti env var) -> a katalógus a buildbe kerül
just build-frontend

# 5. a web (az nginx a kész `dist/`-et szolgálja ki)
docker compose -f infra/compose/local.yml up -d web
```

> **A `just up` recept NEM jó erre a sorrendre:** a `db-migrate`-et **a compose
> elindítása előtt** futtatja → **a `DATABASE_URL` beállítva a migráció
> elbukik** (a DB még nem áll) → **a compose el sem indul**; **a `DATABASE_URL`
> nélkül a migráció kimarad** → **a séma nem lesz meg** → **az API konténer nem
> indul el**. A fenti kézi sorrend ezt megoldja: **a `db-migrate` a DB után**, a
> **`build-frontend` az API után** fut (a `build_frontend.py` a `DATABASE_URL`
> env varját használja → **a fenti export nélkül a `pgserver`-es ideiglenes
> adatbázist indítaná** → **a build üres katalógust égetne be**).

### 3.4 A helyi ellenőrzőlista

```bash
# a health
curl -s http://127.0.0.1:8000/health | jq
# -> {"status":"ok","database":"ok"}

# a katalógus (a hullámhossz-ellenőrzés: a `meta.total` a teljes katalógrend)
curl -s "http://127.0.0.1:8000/api/v1/vessels?area=duna&per_page=1" | jq '.meta'

# a statikus oldal (a build kimenete)
curl -s http://127.0.0.1:8931/hu/duna/hajok/ | head -30

# a hajóadatlap (a slug a fenti válaszból)
curl -s "http://127.0.0.1:8000/api/v1/vessels?area=duna&per_page=1" | jq -r '.data[0].slug'
```

**Amit a böngészőben nézni kell:**

| Oldal | Mire |
|---|---|
| `http://127.0.0.1:8931/hu/duna/hajok/` | a katalógus betölt (a `meta.total` a buildben **bevágott** → **a build előtti állapotot mutatja**) |
| `.../en/duna/hajok/` | az angol oldal (a hajtípus-nevek már fordítottak) |
| `.../de/duna/hajok/` | a német oldal (a **hiányzó fordítások** a tartalomcsapaté) |
| egy hajóadatlap | **a forrás és a frissítés dátuma** és a **mezőnkénti eredet** |
| a kereső | a `?q=` → a találat → **a nyelvváltás megtartja a keresést** |

### 3.5 A szerkesztő tesztelése (a DB-szerepekkel)

**A `preview.py` a szerkesztői DB-kapcsolatokat nem állítja be** → **a szerkesztő
503-at ad** → **a teljes szerkesztői lánc teszteléséhez**:

```bash
# a szerepek (a `create-login-roles.sh` a .env URL-jeiből veszi a LOGIN
# neveket és a jelszavakat) -> a pgserver esetén a psql közvetlen
# (a `PSQL_BIN`) -> a `PGHOST` a socket könyvtár
export PSQL_BIN="$(dirname "$(find ~/.venv -name psql -type f | head -1)")/psql"
export PGHOST=<a pgserver socket könyvtára>
export PGUSER=postgres
export PGDATABASE=postgres
export DUNA_ENV_FILE="$PWD/.env"   # a helyi .env (a .gitignore-ban van)
COMPOSE_FILE=infra/compose/local.yml ./infra/create-login-roles.sh
```

> **A helyi `.env`-ben a `DATABASE_URL` a hosztoldali URL** (`127.0.0.1`, a
> pgserver socketen) → **a compose-s belüli URL más** (`postgres:5432`) → **a két
> URL-t külön kell írni** → **a `create-login-roles.sh` a LOGIN neveket a
> hosztoldali URL-ből veszi** → **a név ugyanaz, a jelszó is** → **a szerep a
> compose-ban is jó**.

**A `.env` (a helyihez)** → **a `DATABASE_URL` a hosztoldali URL** (→ `127.0.0.1`)
→ **a `POSTGRES_PASSWORD`** → **a `LOGIN_ENABLED=true`** (a bejelentkező
felülethez) → **a `CORS_ORIGINS`** (a web originje).

> **A HÁROM FELTÉTEL, AMI NÉLKÜL A BEJELENTKEZÉS NEM MŰKÖDIK** (a
> `editor_login.py` induláskor ellenőrzi → **a config hiba 503** → **a szerkesztő
> nem érhető el**):
>
> 1. **A `LOGIN_ORIGINS` csak HTTPS lehet** → **a sima http-s helyi kiszolgálás
>    NEM elég** → **a helyi próbához TLS kell** (a self-signed tanúsítvány a
>    böngészőben figyelmeztetést okoz → **a „folytatás" gombbal el kell fogadni**).
> 2. **A `LOGIN_LIMITER_SECRET` legalább 32 bájtos** (a `local` próbához is kell,
>    mert a limiter DB-alapú).
> 3. **A `LOGIN_TRUSTED_PROXY_CIDRS` explicit** (proxy nélkül az üres
>    karakterlánc).
>
> **A `log_error_verbosity=terse` a LOGIN szerepen** → **a
> `create-login-roles.sh` beállítja** (a PostgreSQL alapértelmezettje `default` →
> **a bejelentkezés-kapcsolat ellenőrzése elutasítana** → **a bejelentkezés 503
> lenne**).

**A TLS a helyi próbához** (a self-signed tanúsítvány + a statikus `dist/`
TLS-es kiszolgálása):

```bash
# a tanúsítvány (a `127.0.0.1` a SAN-ja)
openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
  -keyout /tmp/vt-key.pem -out /tmp/vt-cert.pem \
  -subj "/CN=127.0.0.1" -addext "subjectAltName=IP:127.0.0.1"
# a statikus szerver (a `dist/` a 8931-en, TLS-en)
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
srv.serve_forever()
PY
```

> **A `SITE_URL` a buildkor** → **a `https://127.0.0.1:8931` kell** → **a
> `canonical` és a `hreflang` is ezt mutatja**.

**Utána a szerkesztői lánc:**

```bash
# az első admin (a bootstrap) -> a TTY kell (a getpass)
uv run python scripts/bootstrap_local_admin.py --email admin@example.org
# a jelszócsere a /szerkeszto/jelszocsere/ oldalon ->
# a `password_change_required` jelölés miatt
# a bejelentkezés a /szerkeszto/bejelentkezes/ oldalon
```

**A CSV-import** (a `POST /api/admin/v1/imports`) → **a szerkesztői felületről** →
**előbb az offline validátorral** (ugyanaz a szabályrendszer):

```bash
uv run python scripts/validate_vessel_csv.py hajo.csv
```

> **A `validate_vessel_csv.py` nem ír a DB-be** (az offline elővalidátor) → **a
> DB-be a szerkesztői felület importál** → **a hibás sorok kimaradnak, a válasz
> felsorolja őket**.

### 3.6 A helyi korlátok (amiket a helyi próba NEM igazol)

| Nem igazolt itt | Miért | Hol igazolódik |
|---|---|---|
| **a Docker image-ek** | a gépen nincs Docker | **a CI `build` jobja** (a `build.yml` → a GHCR) |
| **a `pg_cron`** | a `pgserver` a stock PostgreSQL (nincs `pg_cron`) | **a staging** (a custom image) |
| **a `pg_stat_statements`** | ugyanígy | **a staging** (a custom image) |
| **a mentés és a drill** | a `pg_basebackup` a konténerben fut | **a staging** |
| **a domain és a valódi TLS** | nincs | **a production** |
| **a többnyelvű tartalom** | a német hiányzik | **a tartalomcsapat** |

---

## 4. A NAS – a staging

**A NAS (a Synology DS920+) a hálózaton belül van** → **a Docker + a compose v2
megvan rajta** → **a `pg_cron` + a PostGIS (a custom image) futtatható** → **a
mérési adat (`/volume1/docker/hermes/data/martin/work/ais-data/`) megvan** → **a
valós katalógus is betölthető** → **a domain és a valódi tanúsítvány NEM** → **a
Caddy a saját CA-val (`tls internal`) oldja** → **a böngésző figyelmeztet a nem
ismert CA miatt**.

### 4.1 Az előfeltételek a NAS-on

| Kell | Miért | Ellenőrzés |
|---|---|---|
| **Docker + a compose v2** | a `docker compose` (nem a `docker-compose`) kell | `docker compose version` |
| **`curl` és `jq`** | a `infra/smoke.sh` mindkettőt használja | `curl --version && jq --version` |
| **`git`** | a deploy a cél-commitra checkoutol | `git --version` |
| **Python 3** | a DB-login URL-eket a szereplétrehozó dekódolja | `python3 --version` |
| **root vagy `sudo`** | a crontab a `/etc/cron.d/duna-ops`-ba kerül | `sudo -n true` |
| **a `/opt/duna`** (a repó checkoutja) | a deploy ide `cd`-el | a deploy felhasználójának **írási joga kell legyen** (a `git checkout` miatt) |
| **a `/srv/app`** | a runtime: a `.env` | `mkdir -p /srv/app` |
| **a `/volume1/docker/duna-staging/{data,backups}`** | a staging adat és mentés (a NAS rendszerkötete 7,9 GB) | `mkdir -p /volume1/docker/duna-staging/{data,backups}` |

> **A hoszt PostgreSQL kliensére nincs szükség:** a `infra/backup.sh` a
> `pg_basebackup`-et és a `pg_dump`-ot **a DB image saját kliensével, a
> konténerben** futtatja (a NAS DSM kliensével a `pg_basebackup` „incompatible
> server version" hibával elbukott).

### 4.2 A portok és a környezeti változók

A NAS-on a `5432`, a `8000`, a `8080`, a `80` és a `443` **foglalt** (a Pi-Hole,
a Hermes, a Zigbee2MQTT és a Caddy) → **a compose env-ekkel állítható**:

```bash
export POSTGRES_PORT=55432   # a DB (a hoszton, a 127.0.0.1-en)
export API_PORT=8001          # az API (a hoszton, a 127.0.0.1-en)
export WEB_PORT=8082          # a web (a hálózaton)
export PROXY_PORT=9443        # a Caddy (a hálózaton)
export VT_SITE_ADDRESS="https://192.168.0.207:9443"
export VT_SITE_HOST="192.168.0.207"   # a hostnév (a port nélkül)
```

> **A `VT_SITE_HOST` KÖTELEZŐ a NAS-próbához** → **a böngésző IP-címre nem küld
> SNI-t** (az RFC 6066 szerint az SNI névsor nem lehet IP-cím) → **a Caddy SNI
> nélkül nem tud tanúsítványt választani** → **a TLS kézfogás „internal
> error"-ral elbukik** → **a `default_sni` (a `Caddyfile`) a `VT_SITE_HOST` nevet
> használja a kliens által nem küldött SNI helyett** → **a staging a böngészőben
> megnyílik**. **A `VT_SITE_HOST` és a `VT_SITE_ADDRESS` host-része együtt
> tartandó.**

**A `LOGIN_ORIGINS` és a `CORS_ORIGINS`** → **a `VT_SITE_ADDRESS` ugyanaz** → **a
`.env`-ben** (`0600 root:root`).

### 4.3 A DB-szerepek

**A migrációk a `postgres` NOLOGIN szerepeket hoznak létre** → **de a LOGIN
szerepeket (a jelszavakkal) az üzemeltető adja meg** → **ez a leggyakoribb
elakadáspont.**

**A `deploy.sh` ezeket automatikusan létrehozza** (a `infra/create-login-roles.sh`):
**a `.env` URL-jeiből veszi a LOGIN nevet és a jelszót** → **nincs külön
jelszó-változó** → **a `.env` a hiteles forrás**. A sorrend a deployen belül: **a
migráció** (a NOLOGIN szerepek) → **a LOGIN szerepek** (a `GRANT` a NOLOGIN
szerepekre) → **az `up -d`**.

| A beállítás | A NOLOGIN szerep | Az öröklés |
|---|---|---|
| `DATABASE_URL` | `public_api` | `INHERIT` |
| `ANON_DATABASE_URL` | `anon` | `INHERIT` |
| `ADMIN_DATABASE_URL` | `vt_session_reader` | `NOINHERIT` |
| `LOGIN_SESSION_DATABASE_URL` | `vt_login_session` | `NOINHERIT` |
| `LOGIN_LIMITER_DATABASE_URL` | `vt_login_limiter` | `NOINHERIT` |
| `PASSWORD_CHANGE_DATABASE_URL` | `vt_password_change` | `NOINHERIT` |
| `USER_ADMIN_DATABASE_URL` | `vt_user_admin` | `NOINHERIT` |
| `VESSEL_EDITOR_DATABASE_URL` | `vt_vessel_editor` | `NOINHERIT` |
| `TRANSLATION_EDITOR_DATABASE_URL` | `vt_translation_editor` | `NOINHERIT` |
| `OPERATOR_EDITOR_DATABASE_URL` | `vt_operator_editor` | `NOINHERIT` |
| `VESSEL_IMPORT_DATABASE_URL` | `vt_vessel_import` | `NOINHERIT` |
| `FEEDBACK_READER_DATABASE_URL` | `vt_feedback_reader` | `NOINHERIT` |
| `FEEDBACK_REVIEW_DATABASE_URL` | `vt_feedback_review_caller` | `NOINHERIT` |
| `FEEDBACK_LIMITER_DATABASE_URL` | `vt_feedback_limiter` | `NOINHERIT` |
| `TRANSLATION_READER_DATABASE_URL` | `vt_translation_gap_reader` | `NOINHERIT` |
| `WATCHDOG_DATABASE_URL` | `vt_watchdog_reader` | `INHERIT` |

**Az `INHERIT` és a `NOINHERIT` különbsége** (a script automatikusan dönt):

- a **`SET LOCAL ROLE`-lal lépő** URL-ek (a session, a szerkesztő, az import, …)
  → **a LOGIN szerep `NOINHERIT`** → **a `SET LOCAL ROLE` kulcsolja a jogot** (a
  `duna/db/session.py` mintája);
- **a `DATABASE_URL` (a `public_api`), az `ANON_DATABASE_URL` (az `anon`) és a
  `WATCHDOG_DATABASE_URL` (a watchdog közvetlenül a LOGIN szereppel kapcsolódik)
  NEM `SET LOCAL ROLE`-lal lép** → **a LOGIN szerepnek `INHERIT` kell** → **a
  tagsági jogot örökli**.

A script a `GRANT ... WITH INHERIT TRUE/FALSE`-szal a **tagság szintjén** is
beállítja az öröklést (`pg_auth_members.inherit_option`, PostgreSQL 16+): a puszta
`GRANT` a tagságot a LOGIN szerep akkori `rolinherit` értékébe rögzíti, így egy
későbbi `ALTER ROLE ... INHERIT` a meglévő tagságot nem írja át (ez okozott
`permission denied for table job_run` hibát a watchdognál a NAS-on).

### 4.4 A `.env`

```ini
# a migráció (a postgres superuser) — a migráció a `CREATE ROLE`-ok miatt
# superuser kell
MIGRATION_DATABASE_URL=postgresql+asyncpg://postgres:<jelszo>@postgres:5432/duna
# az app (a szűk public_api LOGIN szerep) -> a sablonban NEM a `postgres`!
# -> a `create-login-roles.sh` ezt a szerepet hozza létre a URL-ből
DATABASE_URL=postgresql+asyncpg://duna_public_api:<jelszo>@postgres:5432/duna
# a postgres szolgáltatás jelszava (a compose)
POSTGRES_PASSWORD=<a postgres jelszo>
# a többi szerep (a 4.3 tábla)
ANON_DATABASE_URL=...
ADMIN_DATABASE_URL=...
# a GHCR a privát képekhez
GHCR_USER=...
GHCR_TOKEN=...
# a watchdog külön, csak-olvasó kapcsolata (a 6. pont) — a LOGIN szerep a
# `vt_watchdog_reader` tagja; a `MIGRATION_DATABASE_URL` és a
# `POSTGRES_PASSWORD` nem kerül az API konténerbe
WATCHDOG_DATABASE_URL=postgresql+asyncpg://duna_watchdog:<jelszo>@postgres:5432/duna
# a vevő-heartbeat A3 határa (a bud01 last_seen_at-jét a load_state írja;
# 30 óra: a napi betöltéshez képest egy kimaradt napot is jelez)
STALE_RECEIVER_INTERVAL=30 hours
```

**Az API konténer külön app-env fájlt olvas.** A `deploy.sh` a `DUNA_APP_ENV_FILE`
fájlba (`/srv/app/app-staging.env`, illetve `/srv/app/app-production.env`, 0600)
a `.env`-ből csak az app-szintű változók allowlistjét írja (a `Settings` mezői és
a watchdog változói); a `MIGRATION_DATABASE_URL`, a `POSTGRES_PASSWORD`, a
`BACKUP_DATABASE_URL` és a `GHCR_TOKEN` kimarad. A fájlt a deploy generálja,
kézzel nem kell karbantartani.

A `/volume1/docker/duna-staging/backups/wal` könyvtárat (a konténerben
`/srv/app/backups/wal`) külön elő kell készíteni úgy, hogy a PostgreSQL image
`postgres` felhasználója írni tudja. A deploy ezt a szolgáltatás leállítása előtt
ellenőrzi. Az archiválás ütköző vagy hiányos fájlt nem ír felül: ilyen hibát az
üzemeltetőnek kell kivizsgálnia.

**A publikus feedback-korlátozó** (a `docs/fejlesztesi-iranyok.md` 8. pontja) a
staging és a production compose-ban a `shared` módra van kényszerítve (az `api`
`environment:` bejegyzése felülírja az `env_file` értékét); a `.env`-ben a
következők kellenek: `FEEDBACK_LIMITER_MODE=shared`, legalább 32 bájtos
`FEEDBACK_LIMITER_SECRET`, és a `FEEDBACK_LIMITER_TRUSTED_PROXY_CIDRS` a
fordított proxy (Caddy) címét tartalmazza — ugyanaz az érték, mint a
`LOGIN_TRUSTED_PROXY_CIDRS` (a NAS-on a staging `192.168.128.5/32`, a production
`192.168.144.5/32`). Üres lista mellett a limiter a Caddy konténer IP-jét látja,
és minden látogató ugyanabba a vödörbe kerül (a hatodik kérésnél mindenki 429-et
kap). Ha a limiter beállításai hiányosak, az app az `invalid` módban marad és a
feedback 503-at ad (fail closed).

### 4.5 A lépések

**0. A repó checkoutja**

```bash
sudo mkdir -p /opt/duna && sudo chown "$USER" /opt/duna
git clone https://github.com/VorosEgyes/vessel-tracker.git /opt/duna
```

**A deploy a `/opt/duna` alatt várja a repót.** A `deploy-nas.sh` a
`git fetch origin <branch>` + `git checkout -- .` + `git checkout --force <SHA>`
sorozatot futtatja a NAS-on, majd a `deploy.sh`-t. A NAS-on lévő untracked
segédscriptek (`phase*.sh`, `nas-env.sh`, `build-images.sh`) nem részei a
repónak; a `git checkout`/`reset` nem törli őket, de a `git status` mutatja őket.
A `nas-env.sh` és a `nas-production-env.sh` sablonja a repóban van
(`infra/nas/nas-env.sh`, `infra/nas/nas-production-env.sh`, titkok nélkül).

**1. A `/srv/app` és a `/volume1` előkészítése**

```bash
sudo mkdir -p /srv/app /volume1/docker/duna-staging/{data,backups}
sudo install -m 600 -o root -g root /dev/null /srv/app/.env
sudo editor /srv/app/.env
```

**2. A build** (a `postgres` és az `api` image a CI-ben; a `web` image a NAS-on épül
a deploy részeként):

```bash
gh workflow run build.yml --ref main
```

**A build után ellenőrizd a naplót:** a `build.yml` a `postgres` és az `api` SHA
tagjét buildeli, `web` job nélkül; a `deploy-staging.sh` a NAS-on futtatja a
`scripts/ci/build_web_image.py`-t, ami a `SITE_URL` és a `PUBLIC_API_BASE_URL` értékét
kapja build-argként, és **a katalógus nem lehet üres** (a build üres katalógussal
elbukik).

**3. A deploy**

```bash
just release-staging
# vagy egy régebbi commitra:
just release-staging <sha>
```

A `just release-staging` (`infra/release.sh`) a kanonikus út: preflight (a SHA a
`main`-en, a `build.yml` zöld a SHA-ra), a futó tag mentése, a deploy, külső
ellenőrzés (site URL, katalógus `meta.total`, health), hiba esetén rollback. A
`just deploy-staging` (a `deploy-nas.sh` közvetlen hívása) megmarad alacsonyabb
szintű útként.

**A sorrend a `deploy.sh` scripten belül**:
`docker login` → `compose pull` → **a WAL-ellenőrzés** → `stop api` → **a
migráció** → **a DB LOGIN szerepek** → `up -d --wait` → **a crontab telepítése**
→ **a smoke teszt**.

**A `stop api` a migráció előtt** (a `pg_cron` és a `pg_dump` miatt).

> **AZ ELSŐ TELEPÍTÉS KÖRKÖRE**: **a web image az élő cél-API-ra épül** → **az
> első telepítéskor nincs még API** → **a `compose pull` nem találja a web
> image-et** → **a bootstrap sorrend:**
>
> ```bash
> # 1. a DB és az API (a web image nélkül)
> sudo env IMAGE_TAG=<sha> ./infra/deploy.sh staging --api-only
> # 2. a mérési adat betöltése (vagy a CSV-import) -> a katalógus NEM lehet üres
> # 3. a web image buildje a NAS-on (a staging API már él és a katalógusa nem üres),
> #    majd a teljes deploy
> DEPLOY_SHA=<sha> bash infra/deploy-staging.sh
> ```
>
> **A 2. lépés kimaradhatatlan:** a `build_web_image.py` a cél-API `meta.total`
> értékét ellenőrzi → **a 0 katalógus buildhiba** (nem figyelmeztetés) → **a zöld
> build üres oldalt adna**.

**4. A proxy**

```bash
docker compose -f infra/compose/nas-proxy.yml up -d
```

A proxy compose a `duna-staging` projekthez csatlakozik (a `name:` ugyanaz), így
a `web` és az `api` service-nevek a közös hálózaton elérhetők. A Caddy a
`/api/*` útvonalat az API-hoz, minden mást a statikus web image-hez irányít.

> **A `DATA_VERSION` (a build cache és az adat):** a statikus build a
> **célkörnyezet DB-jéből** olvas (a `getStaticPaths` a build időben hívja az
> API-t) → **a Docker cache a kódon belül számít** → **a DB változását a cache
> nem látja** → **a `pnpm build` rétege cache-elt marad** → **a deploy a betöltő
> előtti HTML-t szolgálja ki** → **a `DATA_VERSION` build argumentum a cache-kulcs
> része** (a default az aktuális UTC idő) → **a build újrafut, ha az adat
> változik** → **a site a friss adatot mutatja**.

> **A WAL ARCHÍVUMOT A DB ELDOBÁSA UTÁN KELL ÜRÍTENI** → **az `archive_command` a
> `cmp`-pel ellenőrzi a másolatot** → **a stale szegmens eltérő tartalma miatt az
> archiválás elakadna**.

### 4.6 Az első admin

```bash
cd /opt/duna
# A `VT_BOOTSTRAP_DATABASE_URL` a superuser -> a `DATABASE_URL` NEM elég
# -> a TTY KELL (a script a `getpass`-szal kéri a jelszót)
# -> a `docker compose exec` TTY-t allokál (a `-T` NEM).
sudo docker compose --env-file /srv/app/.env -f infra/compose/staging.yml exec \
  api sh -c 'VT_BOOTSTRAP_DATABASE_URL="$MIGRATION_DATABASE_URL" exec python scripts/bootstrap_local_admin.py --email admin@example.org'
```

> **A bootstrap csak egyszer futhat:** ha már van emberi admin, a script **nem
> módosít semmit** és hibával kilép.

### 4.7 Az ellenőrzés

```bash
cd /opt/duna && sudo ./infra/smoke.sh staging
sudo docker compose --env-file /srv/app/.env -f infra/compose/staging.yml ps
sudo docker compose --env-file /srv/app/.env -f infra/compose/staging.yml logs --tail=50 api
curl -s http://127.0.0.1:8001/health | jq         # {"status":"ok","database":"ok"}
```

**A cron** (`/etc/cron.d/duna-ops`, a `deploy.sh` telepíti):

| Mikor | Mi |
|---|---|
| vasárnap 03:17 | `infra/backup.sh` → `/var/log/duna-backup.log` |
| vasárnap 04:47 | `infra/restore-drill.sh` → `/var/log/duna-restore-drill.log` |
| naponta 05:17 | `infra/load-state.sh` → `/var/log/duna-load-state.log` |
| óránként :23 | `infra/watchdog/watchdog.sh` → `/var/log/duna-watchdog.log` |

A cron-feladatok megosztott `flock -s` zárat tartanak a `/tmp/duna-deploy.lock` fájlon,
a deploy (`flock -x`) alatt nem futnak. A `deploy.sh`
a közös `/etc/cron.d/duna-prune` fájlt is telepíti (vasárnap 06:07:
`infra/prune-images.sh --apply` → `/var/log/duna-prune.log`); a staging auto-deploy a
NAS-on kézzel telepített `/etc/cron.d/duna-auto`-ból fut (öt percenként,
`infra/auto-deploy-staging.sh` → `/volume1/docker/duna-staging/auto-deploy.log`).

---

## 5. A production a NAS-on

**A production a NAS-on fut** (a staging mellett, ugyanazon a gépen) → **a
GitHub-hosted runner nem éri el a privát LAN-címet** → **a deploy a LAN-on lévő
gépről indul** (a `just deploy-production`) → **a jóváhagyás a GitHub environment
reviewer marad** (a `production` environment) → **a LAN-on futó deploy ellenőrzi,
hogy a deployolt commit jóváhagyott release**.

### 5.1 A környezetenként külön állapot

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
| **a mentés és az adat** | `/volume1/docker/duna-staging/{backups,data}` | `/volume1/docker/duna-production/{backups,data}` |

> **A KÜLÖN CRON-FÁJL KÖTELEZŐ:** a közös `/etc/cron.d/duna-ops` fájlban a
> production deploy felülírná a staging sorait → **a staging napi betöltése a
> production DB-jébe menne** → **a `deploy.sh` környezetenként külön cron-fájlt
> telepít**.
>
> **A `BACKUP_DIR` A `/volume1`-EN:** a NAS gyökérpartíciója **7,9 GB** (a
> rendszerpartíció; a `docker` a `/volume1`-en van) → **a production mentései és
> a WAL archívum a `/volume1`-en vannak** → **a gyökérpartíció nem fogy el**.
>
> **A WEB IMAGE A NAS-ON ÉPÜL:** a registryben lévő web image a seedelt (1 hajós)
> DB-vel épül → **a productionben nem futhat** → **a `deploy.sh` a web image-et
> nem húzza** (`DUNA_WEB_IMAGE_SOURCE=local`) → **a `production-<sha>` tag a
> NAS-on épül, a valós production API ellen**.

### 5.2 A release és a jóváhagyás

```bash
# 1. a release branch a GitHubon (a main-ből indult)
git checkout -b release/<nev> main && git push origin release/<nev>

# 2. a jóváhagyás a GitHub `production` environmentben (a release branch HEAD SHA-jához)
gh workflow run deploy-production.yml \
  -f release_branch=release/<nev> -f image_tag=<a release branch teljes SHA-ja>
```

Az image SHA-jának a kiválasztott release branch HEAD-jével kell egyeznie. A
`infra/check-production-approval.sh` ellenőrzi a jóváhagyást — **a jelenlegi
implementáció nem a deploy jóváhagyását igazolja** (lásd a 9. fejezetet).

### 5.3 A deploy

```bash
just release-production <sha>
```

A `release.sh` elvégzi a preflightot (a SHA a `release/*` ágon van, a `build.yml`
zöld, a `check-production-approval.sh` jóváhagyás), menti a futó taget, deployol a
NAS-ra (`deploy-nas.sh` → `deploy-production.sh`), majd külső ellenőrzést végez;
hiba esetén az `infra/rollback-nas.sh` visszaállítja az előző image-eket. A
`just deploy-production` (a `deploy-nas.sh` közvetlen hívása,
`PRODUCTION_BRANCH=release/<nev>`) megmarad alacsonyabb szintű útként. A NAS-on épül
a web image, fut a migráció, indulnak a konténerek, települ a cron, fut a smoke teszt
és a proxy.

### 5.4 Az első betöltés

```bash
DUNA_ENVIRONMENT=production DUNA_ENV_FILE=/srv/app/production.env \
  ./infra/load-state.sh
```

**A production DB az első betöltés előtt üres** → a katalógus a betöltés után
épül fel.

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
| a `pg_stat_statements` nincs | az extension nincs a DB-ben | **nem hiba:** a watchdog figyelmeztet |
| a web image a localhostot hívja | a `SITE_URL`/`PUBLIC_API_BASE_URL` nem volt beállítva a build előtt | **a build újrafuttatása** a beállítás után |
| a `pg_basebackup` nem tud csatlakozni | a `postgres` hosztnév a compose hálózatán belül létezik csak | a mentés a **konténerben** fut a unix socketen |
| a `pg_dump` elbukik a URL-en | a `postgresql+asyncpg://` a SQLAlchemy alakja, **a libpq nem ismeri** | **a `postgresql://` forma** |
| `a bootstrap_local_admin.py: nem található` a konténerben | a `scripts/` nem volt az image-ben | **a `Dockerfile` bemásolja** → **a `docker compose exec` (TTY-vel) futtatja** |
| **a `just up` a friss gépen elbukik** | a recept a `db-migrate`-et **a compose előtt** futtatja | **a 3.3 kézi sorrendje** |
| **a 8000. port foglalt** | egy másik preview/API fut | **a `--api-port 8001`** (a `preview.py` ezt világosan jelzi) |
| **a build üres katalógust éget be** | a `build_frontend.py` a `DATABASE_URL` nélkül a **saját pgserverét** indítja | **a `DATABASE_URL` legyen exportálva** a build előtt |
| **a nyelvváltás/visszalépés a 80-as portra ugrik** | **a belső link perjel nélküli volt** → **az nginx 301-et ad** → **a default absolute redirect a port nélküli URL-t állítja be** | **minden belső link záró perjeles** **ÉS** `absolute_redirect off;` a `infra/docker/nginx/default.conf`-ban → **a 301 relatív** → **a `build.test.ts` regressziós tesztje minden belső linkre ellenőrzi a perjelt** |
| a `/opt/duna` checkout nem írható | egy root-féle `git fetch` után a deploy user nem tud írni a `.git/objects`-be | `sudo chown -R <deploy_user> /opt/duna` |

---

## 7. A rollback

**Az automatikus rollback a korábbi image-eket és a sémát is visszaállítja.** A
`deploy.sh` a migráció előtt és után leolvassa az Alembic-revíziót; ha a séma
változott, a `${DUNA_APP_ENV_FILE}.state` fájlba (`/srv/app/app-staging.env.state` /
`/srv/app/app-production.env.state`, 0644) írja a korábbi és az új revíziót. Hiba
esetén a `rollback` az új image-dzsel lefuttatja az `alembic downgrade <korábbi
revízió>`-t, majd visszaállítja a korábbi `api` és `web` image-et. A `release.sh`
utólagos ellenőrzésének hibájánál (és kézi rollbacknél) a `rollback-nas.sh` a
futó api konténer image-éből képzett taggel downgradel a régi image-ek
visszaállítása előtt. Ha a downgrade elbukik (pl. a migráció nem visszafordítható,
vagy az adat nem engedi), a script figyelmeztet, és a régi image-eket akkor is
visszaállítja — ilyenkor a DB az új sémán marad, és kézi beavatkozás kell: a
migráció visszavonása előtt ellenőrizni kell az érintett adatokat, függőségeket és
a mentést. Ha a deploy nem migrált, az állapotfájl nem (vagy törölve) marad, és a
rollback csak az image-eket állítja vissza. Részletek a
[fejlesztési irányok](fejlesztesi-iranyok.md) 2.3 pontjában.

A heti visszaállítási próba (`restore-drill.sh`) a legfrissebb teljes mentést egy
eldobható `postgres` konténerbe tölti (a mentés fájljait olvasható másolatként a drill
munkakönyvtárába másolja, mert a `full-*` könyvtár `0700 root`), `pg_verifybackup`-val
és séma-/sor-ellenőrzéssel validálja, és az eredményt a környezet `job_run` táblájába írja (`restore-drill`); a
watchdog A9 a sikertelen próbára és a 8 napja hiányzó sikeres próbára is riaszt. A
`backup.sh` a `pg_basebackup` után `pg_verifybackup`-ot futtat, és a `DUNA_OFFSITE_DIR`
alá (a NAS-on a külön USB kötetre) is másol. A PITR drill támogatja a céldátumos
WAL-visszajátszását, az éles pont-helyreállítást még ellenőrizni kell; az RPO/RTO
a `09` 2.4 pontjában van.

---

## 8. Az ellenőrzési lista

**A helyi ellenőrzés után:**

1. **A `curl /health`** → `{"status":"ok","database":"ok"}`.
2. **A katalógus API** → a `meta.total` → **a hajószám**.
3. **A statikus oldal** → a böngészőben → **a katalógus betölt**.
4. **A `--public-url` ellenőrzése** → a böngésző hálózatfülön **az API-t hívja**
   (nem a `localhost`-ot).
5. **A szerkesztő** (a 3.5 után) → a bejelentkezés, a jelszócsere, egy
   mezőjavítás, a CSV-import → **a naplóban az `audit_log`**.
6. **A maradék problémák** — a `preview.py` minden `FIGYELEM` sora.

**A staging után:**

1. **A smoke teszt kimenete** (minden lépés) → a `infra/smoke.sh` zöld.
2. **A `docker compose ps`** → mind a három szolgáltatás `running`.
3. **A nyilvános oldal** (a `VT_SITE_ADDRESS`-en) → a katalógus betölt, és a
   böngésző **az API-t hívja**.
4. **A `/etc/cron.d/duna-ops`** → a cronok a helyén (a heti mentés, a
   heti visszaállítási próba, a napi betöltés, a heti lehúzás ellenőrzése, az
   óránkénti watchdog).
5. **A `git log -1` a `/opt/duna`-ban** → a deployolt sha.

**A production után:**

1. **A `check-production-approval.sh` kimenete** → a deployolt SHA jóváhagyott.
2. **A `/etc/cron.d/duna-ops-production`** → a négy cron sor a helyén, a
   production portjaival.
3. **A `/var/log/duna-production-*.log`** → a mentés és a betöltés futott.
4. **A katalógus** → a `meta.total` nem 0.

---

## 9. A fejlesztési irányok

A teljes lista a [fejlesztési irányok](fejlesztesi-iranyok.md) dokumentumban van;
a telepítést érintő pontok:

1. **A `check-pull.sh` ütemezése** (A1): hétfőn 09:00-kor ellenőrzi a heti lehúzás
   frissességét.
2. **A távoli (telephelyi) mentésmásolat és a titkosítás**: az USB-kötetes offsite
   másolat fájlegyezését a backup ellenőrzi és a restore-drill használja; a távoli
   telephelyi másolat és a mentés titkosítása üzemeltetői döntés.
3. **A PITR éles igazolása**: a restore drill tud céldátumos WAL-visszajátszást,
   de a NAS-on tényleges pont-helyreállítási próba még szükséges.
