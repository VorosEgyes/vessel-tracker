import os
import sys
from uuid import uuid4

import pytest
import sqlalchemy as sa
from scripts.bootstrap_local_admin import create_first_admin, main

from duna.services.passwords import hash_password, verify_password

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.fixture
def operator_connection():
    url = sa.engine.make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql+psycopg")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()
    engine.dispose()


def test_initial_admin_is_created_once_without_a_session(operator_connection):
    encoded = hash_password("a sufficiently long test password")
    user_id = create_first_admin(operator_connection, "  FIRST@EXAMPLE.ORG  ", encoded)
    row = operator_connection.execute(
        sa.text("""
            SELECT email, auth_provider, role, status, password_hash,
                   session_token_hash, session_expires_at, password_change_required
            FROM app_user WHERE id = :id
        """),
        {"id": user_id},
    ).one()
    assert row[:4] == ("first@example.org", "local", "admin", "active")
    assert verify_password("a sufficiently long test password", row.password_hash)
    assert row.session_token_hash is None and row.session_expires_at is None
    assert row.password_change_required is True
    audit = operator_connection.execute(
        sa.text("""
            SELECT actor_id, action, entity_type, entity_id, before, after
            FROM audit_log WHERE entity_type = 'app_user' AND entity_id = :id
        """),
        {"id": user_id},
    ).one()
    assert audit[:5] == (None, "INSERT", "app_user", user_id, None)
    assert audit.after == {
        "operation": "bootstrap_first_admin",
        "database_session_user": operator_connection.scalar(sa.text("SELECT session_user")),
        "auth_provider": "local",
        "role": "admin",
    }
    with pytest.raises(ValueError, match="already exists"):
        create_first_admin(operator_connection, "another@example.org", encoded)


def test_disabled_admin_also_prevents_bootstrap(operator_connection):
    operator_connection.execute(
        sa.text(
            "INSERT INTO app_user (auth_provider, role, status) "
            "VALUES ('oidc', 'admin', 'disabled')"
        )
    )
    with pytest.raises(ValueError, match="already exists"):
        create_first_admin(operator_connection, "another@example.org", "unused")


def test_bootstrap_locks_out_concurrent_account_creation(operator_connection):
    create_first_admin(operator_connection, "first@example.org", "unused")
    engine = operator_connection.engine
    with engine.connect() as concurrent, concurrent.begin():
        concurrent.exec_driver_sql("SET LOCAL lock_timeout = '100ms'")
        with pytest.raises(sa.exc.OperationalError) as error:
            concurrent.execute(
                sa.text("INSERT INTO app_user (auth_provider, role) VALUES ('oidc', 'admin')")
            )
        assert error.value.orig.sqlstate == "55P03"


def test_interactive_command_creates_account_without_echoing_password(
    operator_connection, monkeypatch, capsys
):
    email = f"bootstrap-{uuid4().hex}@example.org"
    password = "a sufficiently long test password"
    monkeypatch.setenv("VT_BOOTSTRAP_DATABASE_URL", os.environ["DATABASE_URL"])
    monkeypatch.setattr(sys, "argv", ["bootstrap", "--email", email])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: password)
    try:
        assert main() == 0
        out = capsys.readouterr()
        assert password not in out.out + out.err
        row = operator_connection.execute(
            sa.text("SELECT password_hash, session_token_hash FROM app_user WHERE email = :email"),
            {"email": email},
        ).one()
        assert verify_password(password, row.password_hash)
        assert row.session_token_hash is None
    finally:
        with operator_connection.engine.begin() as conn:
            conn.execute(
                sa.text("""
                    DELETE FROM audit_log WHERE entity_type = 'app_user'
                    AND entity_id = (SELECT id FROM app_user WHERE email = :email)
                    AND after ->> 'operation' = 'bootstrap_first_admin'
                """),
                {"email": email},
            )
            conn.execute(sa.text("DELETE FROM app_user WHERE email = :email"), {"email": email})


def test_audit_failure_rolls_back_first_admin(operator_connection, monkeypatch):
    execute = operator_connection.execute

    def failing_audit(statement, *args, **kwargs):
        if "INSERT INTO audit_log" in str(statement):
            raise RuntimeError("injected audit failure")
        return execute(statement, *args, **kwargs)

    monkeypatch.setattr(operator_connection, "execute", failing_audit)
    email = f"rollback-{uuid4().hex}@example.org"
    with pytest.raises(RuntimeError, match="audit failure"), operator_connection.begin_nested():
        create_first_admin(operator_connection, email, "unused")
    assert (
        operator_connection.scalar(
            sa.text("SELECT count(*) FROM app_user WHERE email = :email"), {"email": email}
        )
        == 0
    )


@pytest.mark.parametrize("email", ["", "no-at", "@example.org", "name@", "a b@example.org"])
def test_invalid_email_is_rejected(operator_connection, email):
    with pytest.raises(ValueError, match="email"):
        create_first_admin(operator_connection, email, "unused")
