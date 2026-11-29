"""Mark newly provisioned accounts that must change their password."""

from alembic import op

revision = "20261128_0007"
down_revision = "20261128_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE app_user ADD COLUMN password_change_required boolean NOT NULL DEFAULT false"
    )
    op.execute("GRANT SELECT (password_change_required) ON app_user TO vt_session_reader")


def downgrade() -> None:
    op.execute("REVOKE SELECT (password_change_required) ON app_user FROM vt_session_reader")
    op.execute("ALTER TABLE app_user DROP COLUMN password_change_required")
