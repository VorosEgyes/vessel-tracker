"""Add a nullable, source-reported accessibility indication."""

import sqlalchemy as sa
from alembic import op

revision = "20261129_0018"
down_revision = "20261129_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vessel", sa.Column("has_reported_accessibility", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("vessel", "has_reported_accessibility")
