"""Allow the editor role to manage the vessel certificates."""

from alembic import op

revision = "20261130_0025"
down_revision = "20261130_0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        GRANT SELECT (id, vessel_id, cert_type, authority, issued_at, expires_at, document_ref),
              INSERT (vessel_id, cert_type, authority, issued_at, expires_at, document_ref)
        ON vessel_cert TO vt_vessel_editor
    """)
    # **A PostgreSQL-nak nincs oszlopszintu DELETE jog** ->
    # **a torles a tabaszintu DELETE-et igényli** -> **az API a
    # `vessel_id`-vel is szukiti a torlest.**
    op.execute("GRANT DELETE ON vessel_cert TO vt_vessel_editor")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON vessel_cert FROM vt_vessel_editor")
    op.execute("""
        REVOKE SELECT (id, vessel_id, cert_type, authority, issued_at, expires_at, document_ref),
                INSERT (vessel_id, cert_type, authority, issued_at, expires_at, document_ref)
        ON vessel_cert FROM vt_vessel_editor
    """)
