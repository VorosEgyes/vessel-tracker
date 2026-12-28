"""Reference API regression tests using an isolated SQL database."""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession

from duna.db.session import get_session
from duna.main import app


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    connection = engine.connect()
    statements = [
        "CREATE TABLE port (id INTEGER, code TEXT, unlocode TEXT, port_type TEXT, waterway_id INTEGER, country_code TEXT, river_km NUMERIC, is_active BOOLEAN)",
        "CREATE TABLE port_i18n (port_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE lock (id INTEGER, code TEXT, port_id INTEGER, chamber_count INTEGER, chamber_length_m NUMERIC, chamber_width_m NUMERIC, max_draft_m NUMERIC, operator_id INTEGER, avg_transit_min INTEGER, river_km NUMERIC)",
        "CREATE TABLE lock_i18n (lock_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE waterway (id INTEGER, code TEXT, waterway_type TEXT, length_km NUMERIC, is_active BOOLEAN)",
        "CREATE TABLE waterway_i18n (waterway_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE river_section (id INTEGER, code TEXT, waterway_id INTEGER, country_code TEXT, km_from NUMERIC, km_to NUMERIC, risk_level TEXT, max_draft_m NUMERIC, fairway_code TEXT)",
        "CREATE TABLE river_section_i18n (river_section_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE basin (id INTEGER, code TEXT, waterway_id INTEGER)",
        "CREATE TABLE basin_i18n (basin_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE vessel_type (code TEXT, un_code_28 TEXT, ais_type_code INTEGER, cargo_category TEXT, is_self_propelled BOOLEAN, operating_area TEXT, category_code TEXT)",
        "CREATE TABLE vessel_type_i18n (vessel_type_code TEXT, lang TEXT, name TEXT)",
        "CREATE TABLE vessel_category (code TEXT, sort_order INTEGER)",
        "CREATE TABLE vessel_category_i18n (category_code TEXT, lang TEXT, name TEXT)",
        "CREATE TABLE operator (id INTEGER, legal_name TEXT, country_code TEXT, website TEXT, founded INTEGER)",
        "CREATE TABLE operator_i18n (operator_id INTEGER, lang TEXT, display_name TEXT)",
        "CREATE TABLE vessel (id INTEGER, operator_id INTEGER, home_port_id INTEGER, destination_port_id INTEGER, slug TEXT, sort_name TEXT, operating_area TEXT, vessel_type_code TEXT, category_code TEXT)",
        "CREATE TABLE vessel_i18n (vessel_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE route (id INTEGER, code TEXT, origin_port_id INTEGER, dest_port_id INTEGER, distance_km NUMERIC, typical_duration_h NUMERIC, cargo_types TEXT)",
        "CREATE TABLE route_i18n (route_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE route_stop (route_id INTEGER, seq INTEGER, port_id INTEGER, typical_offset_h NUMERIC)",
        "CREATE TABLE cargo_type (code TEXT, nst_code TEXT, adn_code TEXT, imdg_code TEXT, is_bulk BOOLEAN, is_container BOOLEAN)",
        "CREATE TABLE cargo_type_i18n (cargo_type_code TEXT, lang TEXT, name TEXT)",
        "CREATE TABLE data_source (id INTEGER, code TEXT, name TEXT, provider TEXT, license_type TEXT, license_ref TEXT, coverage_desc TEXT, quality_tier TEXT, is_primary BOOLEAN, active BOOLEAN)",
        "CREATE TABLE berth (id INTEGER, port_id INTEGER, code TEXT, length_m NUMERIC, depth_m NUMERIC, max_draft_m NUMERIC, unload_rate_t_h NUMERIC)",
        "CREATE TABLE terminal (id INTEGER, port_id INTEGER, operator_id INTEGER, annual_capacity_t NUMERIC, storage_capacity_t NUMERIC, rail_access BOOLEAN, gear_types TEXT)",
        "CREATE TABLE lock_status (id INTEGER, lock_id INTEGER, status TEXT, valid_from TEXT, valid_to TEXT, note TEXT, source TEXT)",
        "INSERT INTO port VALUES (1, 'BUD', 'HUBUD', 'public_port', 1, 'HU', 1642, 1), (2, 'SIO', NULL, 'marina', 2, 'HU', NULL, 1), (3, 'NONE', NULL, 'terminal', 1, 'HU', NULL, 1), (4, 'BLANK', NULL, 'terminal', 1, 'HU', NULL, 1)",
        "INSERT INTO port_i18n VALUES (1, 'hu', 'Budapest'), (1, 'en', 'Budapest port'), (2, 'hu', 'Siófok')",
        "INSERT INTO lock VALUES (1, 'L1', 1, 1, 20, 10, 3, NULL, 5, 1642)",
        "INSERT INTO lock_i18n VALUES (1, 'hu', 'Zsilip')",
        "INSERT INTO waterway VALUES (1, 'DUNA', 'main', 2850, 1)",
        "INSERT INTO waterway_i18n VALUES (1, 'hu', 'Duna'), (1, 'en', 'Danube')",
        "INSERT INTO river_section VALUES (1, 'SEC', 1, 'HU', 1600, 1700, 'low', NULL, NULL)",
        "INSERT INTO basin VALUES (1, 'WEST', 1)",
        "INSERT INTO vessel_type VALUES ('SHIP', NULL, 60, NULL, 1, 'duna', 'passenger_ship')",
        "INSERT INTO vessel_category VALUES ('passenger_ship', 10), ('cargo_ship', 20)",
        "INSERT INTO vessel_category_i18n VALUES ('passenger_ship', 'en', 'Passenger ship'), ('cargo_ship', 'de', 'Frachtschiff')",
        "INSERT INTO operator VALUES (1, 'Shipping Ltd', 'HU', NULL, NULL), (2, 'Other Ltd', 'HU', NULL, NULL)",
        "INSERT INTO operator_i18n VALUES (1, 'en', 'English Shipping'), (1, 'hu', ' '), (2, 'de', 'Deutscher Betreiber')",
        "INSERT INTO vessel VALUES (1, 1, 1, 1, 'ship-one', 'Ship One', 'duna', 'SHIP', NULL), (2, 1, 1, NULL, 'ship-two', 'Ship Two', 'duna', 'SHIP', NULL), (3, 2, NULL, 1, 'ship-three', 'Ship Three', 'balaton', 'SHIP', NULL), (4, NULL, 1, NULL, 'ship-four', 'Ship Four', 'duna', 'SHIP', 'cargo_ship')",
        "INSERT INTO vessel_i18n VALUES (1, 'hu', 'Magyar hajó'), (1, 'en', 'English ship'), (2, 'de', 'Deutsches Schiff')",
        "INSERT INTO route VALUES (1, 'R1', 1, 2, 100, 4, NULL)",
        "INSERT INTO route_stop VALUES (1, 2, 2, 4), (1, 1, 1, 0)",
        "INSERT INTO cargo_type VALUES ('BULK', NULL, NULL, NULL, 1, 0)",
        "INSERT INTO data_source VALUES (1, 'own-ais-budapest', 'Sajat AIS-vevo (Budapest)', 'vessel-tracker', 'own', NULL, 'Budapest, a Duna belso szakasza', 'a', 1, 1), (2, 'wikipedia', 'Wikipédia', 'Wikimedia Foundation', 'public', 'CC BY-SA 4.0', 'A Wikipédia szócikkei', 'b', 0, 1), (3, 'retired', 'Kivont forras', NULL, 'unknown', NULL, NULL, 'c', 0, 0)",
        "INSERT INTO berth VALUES (1, 1, 'B1', 20, 3, 2, NULL)",
        "INSERT INTO terminal VALUES (1, 1, NULL, NULL, NULL, 0, NULL)",
        "INSERT INTO lock_status VALUES (1, 1, 'open', '2026-01-01T10:00:00Z', NULL, NULL, 'manual'), (2, 1, 'closed', '2026-02-01T10:00:00Z', NULL, NULL, 'notice')",
    ]
    for sql in statements:
        connection.exec_driver_sql(sql)
    connection.exec_driver_sql(
        "INSERT INTO port_i18n VALUES (?, ?, ?), (?, ?, ?), (?, ?, ?)",
        (4, "hu", " \t\n", 4, "en", "\u00a0", 4, "de", "Hafen"),
    )
    connection.exec_driver_sql(
        "INSERT INTO lock_i18n VALUES (?, ?, ?), (?, ?, ?)",
        (1, "en", "\t\u00a0", 1, "de", "\n"),
    )
    connection.exec_driver_sql(
        "INSERT INTO vessel_type_i18n VALUES (?, ?, ?), (?, ?, ?)",
        ("SHIP", "hu", "\t\u00a0", "SHIP", "en", "Ship"),
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = connection.execute
    app.dependency_overrides[get_session] = lambda: session
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_session)
        connection.close()
        engine.dispose()


@pytest.mark.parametrize(
    "path",
    [
        "ports",
        "locks",
        "waterways",
        "river-sections",
        "basins",
        "vessel-types",
        "vessel-categories",
        "operators",
        "routes",
        "cargo-types",
    ],
)
def test_reference_endpoints_and_pagination(client, path):
    response = client.get(f"/api/v1/{path}", params={"page": 1, "per_page": 1, "lang": "de"})
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["total"] >= 1
    assert len(body["data"]) == 1
    assert body["data"][0]["name"]
    assert body["data"][0]["name_fallback"] is True
    assert body["meta"]["has_more"] == (body["meta"]["total"] > 1)


def test_data_sources_lists_only_active_sources_primary_first(client):
    response = client.get("/api/v1/data-sources", params={"lang": "de"})
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["total"] == 2
    assert [item["code"] for item in body["data"]] == [
        "own-ais-budapest",
        "wikipedia",
    ]
    assert body["data"][0]["is_primary"] is True
    assert body["data"][0]["license_type"] == "own"
    assert body["data"][1]["is_primary"] is False
    assert body["data"][1]["license_ref"] == "CC BY-SA 4.0"

    page = client.get("/api/v1/data-sources", params={"page": 1, "per_page": 1})
    assert page.status_code == 200
    assert page.json()["meta"]["has_more"] is True
    assert len(page.json()["data"]) == 1


def test_operators_has_vessels_filters_to_the_published_area(client):
    all_operators = client.get("/api/v1/operators", params={"lang": "en"})
    assert all_operators.status_code == 200
    assert {item["id"] for item in all_operators.json()["data"]} == {1, 2}
    # **A 2-es operator csak balatoni hajoval rendelkezik** -> **a
    # publikalt teruletes szuro kizarja** -> **csak az 1-es marad**.
    filtered = client.get("/api/v1/operators", params={"lang": "en", "has_vessels": "true"})
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["data"]] == [1]
    assert filtered.json()["meta"]["total"] == 1
    assert client.get("/api/v1/operators", params={"has_vessels": "maybe"}).status_code == 422


def test_port_filters_fallback_and_literal_search(client):
    response = client.get(
        "/api/v1/ports",
        params={
            "lang": "de",
            "waterway_id": 1,
            "country_code": "HU",
            "port_type": "public_port",
            "q": "HUBUD",
        },
    )
    assert response.status_code == 200
    assert response.json()["meta"]["total"] == 1
    item = response.json()["data"][0]
    assert item["name"] == "Budapest port"
    assert item["name_language"] == "en"
    assert item["available_languages"] == ["hu", "en"]
    assert client.get("/api/v1/ports", params={"q": "%"}).json()["data"] == []
    assert client.get("/api/v1/ports", params={"q": " "}).status_code == 422
    assert client.get("/api/v1/ports", params={"per_page": 0}).status_code == 422
    assert client.get("/api/v1/ports", params={"unknown": "value"}).status_code == 422


def test_detail_children_statuses_routes_and_missing(client):
    port = client.get("/api/v1/ports/1", params={"lang": "en"}).json()["data"]
    assert port["available_languages"] == ["hu", "en"]
    assert port["berths"][0]["code"] == "B1"
    assert port["terminals"][0]["id"] == 1
    assert port["locks"][0]["name"] == "Zsilip"
    lock = client.get("/api/v1/locks/1").json()["data"]
    assert [status["status"] for status in lock["statuses"]] == ["closed", "open"]
    route = client.get("/api/v1/routes").json()["data"][0]
    assert [stop["seq"] for stop in route["stops"]] == [1, 2]
    assert client.get("/api/v1/ports/99").status_code == 404
    assert client.get("/api/v1/locks/99").status_code == 404
    assert "/api/v1/ports" in client.get("/openapi.json").json()["paths"]


def test_port_available_languages_do_not_confuse_fallback_with_translation(client):
    result = client.get("/api/v1/ports", params={"lang": "de"}).json()["data"]
    assert result[1]["name_language"] == "hu"
    assert result[1]["available_languages"] == ["hu"]
    assert result[2]["name"] == "NONE"
    assert result[2]["name_language"] is None
    assert result[2]["available_languages"] == []
    assert client.get("/api/v1/ports/2", params={"lang": "de"}).json()["data"][
        "available_languages"
    ] == ["hu"]


def test_blank_port_names_are_not_translations_or_fallbacks(client):
    item = client.get("/api/v1/ports", params={"lang": "hu"}).json()["data"][3]
    assert item["name"] == "BLANK"
    assert item["name_language"] is None
    assert item["available_languages"] == ["de"]
    detail = client.get("/api/v1/ports/4", params={"lang": "de"}).json()["data"]
    assert detail["name"] == "Hafen"
    assert detail["available_languages"] == ["de"]


def test_vessel_type_and_category_has_vessels_filters_to_the_published_area(client):
    all_types = client.get("/api/v1/vessel-types", params={"lang": "en"})
    assert all_types.status_code == 200
    assert all_types.json()["data"][0]["category_code"] == "passenger_ship"
    filtered = client.get("/api/v1/vessel-types", params={"lang": "en", "has_vessels": "true"})
    assert filtered.status_code == 200
    assert [item["code"] for item in filtered.json()["data"]] == ["SHIP"]
    # **A kategória-szűrő az effektív kategóriát (a szerkesztői
    # felülírással) nézi** -> **a 4-es hajó felülírása miatt a
    # `cargo_ship` is használt** -> **a `passenger_ship` a balatoni
    # nélkül is látható**.
    categories = client.get(
        "/api/v1/vessel-categories", params={"lang": "de", "has_vessels": "true"}
    )
    assert categories.status_code == 200
    body = categories.json()
    assert [item["code"] for item in body["data"]] == ["passenger_ship", "cargo_ship"]
    assert body["data"][0]["name"] == "Passenger ship"
    assert body["data"][0]["name_language"] == "en"
    assert body["data"][0]["name_fallback"]
    assert body["data"][1]["name"] == "Frachtschiff"
    assert not body["data"][1]["name_fallback"]
    assert (
        client.get("/api/v1/vessel-categories", params={"has_vessels": "maybe"}).status_code == 422
    )


def test_vessel_type_blank_name_falls_back_to_nonempty_translation(client):
    item = client.get("/api/v1/vessel-types", params={"lang": "hu"}).json()["data"][0]
    assert item["name"] == "Ship"
    assert item["name_language"] == "en"
    assert item["name_fallback"]


def test_blank_lock_names_fall_back_in_list_and_nested_port_detail(client):
    lock = client.get("/api/v1/locks", params={"lang": "de"}).json()["data"][0]
    nested = client.get("/api/v1/ports/1", params={"lang": "de"}).json()["data"]["locks"][0]
    detail = client.get("/api/v1/locks/1", params={"lang": "de"}).json()["data"]
    for item in (lock, nested, detail):
        assert item["name"] == "Zsilip"
        assert item["name_language"] == "hu"
        assert item["name_fallback"] is True
        assert item["available_languages"] == ["hu"]


def test_port_operators_group_relations_and_paginate(client):
    response = client.get("/api/v1/ports/1/operators", params={"lang": "de", "per_page": 1})
    assert response.status_code == 200
    body = response.json()
    # **A BALATONI HAJO NEM SZIVAROG A KIKOTON KERESZTUL** (a
    # `funkcio-leiras` §1) -> **a 3-as (balatoni) hajo kimarad** ->
    # **a csoportok szama 2** (az 1-es uzemelteto + a NULL).
    assert body["meta"]["total"] == 2 and body["meta"]["has_more"]
    assert body["data"] == [
        {
            "operator_id": 1,
            "name": "English Shipping",
            "name_language": "en",
            "name_fallback": True,
            "relations": ["home"],
        }
    ]
    assert (
        client.get("/api/v1/ports/1/operators", params={"lang": "hu"}).json()["data"][0][
            "name_language"
        ]
        == "en"
    )
    # **A MASODIK OLDAL A NULL UZEMELTETO CSOPORT** -> **a 2-es
    # uzemelteto (a 3-as, BALATONI hajo uzemeltetoje) kimarad** ->
    # **a masik terulet uzemeltetoje nem szivarog**.
    second = client.get(
        "/api/v1/ports/1/operators", params={"lang": "de", "per_page": 1, "page": 2}
    ).json()
    assert second["data"][0]["relations"] == ["home"]
    assert second["data"][0]["operator_id"] is None
    assert second["data"][0]["name"] is None
    assert not second["meta"]["has_more"]
    third = client.get("/api/v1/ports/1/operators", params={"per_page": 1, "page": 3}).json()
    assert third["data"] == []
    empty_page = client.get("/api/v1/ports/1/operators", params={"per_page": 1, "page": 4}).json()
    assert empty_page["data"] == [] and empty_page["meta"]["total"] == 2
    empty_port = client.get("/api/v1/ports/2/operators").json()
    assert empty_port["data"] == [] and empty_port["meta"]["total"] == 0
    assert client.get("/api/v1/ports/99/operators").status_code == 404
    assert client.get("/api/v1/ports/1/operators", params={"page": 0}).status_code == 422
    assert client.get("/api/v1/ports/9223372036854775808/operators").status_code == 422
    assert (
        client.get(
            "/api/v1/ports/1/operators", params={"page": 9223372036854775807, "per_page": 2}
        ).status_code
        == 422
    )


def test_port_vessels_are_deduplicated_localized_and_paginated(client):
    first = client.get("/api/v1/ports/1/vessels", params={"lang": "de", "per_page": 1})
    assert first.status_code == 200
    body = first.json()
    assert body["port_code"] == "BUD" and body["waterway_id"] == 1
    # **a balatoni hajo (a 3-as) kimarad** -> **a teljes darabszam 3**
    assert body["meta"]["total"] == 3 and body["meta"]["has_more"]
    assert body["data"][0] == {
        "id": 1,
        "slug": "ship-one",
        "operating_area": "duna",
        "name": "English ship",
        "name_language": "en",
        "name_fallback": True,
        "relations": ["home"],
    }
    second = client.get(
        "/api/v1/ports/1/vessels", params={"lang": "hu", "per_page": 1, "page": 2}
    ).json()["data"][0]
    assert second["name"] == "Deutsches Schiff"
    assert second["name_language"] == "de" and second["name_fallback"]
    assert second["relations"] == ["home"]
    # **a harmadik oldalon a 4-es hajo van** (a 3-as, balatoni hajo
    # kimarad a listabol)
    third = client.get("/api/v1/ports/1/vessels", params={"per_page": 1, "page": 3}).json()
    assert third["data"][0]["relations"] == ["home"]
    assert third["data"][0]["name"] == "Ship Four"
    assert third["data"][0]["name_language"] is None
    empty = client.get("/api/v1/ports/1/vessels", params={"page": 9}).json()
    assert empty["data"] == [] and empty["meta"]["total"] == 3
    assert client.get("/api/v1/ports/2/vessels").json()["meta"]["total"] == 0
    assert client.get("/api/v1/ports/99/vessels").status_code == 404
    assert client.get("/api/v1/ports/1/vessels", params={"page": 0}).status_code == 422
    assert client.get("/api/v1/ports/9223372036854775808/vessels").status_code == 422
    assert (
        client.get(
            "/api/v1/ports/1/vessels", params={"page": 9223372036854775807, "per_page": 2}
        ).status_code
        == 422
    )
