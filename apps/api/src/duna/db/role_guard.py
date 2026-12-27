"""Közös SQL-feltételek a korlátozott LOGIN/NOLOGIN szerepkör-párokhoz.

A külön jogosultságú kapcsolatok (feedback review, megosztott feedback
limiter, fordítás-olvasó, szerkesztői bejelentkezés) ugyanazt az
alapellenőrzést végzik a `pg_roles`/`pg_auth_members`/`pg_class`
katalógusokon: a LOGIN szerepkör csak a cél NOLOGIN szerepkörrel
rendelkezik, egyikük sem privilegizált, és nem érhetnek el a megengedett
objektumokon kívül mást. Ezek a függvények adják a közös SQL-részeket.
"""

from __future__ import annotations


def restricted_role_pair_sql(login: str = "login", caller: str = "caller") -> str:
    """A LOGIN/NOLOGIN szerepkör-pár alap korlátozottsági feltételei.

    - a `login` LOGIN szerepkör, a `caller` NOLOGIN;
    - egyik sem privilegizált (`super`/`createdb`/`createrole`/
      `replication`/`bypassrls`/`inherit`);
    - a `login` csak a `caller` tagja (`set_option`, nem `admin_option`),
      más tagsága nincs, és a `caller` sem tagja másnak;
    - egyikük sem hozhat létre adatbázist vagy sémát.
    """
    return f"""(
        {login}.rolcanlogin AND NOT (
            {login}.rolsuper OR {login}.rolcreatedb OR {login}.rolcreaterole
            OR {login}.rolreplication OR {login}.rolbypassrls OR {login}.rolinherit
        )
        AND NOT (
            {caller}.rolcanlogin OR {caller}.rolsuper OR {caller}.rolcreatedb
            OR {caller}.rolcreaterole OR {caller}.rolreplication
            OR {caller}.rolbypassrls OR {caller}.rolinherit
        )
        AND EXISTS (
            SELECT 1 FROM pg_catalog.pg_auth_members m
            WHERE m.member = {login}.oid AND m.roleid = {caller}.oid
              AND NOT m.admin_option AND m.set_option
        )
        AND NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_auth_members m
            WHERE (m.member = {login}.oid AND m.roleid <> {caller}.oid)
               OR m.member = {caller}.oid
        )
        AND NOT pg_catalog.has_database_privilege({login}.oid, current_database(), 'CREATE')
        AND NOT pg_catalog.has_database_privilege({caller}.oid, current_database(), 'CREATE')
        AND NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_namespace n
            WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
              AND (pg_catalog.has_schema_privilege({login}.oid, n.oid, 'CREATE')
                OR pg_catalog.has_schema_privilege({caller}.oid, n.oid, 'CREATE'))
        )
    )"""


def relation_privilege_guard_sql(
    *,
    login: str = "login",
    caller: str = "caller",
    allowed_tables: tuple[str, ...] = (),
) -> str:
    """Egyik szerepkör sem érhet el táblát/oszlopot/szekvenciát a megengedetteken kívül.

    Az `allowed_tables` elemei `schema.table` alakú nevek; ezeken
    bármilyen tábla- vagy oszlopjogosultság megengedett (a szűkebb
    jogosultságot a hívó külön ellenőrzi).
    """
    excluded = ""
    if allowed_tables:
        names = ", ".join(f"pg_catalog.to_regclass('{name}')" for name in allowed_tables)
        excluded = f"AND c.oid NOT IN ({names})"
    return f"""(
        NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
              {excluded}
              AND (
                (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                    pg_catalog.has_table_privilege(
                        {login}.oid, c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                    OR pg_catalog.has_any_column_privilege(
                        {login}.oid, c.oid, 'SELECT, INSERT, UPDATE, REFERENCES')
                    OR pg_catalog.has_table_privilege(
                        {caller}.oid, c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                    OR pg_catalog.has_any_column_privilege(
                        {caller}.oid, c.oid, 'SELECT, INSERT, UPDATE, REFERENCES')
                ))
                OR (c.relkind = 'S' AND (
                    pg_catalog.has_sequence_privilege(
                        {login}.oid, c.oid, 'USAGE, SELECT, UPDATE')
                    OR pg_catalog.has_sequence_privilege(
                        {caller}.oid, c.oid, 'USAGE, SELECT, UPDATE')
                ))
              )
        )
    )"""


def role_dependency_guard_sql(login: str = "login", caller: str = "caller") -> str:
    """A szerepkörökhöz nem tartozhat váratlan objektum-tulajdonjog/függőség."""
    return f"""(
        NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_shdepend d
            WHERE d.refclassid = 'pg_catalog.pg_authid'::pg_catalog.regclass
              AND d.refobjid IN ({login}.oid, {caller}.oid)
              AND d.deptype IN ('a', 'o')
              AND d.dbid IN (
                  0, (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
              )
              AND d.classid NOT IN (
                  'pg_catalog.pg_database'::pg_catalog.regclass,
                  'pg_catalog.pg_class'::pg_catalog.regclass,
                  'pg_catalog.pg_namespace'::pg_catalog.regclass,
                  'pg_catalog.pg_proc'::pg_catalog.regclass
              )
        )
    )"""
