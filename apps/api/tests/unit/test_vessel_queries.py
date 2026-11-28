"""Regression tests for catalog, search and detail query behavior."""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession

from duna.db.session import get_session
from duna.main import app
from duna.repositories.search_repo import SearchParams, search
from duna.repositories.vessel_detail_repo import get_vessel_detail
from duna.repositories.vessel_repo import VesselFilters, list_vessels
from duna.repositories.vessel_sub_repo import list_ownership


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    connection = engine.connect()
    statements = [
        """CREATE TABLE vessel (
            id INTEGER PRIMARY KEY, slug TEXT, sort_name TEXT, vessel_type_code TEXT,
            operating_area TEXT, status TEXT, verification_level TEXT, operator_id INTEGER,
            home_port_id INTEGER, flag_country_code TEXT, length_m NUMERIC, updated_at TEXT,
            mmsi INTEGER, eni TEXT, imo TEXT, callsign TEXT, build_year INTEGER,
            beam_m NUMERIC, draught_max_m NUMERIC, gross_tonnage NUMERIC,
            deadweight_t NUMERIC, power_kw INTEGER, teu INTEGER, passenger_capacity INTEGER,
            is_passenger_certified BOOLEAN, destination TEXT
        )""",
        "CREATE TABLE vessel_i18n (vessel_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE vessel_type (code TEXT PRIMARY KEY, is_self_propelled BOOLEAN)",
        "CREATE TABLE vessel_type_i18n (vessel_type_code TEXT, lang TEXT, name TEXT)",
        "CREATE TABLE operator_i18n (operator_id INTEGER, lang TEXT, display_name TEXT)",
        "CREATE TABLE port_i18n (port_id INTEGER, lang TEXT, name TEXT)",
        """CREATE TABLE vessel_identifier (
            id INTEGER PRIMARY KEY, vessel_id INTEGER, identifier_type TEXT,
            value TEXT, is_primary BOOLEAN, valid_to TEXT
        )""",
        """CREATE TABLE vessel_verification (
            vessel_id INTEGER, computed_verification_level TEXT, is_stale BOOLEAN
        )""",
        """CREATE TABLE vessel_last_position (
            vessel_id INTEGER, ts TEXT, river_km NUMERIC, river_section_id INTEGER, basin_id INTEGER
        )""",
        "CREATE TABLE country (code TEXT, name_local TEXT)",
        """CREATE TABLE vessel_data_origin (
            vessel_id INTEGER, field_name TEXT, origin TEXT, value_snapshot TEXT,
            observed_at TEXT, confidence NUMERIC, is_current BOOLEAN, source_id INTEGER
        )""",
        "CREATE TABLE data_source (id INTEGER, name TEXT)",
        "CREATE TABLE vessel_ownership (vessel_id INTEGER, operator_id INTEGER, valid_from TEXT, valid_to TEXT)",
        "CREATE TABLE waterway_i18n (waterway_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE river_section (id INTEGER, waterway_id INTEGER)",
        "CREATE TABLE river_section_i18n (river_section_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE basin (id INTEGER, waterway_id INTEGER)",
        "CREATE TABLE basin_i18n (basin_id INTEGER, lang TEXT, name TEXT)",
        """INSERT INTO vessel (id, slug, sort_name, vessel_type_code, operating_area, status,
             verification_level, operator_id, flag_country_code, is_passenger_certified, updated_at, power_kw)
             VALUES (1, 'a', 'teszthajo a', 'ship', 'duna', 'active', 'name_only', 1, 'HU', 0, '2026-01-01 12:00:00', 0),
                    (2, 'b', 'teszthajo b', 'ship', 'duna', 'active', 'name_only', 1, 'HU', 0, '2026-01-01 12:00:00', NULL),
                    (3, 'c', 'balaton', 'ship', 'balaton', 'active', 'name_only', 1, 'HU', 0, '2026-01-01 12:00:00', NULL)""",
        "INSERT INTO vessel_i18n VALUES "
        "(1, 'hu', 'TESZTHAJÓ A'), (2, 'hu', 'TESZTHAJÓ B'), (3, 'hu', 'BALATON')",
        "INSERT INTO vessel_type_i18n VALUES ('ship', 'hu', 'Hajó'), ('ship', 'en', 'Ship')",
        "INSERT INTO vessel_type VALUES ('ship', 1)",
        "INSERT INTO operator_i18n VALUES (1, 'hu', 'Magyar'), (1, 'en', 'English')",
        """INSERT INTO vessel_identifier VALUES
            (1, 1, 'eni', '12345678', 1, NULL), (2, 1, 'mmsi', '243000001', 1, NULL),
            (3, 3, 'eni', '87654321', 1, NULL),
            (4, 3, 'national_reg_no', 'BAL-1', 0, NULL)""",
        """INSERT INTO vessel_verification VALUES
            (1, 'name_only', 0), (2, 'name_only', 0), (3, 'name_only', 0)""",
        "INSERT INTO country VALUES ('HU', 'Magyarország')",
        "INSERT INTO vessel_last_position VALUES (1, '2026-01-01 12:00:00', 1642, 5, NULL)",
        "INSERT INTO river_section VALUES (5, 6)",
        "INSERT INTO river_section_i18n VALUES (5, 'hu', 'Szob–Budapest')",
        "INSERT INTO waterway_i18n VALUES (6, 'hu', 'Duna'), (6, 'en', 'Danube')",
    ]
    for statement in statements:
        connection.exec_driver_sql(statement)
    mock_session = AsyncMock(spec=AsyncSession)
    mock_session.execute.side_effect = connection.execute
    yield mock_session
    connection.close()
    engine.dispose()


@pytest.mark.asyncio
async def test_catalog_single_row_per_vessel_and_query_pagination(session):
    items, total, more = await list_vessels(session, VesselFilters(area="duna", lang="en"))
    assert total == 2
    assert [item.id for item in items] == [1, 2]
    assert items[0].identifier == "12345678"
    assert items[0].name == "TESZTHAJÓ A"
    assert items[0].available_languages == ["hu"]
    assert items[1].available_languages == ["hu"]
    assert items[0].vessel_type_name == "Ship"
    assert items[0].operator_name == "English"
    assert not more

    items, total, more = await list_vessels(
        session, VesselFilters(area="duna", q="teszthajo", per_page=1)
    )
    assert len(items) == 1
    assert total is None
    assert more
    items, _, more = await list_vessels(
        session, VesselFilters(area="duna", q="teszthajo", per_page=1, page=2)
    )
    assert len(items) == 1
    assert not more


@pytest.mark.asyncio
async def test_catalog_reports_only_languages_with_vessel_names(session):
    await session.execute(
        text("INSERT INTO vessel_i18n VALUES (1, 'en', 'VESSEL A')")
    )
    items, _, _ = await list_vessels(session, VesselFilters(area="duna"))
    by_id = {item.id: item for item in items}
    assert by_id[1].available_languages == ["hu", "en"]
    assert by_id[2].available_languages == ["hu"]


@pytest.mark.asyncio
async def test_search_identifier_matches_non_displayed_identifier_and_other_area(session):
    items, total, _, _ = await search(session, SearchParams("duna", "243000001", "en"))
    assert [item.id for item in items] == [1]
    assert total == 1
    items, _, hint, _ = await search(session, SearchParams("duna", "87654321"))
    assert items == []
    assert hint is True
    items, _, _, more = await search(session, SearchParams("duna", "teszthajo", limit=1))
    assert len(items) == 1
    assert more


@pytest.mark.asyncio
async def test_display_identifier_preference_by_area_and_active_status(session):
    await session.execute(
        text("INSERT INTO vessel_identifier VALUES (5, 1, 'eni', 'old', 1, '2020-01-01')")
    )
    duna, _, _ = await list_vessels(session, VesselFilters(area="duna"))
    balaton, _, _ = await list_vessels(session, VesselFilters(area="balaton"))
    assert (duna[0].identifier_type, duna[0].identifier) == ("eni", "12345678")
    assert (balaton[0].identifier_type, balaton[0].identifier) == ("national_reg_no", "BAL-1")


@pytest.mark.asyncio
async def test_catalog_and_search_map_the_same_row(session):
    await session.execute(text("UPDATE vessel_verification SET is_stale = 1 WHERE vessel_id = 1"))
    catalog, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="en"))
    results, _, _, _ = await search(session, SearchParams("duna", "243000001", "en"))
    assert results == [catalog[0]]
    assert results[0].verification_source == "stored_stale"
    assert results[0].available_languages == catalog[0].available_languages


@pytest.mark.asyncio
async def test_ownership_uses_the_same_language_fallback(session):
    await session.execute(text("INSERT INTO vessel_ownership VALUES (1, 1, '2020-01-01', NULL)"))
    assert (await list_ownership(session, 1, "hu"))[0].operator_name == "Magyar"
    assert (await list_ownership(session, 1, "de"))[0].operator_name == "English"


@pytest.mark.asyncio
async def test_detail_language_fallback_and_location(session):
    detail = await get_vessel_detail(session, 1, "en")
    assert detail is not None
    assert detail.data.name == "TESZTHAJÓ A"
    assert detail.data.vessel_type_name == "Ship"
    assert detail.data.operator_name == "English"
    assert detail.data.power_kw == 0
    assert detail.data.is_self_propelled is True
    assert detail.data.updated_at.isoformat() == "2026-01-01T12:00:00"
    assert detail.data.location_text == "Danube, 1642 km, Szob–Budapest"
    assert detail.meta.translation_fallback is not None
    assert detail.meta.translation_fallback["vessel_type_name"].used == "en"
    assert not detail.meta.translation_fallback["vessel_type_name"].fallback
    assert detail.meta.translation_fallback["operator_name"].used == "en"
    assert "home_port_name" not in detail.meta.translation_fallback

    await session.execute(text("UPDATE vessel_type SET is_self_propelled = 0 WHERE code = 'ship'"))
    detail = await get_vessel_detail(session, 1, "en")
    assert detail is not None
    assert detail.data.is_self_propelled is False


@pytest.mark.asyncio
async def test_detail_translation_metadata_matches_selected_values(session):
    await session.execute(text("UPDATE vessel SET home_port_id = 5 WHERE id = 1"))
    await session.execute(text("INSERT INTO port_i18n VALUES (5, 'hu', 'Kikötő')"))
    detail = await get_vessel_detail(session, 1, "de")
    assert detail is not None and detail.meta.translation_fallback is not None
    assert detail.data.vessel_type_name == "Ship"
    assert detail.meta.translation_fallback["vessel_type_name"].model_dump() == {
        "requested": "de",
        "used": "en",
        "fallback": True,
        "missing": False,
    }
    assert detail.data.operator_name == "English"
    assert detail.meta.translation_fallback["operator_name"].used == "en"
    assert detail.data.home_port_name == "Kikötő"
    assert detail.meta.translation_fallback["home_port_name"].used == "hu"
    await session.execute(text("UPDATE operator_i18n SET display_name = NULL WHERE lang = 'hu'"))
    nullable = await get_vessel_detail(session, 1, "hu")
    assert nullable is not None and nullable.meta.translation_fallback is not None
    assert nullable.data.operator_name == "English"
    assert nullable.meta.translation_fallback["operator_name"].used == "en"
    assert nullable.meta.translation_fallback["operator_name"].fallback
    await session.execute(text("DELETE FROM vessel_type_i18n"))
    await session.execute(text("DELETE FROM operator_i18n"))
    await session.execute(text("DELETE FROM port_i18n"))
    missing = await get_vessel_detail(session, 1, "de")
    assert missing is not None and missing.meta.translation_fallback is not None
    assert missing.data.vessel_type_name == "ship"
    assert missing.data.operator_name is None and missing.data.home_port_name is None
    for fallback in missing.meta.translation_fallback.values():
        assert fallback.used is None and fallback.missing and not fallback.fallback


def test_invalid_and_unsupported_filters_are_rejected():
    app.dependency_overrides[get_session] = lambda: None
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/vessels?area=invalid").status_code == 422
            assert client.get("/api/v1/vessels?area=duna&moving=true").status_code == 422
            assert client.get("/api/v1/search?area=invalid&q=test").status_code == 422
            assert client.get("/api/v1/search?area=duna&q=%20%20").status_code == 422
    finally:
        app.dependency_overrides.pop(get_session)
