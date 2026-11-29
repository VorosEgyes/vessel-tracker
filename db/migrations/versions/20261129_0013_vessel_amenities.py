"""Add nullable vessel amenity information."""

import sqlalchemy as sa
from alembic import op

revision = "20261129_0013"
down_revision = "20261128_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vessel", sa.Column("has_enclosed_deck", sa.Boolean(), nullable=True))
    op.add_column("vessel", sa.Column("has_toilet", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("vessel", "has_toilet")
    op.drop_column("vessel", "has_enclosed_deck")
