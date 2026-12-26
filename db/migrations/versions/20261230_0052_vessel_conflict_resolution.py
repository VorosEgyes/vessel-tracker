"""A "mindkettő" konfliktusdöntés feloldása és a konfliktuslista szűrése.

**A hiba:** a `decide_conflict` a `both` döntésnél azonnal visszatért,
audit nélkül, és a mező a `vessel_data_origin_conflicts` nézetben
továbbra is feloldatlanként szerepelt (két aktív eredet).

**A javítás:** a `vessel_conflict_resolution` tábla rögzíti a feloldást
(a döntést, a döntéshozót és az időpontot); a nézet kizárja azokat a
mezőket, amelyeknek van a legutóbbi aktív eredetnél nem régebbi
feloldása. Újabb aktív eredet (későbbi `observed_at`) után a konfliktus
ismét megjelenik.

A szerkesztő szerep (`vt_vessel_editor`) SELECT/INSERT/UPDATE/DELETE
jogot kap a táblára, mert a döntés írja és törli a sort.
"""

from alembic import op

revision = "20261230_0052"
down_revision = "20261229_0051"
branch_labels = None
depends_on = None

_PREVIOUS_VIEW = """
CREATE OR REPLACE VIEW vessel_data_origin_conflicts AS
SELECT vessel_id, field_name, count(*) AS origin_count,
       array_agg(DISTINCT origin) AS origins
FROM vessel_data_origin
WHERE is_current
GROUP BY vessel_id, field_name
HAVING count(*) > 1
"""

_NEW_VIEW = """
CREATE OR REPLACE VIEW vessel_data_origin_conflicts AS
SELECT conflict.vessel_id, conflict.field_name,
       conflict.origin_count, conflict.origins
FROM (
    SELECT vessel_id, field_name, count(*) AS origin_count,
           array_agg(DISTINCT origin) AS origins,
           max(observed_at) AS last_observed_at
    FROM vessel_data_origin
    WHERE is_current
    GROUP BY vessel_id, field_name
    HAVING count(*) > 1
) AS conflict
WHERE NOT EXISTS (
    SELECT 1 FROM vessel_conflict_resolution resolution
    WHERE resolution.vessel_id = conflict.vessel_id
      AND resolution.field_name = conflict.field_name
      AND resolution.resolved_at >= conflict.last_observed_at
)
"""


def upgrade() -> None:
    op.execute("""
        CREATE TABLE vessel_conflict_resolution (
            vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
            field_name  text NOT NULL,
            decision    text NOT NULL
                        CHECK (decision IN
                          ('ais','operator_claimed','official','editorial','both')),
            resolved_by bigint REFERENCES app_user(id) ON DELETE SET NULL,
            resolved_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (vessel_id, field_name)
        )
    """)
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON vessel_conflict_resolution TO vt_vessel_editor"
    )
    op.execute(_NEW_VIEW)


def downgrade() -> None:
    op.execute(_PREVIOUS_VIEW)
    op.execute("REVOKE ALL ON vessel_conflict_resolution FROM vt_vessel_editor")
    op.execute("DROP TABLE vessel_conflict_resolution")
