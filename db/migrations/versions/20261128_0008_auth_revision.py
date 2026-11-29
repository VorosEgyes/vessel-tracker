"""Invalidate verified credentials after authentication-related account changes."""

from alembic import op

revision = "20261128_0008"
down_revision = "20261128_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE app_user ADD COLUMN auth_revision bigint NOT NULL DEFAULT 0 "
        "CHECK (auth_revision >= 0)"
    )
    op.execute("""
        CREATE FUNCTION update_auth_revision() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF ROW(NEW.email, NEW.auth_provider, NEW.auth_subject, NEW.password_hash,
                   NEW.status, NEW.role, NEW.password_change_required)
               IS DISTINCT FROM
               ROW(OLD.email, OLD.auth_provider, OLD.auth_subject, OLD.password_hash,
                   OLD.status, OLD.role, OLD.password_change_required) THEN
                NEW.auth_revision := OLD.auth_revision + 1;
            ELSE
                NEW.auth_revision := OLD.auth_revision;
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER zzz_app_user_auth_revision
        BEFORE UPDATE ON app_user FOR EACH ROW EXECUTE FUNCTION update_auth_revision()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER zzz_app_user_auth_revision ON app_user")
    op.execute("DROP FUNCTION update_auth_revision()")
    op.execute("ALTER TABLE app_user DROP COLUMN auth_revision")
