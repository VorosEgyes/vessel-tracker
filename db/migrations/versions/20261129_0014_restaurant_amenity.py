"""Add nullable onboard restaurant information."""

import sqlalchemy as sa
from alembic import op

revision = "20261129_0014"
down_revision = "20261129_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vessel", sa.Column("has_restaurant", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("vessel", "has_restaurant")
