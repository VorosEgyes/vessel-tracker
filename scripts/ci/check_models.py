#!/usr/bin/env python3
"""Az ORM modellek és nézetek ellenőrzése a DB-sémához (a 03 §5.1a).

**A `03` szerint a `db/models.py` a `02`-es terv ORM-reprezentációja**,
és **a séma migrációkból generálódik** → **nincs kézi másolat.**
Egyelőre a modellek kézzel vannak megírva → **ez a script ellenőrzi,
hogy a kézi modellek megfelelnek a valós sémának.**

**Miért kell:** a kézi modellek könnyen elcsúsznak (a `country.name`
vs. `name_local`, az `operator.legal_name`, a `port` nevének a
`port_i18n`-ben való léte) → **ez a hiba a runtime-ban (a `INSERT`/
`SELECT` elbukik) jelenik meg, nem a tesztben** → **a CI-ban fut,
a `just check` részeként.**

**Amit ellenőriz** a `models.py` + `views.py` által definiált
relációkra a migrált DB-vel szemben:
- a reláció létezését;
- az oszlopok KÉTIRÁNYÚ egyezését (a modell oszlopa a DB-ben, és a
  DB oszlopa a modellben — a DB-only oszlop is hiba);
- a típus egyezését (a PostgreSQL `format_type`-tal, normalizálva);
- a nullabilitás tényleges egyezését (tábláknál; a nézeteken a DB
  `attnotnull` mindig hamis, ezért ott nem ellenőrzött);
- az elsődleges kulcs egyezését (`pg_index`, csak tábláknál).

**Amit NEM tekint hibának:** a DB-ben lévő, modell nélküli relációkat
(a teljes sémában sok referencia- és naplótábla van, amit az ORM
szándékosan nem ír le) — ezek számát az összegző sor jelzi.

**A forrás:** a `just db-migrate` utáni valós PostgreSQL
(`pg_class`/`pg_attribute`) → **a `pg_cron`/a preprocesszorok nem
számítanak** (a PostGIS nélküli DB-ben a `geometry(...)` oszlop `text`,
ezt a típus-összevetés elfogadja).

Hasznalat:
    just models-check
"""

from __future__ import annotations

import os
import re
import sys

# **az ORM modellek és a nézetek betöltése** (a `Base.metadata` a forrás)
from duna.db import views as _views  # noqa: F401
from duna.db.models import Base

# a PostgreSQL relkind, ami nézet (nem tábla: nincs PK és tényleges NOT NULL)
_VIEW_KINDS = frozenset({"v", "m"})


def normalize_type(type_name: str) -> str:
    """A típusnév normalizálása az összevetéshez.

    A `format_type` (DB) és a SQLAlchemy `compile` (modell) eltérő
    írásmódját egységesíti: kisbetű, a szóközök a zárójelek körül
    eltűnnek, a `character(n)` → `char(n)`, a `character varying` →
    `varchar`, a méret nélküli `varchar` → `text` (a sémában a
    szöveges oszlopok `text`-ek).
    """
    name = re.sub(r"\s+", " ", type_name.strip().lower())
    name = re.sub(r"\s*\(\s*", "(", name)
    name = re.sub(r"\s*\)", ")", name)
    name = re.sub(r"\s*,\s*", ",", name)
    name = name.replace("character varying", "varchar")
    name = name.replace("character(", "char(")
    if name == "varchar":
        name = "text"
    return name


def _types_match(model_type: str, db_type: str) -> bool:
    """A modell- és a DB-típus egyezése.

    **PostGIS nélküli DB:** a `0001` preprocesszora a `geometry(...)`
    oszlopokat `text`-re cseréli → a modell `geometry(...)` típusa
    ilyen DB-oszloppal is egyezőnek számít. PostGIS-os DB-ben a
    `geometry(...)` típusnak (típussal és SRID-dal) pontosan kell
    egyeznie.
    """
    if model_type == db_type:
        return True
    return model_type.startswith("geometry(") and db_type == "text"


def db_schema() -> tuple[
    dict[str, dict[str, tuple[str, bool]]], dict[str, set[str]], dict[str, str]
]:
    """A valós DB relációi, oszlopai (típussal, NOT NULL jelöléssel), PK-i és relkindjei.

    **A DB-ből olvasunk** (nem a fájlból) → **a migráció utáni valós
    állapotot ellenőrizzük** → **a `pg_cron`/a preprocesszorok
    nem befolyásolják** (azok nem oszlopokat hoznak létre).

    **A visszatérés:** `({reláció: {oszlop: (típus, not_null)}},
    {reláció: {pk_oszlop}}, {reláció: relkind})`.
    """
    import sqlalchemy as sa

    from duna.config import Settings

    settings = Settings()
    engine = sa.create_engine(settings.sync_database_url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT c.relname, c.relkind, a.attname, "
                    "format_type(a.atttypid, a.atttypmod), a.attnotnull "
                    "FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_attribute a ON a.attrelid = c.oid "
                    "WHERE n.nspname = 'public' "
                    "AND c.relkind IN ('r', 'p', 'v', 'm') "
                    "AND a.attnum > 0 AND NOT a.attisdropped "
                    "ORDER BY c.relname, a.attnum"
                )
            ).all()
            # **az elsődleges kulcsok** (a `pg_index` a partícionált
            # tábla PK-ját is hozza) -> **a modell PK-jával összevetjük**
            primary_key_rows = conn.execute(
                sa.text(
                    "SELECT c.relname AS table_name, a.attname AS column_name "
                    "FROM pg_index i "
                    "JOIN pg_class c ON c.oid = i.indrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY(i.indkey) "
                    "WHERE i.indisprimary AND n.nspname = 'public' "
                    "ORDER BY c.relname, a.attname"
                )
            ).all()
    finally:
        engine.dispose()

    relations: dict[str, dict[str, tuple[str, bool]]] = {}
    kinds: dict[str, str] = {}
    for relname, relkind, column_name, data_type, not_null in rows:
        kinds[relname] = relkind
        relations.setdefault(relname, {})[column_name] = (
            normalize_type(data_type),
            bool(not_null),
        )
    primary_keys: dict[str, set[str]] = {}
    for table_name, column_name in primary_key_rows:
        primary_keys.setdefault(table_name, set()).add(column_name)
    return relations, primary_keys, kinds


def model_tables() -> dict[str, dict[str, tuple[str, bool]]]:
    """A `models.py`-ben és a `views.py`-ban definiált relációk oszlopai.

    **A visszatérés:** `{reláció: {oszlop: (típus, nullable)}}` a
    PostgreSQL dialektusra fordított és normalizált típussal.
    """
    from sqlalchemy.dialects import postgresql

    dialect = postgresql.dialect()
    tables: dict[str, dict[str, tuple[str, bool]]] = {}
    for table in Base.metadata.tables.values():
        tables[table.name] = {
            col.name: (
                normalize_type(col.type.compile(dialect=dialect)),
                bool(col.nullable),
            )
            for col in table.columns
        }
    return tables


def model_primary_keys() -> dict[str, set[str]]:
    """A `models.py`-ben definiált ORM-táblák elsődleges kulcsai.

    **A visszatérés:** `{tabla: {pk_oszlop}}`.
    """
    return {
        table.name: {col.name for col in table.primary_key.columns}
        for table in Base.metadata.tables.values()
    }


def main() -> int:
    """A modellek ellenőrzése."""
    original_url = os.environ.get("DATABASE_URL")
    if not original_url:
        if __package__:
            from .run_integration import _run_migrations, _start_pgserver
        else:
            from run_integration import _run_migrations, _start_pgserver

        try:
            os.environ["DATABASE_URL"] = _start_pgserver()
            _run_migrations()
            return _check_models()
        finally:
            if original_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = original_url
    return _check_models()


def _check_models() -> int:
    db, db_primary_keys, db_kinds = db_schema()
    models = model_tables()
    model_pks = model_primary_keys()

    errors: list[str] = []
    table_count = 0
    view_count = 0
    pk_count = 0

    for name in sorted(models):
        if name not in db:
            errors.append(f"a modellben van, a DB-ben nincs: {name}")
            continue

        is_view = db_kinds.get(name, "r") in _VIEW_KINDS
        if is_view:
            view_count += 1
        else:
            table_count += 1

        model_columns = models[name]
        db_columns = db[name]

        # --- 1) a modell oszlopai legyenek a DB oszlopai ---
        # (a modell egy oszlopa, ami a DB-ben nincs -> az `INSERT`/`SELECT`
        # elbukna: pl. a `country.name` vs. a `name_local`)
        missing_in_db = set(model_columns) - set(db_columns)
        if missing_in_db:
            errors.append(
                f"a {name} modell oszlopa nincs a DB-ben: {', '.join(sorted(missing_in_db))}"
            )

        # --- 2) a DB oszlopai legyenek a modellben ---
        # (a DB-only oszlop -> a modellből hiányzik; a teljes séma
        # lefedi a modellek oszlopait)
        extra_in_db = set(db_columns) - set(model_columns)
        if extra_in_db:
            errors.append(
                f"a {name} DB oszlopa nincs a modellben: {', '.join(sorted(extra_in_db))}"
            )

        # --- 3) a közös oszlopok típusa és nullabilitása ---
        for column_name in sorted(set(model_columns) & set(db_columns)):
            model_type, model_nullable = model_columns[column_name]
            db_type, db_not_null = db_columns[column_name]
            if not _types_match(model_type, db_type):
                errors.append(
                    f"a {name}.{column_name} típusa eltér: a modellben "
                    f"{model_type}, a DB-ben {db_type}"
                )
            if not is_view and model_nullable == db_not_null:
                errors.append(
                    f"a {name}.{column_name} nullabilitása eltér: a modellben "
                    f"{'nullable' if model_nullable else 'NOT NULL'}, a DB-ben "
                    f"{'NOT NULL' if db_not_null else 'nullable'}"
                )

        # --- 4) az elsődleges kulcs egyezzen a DB kulcsával ---
        # (a rossz PK -> az `INSERT`/`UPDATE`/`DELETE` más sorokat érint
        # vagy elbukik: pl. a `vessel_ownership`; a nézeteken nincs PK)
        if not is_view:
            pk_count += 1
            expected_pk = model_pks.get(name, set())
            actual_pk = db_primary_keys.get(name, set())
            if expected_pk != actual_pk:
                errors.append(
                    f"a {name} elsődleges kulcsa eltér: a modellben "
                    f"({', '.join(sorted(expected_pk))}), a DB-ben "
                    f"({', '.join(sorted(actual_pk))})"
                )

    # a DB-ben lévő, modell nélküli relációk nem hibák (az ORM szándékosan
    # csak a törzstáblákat és a két nézetet írja le) -> csak összegzés
    db_only = set(db) - set(models)

    if errors:
        print("A MODELLEK NEM MEGFELELOEK A SEMAHoz:")
        for e in errors:
            print(f"  - {e}")
        print()
        print(
            "**A `db/models.py` a `02` DDL ORM-reprezentacioja** -> "
            "a `models.py`-ben a hianyz oszlopot hozzá kell adni "
            "(a `03` §5.1a)."
        )
        return 1

    print(
        f"a modellek megfelelnek a semanak ({table_count} tabla, "
        f"{view_count} nezet, {sum(len(c) for c in models.values())} oszlop, "
        f"{pk_count} elsodleges kulcs; {len(db_only)} DB-only relacio)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
