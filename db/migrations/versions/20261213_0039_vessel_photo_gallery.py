"""Legfeljebb három kép hajónként: egy fő kép és két galéria kép.

**A felhasználó kérése (2026-12-13):** „van egy fő kép, de legyen meg
két galériaképként a fő oldalon; képekre kattintva lapozással nézhető a
3 kép".

**A `0034` migráció EGY képet tárolt** (a `vessel_id` a PRIMARY KEY) ->
**a tábla most három képet tárol** -> **a `position` (1-3) a helyet
jelöli** -> **az 1-es pozíció a FŐ KÉP** (a hero), **a 2-es és a 3-as
a galéria** -> **a `(vessel_id, position)` egyedi** -> **hajónként
legfeljebb három kép** -> **a sajt `id` a primary key** (a `vessel_id`
csak az összekötés) -> **a `public_api` a `position`-t is olvashatja**.

**A meglévő képek a FŐ KÉP helyére kerülnek** (a `position` 1) -> **a
publikus oldal nem törik el** -> **a galéria a feltöltés után jelenik
meg**.

**A `0001` migráció FAGYASZTOTT** -> **a változás új migráció**.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261213_0039"
down_revision = "20261212_0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # **a sajt azonosito** -> **a `vessel_id` csak az osszekoteles** ->
    # **a `position` a hely** (a meglévok a fo kep helyere kerulnek).
    op.execute("""
        ALTER TABLE public.vessel_photo
            ADD COLUMN id bigint GENERATED ALWAYS AS IDENTITY,
            ADD COLUMN position smallint NOT NULL DEFAULT 1
    """)
    op.execute("ALTER TABLE public.vessel_photo ALTER COLUMN position DROP DEFAULT")
    op.execute("ALTER TABLE public.vessel_photo DROP CONSTRAINT vessel_photo_pkey")
    op.execute("ALTER TABLE public.vessel_photo ADD CONSTRAINT vessel_photo_pkey PRIMARY KEY (id)")
    # **a helyek egyedisege** -> **legfeljebb harom kep hajonkent**.
    op.execute("""
        ALTER TABLE public.vessel_photo
            ADD CONSTRAINT vessel_photo_vessel_id_position_key UNIQUE (vessel_id, position)
    """)
    op.execute("""
        GRANT SELECT (id, vessel_id, position, content, media_type, source, rights, updated_at)
        ON public.vessel_photo TO public_api
    """)


def downgrade() -> None:
    # **A `0034` strukturaja hajonkent EGY kepet bir** -> **a galeria
    # kep nem fer bele** -> **a `RuntimeError` megvedi a kepeket** ->
    # **a downgrade nem torol adatot, hanem megall**.
    gallery = (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM public.vessel_photo WHERE position <> 1"))
        .scalar()
    )
    if gallery:
        raise RuntimeError(
            "The vessel photo table holds gallery photos that do not fit the "
            "single-photo schema; export the photos before downgrading"
        )
    op.execute("""
        GRANT SELECT (vessel_id, content, media_type, source, rights, updated_at)
        ON public.vessel_photo TO public_api
    """)
    op.execute("""
        ALTER TABLE public.vessel_photo
            DROP CONSTRAINT vessel_photo_vessel_id_position_key
    """)
    op.execute("ALTER TABLE public.vessel_photo DROP COLUMN position")
    op.execute("ALTER TABLE public.vessel_photo DROP CONSTRAINT vessel_photo_pkey")
    op.execute("""
        ALTER TABLE public.vessel_photo
            ADD CONSTRAINT vessel_photo_pkey PRIMARY KEY (vessel_id)
    """)
    op.execute("ALTER TABLE public.vessel_photo DROP COLUMN id")
