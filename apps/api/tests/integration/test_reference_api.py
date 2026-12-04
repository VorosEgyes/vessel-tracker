"""Reference endpoints against the migrated PostgreSQL schema."""

import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from duna.main import app
from duna.repositories.reference_repo import (
    get_reference,
    list_port_operators,
    list_port_vessels,
    list_reference,
)

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


@pytest.mark.parametrize(
    "path",
    [
        "ports",
        "locks",
        "waterways",
        "river-sections",
        "basins",
        "vessel-types",
        "operators",
        "routes",
        "cargo-types",
    ],
)
def test_reference_endpoints_postgresql(path):
    with TestClient(app) as client:
        response = client.get(f"/api/v1/{path}", params={"lang": "en", "per_page": 2})
        assert response.status_code == 200
        assert response.json()["meta"]["total"] >= len(response.json()["data"])


def test_reference_filters_and_missing_details_postgresql():
    with TestClient(app) as client:
        response = client.get("/api/v1/ports", params={"q": "%", "country_code": "HU"})
        assert response.status_code == 200
        assert client.get("/api/v1/ports/999999999").status_code == 404
        assert client.get("/api/v1/locks/999999999").status_code == 404


async def test_public_role_can_read_port_translations_and_detail():
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    owner = sa.create_engine(url.set(drivername="postgresql+psycopg"), poolclass=sa.pool.NullPool)
    engine = create_async_engine(url.set(drivername="postgresql+asyncpg"))
    code = f"REF-{uuid4().hex}"
    with owner.begin() as conn:
        port_id = conn.scalar(
            sa.text("""
                INSERT INTO port (code, port_type, waterway_id, country_code)
                VALUES (:code, 'public_port',
                        (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU') RETURNING id
            """),
            {"code": code},
        )
        conn.execute(
            sa.text("""
                INSERT INTO port_i18n (port_id, lang, name)
                VALUES (:id, 'hu', 'Tesztkikötő'), (:id, 'en', 'Test port'),
                       (:id, 'de', :blank_name)
            """),
            {"id": port_id, "blank_name": "\t\u00a0"},
        )
        lock_id = conn.scalar(
            sa.text("INSERT INTO lock (port_id, code) VALUES (:id, :code) RETURNING id"),
            {"id": port_id, "code": f"LOCK-{code}"},
        )
        conn.execute(
            sa.text("""
                INSERT INTO lock_i18n (lock_id, lang, name)
                VALUES (:id, 'hu', 'Zsilip'), (:id, 'de', :blank_name)
            """),
            {"id": lock_id, "blank_name": "\t\u00a0"},
        )
    try:
        async with async_sessionmaker(engine)() as session, session.begin():
            await session.execute(sa.text("SET LOCAL ROLE public_api"))
            items, total = await list_reference(session, "ports", "de", 1, 50, filters={"q": code})
            assert total == 1
            assert items[0]["available_languages"] == ["hu", "en"]
            detail = await get_reference(session, "ports", port_id, "de")
            assert detail is not None
            assert detail["available_languages"] == ["hu", "en"]
            assert detail["name"] == "Test port"
            assert detail["berths"] == []
            assert detail["locks"][0]["name"] == "Zsilip"
            assert detail["locks"][0]["name_language"] == "hu"
            assert detail["locks"][0]["name_fallback"] is True
            assert detail["locks"][0]["available_languages"] == ["hu"]
            lock = await get_reference(session, "locks", lock_id, "de")
            assert lock is not None
            assert lock["name"] == "Zsilip"
            assert lock["available_languages"] == ["hu"]
            assert await get_reference(session, "ports", 999999999, "de") is None
    finally:
        await engine.dispose()
        with owner.begin() as conn:
            conn.execute(sa.text("DELETE FROM port WHERE id = :id"), {"id": port_id})
            conn.execute(
                sa.text("""
                    DELETE FROM audit_log
                    WHERE entity_type IN ('port', 'port_i18n') AND entity_id = :id
                """),
                {"id": port_id},
            )
            conn.execute(
                sa.text("""
                    DELETE FROM audit_log
                    WHERE entity_type IN ('lock', 'lock_i18n') AND entity_id = :id
                """),
                {"id": lock_id},
            )
        owner.dispose()


async def test_public_role_can_read_grouped_port_operators():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with async_sessionmaker(bind=connection)() as session:
                    port_id = (
                        await session.execute(
                            sa.text("""
                                INSERT INTO port (code, port_type, waterway_id, country_code)
                                VALUES (:code, 'public_port',
                                        (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU')
                                RETURNING id
                            """),
                            {"code": f"REF-{uuid4().hex}"},
                        )
                    ).scalar_one()
                    operator_id = (
                        await session.execute(
                            sa.text("""
                                INSERT INTO operator (legal_name, country_code)
                                VALUES ('Test operator', 'HU') RETURNING id
                            """)
                        )
                    ).scalar_one()
                    await session.execute(
                        sa.text("""
                            INSERT INTO operator_i18n (operator_id, lang, display_name)
                            VALUES (:id, 'en', 'English operator'), (:id, 'de', :blank)
                        """),
                        {"id": operator_id, "blank": "\t\u00a0"},
                    )
                    vessel_id = await session.scalar(
                        sa.text("""
                            INSERT INTO vessel
                                (slug, vessel_type_code, flag_country_code, operator_id,
                                 home_port_id, destination_port_id)
                            VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'HU',
                                    :operator, :port, :port)
                            RETURNING id
                        """),
                        {"slug": f"ref-{uuid4().hex}", "operator": operator_id, "port": port_id},
                    )
                    await session.execute(
                        sa.text("""
                            INSERT INTO vessel_i18n (vessel_id, lang, name)
                            VALUES (:id, 'en', 'English ship'), (:id, 'de', :blank)
                        """),
                        {"id": vessel_id, "blank": "\t\u00a0"},
                    )
                    await session.execute(sa.text("SET LOCAL ROLE public_api"))
                    result = await list_port_operators(session, port_id, "de", 1, 50)
                    assert result is not None
                    items, total, identity = result
                    assert total == 1
                    assert identity["waterway_id"] is not None
                    assert items[0]["name"] == "English operator"
                    assert items[0]["name_language"] == "en"
                    assert items[0]["relations"] == ["home", "destination"]
                    vessels = await list_port_vessels(session, port_id, "de", 1, 50)
                    assert vessels is not None
                    vessel_items, vessel_total, vessel_identity = vessels
                    assert vessel_total == 1 and vessel_identity == identity
                    assert vessel_items[0]["id"] == vessel_id
                    assert vessel_items[0]["name"] == "English ship"
                    assert vessel_items[0]["name_language"] == "en"
                    assert vessel_items[0]["relations"] == ["home", "destination"]
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


async def test_a_balatoni_hajo_nem_szivarog_a_kikoton_keresztul():
    """**A KIKOTO-HAJO ES A KIKOTO-UZEMELTETO LISTA IS TERULET-SZUR**
    (a `funkcio-leiras` §1: a balatoni adatok nem publikalodnak) ->
    **a balatoni hajo a kikoton keresztul sem listazható**.
    """
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with async_sessionmaker(bind=connection)() as session:
                    port_id = (
                        await session.execute(
                            sa.text("""
                                INSERT INTO port (code, port_type, waterway_id, country_code)
                                VALUES (:code, 'public_port',
                                        (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU')
                                RETURNING id
                            """),
                            {"code": f"AREA-{uuid4().hex}"},
                        )
                    ).scalar_one()
                    operator_id = (
                        await session.execute(
                            sa.text("""
                                INSERT INTO operator (legal_name, country_code)
                                VALUES ('Area operator', 'HU') RETURNING id
                            """)
                        )
                    ).scalar_one()
                    vessel_id = await session.scalar(
                        sa.text("""
                            INSERT INTO vessel
                                (slug, vessel_type_code, flag_country_code, operator_id,
                                 home_port_id, destination_port_id, operating_area)
                            VALUES (:slug, (SELECT code FROM vessel_type LIMIT 1), 'HU',
                                    :operator, :port, :port, 'balaton')
                            RETURNING id
                        """),
                        {"slug": f"area-{uuid4().hex}", "operator": operator_id, "port": port_id},
                    )
                    await session.execute(
                        sa.text("""
                            INSERT INTO vessel_i18n (vessel_id, lang, name)
                            VALUES (:id, 'hu', 'BALATONI HAJO')
                        """),
                        {"id": vessel_id},
                    )
                    await session.execute(sa.text("SET LOCAL ROLE public_api"))
                    vessels = await list_port_vessels(session, port_id, "hu", 1, 50)
                    assert vessels is not None
                    vessel_items, vessel_total, _ = vessels
                    assert vessel_total == 0
                    assert vessel_items == []
                    operators = await list_port_operators(session, port_id, "hu", 1, 50)
                    assert operators is not None
                    operator_items, operator_total, _ = operators
                    assert operator_total == 0
                    assert operator_items == []
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
