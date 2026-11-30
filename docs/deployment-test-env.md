# Az első telepítés egy tesztkörnyezetben (ügynök-útmutató)

**A cél:** a `vessel-tracker` R1 első **értékes** telepítése egy teszt-
környezetbe, a repóban lévő `infra/deploy.sh` útvonalán.

**A hatókör:** ez a dokumentum a **technikai lépést** írja le. A kiadás
üzleti oldala (a domain, a TLS, a tartalom, a valós adat) nem itt van.

> **A `07` – CI/CD-terv §3.2, §5.3, §6.1a, §9 és a `09` – üzemeltetés-terv
> §3.1, §3.2, §5.1 a szerződések forrásai.** A repóban a `infra/` és a
> `apps/*/Dockerfile` a megvalósítás; **ez a dokumentum a sorrendet és a
> csapdákat mondja el**.

---

## 1. Amit a deploy NEM csinál

| Nincs benne | Miért | Mi kell hozzá |
|---|---|---|
| **a domain és a TLS** | a `web` konténer a 80-as porton publikál; **a TLS-t a gazda reverse proxyje zárja le** (a `07` §10 Q1) | a domain + a tanúsítvány + a proxy beállítása |
| **a tartalom és a fordítások** | a `német` fordítások a tartalomcsapaté (a `07` §10) | a `just reference-translation-report` hiánylistája |
| **a hajós adat** | **a seedben nincs hajó** (a `02` §12) | a mérési adat vagy a CSV-import |
| **a mentés próbája** | a `09` §3.2 a drill a **staging** kompozban fut, hetente | a `pg_basebackup` a hoszton (lásd a 3.1-et) |
| **a VPS lemezméretének tervezése** | a `09` §10 Q6: **a lemez mérete ismeretlen** → a 90 napos `position` TTL (~15–25 GB) tervezése **blokkoló** | a lemez mérete |

---

## 2. A sorrend áttekintése

```
0. a repo checkoutja a VPS-en (/opt/duna)
1. a GitHub beállítások (a secret, a var-ok)
2. a /srv/app előkészítése (a .env, az adatok, a mentések)
3. a build (a web image a SITE_URL-lel épül -> a var-ok ELŐTT kell!)
4. a deploy (a migráció -> a LOGIN szerepek -> az up -d -> a smoke teszt
   -> a crontab)
5. az első admin (a bootstrap) + a jelszócsere
6. az ellenőrzés
```

**A 3. és a 4. lépés között nem lehet átugrani:** a web image a
`SITE_URL`-t és a `PUBLIC_API_BASE_URL`-t **a buildben égeti be** → **a
beállítások utólagos módosítása nem hat a már buildelt image-re**.

---

## 3. Az előfeltételek

### 3.1 A VPS-en

| Kell | Miért | Ellenőrzés |
|---|---|---|
| **Docker + a compose v2** | a `docker compose` (nem a `docker-compose`) kell | `docker compose version` |
| **`curl` és `jq`** | a `infra/smoke.sh` mindkettőt használja | `curl --version && jq --version` |
| **`git`** | a deploy a cél-commitra checkoutol (lásd a 4. lépést) → **a deploy workflow csinálja** | `git --version` |
| **a PostgreSQL kliens** (`pg_basebackup`, `pg_dump`) | **a `infra/backup.sh` a HOSTON fut** (a host cronja) → **a hoszton kell lenniük** | `pg_basebackup --version` |
| **a DB elérhető a hoszton** | a `pg_basebackup` a hoszton csatlakozik → **a compose a `127.0.0.1:5432`-en publikalja** (nem publikus) | `nc -z 127.0.0.1 5432` |
| **root vagy `sudo`** | a crontab a `/etc/cron.d/duna-ops`-ba kerül (a `07` §6.1a) | `sudo -n true` |
| **a `/opt/duna`** (a repo checkoutja) | a deploy workflow ide `cd`-el | a deploy felhasználójának **írási joga kell legyen** (a `git checkout` miatt) |
| **a `/srv/app`** | a runtime: a `.env`, az adatok, a mentések (a `07` §7.2) | `mkdir -p /srv/app/{data,backups}` |

**A lemez:** egy teszt-környezetben a `position` tábla kicsi (a mérési
adat nélkül nincs pozíció) → **a lemezméret itt nem blokkoló**. A
productionben az (a `09` §10 Q6).

### 3.2 A GitHubban

| Beállítás | Hol | Mire |
|---|---|---|
| `DEPLOY_SSH_KEY` | **secret** | az SSH kulcs a VPS-hez |
| `STAGING_HOST` | **variable** | a VPS címe |
| `STAGING_USER` | **variable** | a deploy felhasználója |
| `SITE_URL` | **variable** | **a web image-be égett** → pl. `https://staging.example.org` |
| `PUBLIC_API_BASE_URL` | **variable** | **a web image-be égett** → a böngésző által hívott API URL (a CORS miatt a `web` originje kell) |
| `GHCR_USER` + `GHCR_TOKEN` | **a VPS-en a `/srv/app/.env`-ben** | a privát GHCR-képek húzása (a GitHub Packages alapból privát) |

**A `SITE_URL` és a `PUBLIC_API_BASE_URL` nélkül a web image
localhosttal épül** → **a nyilvános oldal nem a valódi API-t hívja**.
A `build.yml` ezt figyelmeztetésként kiírja, **nem áll le** → **a
beállítást ellenőrizni kell a build naplójában**.

### 3.3 A DB-ben

**A migrációk a `postgres` NOLOGIN szerepeket hoznak létre** (a `02`
§5.1–§5.3) → **de a LOGIN szerepeket (a jelszavakkal) az üzemeltető
adja meg** → **ez a leggyakoribb elakadáspont**.

**A `deploy.sh` ezeket automatikusan létrehozza** (a
`infra/create-login-roles.sh`): **a `.env` URL-jeiből veszi a LOGIN
nevet és a jelszót** → **nincs külön jelszó-változó** → **a `.env` a
hiteles forrás**. A sorrend a deployen belül: **a migráció** (a
NOLOGIN szerepek) → **a LOGIN szerepek** (a `GRANT` a NOLOGIN szerepekre)
→ **az `up -d`**.

**A kapcsolódás a szerepekhez:**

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
  import, ...) → **a LOGIN szerep `NOINHERIT`** → **a `SET LOCAL
  ROLE` kulcsolja a jogot** (a `duna/db/session.py` mintája);
- **a `DATABASE_URL` (a `public_api`) és az `ANON_DATABASE_URL` (az
  `anon`) NEM `SET LOCAL ROLE`-lal lép** → **a LOGIN szerepnek
  `INHERIT` kell** → **a tagsági jogot örökli**.

> **A `NOINHERIT` a `SET LOCAL ROLE` mellett rendben van** → **a
> `public_api` és az `anon` kivétel** → **a script ezt a két URL-t
> `INHERIT`-tel hozza létre.**

---

## 4. A lépések

### 0. A repo checkoutja

```bash
sudo mkdir -p /opt/duna && sudo chown "$USER" /opt/duna
git clone https://github.com/VorosEgyes/vessel-tracker.git /opt/duna
cd /opt/duna && git fetch --quiet origin main && git checkout --quiet <sha>
```

**A deploy a `/opt/duna` alatt várja a repót** → **a checkout tiszta
legyen** (a `git checkout` elbukik, ha van helyi módosítás).

### 1. A GitHub beállítások

A fenti táblázat szerint (`gh variable set`, `gh secret set`). A
`SITE_URL` és a `PUBLIC_API_BASE_URL` **a build előtt** kell.

### 2. A `/srv/app` előkészítése

```bash
sudo mkdir -p /srv/app/data /srv/app/backups
sudo install -m 600 -o root -g root /dev/null /srv/app/.env
sudo editor /srv/app/.env
```

A `.env` (a `07` §2.3 és a `.env.example` alapján):

```ini
# a migracio (a postgres superuser) — a `02` §9
MIGRATION_DATABASE_URL=postgresql+asyncpg://postgres:<jelszo>@postgres:5432/duna
# az app (a szuk public_api szerep)
DATABASE_URL=postgresql+asyncpg://duna_public_api:<jelszo>@postgres:5432/duna
# a tobbi szerep (a 3.3 tabla)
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

> **A `DATABASE_URL` a `public_api`** (a `02` §9) → **a migráció
> külön URL-t igényel** → **a `MIGRATION_DATABASE_URL` nélkül a
> migráció superuser jog nélkül fut** és a `CREATE ROLE`-ok elbuknak.

> **A `BACKUP_DATABASE_URL` a hoszt oldali URL** → **a `postgres`
> hosztnevet a compose hálózatán belül oldja fel** → **a hoszton nem
> létezik** → **a `127.0.0.1` kell**. A `pg_dump` a `+asyncpg` URL-t
> nem érti → **a `postgresql://` forma kell**.

### 3. A build

A web image a katalógust **az élő API-ból** tölti be a buildben → **a
build a CI-ben fut**:

```bash
gh workflow run build.yml --ref main
```

**A build után ellenőrizd a naplót:** a `SITE_URL` és a
`PUBLIC_API_BASE_URL` a `--build-arg` értékeként kell megjelennie.

### 4. A deploy

```bash
cd /opt/duna
IMAGE_TAG=<sha> ./infra/deploy.sh staging
```

**A sorrend a scripten belül** (a `07` §5.3):
`stop api` → `docker login` (a GHCR) → **a migráció** → **a DB LOGIN
szerepek** → `up -d` → **a smoke teszt** → **a crontab telepítése**.

**A `stop api` a migráció előtt** (a `pg_cron` és a `pg_dump` miatt).

**A LOGIN szerepek a migráció UTAN, az `up -d` előtt** (a `02` §9) → **a
NOLOGIN szerepeket a migráció hozza létre** → **a `GRANT` csak utána
mehet** → **a `create-login-roles.sh` ezt a sorrendet betartja**.

**Ha a smoke teszt a katalógusnál figyelmeztet:** az üres katalógus
**nem hiba** → **a valódi ellenőrzés a 6. lépés**.

### 5. Az első admin

```bash
cd /opt/duna
# **A `VT_BOOTSTRAP_DATABASE_URL` a superuser** (az "operator"
# kapcsolat) -> **a `DATABASE_URL` NEM elég** -> **a migracio utan a
# szerepek megvannak** -> **a bootstrap a migracio UTAN fut**.
# **A TTY KELL** (a script a `getpass`-szal kéri a jelszót) ->
# **a `docker compose exec` TTY-t allokál** (a `-T` NEM).
docker compose -f infra/compose/staging.yml exec \
  -e VT_BOOTSTRAP_DATABASE_URL="$MIGRATION_DATABASE_URL" \
  api python scripts/bootstrap_local_admin.py --email admin@example.org
```

**A bootstrap `password_change_required=true` jelölést állít** → **az
adminnek a `/szerkeszto/jelszocsere/` oldalon kell megváltoztatnia a
jelszavát** → **a `LOGIN_ENABLED=true` env var kell ehhez**
(`LOGIN_ENABLED=false` esetén a bejelentkező felület nem működik).

> **A bootstrap csak egyszer futhat:** ha már van emberi admin, a
> script **nem módosít semmit** és hibával kilép (a `02` §5.3).

### 6. Az ellenőrzés

```bash
cd /opt/duna && ./infra/smoke.sh staging          # a teljes smoke teszt
docker compose -f infra/compose/staging.yml ps   # mind fut-e
docker compose -f infra/compose/staging.yml logs --tail=50 api
curl -s http://127.0.0.1:8000/health | jq         # {"status":"ok","database":"ok"}
```

**A nyilvános oldal ellenőrzése** (a `SITE_URL`-en):

```bash
curl -sI "$SITE_URL" | head -1                    # 200
curl -s "$SITE_URL/hu/duna/hajok/" | head -20      # a statikus oldal
```

---

## 5. A gyakori csapdák

| A tünet | Az ok | A megoldás |
|---|---|---|
| `a POSTGRES_PASSWORD is required` | a compose a **helyettesítést a shell környezetből** olvassa, nem az `env_file`-ból | a `deploy.sh` a `/srv/app/.env`-ből betölti → **a fájl létezzen** |
| `permission denied for database` a migrációnál | a `DATABASE_URL` a szűk `public_api` | **a `MIGRATION_DATABASE_URL` a superuser** (a `deploy.sh` a `-e` kapcsolóval felülírja) |
| `role "vt_vessel_editor" does not exist` | a migráció még nem futott | **a `deploy.sh` először a migrációt futtatja** → **a LOGIN szerepek utána jönnek** (a `create-login-roles.sh`) |
| `permission denied to set role` | a LOGIN szerep nem tagja a NOLOGIN szerepnek | **a `create-login-roles.sh` adja a `GRANT`-ot** → **a `.env` URL-jének meg kell lennie** (különben a script kihagyja) |
| a régi kód fut az új image-ekkel | a workflow **nem checkoutolt** a cél-commitot | **a deploy workflow `git fetch` + `git checkout ${IMAGE_TAG}`** (a `4abe430` után) |
| a smoke teszt a `pg_cron`-nál bukik | a stock PostGIS image nincs `pg_cron`-nal | **a custom image kell** (`infra/docker/postgres/Dockerfile`) → a GHCR-ból húzva |
| a `pg_stat_statements` nincs | az extension nincs a DB-ben | **nem hiba:** a watchdog figyelmeztet (a `09` §5.1) |
| a web image a localhostot hívja | a `SITE_URL`/`PUBLIC_API_BASE_URL` nem volt beállítva a build előtt | **a build újrafuttatása** a beállítás után |
| a `pg_basebackup` nem tud csatlakozni | a `postgres` hosztnév a compose hálózatán belül létezik csak | **a `BACKUP_DATABASE_URL` a `127.0.0.1`-t használja** (a `postgres:5432` nem) |
| a `pg_dump` elbukik a URL-en | a `postgresql+asyncpg://` a SQLAlchemy alakja, **a libpq nem ismeri** | **a `postgresql://` forma** (a `BACKUP_DATABASE_URL`-ben) |
| `a bootstrap_local_admin.py: nem található` a konténerben | a `scripts/` nem volt az image-ben | **a `Dockerfile` bemásolja** → **a `docker compose exec` (TTY-vel) futtatja** |
| `a staging kornyezet nincs beallitva -> a deploy kihagyva` | a `STAGING_HOST` vagy a `DEPLOY_SSH_KEY` hiányzik | **a GitHub beállításai** (a 3.2) → **a deploy kihagyása nem hiba** |

---

## 6. A rollback

**A `07` §6.2 szerint** (a productionön a `release/*` branch újraindításával,
a `git revert` + `alembic downgrade`):

```bash
cd /opt/duna
docker compose -f infra/compose/staging.yml stop api
docker compose -f infra/compose/staging.yml run --rm \
  -e DATABASE_URL="$MIGRATION_DATABASE_URL" api alembic downgrade -1
docker compose -f infra/compose/staging.yml up -d
```

**A `downgrade -1` csak EGY migrációt von vissza** → **a többire a
`git checkout <korábbi sha>` kell** (a `git revert` a kódon, a
`downgrade` a sémán).

**A `0031` és a `0030` a `downgrade`-je tiszta** (a `0031` az angol
neveket törli, a `0030` a jogosultságokat vonja vissza) → **a
`downgrade` nem hagy árva adatot**.

---

## 7. Amit vissza kell adni

1. **A smoke teszt kimenete** (minden lépés) → a `infra/smoke.sh` zöld.
2. **A `docker compose ps`** → mind a három szolgáltatás `running`.
3. **A `curl /health`** → `{"status":"ok","database":"ok"}`.
4. **A nyilvános oldal** (a `SITE_URL`-en) → a katalógus betölt, és a
   böngésző **az API-t hívja** (a hálózat fülön).
5. **A `/etc/cron.d/duna-ops`** → a **három** cron sor a helyén (a
   heti mentés, a heti visszaállítási próba, az óránkénti watchdog).
6. **A `git log -1` a `/opt/duna`-ban** → a deployelt sha.
7. **A maradék problémák** — a `deploy.sh` minden `FIGYELEM` sora.

---

*Ez a dokumentum a `07` – CI/CD-terv §11 kiegészítése. A terv a
szerződések forrása; ez a dokumentum a **végrehajtási sorrend**.*
