"""Allow the editor role to handle the operator claims."""

from alembic import op

revision = "20261130_0027"
down_revision = "20261130_0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # **A kérelem egy `feedback` sor** -> **a szerkeszto a feedback-et
    # olvassa (a keres tartalma) es a dontessel zárja le.**
    op.execute("""
        GRANT SELECT (id, vessel_id, subject, category, body, status, created_at,
                      handled_at)
        ON feedback TO vt_vessel_editor
    """)
    op.execute("""
        GRANT UPDATE (status, handled_at) ON feedback TO vt_vessel_editor
    """)


def downgrade() -> None:
    op.execute("REVOKE UPDATE (status, handled_at) ON feedback FROM vt_vessel_editor")
    op.execute("""
        REVOKE SELECT (id, vessel_id, subject, category, body, status, created_at,
                       handled_at)
        ON feedback FROM vt_vessel_editor
    """)
