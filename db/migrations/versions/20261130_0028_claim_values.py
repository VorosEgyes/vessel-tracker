"""Store the claimed field values with the feedback row."""

from alembic import op

revision = "20261130_0028"
down_revision = "20261130_0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE feedback ADD COLUMN claimed_values jsonb")
    op.execute("""
        GRANT SELECT (claimed_values) ON feedback TO vt_vessel_editor
    """)


def downgrade() -> None:
    op.execute("REVOKE SELECT (claimed_values) ON feedback FROM vt_vessel_editor")
    op.execute("ALTER TABLE feedback DROP COLUMN claimed_values")
