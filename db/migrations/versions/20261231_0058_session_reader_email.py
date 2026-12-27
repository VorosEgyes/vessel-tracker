"""A bejelentkezett szerkeszto e-mail-cime a munkamenet-válaszban.

**A cel:** a szerkesztoi felulet fejlece mutatja, ki van bejelentkezve.
A `/api/admin/v1/csrf` valasz a `vt_session_reader` szereppel olvassa
az `app_user` sort, amelynek eddig nem volt SELECT joga az `email`
oszlopra.

**A javitas:** a `vt_session_reader` SELECT jogot kap az `app_user.email`
oszlopra (a tobbi munkamenet-oszloppal azonos modon).
"""

from alembic import op

revision = "20261231_0058"
down_revision = "20261231_0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT SELECT (email) ON app_user TO vt_session_reader")


def downgrade() -> None:
    op.execute("REVOKE SELECT (email) ON app_user FROM vt_session_reader")
