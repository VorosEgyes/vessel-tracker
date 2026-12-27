"""A közös szerepkör-ellenőrző SQL-építők tesztjei."""

from __future__ import annotations

from duna.db.role_guard import (
    relation_privilege_guard_sql,
    restricted_role_pair_sql,
    role_dependency_guard_sql,
)


def test_restricted_role_pair_uses_custom_aliases() -> None:
    sql = restricted_role_pair_sql(login="login", caller="target")

    assert "login.rolcanlogin" in sql
    assert "target.rolcanlogin" in sql
    assert "m.member = login.oid AND m.roleid = target.oid" in sql
    assert "pg_catalog.has_database_privilege(login.oid" in sql
    assert "pg_catalog.has_schema_privilege(target.oid" in sql


def test_restricted_role_pair_rejects_all_privileged_flags() -> None:
    sql = restricted_role_pair_sql()

    for flag in (
        "rolsuper",
        "rolcreatedb",
        "rolcreaterole",
        "rolreplication",
        "rolbypassrls",
        "rolinherit",
    ):
        assert f"login.{flag}" in sql
        assert f"caller.{flag}" in sql


def test_relation_guard_excludes_only_the_allowed_table() -> None:
    sql = relation_privilege_guard_sql(allowed_tables=("public.feedback_attempt_limit",))

    assert "c.oid NOT IN (pg_catalog.to_regclass('public.feedback_attempt_limit'))" in sql
    assert "has_table_privilege" in sql
    assert "has_any_column_privilege" in sql
    assert "has_sequence_privilege" in sql


def test_relation_guard_without_allowed_tables_has_no_exclusion() -> None:
    sql = relation_privilege_guard_sql()

    assert "NOT IN" not in sql
    assert "pg_catalog.to_regclass" not in sql


def test_role_dependency_guard_checks_ownership_and_privileges_only() -> None:
    sql = role_dependency_guard_sql()

    assert "pg_catalog.pg_shdepend" in sql
    assert "pg_catalog.pg_authid" in sql
    assert "d.deptype IN ('a', 'o')" in sql
    assert "pg_catalog.pg_proc" in sql
