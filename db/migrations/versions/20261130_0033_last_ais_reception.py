"""Store the last AIS reception independently of the last position."""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0033"
down_revision = "20261130_0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "vessel", sa.Column("last_ais_received_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("vessel", "last_ais_received_at")
