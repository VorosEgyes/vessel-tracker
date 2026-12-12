# **Az API image** (a `07` §3.2 — a terv literal előírása, a deploy
# miatt szükséges kiegészítésekkel).
#
# **A `uv.lock` a reprodukálhatóság kulcsa** — a `uv sync --frozen`
# **nem** frissíti a lockot -> **a CI ugyanazt a függőségverziót kapja,
# mint a fejlesztő**.
#
# **A `db/migrations/` és az `alembic.ini` a runtime image-be kerül:**
# a deploy a `docker compose run --rm api alembic upgrade head`
# parancsot futtatja (a `07` §5.3) -> **a migráció a containeren
# belul fut**, nem a hoszton.
#
# **A `README.md` is kell:** a `pyproject.toml` a `readme = "README.md"`
# mezővel hivatkozza -> **a `uv sync` projekt-buildje (a hatchling)
# a fájlt keresi.**

FROM python:3.14-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project
COPY apps/api ./apps/api
RUN uv sync --frozen

FROM python:3.14-slim
WORKDIR /app
# **A `postgresql-client` KELL** -> **az elso migracio (`0001`) a
# `psql` subprocessszel futtatja a semat** (a `psycopg` a simple query
# protokollban nem engedi a tobbos statementes SQL-t) ->
# **a `psql`-t a `PGPGBIN`-bol, a PATH-bol vagy a venv `pgserver`
# peldanyabol keresi** -> **a venvben a `pgserver` csak a DEV
# fuggosege** -> **a runtime image-ben nincs** ->
# **a migracio a kontenerben elbukna** ("a psql nem talalhato") ->
# **a Debian csomag a PATH-ba kerul**.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /app /app
ENV PATH="/app/.venv/bin:$PATH"
# **A Python ne buffereljen** (a `docker logs` azonnal lassa a sort) ->
# **a `PYTHONDONTWRITEBYTECODE` a futasido alatti .pyc-irasat tiltja**.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
# **A migracio a containeren belul fut** (a `07` §5.3) ->
# **a `script_location` a `db/migrations/`** -> **a `db/` a root alatt kell**.
COPY alembic.ini ./alembic.ini
COPY db/migrations ./db/migrations
# **A `db/tools/` is kell:** a `just ddl-validate` a containerben is
# futtathato (a smoke teszt nem, de az operatores ellenorzes igen).
COPY db/tools ./db/tools
# **A BETOLTOK A KEPBEN** (a `scripts/dev/load_state.py` a napi CSV-ut,
# a `load_measurement.py` a heti nyers SQLite-ut) -> **a NAS-on a hoston
# nincs Python kornyezet** -> **a betolto a kontenerben fut**
# (`infra/load-state.sh` a compose `run`-nal inditja) ->
# **a betolto a `db/ddl/schema-source.md`-t is olvassa** (a hajotipus-
# mapping) -> **a `db/ddl` is a kepben kell legyen**.
COPY db/ddl ./db/ddl
COPY scripts/dev ./scripts/dev
# **A watchdog a KONTENERBEN fut** (a `09` §5.1: az `asyncpg` es az
# `httpx` itt van) -> **a host cronja a `docker compose exec`-tel
# hívja** -> **a scriptnek a image-ben kell lennie**.
COPY infra/watchdog ./infra/watchdog
# **A bootstrap script** (az elsso admin letrehozasa, a `02` §5.3) ->
# **a `duna` csomag a venvben van, a scriptnek is a kepben kell
# lennie** -> **a kontenerbol futtathato** (a `docker compose exec`
# TTY-vel).
COPY scripts/bootstrap_local_admin.py ./scripts/bootstrap_local_admin.py
# **A nem root felhasznalo** (a `09` §4.1: a kontener nem fut rootkent).
RUN useradd --create-home --uid 10001 duna \
    && chown -R duna:duna /app
USER duna
EXPOSE 8000
# **A health check a `/health` vegpontot szolja** (a `07` §9 a
# `/healthz`-t ir, de **a kódban `/health` van** -> **a kód az igazsag**).
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["uvicorn", "duna.main:app", "--host", "0.0.0.0", "--port", "8000"]
