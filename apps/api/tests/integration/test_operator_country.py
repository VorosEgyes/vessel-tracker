"""Verify operator country independently of the vessel flag."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from duna.repositories.vessel_detail_repo import get_vessel_detail

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.mark.asyncio
async def test_public_role_reads_operator_country_without_using_flag_country():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            try:
                operator_id = await conn.scalar(
                    text("""
                        INSERT INTO operator (legal_name, country_code)
                        VALUES (:name, 'DE') RETURNING id
                    """),
                    {"name": f"test-operator-{uuid4().hex}"},
                )
                vessel_id = await conn.scalar(
                    text("""
                        INSERT INTO vessel
                            (slug, sort_name, vessel_type_code, operating_area,
                             flag_country_code, operator_id)
                        VALUES (:slug, 'test', 'ERI_8000', 'duna', 'HU', :operator)
                        RETURNING id
                    """),
                    {"slug": f"test-country-{uuid4().hex}", "operator": operator_id},
                )
                flag_name = await conn.scalar(
                    text("SELECT name_local FROM country WHERE code = 'HU'")
                )
                assert flag_name is not None
                await conn.execute(text("SET LOCAL ROLE public_api"))
                async with AsyncSession(bind=conn) as session:
                    detail = await get_vessel_detail(session, vessel_id, "en")
                assert detail is not None
                assert detail.data.operator_country_code == "DE"
                assert detail.data.flag_country_code == "HU"
                assert detail.data.flag_country_name == flag_name
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
