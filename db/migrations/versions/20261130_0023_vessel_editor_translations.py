"""Allow the editor role to correct the translatable vessel fields."""

from alembic import op

revision = "20261130_0023"
down_revision = "20261129_0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        GRANT SELECT (sort_name, slug, status, mmsi, eni, imo),
              UPDATE (sort_name) ON vessel TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (vessel_id, lang, name, description),
              INSERT (vessel_id, lang, name, description),
              UPDATE (name, description)
        ON vessel_i18n TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (code) ON language TO vt_vessel_editor
    """)


def downgrade() -> None:
    op.execute("""
        REVOKE SELECT (code) ON language FROM vt_vessel_editor
    """)
    op.execute("""
        REVOKE SELECT (vessel_id, lang, name, description),
                INSERT (vessel_id, lang, name, description),
                UPDATE (name, description)
        ON vessel_i18n FROM vt_vessel_editor
    """)
    op.execute("""
        REVOKE SELECT (sort_name, slug, status, mmsi, eni, imo),
                UPDATE (sort_name) ON vessel FROM vt_vessel_editor
    """)
