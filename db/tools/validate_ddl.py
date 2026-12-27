#!/usr/bin/env python3
"""A séma forrásfájljának validálása valós PostgreSQL-en.

Kicsomagolja a SQL blokkokat a `db/ddl/schema-source.md` forrásfájlból, és
futtatja egy élő PostgreSQL 17 példányon (pgserver). A geometria/GiST/trgm
részek a konténerben nem elérhető PostGIS/pg_trgm nélkül, ezért egy
'--no-gis' preprocesszor kapcsolóval text-re cserélhetők — a
constraint-logika ettől még változatlanul fut.

Használat:
    uv run python db/tools/validate_ddl.py [--no-gis] [--keep]

Kimenet: a létrejött táblák, indexek, constraint-ek száma + a funkcionális
füstteszt (a CHECK, a trigger, az upsert, a szerepkörök) + a hibák.

A füstteszt MINDIG fut (a `--keep` csak a séma megtartása).
"""

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).parent
# A validalt terv. **A V-N-1 finding szerint a hardcoded utvonal
# hiba volt**: a script a live fajlt olvasta, nem azt, amit a
# reviewer auditalt. Most a parameter a default, es a --plan
# kapcsoloval felulirhato.
# A repo-relative default: a forrás a db/ddl/ alatt van.
# (A kesztyeben a script a db/tools/ alatt fut, a repo-gyokertol
# szamitva — igy a script a helyerol független.)
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_PLAN = _REPO_ROOT / "db" / "ddl" / "schema-source.md"
PLAN = DEFAULT_PLAN

PGDATA: pathlib.Path | None = None


# a psql binary — a main() allitja be (a find_psql() kereses)
PSQL: pathlib.Path | None = None


def find_psql() -> pathlib.Path | None:
    """A psql binary megkeresese.

    **A 2026-11-24-i javítás:** a hardcoded
    `.venv312/lib/python3.12/site-packages/pgserver/...` utvonal **a
    kesztyeben mukodott, de a CI-ban (a `07` §8.1: `just ddl-validate`)
    NEM** → a pipeline elbukott volna. A kereses sorrendje:
      1. a `PGPGBIN` env (a standard PostgreSQL elhelyezes)
      2. a `PATH` on (a rendszer PostgreSQL)
      3. a venv `pgserver` csomagja (a kesztyeben)
      4. a repo alatti `db/tools/.venv*` (a kesztyeben)
    """
    candidates: list[pathlib.Path] = []

    pgbin = os.environ.get("PGPGBIN")
    if pgbin:
        candidates.append(pathlib.Path(pgbin) / "psql")

    which = shutil.which("psql")
    if which:
        candidates.append(pathlib.Path(which))

    # a pgserver a venv-ben (a script kozvetlen kornyezete)
    for site in HERE.parent.glob(".venv*/lib/python*/site-packages/pgserver/pginstall/bin/psql"):
        candidates.append(site)

    # a pgserver a rendszer-pythonban
    for site in pathlib.Path(sys.prefix).glob(
        "lib/python*/site-packages/pgserver/pginstall/bin/psql"
    ):
        candidates.append(site)

    for c in candidates:
        if c.exists() and os.access(c, os.X_OK):
            return c
    return None


# **a forrás SQL-blokkjainak a száma** -> **a kivonás ellenőrzi** ->
# **egy elírt címke vagy egy hiányzó blokk nem csúszhat át csendben**
# (a `gen_ddl.py` ugyanezt a számot használja).
SQL_BLOCK_COUNT = 44
SQL_BLOCK_RE = re.compile(r"```[ \t]*(?i:sql)[ \t]*\r?\n(.*?)```", re.S)


def extract_blocks(md_text: str) -> list[str]:
    """A ```sql blokkok (a blokkszám ellenőrzésével)."""
    blocks = SQL_BLOCK_RE.findall(md_text)
    if len(blocks) != SQL_BLOCK_COUNT:
        print(
            f"HIBA: a sémaforrásban {len(blocks)} ```sql blokk van, "
            f"a várt {SQL_BLOCK_COUNT} (elírt címke vagy hiányzó blokk?)",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return blocks


def extract_ddl(md_text: str) -> str:
    return "\n;\n".join(b.strip() for b in extract_blocks(md_text))


def strip_gis(sql: str) -> str:
    """geometry(Point,4326) -> text; GIST index -> btree; GIN trgm -> btree."""
    sql = re.sub(r"geometry\s*\(\s*\w+\s*,\s*4326\s*\)", "text", sql)
    sql = re.sub(r"geometry\s*\(\s*\w+\s*\)", "text", sql)
    sql = re.sub(
        r"CREATE INDEX (\w+) ON (\w+) USING GIST \((\w+)\);", r"CREATE INDEX \1 ON \2 (\3);", sql
    )
    return sql


def strip_unaccent(sql: str) -> str:
    """Az `unaccent()` hivasok kimaradnak: az extension nem elerheto a
    stock PostgreSQL-ben. A `lower(unaccent(x))` -> `lower(x)`.

    A normalizalas ilyenkor a DB nélkül marad — ez csak a
    VALIDACIO korlata, a termelesi DB-ben (a custom image-ben)
    az `unaccent` extension elerheto.
    """
    sql = re.sub(r"lower\(unaccent\(([^)]+)\)\)", r"lower(\1)", sql)
    sql = re.sub(r"unaccent\(([^)]+)\)", r"\1", sql)
    # A GIN trgm operator-osztaly nem elerheto a stock PostgreSQL-ben
    # (a pg_trgm extension hianyzik) -> sima btree index.
    # A 'gin_trgm_ops' tokent el kell távolítani, és a GIN-t BTREE-re
    # cserelni (a text-nek nincs GIN default operator-osztalya).
    sql = re.sub(r"\s+gin_trgm_ops\)", ")", sql)
    sql = re.sub(r"USING GIN\s*\(", "USING BTREE (", sql)
    return sql


def strip_crypto(sql: str) -> str:
    """A `pgcrypto` extension nem elerheto a stock PostgreSQL-ben.

    A `digest(x, 'sha256')` a nyers AIS dedup-kulcsa (V-N-5) -> a
    validacioban egy determinisztikus helyettesitoval kell eljarni,
    hogy a DDL forduljon. A production DB-ben (a custom image-ben)
    a `pgcrypto` extension megvan.
    """
    sql = sql.replace("digest(", "md5(")  # a 16 bajtos hash a 32 helyett
    # az md5() egy argumentumot kap, a digest() kettot -> a masodik
    # ('sha256') argumentumot el kell távolítani. A kifejezes
    # tobbsoros is lehet, ezert nem egy regex-re illesztunk, hanem
    # a kulcssztringet keressuk.
    sql = sql.replace(",\n            'sha256'\n        )", "\n        )")
    sql = sql.replace(", 'sha256')", ")")
    return sql


def strip_cron(sql: str) -> str:
    sql = re.sub(
        r"CREATE EXTENSION IF NOT EXISTS pg_cron;",
        "-- (pg_cron kimaradt: nem elerheto a stock PostgreSQL-ben)",
        sql,
    )
    # SELECT cron.schedule('...', '...', $$...$$);  ->  komment
    #
    # FONTOS: a harmadik argumentum egy dollar-quoted string ($$...$$),
    # ezert a minta a zaro $$-ig megy, nem egy tetszolesges ); -ig.
    # A mohó `.*?\);` minta a kovetkezo DO $$ ... $$; blokkot is
    # elnyelte volna (a szerep-letrehozast).
    # A hivas tobb soros is lehet -> a minta a dollar-quoted
    # string VEGIG megy ($$...$$), nem egy tetszolesges karakterig.
    sql = re.sub(
        r"SELECT cron\.schedule\(\s*'[^']*'\s*,\s*'[^']*'\s*,\s*\$\$.*?\$\$\s*\);",
        "-- (cron.schedule kimaradt: pg_cron nem elerheto)",
        sql,
        flags=re.S,
    )
    # ellenorzes: a dollar-quote parossaga nem tolhat el
    if sql.count("$$") % 2 != 0:
        raise SystemExit(
            "HIBA: a dollar-quote paratlan a preprocesszor utan "
            f"({sql.count('$$')} token) — a strip_cron elnyelt egy blokkot."
        )
    return sql


def psql_tuples(sql: str) -> list[str]:
    """Egy lekérdezes a fejlec nelkul (a psql -t -A flagokkal).

    A -t (tuples only) es -A (unaligned) egyutt kikapcsolja a
    fejlecet, az elvalaszto sort es a gyakorlo sort — a kimenet
    tiszta adat (soronkent egy elem, a tabulaktorral elvalasztva).
    """
    if PGDATA is None:
        raise RuntimeError("The validation database has not been started")
    env = dict(os.environ)
    env.update({"PGHOST": str(PGDATA), "PGUSER": "postgres", "PGDATABASE": "postgres"})
    cmd = [str(PSQL), "-v", "ON_ERROR_STOP=1", "-t", "-A", "-F", "|", "-c", sql]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"HIBA a lekerdezesnel: {r.stderr[-800:]}")
    return [line.strip() for line in r.stdout.strip().splitlines() if line.strip()]


def psql(
    sql: str | None = None, args: list[str] | None = None, stdin_text: str | None = None
) -> subprocess.CompletedProcess:
    if PGDATA is None:
        raise RuntimeError("The validation database has not been started")
    env = dict(os.environ)
    env.update({"PGHOST": str(PGDATA), "PGUSER": "postgres", "PGDATABASE": "postgres"})
    cmd = [str(PSQL), "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose"]
    if stdin_text is not None:
        cmd += ["-f", "-"]
    elif args:
        cmd += args
    else:
        cmd += ["-c", sql]
    return subprocess.run(cmd, capture_output=True, text=True, env=env, input=stdin_text)


def expect_sql_error(result: subprocess.CompletedProcess, sqlstate: str) -> None:
    if result.returncode == 0 or not re.search(rf"ERROR:\s+{re.escape(sqlstate)}:", result.stderr):
        raise RuntimeError(f"HIBA: a vart SQLSTATE {sqlstate}; kapott: {result.stderr[-800:]}")


def _without_comments(sql: str) -> str:
    """A `--` kommentsorok nélküli SQL (a DDL-elemzéshez)."""
    return "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))


def expected_geometry_columns(ddl: str) -> dict[tuple[str, str], str]:
    """A forrás geometria-oszlopai: `{(tabla, oszlop): 'geometry(point,4326)'}`."""
    sql = _without_comments(ddl)
    columns: dict[tuple[str, str], str] = {}
    for table, body in re.findall(
        r"CREATE TABLE\s+(?:public\.)?(\w+)\s*\((.*?)\n\)\s*(?:PARTITION BY[^;]*)?;",
        sql,
        re.S,
    ):
        for column, geom in re.findall(r"^\s*(\w+)\s+(geometry\([^)]*\))", body, re.M):
            columns[(table.lower(), column.lower())] = geom.lower().replace(" ", "")
    for table, column, geom in re.findall(
        r"ALTER TABLE\s+(?:ONLY\s+)?(?:public\.)?(\w+)\s+ADD COLUMN\s+(\w+)\s+(geometry\([^)]*\))",
        sql,
        re.I,
    ):
        columns[(table.lower(), column.lower())] = geom.lower().replace(" ", "")
    return columns


def expected_indexes(ddl: str, method: str) -> dict[str, tuple[str, str, str]]:
    """A forrás GIST/GIN indexei: `{nev: (tabla, kifejezes, modszer)}`."""
    sql = _without_comments(ddl)
    found: dict[str, tuple[str, str, str]] = {}
    for name, table, expression in re.findall(
        rf"CREATE (?:UNIQUE )?INDEX\s+(\w+)\s+ON\s+(?:public\.)?(\w+)\s+"
        rf"USING {method}\s*\((.*?)\)\s*;",
        sql,
        re.S | re.I,
    ):
        found[name.lower()] = (
            table.lower(),
            " ".join(expression.split()).lower(),
            method.lower(),
        )
    return found


def expected_views(ddl: str) -> set[str]:
    """A forrás nézetei (`CREATE VIEW ... AS`)."""
    sql = _without_comments(ddl)
    return {
        name.lower() for name in re.findall(r"CREATE VIEW\s+(?:public\.)?(\w+)\s+AS", sql, re.I)
    }


def _apply_database_url_to_env(env: dict[str, str]) -> bool:
    """A `DATABASE_URL` -> a `PG*` env-változók (a `--from-migrations` módhoz)."""
    from sqlalchemy.engine import make_url

    url = env.get("DATABASE_URL", "")
    if not url:
        return False
    parsed = make_url(url.replace("+asyncpg", "+psycopg"))
    host = parsed.query.get("host", parsed.host)
    port = parsed.query.get("port", parsed.port)
    if isinstance(host, tuple) or isinstance(port, tuple):
        raise ValueError("a DATABASE_URL tobb host vagy port erteket tartalmaz")
    if host:
        env["PGHOST"] = str(host)
    if port is not None:
        env["PGPORT"] = str(port)
    if parsed.username:
        env["PGUSER"] = parsed.username
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    if parsed.database:
        env["PGDATABASE"] = parsed.database
    return True


def run_psql_url(sql: str) -> str:
    """Egy lekérdezés a `DATABASE_URL`-lel (a `--from-migrations` módhoz)."""
    env = dict(os.environ)
    if not _apply_database_url_to_env(env):
        raise RuntimeError("a DATABASE_URL nincs beallitva")
    if PSQL is None:
        raise RuntimeError("a psql binary nem talalhato")
    result = subprocess.run(
        [str(PSQL), "-v", "ON_ERROR_STOP=1", "-t", "-A", "-F", "|", "-c", sql],
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(f"HIBA a lekerdezesnel: {result.stderr[-800:]}")
    return result.stdout


def run_from_migrations(plan: pathlib.Path) -> int:
    """A migrált DB GIS-részeinek ellenőrzése a `schema-source.md`-hez.

    **A `--no-gis` validáció a stock PostgreSQL-en a sémát építi fel, a
    geometriát text-re cseréli** -> **a PostGIS-os DB-ben a
    `geometry(Point,4326)`/SRID és a GIST/GIN indexek soha nem
    validálódtak** -> **ez a mód a MIGRÁLT DB-t (`DATABASE_URL`)
    hasonlítja a forráshoz**: minden geometria-oszlop (típus + 4326-os
    SRID), minden GIST/GIN index és minden nézet létezik-e.
    """
    print(f"--- a validalt terv: {plan} ---")
    print("--- a --from-migrations a migralt DB-t ellenorzi (DATABASE_URL) ---")
    md = plan.read_text(encoding="utf-8")
    ddl = extract_ddl(md)
    expected_geoms = expected_geometry_columns(ddl)
    expected_gist = expected_indexes(ddl, "GIST")
    expected_gin = expected_indexes(ddl, "GIN")
    expected_view_names = expected_views(ddl)
    errors: list[str] = []

    postgis = run_psql_url("SELECT count(*) FROM pg_extension WHERE extname = 'postgis';").strip()
    if not postgis or postgis == "0":
        print("HIBA: a --from-migrations PostGIS-os adatbazist igenyel (a DATABASE_URL)")
        return 2

    geom_rows = run_psql_url(
        "SELECT c.relname, a.attname, "
        "lower(format_type(a.atttypid, a.atttypmod)), "
        "postgis_typmod_srid(a.atttypmod) "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') "
        "AND format_type(a.atttypid, a.atttypmod) LIKE 'geometry%' "
        "ORDER BY c.relname, a.attname"
    )
    db_geoms: dict[tuple[str, str], tuple[str, str]] = {}
    for line in geom_rows.splitlines():
        if not line.strip():
            continue
        table, column, type_name, srid = line.split("|")
        db_geoms[(table.lower(), column.lower())] = (type_name.replace(" ", ""), srid.strip())
    for key, expected_type in sorted(expected_geoms.items()):
        label = f"{key[0]}.{key[1]}"
        if key not in db_geoms:
            errors.append(f"a {label} geometria-oszlop nincs a DB-ben")
            continue
        actual_type, srid = db_geoms[key]
        if actual_type != expected_type:
            errors.append(
                f"a {label} tipusa elter: a forrasban {expected_type}, a DB-ben {actual_type}"
            )
        if srid != "4326":
            errors.append(f"a {label} SRID-je {srid}, a vart 4326")
    for key in sorted(set(db_geoms) - set(expected_geoms)):
        errors.append(f"a DB-ben van a forrasban nem szereplo geometria-oszlop: {key[0]}.{key[1]}")

    index_rows = run_psql_url(
        "SELECT ic.relname, am.amname, pg_get_indexdef(i.indexrelid) "
        "FROM pg_index i JOIN pg_class ic ON ic.oid = i.indexrelid "
        "JOIN pg_namespace n ON n.oid = ic.relnamespace "
        "JOIN pg_am am ON am.oid = ic.relam "
        "WHERE n.nspname = 'public' AND ic.relkind = 'i'"
    )
    db_indexes: dict[str, tuple[str, str]] = {}
    for line in index_rows.splitlines():
        if not line.strip():
            continue
        parts = line.split("|", 2)
        if len(parts) != 3:
            continue
        name, method, indexdef = parts
        db_indexes[name.lower()] = (method.lower(), indexdef.lower())
    for expected_map, method in ((expected_gist, "gist"), (expected_gin, "gin")):
        for name, (_table, expression, _method) in sorted(expected_map.items()):
            if name not in db_indexes:
                errors.append(f"a {name} index ({method}) nincs a DB-ben")
                continue
            actual_method, indexdef = db_indexes[name]
            if actual_method != method:
                errors.append(f"a {name} index metodusa {actual_method}, a vart {method}")
            if method == "gist":
                if expression not in indexdef:
                    errors.append(
                        f"a {name} GIST index nem a {expression} oszlopra epul: {indexdef}"
                    )
            elif "gin_trgm_ops" in expression and "gin_trgm_ops" not in indexdef:
                errors.append(f"a {name} GIN index nem trgm operator-osztalyu: {indexdef}")

    view_rows = run_psql_url(
        "SELECT table_name FROM information_schema.views WHERE table_schema = 'public'"
    )
    db_views = {line.strip().lower() for line in view_rows.splitlines() if line.strip()}
    for view in sorted(expected_view_names):
        if view not in db_views:
            errors.append(f"a {view} nezet nincs a DB-ben")

    if errors:
        print("A MIGRALT DB GIS-RESZEI ELTERNEK A FORRASTOL:")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(
        "OK: a migralt DB GIS-reszei egyeznek a forrassal "
        f"({len(expected_geoms)} geometria-oszlop, {len(expected_gist)} GIST index, "
        f"{len(expected_gin)} GIN index, {len(expected_view_names)} nezet)"
    )
    return 0


def main() -> int:
    global PLAN, PGDATA
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--no-gis", action="store_true", help="a geometria/GiST/trgm reszeket text-re csereli"
    )
    ap.add_argument("--keep", action="store_true", help="nem dobja el a schema utan (a debughoz)")
    ap.add_argument(
        "--plan", type=pathlib.Path, default=None, help="a validalt terv fajlja (a default a live)"
    )
    ap.add_argument(
        "--from-migrations",
        action="store_true",
        help="a mar migralt DB (DATABASE_URL) GIS-reszeit ellenorzi a forrashoz",
    )
    args = ap.parse_args()

    if args.plan:
        PLAN = args.plan

    global PSQL
    psql_bin = find_psql()
    if psql_bin is None:
        print("HIBA: a psql binary nem talalhato.")
        print("  A kereses sorrendje: a $PGPGBIN, a PATH, a pgserver a venv-ben.")
        print("  A CI-ban (a 07 §8.1) a PostgreSQL image a postgres user")
        print("  psql-jat adja -> a $PGPGBIN vagy a PATH megfelelő.")
        return 2
    PSQL = psql_bin
    print(f"--- a psql: {PSQL}")
    if not PLAN.exists():
        print(f"HIBA: a terv nem talalhato: {PLAN}")
        return 2
    if args.from_migrations:
        return run_from_migrations(PLAN)
    print(f"--- a validalt terv: {PLAN} ---")

    md = PLAN.read_text(encoding="utf-8")
    ddl = extract_ddl(md)
    if args.no_gis:
        ddl = strip_gis(ddl)
        ddl = strip_unaccent(ddl)
        ddl = strip_crypto(ddl)
    ddl = strip_cron(ddl)

    n_tables = len(re.findall(r"CREATE TABLE", ddl))
    n_indexes = len(re.findall(r"CREATE (?:UNIQUE )?INDEX", ddl))
    n_fks = len(re.findall(r"REFERENCES", ddl))
    n_checks = len(re.findall(r"CHECK\s*\(", ddl))
    print("--- a tervbol kinyert DDL ---")
    print(f"  tabla: {n_tables} | index: {n_indexes} | FK: {n_fks} | CHECK: {n_checks}")
    print(f"  GIS preprocesszor: {'igen (text)' if args.no_gis else 'nem'}")

    # Each invocation owns a fresh cluster; never reuse or remove a shared path.
    try:
        import pgserver

        cleanup_mode = "stop" if args.keep else "delete"
        PGDATA = pathlib.Path(tempfile.mkdtemp(prefix="vt-ddl-validate-"))
        pgserver.get_server(str(PGDATA), cleanup_mode=cleanup_mode)
        print(f"--- a postgres elindult: {PGDATA} (cleanup: {cleanup_mode}) ---")
    except ModuleNotFoundError as exc:
        # **A 2026-11-24-i javítás:** a pgserver a venv-ben van
        # (a `uv sync` utan) → a scriptet A SAJAT interpreterevel
        # kell futtatni (a CI-ban: `uv run python db/tools/validate_ddl.py`).
        print(f"HIBA: a '{exc.name}' modul nem talalhato.")
        print(f"  a futtato python: {sys.executable}")
        print("  A pgserver a virtualis kornyezetben van -> a scriptet")
        print("  ugyond futtasd:  uv run python db/tools/validate_ddl.py")
        return 1
    except Exception as exc:  # pragma: no cover
        print("HIBA: a postgres inditasa nem sikerult:", exc)
        return 1

    # reset
    reset = (
        "DROP SCHEMA public CASCADE; CREATE SCHEMA public; GRANT ALL ON SCHEMA public TO postgres;"
    )
    r = psql(sql=reset)
    if r.returncode != 0:
        print("HIBA a resetnel:", r.stderr[-1500:])
        return 1

    # a DDL futtatasa
    r = psql(stdin_text=ddl)
    if r.returncode != 0:
        print("=== A DDL FUTASA MEGHIBASODOTT ===")
        print(r.stderr[-4000:])
        return 1

    print("=== A DDL SIKERESEN LEFUTOTT ===")

    # utolag ellenorzes
    checks = {
        "tabla": "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'",
        "index": "SELECT count(*) FROM pg_indexes WHERE schemaname='public'",
        "FK constraint": "SELECT count(*) FROM information_schema.table_constraints WHERE constraint_schema='public' AND constraint_type='FOREIGN KEY'",
        "CHECK constraint": "SELECT count(*) FROM information_schema.table_constraints WHERE constraint_schema='public' AND constraint_type='CHECK'",
        "particionált tabla": "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind='p' AND n.nspname='public'",
        "trigger": "SELECT count(*) FROM information_schema.triggers WHERE trigger_schema='public'",
    }
    for label, q in checks.items():
        out = psql(sql=q)
        if out.returncode != 0:
            print(f"HIBA: a {label} ellenőrzése sikertelen: {out.stderr[-800:]}", file=sys.stderr)
            return 1
        print(f"  {label}: {out.stdout.strip()}")

    # A funkcionalis fust MINDIG fut (a 2026-11-24-i javítás):
    # korabban a "--keep" kapcsolotol fuggott, pedig a "--keep" csak
    # a schema MEGTARTASA (a debughoz) -> a CI-ben (a 07 §8.1:
    # "just ddl-validate") a fustteszt egyaltalan nem futott volna
    # -> a constraint-logika (a CHECK, a trigger, az upsert) ellen
    # szoritetlen maradt volna.
    smoke_test()

    if not args.keep:
        print("  (az ideiglenes adatbazist a folyamat kilepeskor torli)")
    return 0


def smoke_test() -> None:
    """Funkcionalis fust: a DDL nemcsak lefordul, hanem mukodik.

    - a partial unique index-ek mukodnek (a README B) szerint)
    - a CHECK constraint-ek mukodnek (a draught_reference pl.)
    - az ingest upsert mukodik a vessel tablan (a legutolso pozicio)
    - a partitionk letrejonnek es a drop_expired_partitions torli oket
    """
    print()
    print("=== a funkcionalis fust ===")

    # a referencia seed
    #
    # **A DDL sajat seedjet hasznaljuk** (a language, a data_source,
    # a country, a waterway, a vessel_type, a basin, a cargo_type es
    # az operator mar bent van) — csak a TESZTHAJOT es a kikotot
    # adjuk hozza, mert az ingest-et (a vessel_type_code kitoltes)
    # ezen keresztul teszteljuk.
    r = psql(
        stdin_text="""
INSERT INTO port (code, port_type, waterway_id, country_code, river_km)
    SELECT 'PT-0147','public_port', w.id,'HU',1642.5
    FROM waterway w WHERE w.code='DUNA';
INSERT INTO port_i18n (port_id, lang, name)
    SELECT p.id, 'hu', 'Budapest' FROM port p WHERE p.code='PT-0147';
INSERT INTO vessel (mmsi, slug, vessel_type_code, operating_area, flag_country_code, length_m, draught_max_m)
    VALUES (244660000, 'test-hajo',
            (SELECT code FROM vessel_type WHERE ais_type_code=8444 LIMIT 1),
            'duna','HU', 110.0, 6.20);
INSERT INTO vessel_i18n (vessel_id, lang, name)
    SELECT v.id, 'hu', 'TESZTHAJO' FROM vessel v WHERE v.slug='test-hajo';

-- A felhasznalok (a seed: a dedikalt 'system' aktor az audit-hoz,
-- a V-N-6 javitasa; es egy 'editor' a role-vedelem tesztjehez).
-- Az `id`-t a DB generalja (GENERATED ALWAYS AS IDENTITY).
-- A 'system' fiok a 'system' auth_providerrel jon (nincs jelszava);
-- a 'local' fiokhoz a password_hash KOTELEZO (P1-14) -> a seed
-- egy hamis (nem hasznalhato) hash-t ad.
INSERT INTO app_user (email, display_name, role, auth_provider, password_hash)
    VALUES ('system@vessel-tracker.local', 'System', 'admin', 'system', NULL),
           ('editor@vessel-tracker.local', 'Szerkeszto', 'editor', 'local',
            '$argon2id$seed$placeholder')
    ON CONFLICT (email) DO NOTHING;
INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
    VALUES (1, 'mmsi', '244660000', true, 'ais');
INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
    VALUES (1, 'eni', '87654321', true, 'ais');
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA a seednel: {r.stderr[-800:]}")
    print("  a referencia seed: OK")

    # **A MASODIK HAJO (kulon ENI-vel)** — **a `0037` utan az ENI a
    # `vessel_identifier` tablaban van** (nem a lapos oszlopban) ->
    # **a masodik hajo az azonositoja is a tablan megy** ->
    # **a harmadik hajo ugyanezzel az ENI-vel utkozik**.
    r = psql(
        stdin_text="""
INSERT INTO vessel (mmsi, slug, vessel_type_code, operating_area, flag_country_code)
    VALUES (244660001, 'test-hajo-2', 'ERI_8444','duna','HU');
INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
    SELECT v.id, 'mmsi', '244660001', true, 'ais' FROM vessel v
     WHERE v.slug = 'test-hajo-2';
INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
    SELECT v.id, 'eni', '11111111', true, 'ais' FROM vessel v
     WHERE v.slug = 'test-hajo-2';
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA: a masodik hajo beszurasa: {r.stderr[-800:]}")
    else:
        print("  a masodik hajo beszurva: OK")

    # **A HARMADIK HAJO** (a slug-ja kell a duplikalt ENI teszthez)
    r = psql(
        stdin_text="""
INSERT INTO vessel (mmsi, slug, vessel_type_code, operating_area, flag_country_code)
    VALUES (244660002, 'test-hajo-3', 'ERI_8444','duna','HU');
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA: a harmadik hajo beszurasa: {r.stderr[-800:]}")
    else:
        print("  a harmadik hajo beszurva: OK")

    # **A DUPLIKALT ENI** (a `0037` utan) -> **az ENI a
    # `vessel_identifier` tablaban van** -> **a
    # `vessel_identifier_active_uniq` indexen a masodik aktiv ENI
    # elbukik** -> **a kanonikus forras az egyedisget orizi**.
    # **A `vessel_id` a slug-bol jon** (nem hardcode-olt) -> **a
    # `GENERATED ALWAYS AS IDENTITY` miatt nem szabad feltetelezni**.
    r = psql(
        stdin_text="""
INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
    SELECT v.id, 'eni', '11111111', true, 'ais' FROM vessel v
     WHERE v.slug = 'test-hajo-3';
"""
    )
    expect_sql_error(r, "23505")
    print("  a partial unique index (ENI a tablan): OK ->", r.stderr.strip().splitlines()[-1][:70])

    # A MEZONKENYI KONFLIKTUS tarolhato (C-1): ket forras, egy mező
    r = psql(
        stdin_text="""
INSERT INTO vessel_data_origin (vessel_id, field_name, origin, value_snapshot, is_current)
    VALUES (1, 'length_m', 'ais', '110.00', true);
INSERT INTO vessel_data_origin (vessel_id, field_name, origin, value_snapshot, is_current)
    VALUES (1, 'length_m', 'operator_claimed', '105.00', true);
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA: a konfliktus nem tarolhato: {r.stderr[-800:]}")
    else:
        rows = psql_tuples(
            "SELECT origin_count, array_length(origins,1) FROM vessel_data_origin_conflicts "
            "WHERE vessel_id=1 AND field_name='length_m';"
        )
        if rows != ["2|2"]:
            raise RuntimeError(f"HIBA: a mezonkenyi konfliktus hibas: {rows}")
        print(f"  a mezonkenyi konfliktus: OK -> {rows[0]}")

    # A BIZONYOSSAGI SZINT szarmaztatott (H-10): a badge nem hazudhat
    r = psql(sql="SELECT computed_verification_level FROM vessel_verification WHERE vessel_id=1;")
    raw = r.stdout.strip()
    lvl = ""
    for ln in raw.splitlines():
        s = ln.strip()
        if s and s != "(1 row)" and not s.startswith("-"):
            lvl = s
    if lvl in ("ais_identified", "ais_partial"):
        print(f"  a vessel_verification nezet: OK -> {lvl}")
    else:
        raise RuntimeError(f"HIBA: a vessel_verification nezet ures vagy hibas -> {lvl!r}")

    # **A BIZONYOSSAGI SZINT mind az 5 erteke elerheto** (a 05 §8.2
    # badge-tablazata; a 2026-11-24-i javitas): a `name_only` (a
    # nevhez kotott forras) es az `unverified` (forras nelkul) is.
    # A `name_only`-hoz egy ures sort_name-ű hajo kell -> a
    # `unverified`-hoz pedig ures nevvel es aktiv ENI-vel (a MMSI
    # AIS-eredetu -> `ais_partial`, nem `unverified`).
    r = psql(
        stdin_text="""
INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code,
                    operating_area, flag_country_code)
VALUES (999999991, 'fust-unverified', '',
        (SELECT code FROM vessel_type LIMIT 1), 'duna',
        (SELECT code FROM country LIMIT 1))
RETURNING id;
"""
    )
    tmp_id = ""
    for ln in r.stdout.strip().splitlines():
        s = ln.strip()
        if s.isdigit():
            tmp_id = s
    if tmp_id:
        r = psql(
            sql=f"SELECT computed_verification_level FROM vessel_verification WHERE vessel_id={tmp_id};"
        )
        ulvl = ""
        for ln in r.stdout.strip().splitlines():
            st = ln.strip()
            if st and st != "(1 row)" and not st.startswith("-"):
                ulvl = st
        if ulvl == "unverified":
            print(f"  a vessel_verification nezet (ures sort_name): OK -> {ulvl}")
        else:
            raise RuntimeError(
                f"HIBA: a vessel_verification nezet ures sort_name-nel nem 'unverified' -> {ulvl!r}"
            )
        # a takaritas: a hajo torlese (a fustteszt utan)
        psql(sql=f"DELETE FROM vessel WHERE id={tmp_id};")
    else:
        raise RuntimeError(f"HIBA: a fustteszt-hajo letrehozasa nem sikerult: {r.stderr[-800:]}")

    # **AZ AZONOSITO-SZINKRON (M-5) ket iranyban:**
    #   vessel -> vessel_identifier (a BEFORE UPDATE trigger)
    #   vessel_identifier -> vessel (az AFTER trigger)
    #
    # **A `0037` UTAN A HIVOJEL IS A LAPOS OSZLOPBA KERUL** ->
    # **a trigger a `is_primary=false` hivojelet is beirja** ->
    # **a lapos `vessel.callsign` oszlop HALOTT volt** ->
    # **a hajoadatlap azonosito panelje ures volt, es a hivojelre
    # kereses soha nem talalt**.
    r = psql(
        stdin_text="""
INSERT INTO vessel_identifier (vessel_id, identifier_type, value, is_primary, origin)
    VALUES (1, 'callsign', 'CALL_1', false, 'ais');
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA: a hivojel INSERT: {r.stderr[-800:]}")
    out = psql(sql="SELECT callsign FROM vessel WHERE id=1;")
    val = ""
    for ln in out.stdout.strip().splitlines():
        s = ln.strip()
        if s and s != "(1 row)" and not s.startswith("-"):
            val = s
    if val != "CALL_1":
        raise RuntimeError(f"HIBA: a hivojel-szinkron (a trigger hatasa): {val!r}")
    print(f"  a hivojel-szinkron (a trigger hatasa): OK -> vessel.callsign = {val!r}")

    # A vessel_identifier -> vessel irany: az UPDATE a vessel_identifier-en
    # a BEFORE UPDATE triggeren keresztul a vessel oszlopaira kerul
    r = psql(
        stdin_text="""
UPDATE vessel_identifier SET value = 'CALL_2'
WHERE vessel_id = 1 AND identifier_type = 'callsign' AND valid_to IS NULL;
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA: a vessel_identifier UPDATE: {r.stderr[-800:]}")
    else:
        out = psql(sql="SELECT callsign FROM vessel WHERE id=1;")
        vv = ""
        for ln in out.stdout.strip().splitlines():
            s = ln.strip()
            if s and s != "(1 row)" and not s.startswith("-"):
                vv = s
        if vv != "CALL_2":
            raise RuntimeError(f"HIBA: a hivojel-szinkron (a trigger hatasa): {vv!r}")
        print(f"  a hivojel-szinkron (az UPDATE utan): OK -> vessel.callsign = {vv!r}")

    # A ROLE-VEDelem (V-N-7 / P1-13): a szerkeszto nem emelheti
    # magat adminna
    r = psql(
        stdin_text="""
UPDATE app_user SET role = 'admin' WHERE email = 'editor@vessel-tracker.local';
"""
    )
    expect_sql_error(r, "P0001")
    msg = " | ".join(r.stderr.strip().splitlines()[-2:])[:90]
    print(f"  a role-vedelem: OK -> {msg}")

    # A DB-SZEREPKOR (a 06 §2.1a / a prof C-4 findingje):
    # a public_api NEM olvashatja az app_user-t (a session-hash nem
    # publikus), az admin_api viszont igen -> a ket szerep hatarai
    # valobban mukodnek.
    r = psql(
        stdin_text="""
SET ROLE public_api;
SELECT count(*) FROM app_user;
"""
    )
    expect_sql_error(r, "42501")
    msg = " | ".join(r.stderr.strip().splitlines()[-2:])[:90]
    print(f"  a public_api nem olvashatja az app_user-t: OK -> {msg}")

    r = psql(
        stdin_text="""
SET ROLE admin_api;
SELECT count(*) FROM app_user;
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA: az admin_api nem olvashatja az app_user-t: {r.stderr[-800:]}")
    else:
        # a password_hash viszont TOGATVA marad
        r2 = psql(
            stdin_text="""
SET ROLE admin_api;
SELECT password_hash FROM app_user LIMIT 1;
"""
        )
        expect_sql_error(r2, "42501")
        msg = " | ".join(r2.stderr.strip().splitlines()[-2:])[:90]
        print(f"  az admin_api a sessiont olvassa, a password_hash-ot nem: OK -> {msg}")

    r = psql(
        stdin_text="""
SET ROLE admin_api;
SELECT count(*) FROM ais_message_raw;
"""
    )
    expect_sql_error(r, "42501")
    print("  az admin_api nem olvashatja a nyers AIS-t: OK")

    # A ROUTE CARGO_TYPES trigger (P1-17): az ismeretlen kodo elbukik
    r = psql(
        stdin_text="""
INSERT INTO route (code, origin_port_id, dest_port_id, cargo_types)
    VALUES ('RT-TEST', 1, 1, ARRAY['NEM_LETEZO_KOD']);
"""
    )
    expect_sql_error(r, "P0001")
    msg = " | ".join(r.stderr.strip().splitlines()[-2:])[:90]
    print(f"  a cargo_types trigger: OK -> {msg}")

    # A feedback status CHECK (P1-16)
    r = psql(
        stdin_text="""
INSERT INTO feedback (category, body, status, handled_at)
    VALUES ('other', 'teszt', 'accepted', NULL);
"""
    )
    expect_sql_error(r, "23514")
    print("  a feedback status CHECK: OK")

    # a slug egyediseg (a mély link, F-CAT-07)
    r = psql(
        stdin_text="""
INSERT INTO vessel (mmsi, slug, vessel_type_code, operating_area, flag_country_code)
    VALUES (244660002, 'test-hajo', 'ERI_8444','duna','HU');
"""
    )
    expect_sql_error(r, "23505")
    print("  a slug unique constraint: OK")

    # a CHECK constraint: a draught_reference csak 'RNW' lehet
    r = psql(
        stdin_text="""
UPDATE vessel SET draught_reference = 'MLWS' WHERE id = 1;
"""
    )
    expect_sql_error(r, "23514")
    print("  a draught_reference CHECK: OK")

    # **az ingest upsert a `vessel` tablan** (a `0036` migracio utan a
    # legutolso pozicio a hajon van -> **a `position` tabla nem ltezik**)
    #
    # **A frissebb nyer:** a regebbi megfigyeles NEM irhatja felul az
    # ujabbat -> **ez a multi-node helyes viselkedése** (a ket
    # telephely atfedese nem veszit adatot).
    #
    # **AZ AZONOS `ts` NEM IRJA FELUL** (a bent levo marad) -> **a
    # determinisztikus eredmeny** (a `position` upsert `ON CONFLICT
    # DO UPDATE` volt -> ott az utolso nyer -> **a viselkeles megvaltozott**,
    # de a gyakorlatban a `ts` millisecondes es kulonbozo -> **az
    # utkozes a gyakorlatban nem fordul elo**).
    r = psql(
        stdin_text="""
UPDATE vessel SET
    last_position_ts = '2026-11-15 10:00:00+00',
    last_sog_mps = 8.2,
    last_geom = 'POINT(19.04 47.50)'
WHERE id = 1 AND (last_position_ts IS NULL OR last_position_ts < '2026-11-15 10:00:00+00');
UPDATE vessel SET
    last_position_ts = '2026-11-15 11:00:00+00',
    last_sog_mps = 9.9
WHERE id = 1 AND (last_position_ts IS NULL OR last_position_ts < '2026-11-15 11:00:00+00');
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA az upsertnel: {r.stderr[-500:]}")
    else:
        rows = psql_tuples("SELECT last_sog_mps = 9.9 FROM vessel WHERE id=1;")
        if rows != ["t"]:
            raise RuntimeError(f"HIBA: a vessel upsert hibas eredmenyt adott: {rows}")
        print("  a vessel upsert: OK (a frissebb pozicio nyer: sog_mps=9.9)")

    # **a regebbi megfigyeles NEM irhatja felul az ujabbat**
    r = psql(
        stdin_text="""
UPDATE vessel SET
    last_position_ts = '2026-11-15 09:00:00+00',
    last_sog_mps = 1.1
WHERE id = 1 AND (last_position_ts IS NULL OR last_position_ts < '2026-11-15 09:00:00+00');
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA a stale upsertnel: {r.stderr[-500:]}")
    else:
        rows = psql_tuples("SELECT last_sog_mps = 9.9 FROM vessel WHERE id=1;")
        if rows != ["t"]:
            raise RuntimeError(f"HIBA: a stale megfigyeles felulirta az ujabb poziciot: {rows}")
        print("  a stale upsert: OK (a regebbi pozicio nem irta felul az ujabbat)")

    # **a `vessel_last_position` nezet a `vessel` soraira mutat**
    rows = psql_tuples("SELECT vessel_id, ts FROM vessel_last_position WHERE vessel_id = 1;")
    if not rows or "2026-11-15" not in rows[0]:
        raise RuntimeError(f"HIBA: a vessel_last_position nezet nem a vessel adatait adja: {rows}")
    print("  a vessel_last_position nezet: OK (a vessel sorara mutat)")

    # a particiok letrejonnek es a TTL funkcio torli a regeket
    r = psql(
        stdin_text="""
CREATE TABLE ais_message_raw_p20260101 PARTITION OF ais_message_raw
    FOR VALUES FROM ('2026-01-01') TO ('2026-02-01');
CREATE TABLE ais_message_raw_p20251101 PARTITION OF ais_message_raw
    FOR VALUES FROM ('2025-11-01') TO ('2025-12-01');
INSERT INTO ais_message_raw (received_at, raw_nmea, msg_type, msg_hash)
    VALUES ('2025-11-15 10:00:00+00', '!AIVDM,1,1,,A,13HOI:0P0000VOHLCnHQKwvL05Ip,0*23', 1,
            decode(md5('test-hash'), 'hex'));
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA a particionnel: {r.stderr[-500:]}")
    else:
        before = psql_tuples("SELECT count(*) FROM ais_message_raw;")
        dropped = psql_tuples("SELECT drop_expired_partitions('ais_message_raw', 14);")
        after = psql_tuples("SELECT count(*) FROM ais_message_raw;")
        if before != ["1"] or after != ["0"] or len(dropped) != 1 or int(dropped[0]) < 1:
            raise RuntimeError(
                f"HIBA: a particio TTL eredmenye hibas: {before}, {dropped}, {after}"
            )
        print(
            f"  a particio + TTL: OK (sorok: {before[0]} -> {after[0]}, "
            f"eldobott particiok: {dropped[0]})"
        )

    # az audit trigger
    r = psql(
        stdin_text="""
UPDATE vessel SET length_m = 111.0 WHERE id = 1;
"""
    )
    if r.returncode != 0:
        raise RuntimeError(f"HIBA az audit trigger-nel: {r.stderr[-500:]}")
    else:
        rows = psql_tuples(
            "SELECT action = 'UPDATE' AND (before->>'length_m')::numeric = 110 "
            "AND (after->>'length_m')::numeric = 111 FROM audit_log ORDER BY id DESC LIMIT 1;"
        )
        if rows != ["t"]:
            raise RuntimeError(f"HIBA: az audit trigger hibas eredmenyt adott: {rows}")
        print("  az audit trigger: OK (length_m: 110 -> 111)")

    # a fuggveny letezik
    fns = psql_tuples(
        "SELECT proname FROM pg_proc WHERE proname IN "
        "('set_updated_at','audit_row_change','drop_expired_partitions',"
        "'sync_vessel_sort_name','sync_vessel_identifiers','sync_vessel_from_identifiers') "
        "ORDER BY proname;"
    )
    if set(fns) != {
        "set_updated_at",
        "audit_row_change",
        "drop_expired_partitions",
        "sync_vessel_sort_name",
        "sync_vessel_identifiers",
        "sync_vessel_from_identifiers",
    }:
        raise RuntimeError(f"HIBA: hianyzo adatbazis-fuggvenyek: {fns}")
    # --- a referenciaadatok seed ellenorzese (a 2026-11-22, a
    # meresi adat utan) ---
    # A schema a seed nelkul hasznalhatatlan: a `vessel_type_i18n`
    # a `language`-re mutat, es a `vessel.vessel_type_code` a
    # `vessel_type`-ra -> az ingest (a tipus kitoltes) elhal.
    r = psql_tuples("""
SELECT
  (SELECT count(*) FROM language),
  (SELECT count(*) FROM vessel_type),
  (SELECT count(*) FROM vessel_type_i18n),
  (SELECT count(*) FROM country),
  (SELECT count(*) FROM waterway),
  (SELECT count(*) FROM river_section),
  (SELECT count(*) FROM basin),
  (SELECT count(*) FROM cargo_type),
  (SELECT count(*) FROM operator),
  (SELECT count(*) FROM data_source);
""")
    if r:
        print(
            "  a referenciaadatok (nyelv|tipus|tipusnev|orszag|vizszonyat|"
            "szakasz|medence|teher|uzemelteto|forras):",
            r[0],
        )
    else:
        raise RuntimeError("HIBA: a referenciaadatok nem olvashatok")

    r = psql_tuples(
        "SELECT count(*) FROM vessel_type_i18n WHERE lang='hu' AND name IS NOT NULL AND name != '';"
    )
    print(f"  a magyar hajotipus-nevek: {r[0] if r else '0'}")

    # a tipus-kod -> a magyar nev mukodik-e (a F-CAT-08)
    r = psql_tuples("""
SELECT vt.ais_type_code || ' = ' || vti.name
FROM vessel_type vt JOIN vessel_type_i18n vti
  ON vti.vessel_type_code = vt.code AND vti.lang = 'hu'
WHERE vt.ais_type_code IN (8444, 8443, 8440, 8000, 60, 80, 8450)
ORDER BY vt.ais_type_code;
""")
    print(f"  a meresi tipusok magyar neve: {r}")

    print(f"  a DB-fuggvenyek: {fns}")


if __name__ == "__main__":
    sys.exit(main())
