"""Az onkentes AIS-kozremukodok es vevo-node-ok adatmodellje."""

from alembic import op

revision = "20261231_0059"
down_revision = "20261231_0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ais_contributor (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            code text NOT NULL UNIQUE CHECK (length(trim(code)) > 0),
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'active', 'suspended', 'withdrawn')),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE ais_receiver_node (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            code text NOT NULL UNIQUE CHECK (length(trim(code)) > 0),
            site_id bigint NOT NULL REFERENCES ais_receiver_site(id) ON DELETE RESTRICT,
            contributor_id bigint REFERENCES ais_contributor(id) ON DELETE RESTRICT,
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'active', 'suspended', 'retired')),
            firmware_version text,
            last_contact_at timestamptz,
            last_data_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ais_receiver_node_site_idx ON ais_receiver_node (site_id)")
    op.execute(
        "CREATE INDEX ais_receiver_node_contributor_idx ON ais_receiver_node (contributor_id)"
    )
    op.execute("""
        ALTER TABLE ais_message_raw ADD COLUMN node_id bigint
            REFERENCES ais_receiver_node(id) ON DELETE RESTRICT
    """)
    op.execute("""
        REVOKE ALL ON ais_contributor, ais_receiver_node FROM
            PUBLIC, anon, public_api, admin_api, app_user_role, editor, admin, etl, api_client
    """)
    op.execute("""
        REVOKE ALL ON SEQUENCE ais_contributor_id_seq, ais_receiver_node_id_seq FROM
            PUBLIC, anon, public_api, admin_api, app_user_role, editor, admin, etl, api_client
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM ais_receiver_node)
               OR EXISTS (SELECT 1 FROM ais_contributor) THEN
                RAISE EXCEPTION 'Cannot downgrade: AIS node or contributor data exists';
            END IF;
        END
        $$
    """)
    op.execute("ALTER TABLE ais_message_raw DROP COLUMN node_id")
    op.execute("DROP TABLE ais_receiver_node")
    op.execute("DROP TABLE ais_contributor")
