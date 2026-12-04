"""Store one editorial vessel photo with its source and usage rights.

**A képek szerkesztői adatok** -> **a downgrade csak üres táblát dobhat
el.** Üres táblánál a `RuntimeError` nem kell: a visszafordíthatósági kapu
(a `just test-reversible`) egy friss adatbázison fut, és ott nincs kép.
Képes adatbázison a `RuntimeError` megvédi a képeket — a `downgrade` ekkor
**nem** töröl adatot, hanem megáll.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0034"
down_revision = "20261130_0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.vessel_photo (
            vessel_id bigint PRIMARY KEY REFERENCES public.vessel(id) ON DELETE CASCADE,
            content bytea NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 5000000),
            media_type text NOT NULL CHECK (media_type IN ('image/jpeg', 'image/png', 'image/webp')),
            source text NOT NULL CHECK (length(trim(source)) BETWEEN 1 AND 500),
            rights text NOT NULL CHECK (length(trim(rights)) BETWEEN 1 AND 500),
            uploaded_by bigint NOT NULL REFERENCES public.app_user(id),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        GRANT SELECT (vessel_id, content, media_type, source, rights, updated_at)
        ON public.vessel_photo TO public_api
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON public.vessel_photo TO vt_vessel_editor")


def downgrade() -> None:
    photos = op.get_bind().execute(sa.text("SELECT count(*) FROM public.vessel_photo")).scalar()
    if photos:
        raise RuntimeError(
            "The vessel photo table holds photos and must be preserved; "
            "export the photos before downgrading"
        )
    op.execute("DROP TABLE public.vessel_photo")
