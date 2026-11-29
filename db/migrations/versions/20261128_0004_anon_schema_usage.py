"""Allow the feedback-only role to resolve objects in the public schema."""

from alembic import op

revision = "20261128_0004"
down_revision = "20261127_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA public TO anon")


def downgrade() -> None:
    op.execute("REVOKE USAGE ON SCHEMA public FROM anon")
