"""Allow the editor role to correct the relations and record the origins."""

from alembic import op

revision = "20261130_0030"
down_revision = "20261130_0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # **A kapcsolatok javitasanak a joga a `0026` migracio adja**
    # (`operator_id`, `home_port_id`, `destination_port_id`) -> **ez itt
    # nem ismetelje meg**, mert a visszavonasa a `0026` jogat venne el.
    op.execute("""
        GRANT SELECT (source_id),
              INSERT (source_id),
              UPDATE (source_id)
        ON vessel_data_origin TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (id, code, name, is_primary, active) ON data_source TO vt_vessel_editor
    """)


def downgrade() -> None:
    op.execute(
        "REVOKE SELECT (id, code, name, is_primary, active) ON data_source FROM vt_vessel_editor"
    )
    op.execute("""
        REVOKE SELECT (source_id),
                INSERT (source_id),
                UPDATE (source_id)
        ON vessel_data_origin FROM vt_vessel_editor
    """)
