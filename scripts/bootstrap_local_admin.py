"""Create the first human admin using an explicitly supplied operator connection."""

import argparse
import getpass
import os
import sys
import warnings

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from duna.services.credentials import normalize_local_email
from duna.services.passwords import hash_password


def create_first_admin(conn: Connection, email: str, password_hash: str) -> int:
    """Insert one initial admin; the caller owns the transaction."""
    email = normalize_local_email(email)

    conn.exec_driver_sql("LOCK TABLE app_user IN SHARE ROW EXCLUSIVE MODE")
    if conn.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM app_user WHERE role = 'admin' "
            "AND auth_provider <> 'system')"
        )
    ):
        raise ValueError("A human administrator already exists; no account was changed")
    result = conn.execute(
        sa.text("""
            INSERT INTO app_user
                (email, auth_provider, role, password_hash, status, password_change_required)
            VALUES (:email, 'local', 'admin', :password_hash, 'active', true)
            RETURNING id
        """),
        {"email": email, "password_hash": password_hash},
    ).scalar_one()
    conn.execute(
        sa.text("""
            INSERT INTO audit_log (actor_id, action, entity_type, entity_id, after)
            VALUES (
                NULL, 'INSERT', 'app_user', :user_id,
                jsonb_build_object(
                    'operation', 'bootstrap_first_admin',
                    'database_session_user', session_user,
                    'auth_provider', 'local',
                    'role', 'admin'
                )
            )
        """),
        {"user_id": result},
    )
    return int(result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True, help="Email address for the initial admin")
    args = parser.parse_args()
    url = os.environ.get("VT_BOOTSTRAP_DATABASE_URL")
    if not url:
        parser.error("VT_BOOTSTRAP_DATABASE_URL must specify the operator database connection")
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        parser.error("An interactive terminal is required for password entry")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Password: ")
            confirmation = getpass.getpass("Repeat password: ")
        if password != confirmation:
            raise ValueError("Passwords do not match")
        password_hash = hash_password(password)
        db_url = sa.engine.make_url(url)
        if db_url.get_backend_name() != "postgresql":
            raise ValueError("The operator connection must target PostgreSQL")
        db_url = db_url.set(drivername="postgresql+psycopg")
        engine = sa.create_engine(db_url, poolclass=sa.pool.NullPool, hide_parameters=True)
        try:
            with engine.begin() as conn:
                user_id = create_first_admin(conn, args.email, password_hash)
        finally:
            engine.dispose()
    except (ValueError, getpass.GetPassWarning) as exc:
        print(f"Admin creation failed: {exc}", file=sys.stderr)
        return 1
    except sa.exc.SQLAlchemyError as exc:
        print(f"Admin creation failed: {type(exc).__name__}", file=sys.stderr)
        return 1

    print(f"Initial local administrator created (id {user_id}); no session was created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
