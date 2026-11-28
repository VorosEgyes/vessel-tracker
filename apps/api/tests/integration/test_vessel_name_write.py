"""Verify canonical vessel-name writes against PostgreSQL."""

import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from duna.services.vessel_service import upsert_vessel_name

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.mark.asyncio
async def test_only_hungarian_name_updates_search_key_and_slug_is_stable() -> None:
    database_url = os.environ["DATABASE_URL"]
    slug = f"write-test-{uuid4().hex}"
    engine = create_async_engine(database_url)
    vessel_id: int | None = None

    try:
        async with engine.begin() as conn:
            vessel_id = await conn.scalar(
                sa.text(
                    """
                    INSERT INTO vessel
                        (slug, sort_name, vessel_type_code, operating_area,
                         flag_country_code, status, verification_level)
                    SELECT :slug, 'initial', (SELECT code FROM vessel_type LIMIT 1),
                           'duna', (SELECT code FROM country LIMIT 1), 'active', 'name_only'
                    RETURNING id
                    """
                ),
                {"slug": slug},
            )
        assert vessel_id is not None

        async with AsyncSession(engine) as session:
            hungarian = await upsert_vessel_name(session, vessel_id, "hu", "Őrség Hajó")
            assert hungarian.slug == slug
            assert (
                await session.scalar(
                    sa.text("SELECT sort_name FROM vessel WHERE id = :id"), {"id": vessel_id}
                )
                == "orseg hajo"
            )

            english = await upsert_vessel_name(session, vessel_id, "en", "Orseg Ship")
            assert english.slug == slug
            assert (
                await session.scalar(
                    sa.text("SELECT sort_name FROM vessel WHERE id = :id"), {"id": vessel_id}
                )
                == "orseg hajo"
            )
    finally:
        if vessel_id is not None:
            async with engine.begin() as conn:
                await conn.execute(sa.text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})
        await engine.dispose()
