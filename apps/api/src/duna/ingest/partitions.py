"""UTC hónaphatárok szerinti partíciók létrehozása a betöltés előtt."""

from __future__ import annotations

import datetime as dt
import re

from sqlalchemy import Connection, text

# **a partícionált táblák és a particiok oszlopa** (a 02 §5.1)
PARTITIONED_TABLES = {
    "position": "ts",
    "ais_message_raw": "received_at",
    "water_level": "ts",
}

_MONTH_RE = re.compile(r"[0-9]{6}\Z")


def _month_bounds(ym: str) -> tuple[str, str]:
    """**A `YYYYMM` -> a hatarok** (a `FROM`/`TO` szovege).

    A kezdőpont befoglaló, a végpont kizáró.
    """
    if not _MONTH_RE.fullmatch(ym):
        raise ValueError(f"érvénytelen hónap, YYYYMM szükséges: {ym!r}")
    year = int(ym[:4])
    month = int(ym[4:])
    start = dt.date(year, month, 1)
    end = dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)
    return start.isoformat(), end.isoformat()


def ensure_partitions(
    conn: Connection,
    table: str,
    months: list[str],
    *,
    schema: str = "public",
) -> list[str]:
    """**A havi partíciók létrehozása** (ha még nincsenek).

    **A visszatérés:** a létrehozott partíciók neve.

    Az ütköző nevű objektum vagy eltérő partícióhatár hibát okoz.
    A default partícióban lévő, az új tartományba eső sorokat a
    PostgreSQL nem helyezi át automatikusan; ilyenkor a létrehozás hibázik.
    """
    if table not in PARTITIONED_TABLES:
        raise ValueError(f"nem particionalt tabla: {table}")

    bounds = [(ym, *_month_bounds(ym)) for ym in sorted(set(months))]
    if not bounds:
        return []

    quote = conn.dialect.identifier_preparer.quote_identifier
    parent = f"{quote(schema)}.{quote(table)}"
    conn.execute(text(f"LOCK TABLE {parent} IN ACCESS EXCLUSIVE MODE"))

    created: list[str] = []
    for ym, start, end in bounds:
        name = f"{table}_p{ym}01"
        existing = conn.execute(
            text("""
                SELECT child.relkind, inherited.inhparent = parent.oid AS is_child,
                       pg_get_expr(child.relpartbound, child.oid) AS bounds
                  FROM pg_class child
                  JOIN pg_namespace ns ON ns.oid = child.relnamespace
                  JOIN pg_class parent ON parent.relname = :table
                  JOIN pg_namespace pns ON pns.oid = parent.relnamespace AND pns.nspname = :schema
                  LEFT JOIN pg_inherits inherited
                    ON inherited.inhrelid = child.oid AND inherited.inhparent = parent.oid
                 WHERE ns.nspname = :schema AND child.relname = :name
            """),
            {"schema": schema, "table": table, "name": name},
        ).first()
        if existing:
            match = re.fullmatch(
                r"FOR VALUES FROM \('([^']+)'\) TO \('([^']+)'\)", existing.bounds or ""
            )
            if existing.relkind != "r" or not existing.is_child or match is None:
                raise ValueError(f"ütköző objektum vagy nem megfelelő partíció: {schema}.{name}")
            correct = conn.execute(
                text(
                    "SELECT CAST(:actual_start AS timestamptz) = CAST(:expected_start AS timestamptz)"
                    " AND CAST(:actual_end AS timestamptz) = CAST(:expected_end AS timestamptz)"
                ),
                {
                    "actual_start": match[1],
                    "actual_end": match[2],
                    "expected_start": f"{start} 00:00:00+00",
                    "expected_end": f"{end} 00:00:00+00",
                },
            ).scalar_one()
            if not correct:
                raise ValueError(f"eltérő partícióhatár: {schema}.{name}: {existing.bounds}")
            continue
        conn.execute(
            text(
                f"CREATE TABLE {quote(schema)}.{quote(name)} PARTITION OF {parent} "
                f"FOR VALUES FROM ('{start} 00:00:00+00') TO ('{end} 00:00:00+00')"
            )
        )
        created.append(name)
    return created


def months_between(start: dt.datetime, end: dt.datetime) -> list[str]:
    """**A `start` és az `end` közötti hónapok** (`YYYYMM`).

    Az időzóna nélküli datetime értékek UTC-t jelentenek.
    """
    start = start.replace(tzinfo=dt.UTC) if start.tzinfo is None else start.astimezone(dt.UTC)
    end = end.replace(tzinfo=dt.UTC) if end.tzinfo is None else end.astimezone(dt.UTC)
    if end < start:
        raise ValueError("a kezdő időpont későbbi a végénél")
    months: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}{month:02d}")
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return months
