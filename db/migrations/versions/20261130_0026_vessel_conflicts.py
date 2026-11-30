"""Allow the editor role to read and resolve the field conflicts."""

from alembic import op

revision = "20261130_0026"
down_revision = "20261130_0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        GRANT SELECT (id, operator_id, home_port_id, destination_port_id),
              UPDATE (operator_id, home_port_id, destination_port_id)
        ON vessel TO vt_vessel_editor
    """)
    op.execute("""
        GRANT UPDATE (is_current) ON vessel_data_origin TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT ON vessel_data_origin_conflicts TO vt_vessel_editor
    """)


def downgrade() -> None:
    op.execute("REVOKE SELECT ON vessel_data_origin_conflicts FROM vt_vessel_editor")
    op.execute("REVOKE UPDATE (is_current) ON vessel_data_origin FROM vt_vessel_editor")
    op.execute("""
        REVOKE SELECT (id, operator_id, home_port_id, destination_port_id),
                UPDATE (operator_id, home_port_id, destination_port_id)
        ON vessel FROM vt_vessel_editor
    """)
