"""Képfeltöltés a nyilvános adatmódosítási visszajelzésben.

A látogató a hajó adatlapján a visszajelzéshez képet is csatolhat. A kép
a jóváhagyásig a `feedback` sorában marad (`photo_*` oszlopok), és csak a
szerkesztői jóváhagyás után kerül a `vessel_photo` táblába. A négy oszlop
vagy mind NULL, vagy mind kitöltött: a képhez forrás és jognyilatkozat
is tartozik.

A `vt_vessel_editor` szerep a kérelmek kezeléséhez olvashatja a függőben
lévő képet, és a jóváhagyáskor vagy elutasításkor NULL-ra állíthatja az
oszlopokat (a jóváhagyott kép már a `vessel_photo`-ban van).
"""

import sqlalchemy as sa
from alembic import op

revision = "20270101_0064"
down_revision = "20270101_0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.feedback
            ADD COLUMN photo_content bytea
                CHECK (photo_content IS NULL
                       OR octet_length(photo_content) BETWEEN 1 AND 5000000),
            ADD COLUMN photo_media_type text
                CHECK (photo_media_type IS NULL
                       OR photo_media_type IN ('image/jpeg', 'image/png', 'image/webp')),
            ADD COLUMN photo_source text
                CHECK (photo_source IS NULL
                       OR length(trim(photo_source)) BETWEEN 1 AND 500),
            ADD COLUMN photo_rights text
                CHECK (photo_rights IS NULL
                       OR length(trim(photo_rights)) BETWEEN 1 AND 500),
            ADD CONSTRAINT feedback_photo_complete CHECK (
                (photo_content IS NULL AND photo_media_type IS NULL
                 AND photo_source IS NULL AND photo_rights IS NULL)
                OR (photo_content IS NOT NULL AND photo_media_type IS NOT NULL
                    AND photo_source IS NOT NULL AND photo_rights IS NOT NULL)
            )
    """)
    op.execute("""
        GRANT SELECT (photo_content, photo_media_type, photo_source, photo_rights),
              UPDATE (photo_content, photo_media_type, photo_source, photo_rights)
        ON public.feedback TO vt_vessel_editor
    """)


def downgrade() -> None:
    pending = (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM public.feedback WHERE photo_content IS NOT NULL"))
        .scalar()
    )
    if pending:
        raise RuntimeError(
            "Pending feedback photos must be preserved; handle them before downgrading"
        )
    op.execute("""
        REVOKE SELECT (photo_content, photo_media_type, photo_source, photo_rights),
               UPDATE (photo_content, photo_media_type, photo_source, photo_rights)
        ON public.feedback FROM vt_vessel_editor
    """)
    op.execute("ALTER TABLE public.feedback DROP CONSTRAINT feedback_photo_complete")
    op.execute("""
        ALTER TABLE public.feedback
            DROP COLUMN photo_rights,
            DROP COLUMN photo_source,
            DROP COLUMN photo_media_type,
            DROP COLUMN photo_content
    """)
