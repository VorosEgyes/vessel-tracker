"""Allow an unknown vessel flag without inventing a country."""

import sqlalchemy as sa
from alembic import op

revision = "20261129_0019"
down_revision = "20261129_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("vessel", "flag_country_code", existing_type=sa.CHAR(2), nullable=True)


def downgrade() -> None:
    op.execute("""
        DO $check$
        BEGIN
            IF EXISTS (SELECT 1 FROM public.vessel WHERE flag_country_code IS NULL) THEN
                RAISE EXCEPTION 'resolve unknown vessel flags before downgrade';
            END IF;
        END
        $check$
    """)
    op.alter_column("vessel", "flag_country_code", existing_type=sa.CHAR(2), nullable=False)
