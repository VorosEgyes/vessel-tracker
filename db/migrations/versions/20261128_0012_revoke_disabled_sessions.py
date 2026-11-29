"""Invalidate existing sessions and revoke sessions whenever an account is disabled."""

from alembic import op

revision = "20261128_0012"
down_revision = "20261128_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION revoke_disabled_user_session() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.status = 'disabled' THEN
                NEW.session_token_hash := NULL;
                NEW.session_expires_at := NULL;
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER app_user_revoke_disabled_session
        BEFORE INSERT OR UPDATE ON app_user
        FOR EACH ROW EXECUTE FUNCTION revoke_disabled_user_session()
    """)
    op.execute("""
        UPDATE app_user SET session_token_hash = NULL, session_expires_at = NULL
        WHERE session_token_hash IS NOT NULL OR session_expires_at IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER app_user_revoke_disabled_session ON app_user")
    op.execute("DROP FUNCTION revoke_disabled_user_session()")
