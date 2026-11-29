"""Allow the isolated login role to find a local credential by email."""

from alembic import op

revision = "20261128_0011"
down_revision = "20261128_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF has_column_privilege('vt_login_session', 'app_user', 'email', 'SELECT') THEN
                RAISE EXCEPTION 'vt_login_session already has email read privilege';
            END IF;
        END
        $$
    """)
    op.execute("GRANT SELECT (email) ON app_user TO vt_login_session")


def downgrade() -> None:
    op.execute("REVOKE SELECT (email) ON app_user FROM vt_login_session")
