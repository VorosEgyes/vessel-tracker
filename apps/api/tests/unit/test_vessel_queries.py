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
from duna.repositories.vessel_sub_repo import list_identifiers, list_ownership


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    connection = engine.connect()
    statements = [
        """CREATE TABLE vessel (
            id INTEGER PRIMARY KEY, slug TEXT, sort_name TEXT, vessel_type_code TEXT,
            category_code TEXT,
            operating_area TEXT, status TEXT, verification_level TEXT, operator_id INTEGER,
            home_port_id INTEGER, home_river_section_id INTEGER, home_basin_id INTEGER,
            last_position_ts TEXT, last_ais_received_at TEXT,
            last_lat_e7 INTEGER, last_lon_e7 INTEGER, last_sog_mps NUMERIC,
            last_cog_deg NUMERIC, last_heading_deg NUMERIC, last_river_km NUMERIC,
            flag_country_code TEXT, length_m NUMERIC, updated_at TEXT,
            mmsi INTEGER, imo TEXT, callsign TEXT, build_year INTEGER,
            beam_m NUMERIC, draught_max_m NUMERIC, draught_reference TEXT,
            power_kw INTEGER, engine_description TEXT,
            passenger_capacity INTEGER
        )""",
        "CREATE TABLE vessel_i18n (vessel_id INTEGER, lang TEXT, name TEXT, description TEXT)",
        "CREATE TABLE vessel_type (code TEXT PRIMARY KEY, is_self_propelled BOOLEAN, category_code TEXT)",
        "CREATE TABLE vessel_type_i18n (vessel_type_code TEXT, lang TEXT, name TEXT)",
        "CREATE TABLE vessel_category (code TEXT PRIMARY KEY, sort_order INTEGER)",
        "CREATE TABLE vessel_category_i18n (category_code TEXT, lang TEXT, name TEXT)",
        "CREATE TABLE operator_i18n (operator_id INTEGER, lang TEXT, display_name TEXT)",
        "CREATE TABLE operator (id INTEGER PRIMARY KEY, country_code TEXT)",
        "CREATE TABLE port (id INTEGER PRIMARY KEY, unlocode TEXT)",
        "CREATE TABLE port_i18n (port_id INTEGER, lang TEXT, name TEXT)",
        """CREATE TABLE vessel_identifier (
            id INTEGER PRIMARY KEY, vessel_id INTEGER, identifier_type TEXT,
            value TEXT, is_primary BOOLEAN, valid_to DATE, origin TEXT DEFAULT 'ais',
            valid_from DATE, source_id INTEGER
        )""",
        """CREATE TABLE vessel_verification (
            vessel_id INTEGER, computed_verification_level TEXT, is_stale BOOLEAN
        )""",
        # **A `vessel_last_position` NÉZET** (a `0036` migráció utána a
        # `vessel` soraira mutat -> **a `position` előzménytábla nem
        # létezik**) -> **a nézet a `vessel` `last_*` mezőiből olvas**.
        """CREATE VIEW vessel_last_position AS
            SELECT id AS vessel_id,
                   last_position_ts AS ts,
                   last_lat_e7 AS lat_e7,
                   last_lon_e7 AS lon_e7,
                   last_sog_mps AS sog_mps,
                   last_cog_deg AS cog_deg,
                   last_heading_deg AS heading_deg,
                   last_river_km AS river_km,
                   home_river_section_id AS river_section_id,
                   home_basin_id AS basin_id,
                   'ais' AS source_kind
              FROM vessel
        """,
        """CREATE TABLE vessel_photo (
            id INTEGER, vessel_id INTEGER, position INTEGER,
            source TEXT, rights TEXT, updated_at TEXT
        )""",
        "CREATE TABLE country (code TEXT, name_local TEXT)",
        """CREATE TABLE vessel_data_origin (
            vessel_id INTEGER, field_name TEXT, origin TEXT, value_snapshot TEXT,
            observed_at TEXT, confidence NUMERIC, is_current BOOLEAN, source_id INTEGER
        )""",
        "CREATE TABLE data_source (id INTEGER, name TEXT, code TEXT)",
        "CREATE TABLE vessel_ownership (vessel_id INTEGER, operator_id INTEGER, valid_from TEXT, valid_to TEXT)",
        "CREATE TABLE waterway_i18n (waterway_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE river_section (id INTEGER, waterway_id INTEGER)",
        "CREATE TABLE river_section_i18n (river_section_id INTEGER, lang TEXT, name TEXT)",
        "CREATE TABLE basin (id INTEGER, waterway_id INTEGER)",
        "CREATE TABLE basin_i18n (basin_id INTEGER, lang TEXT, name TEXT)",
        """INSERT INTO vessel (id, slug, sort_name, vessel_type_code, operating_area, status,
             verification_level, operator_id, flag_country_code, updated_at, power_kw, engine_description)
             VALUES (1, 'a', 'teszthajo a', 'ship', 'duna', 'active', 'name_only', 1, 'HU', '2026-01-01 12:00:00', 0, '2x1544 LE'),
                    (2, 'b', 'teszthajo b', 'ship', 'duna', 'active', 'name_only', 1, 'HU', '2026-01-01 12:00:00', NULL, NULL),
                    (3, 'c', 'balaton', 'ship', 'balaton', 'active', 'name_only', 1, 'HU', '2026-01-01 12:00:00', NULL, NULL)""",
        "INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES "
        "(1, 'hu', 'TESZTHAJÓ A'), (2, 'hu', 'TESZTHAJÓ B'), (3, 'hu', 'BALATON')",
        "INSERT INTO vessel_type_i18n VALUES ('ship', 'hu', 'Hajó'), ('ship', 'en', 'Ship')",
        "INSERT INTO vessel_type VALUES ('ship', 1, 'passenger_ship')",
        "INSERT INTO vessel_category VALUES ('passenger_ship', 20), ('cargo_ship', 40)",
        "INSERT INTO vessel_category_i18n VALUES "
        "('passenger_ship', 'hu', 'személyhajó'), ('passenger_ship', 'en', 'passenger ship'), "
        "('cargo_ship', 'hu', 'teherhajó'), ('cargo_ship', 'en', 'cargo ship')",
        "INSERT INTO operator_i18n VALUES (1, 'hu', 'Magyar'), (1, 'en', 'English')",
        "INSERT INTO operator VALUES (1, 'DE')",
        """INSERT INTO vessel_identifier
            (id, vessel_id, identifier_type, value, is_primary, valid_to) VALUES
            (1, 1, 'eni', '12345678', 1, NULL), (2, 1, 'mmsi', '243000001', 1, NULL),
            (3, 3, 'eni', '87654321', 1, NULL),
            (4, 3, 'national_reg_no', 'BAL-1', 0, NULL)""",
        """INSERT INTO vessel_verification VALUES
            (1, 'name_only', 0), (2, 'name_only', 0), (3, 'name_only', 0)""",
        "INSERT INTO country VALUES ('HU', 'Magyarország')",
        # **a legutolsó pozíció a `vessel` során** (a `0036` után)
        "UPDATE vessel SET last_position_ts = '2026-01-01 12:00:00', "
        "last_river_km = 1642, home_river_section_id = 5, last_sog_mps = 0 "
        "WHERE id = 1",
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
    assert items[0].vessel_category_code == "passenger_ship"
    assert items[0].vessel_category_name == "passenger ship"
    assert items[0].vessel_category_name_language == "en"
    assert not items[0].vessel_category_name_fallback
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
async def test_editorial_category_overrides_the_type_category_and_filters(session):
    items, total, _ = await list_vessels(
        session, VesselFilters(area="duna", category_code="passenger_ship")
    )
    assert total == 2
    assert [item.id for item in items] == [1, 2]
    await session.execute(text("UPDATE vessel SET category_code = 'cargo_ship' WHERE id = 1"))
    items, total, _ = await list_vessels(
        session, VesselFilters(area="duna", category_code="cargo_ship", lang="hu")
    )
    assert total == 1
    assert [item.id for item in items] == [1]
    assert items[0].vessel_category_code == "cargo_ship"
    assert items[0].vessel_category_name == "teherhajó"
    assert items[0].vessel_type_name == "Hajó"
    items, total, _ = await list_vessels(
        session, VesselFilters(area="duna", category_code="passenger_ship")
    )
    assert total == 1
    assert [item.id for item in items] == [2]


@pytest.mark.asyncio
async def test_catalog_and_search_report_selected_type_language(session):
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="hu"))
    assert items[0].vessel_type_name_language == "hu"
    assert not items[0].vessel_type_name_fallback
    await session.execute(
        text("INSERT INTO vessel_type_i18n VALUES ('ship', 'de', :blank)"),
        {"blank": "\t\u00a0"},
    )
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="de"))
    assert items[0].vessel_type_name == "Ship"
    assert items[0].vessel_type_name_language == "en"
    assert items[0].vessel_type_name_fallback
    results, _, _ = await search(session, SearchParams(area="duna", q="12345678", lang="de"))
    assert results[0].vessel_type_name_language == "en"
    assert results[0].vessel_type_name_fallback
    await session.execute(text("DELETE FROM vessel_type_i18n WHERE lang IN ('en', 'hu')"))
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="de"))
    assert items[0].vessel_type_name == "ship"
    assert items[0].vessel_type_name_language is None
    assert items[0].vessel_type_name_fallback
    results, _, _ = await search(session, SearchParams(area="duna", q="12345678", lang="de"))
    assert results[0].vessel_type_name == "ship"
    assert results[0].vessel_type_name_language is None
    assert results[0].vessel_type_name_fallback
    detail = await get_vessel_detail(session, 1, "de")
    assert detail is not None
    assert detail.data.vessel_type_name == "ship"
    assert detail.meta.translation_fallback is not None
    assert detail.meta.translation_fallback["vessel_type_name"].missing


@pytest.mark.asyncio
async def test_catalog_and_search_distinguish_operator_translation_from_no_operator(session):
    await session.execute(
        text("INSERT INTO operator_i18n VALUES (1, 'de', :blank)"), {"blank": "\t\u00a0"}
    )
    for query in (
        lambda: list_vessels(session, VesselFilters(area="duna", q="12345678", lang="de")),
        lambda: search(session, SearchParams(area="duna", q="12345678", lang="de")),
    ):
        items = (await query())[0]
        assert items[0].operator_name == "English"
        assert items[0].operator_name_translation.model_dump() == {
            "requested": "de",
            "used": "en",
            "fallback": True,
            "missing": False,
        }
    await session.execute(text("DELETE FROM operator_i18n WHERE lang IN ('en', 'hu')"))
    await session.execute(
        text("UPDATE operator_i18n SET display_name = 'Deutsch' WHERE lang = 'de'")
    )
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="hu"))
    assert items[0].operator_name == "Deutsch"
    assert items[0].operator_name_translation.used == "de"
    assert items[0].operator_name_translation.fallback
    detail = await get_vessel_detail(session, 1, "hu")
    assert detail.data.operator_name == "Deutsch"
    assert detail.meta.translation_fallback["operator_name"].used == "de"
    await session.execute(text("INSERT INTO vessel_ownership VALUES (1, 1, '2020-01-01', NULL)"))
    ownership = (await list_ownership(session, 1, "hu"))[0]
    assert ownership.operator_name == "Deutsch"
    assert ownership.operator_name_translation.used == "de"
    await session.execute(text("UPDATE operator_i18n SET display_name = ' ' WHERE lang = 'de'"))
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="hu"))
    assert items[0].operator_name is None
    assert items[0].operator_name_translation.missing
    ownership = (await list_ownership(session, 1, "hu"))[0]
    assert ownership.operator_name_translation.missing
    await session.execute(text("UPDATE vessel SET operator_id = NULL WHERE id = 1"))
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="hu"))
    assert items[0].operator_name_translation is None
    results, _, _ = await search(session, SearchParams(area="duna", q="12345678", lang="hu"))
    assert results[0].operator_name_translation is None


@pytest.mark.asyncio
async def test_catalog_searches_exact_identifiers_with_other_filters(session):
    # **A LAPOS `vessel.eni`/`vessel.mmsi`/`vessel.imo` OSZLOPOK
    # HALOTT VOLTAK** (a 2026-12-07-i hajoadatlap-egyszerusites) ->
    # **egyik loader sem irta oket** -> **a `vessel_identifier` tabla a
    # KANONIKUS** -> **a szures innen olvas** -> **a lapos oszlopokon
    # allo ertek NEM SZAMIT** (a teszt ezt igazolja).
    await session.execute(text("UPDATE vessel SET mmsi = 243123456, imo = '7654321' WHERE id = 1"))
    await session.execute(
        text("""
            INSERT INTO vessel_identifier
                (id, vessel_id, identifier_type, value, is_primary, valid_to) VALUES
                (5, 1, 'national_reg_no', 'BOAT-1', 0, NULL),
                (6, 1, 'callsign', 'BOAT-1', 0, NULL),
                (7, 1, 'callsign', 'EXPIRED', 0, '2020-01-01'),
                (8, 1, 'eni', '99999999', 0, NULL),
                (9, 1, 'mmsi', '243123456', 0, NULL),
                (10, 1, 'imo', '7654321', 0, NULL)
        """)
    )
    for query in ("243000001", "BOAT-1", "99999999", "243123456", "7654321"):
        items, total, _ = await list_vessels(
            session, VesselFilters(area="duna", q=query, operator_id=1)
        )
        assert [item.id for item in items] == [1]
        assert total is None
        excluded, _, _ = await list_vessels(
            session, VesselFilters(area="duna", q=query, operator_id=2)
        )
        assert excluded == []
    for query in ("EXPIRED", "BOAT", "%", "_", "🚢", "87654321"):
        items, _, _ = await list_vessels(session, VesselFilters(area="duna", q=query))
        assert items == []
    lake, _, _ = await list_vessels(session, VesselFilters(area="balaton", q="87654321"))
    assert [item.id for item in lake] == [3]


@pytest.mark.asyncio
async def test_a_vessel_of_another_area_never_leaks_into_the_duna_catalog(session) -> None:
    """**A terület-szivárgás:** a másik terület hajója nem kerül a duna katalógusba.

    **Az AIS-vétel önmagában nem változtatja meg a hajó területét:** a
    funkcióleírás szerint a balatoni adatok az R1-ben nem publikálódnak.
    """
    await session.execute(
        text(
            "INSERT INTO vessel (id, slug, sort_name, vessel_type_code, operating_area, status,"
            " verification_level, last_ais_received_at)"
            " VALUES (4, 'd', 'balatoni veto', 'ship', 'balaton', 'active', 'name_only',"
            " '2026-01-01 12:00:00')"
        )
    )
    await session.execute(
        text("INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (4, 'hu', 'BALATONI VETŐ')")
    )
    await session.execute(text("INSERT INTO vessel_verification VALUES (4, 'name_only', 0)"))

    items, total, _ = await list_vessels(session, VesselFilters(area="duna", lang="hu"))
    assert total == 2
    assert all(item.id != 4 for item in items)

    found, _, _ = await list_vessels(session, VesselFilters(area="duna", q="BALATONI"))
    assert found == []

    lake, lake_total, _ = await list_vessels(session, VesselFilters(area="balaton", lang="hu"))
    assert lake_total == 2
    assert [item.id for item in lake] == [3, 4]


@pytest.mark.asyncio
async def test_global_search_treats_wildcards_as_literal(session):
    await session.execute(text("UPDATE vessel SET sort_name = 'abc def' WHERE id = 2"))
    await session.execute(text("UPDATE vessel_i18n SET name = 'abc def' WHERE vessel_id = 2"))
    for query in ("%%", "__", "teszt%ajo", "teszt_ajo", "abc%def", "abc_def", "%🚢"):
        items, _, _ = await search(session, SearchParams(area="duna", q=query))
        assert items == []
    await session.execute(text("UPDATE vessel_i18n SET name = 'Hajó 50%_A' WHERE vessel_id = 1"))
    await session.execute(text("UPDATE vessel SET sort_name = 'hajo 50  a' WHERE id = 1"))
    # **A HIVOJEL A `vessel_identifier` TABLABAN VAN** (a 2026-12-07-i
    # hajoadatlap-egyszerusites) -> **a lapos `vessel.callsign` oszlop
    # HALOTT volt** -> **a jokeres egyezes is a lapos oszlopon futott**
    # -> **a hivojelre keresés nem mukodott** -> **most a tablabol jon**.
    await session.execute(text("DELETE FROM vessel_identifier WHERE vessel_id = 2"))
    await session.execute(
        text(
            "INSERT INTO vessel_identifier (id, vessel_id, identifier_type, value, is_primary, valid_to) VALUES (20, 2, 'callsign', 'CALL_1', 0, NULL)"
        )
    )
    await session.execute(text("UPDATE vessel_i18n SET name = 'Lake 50%_A' WHERE vessel_id = 3"))
    items, _, _ = await search(session, SearchParams(area="duna", q="%🚢"))
    assert items == []
    items, _, _ = await search(session, SearchParams(area="duna", q="%\u0301"))
    assert items == []
    await session.execute(text("UPDATE vessel_identifier SET value = 'A%' WHERE vessel_id = 2"))
    items, _, _ = await search(session, SearchParams(area="duna", q="A\u0338%"))
    assert items == []
    await session.execute(text("UPDATE vessel_identifier SET value = 'CALL_1' WHERE vessel_id = 2"))
    for query, expected in (("50%", 1), ("%_A", 1), ("hajo 50%", 1), ("CALL_", 2)):
        items, _, _ = await search(session, SearchParams(area="duna", q=query))
        assert [item.id for item in items] == [expected]
    items, _, _ = await search(session, SearchParams(area="balaton", q="CALL_"))
    assert items == []
    items, _, _ = await search(session, SearchParams(area="balaton", q="50%"))
    assert [item.id for item in items] == [3]
    await session.execute(
        text(
            "INSERT INTO vessel_identifier (id, vessel_id, identifier_type, value, is_primary, valid_to) VALUES (5, 1, 'callsign', 'ID_%', 1, NULL)"
        )
    )
    items, total, _ = await search(session, SearchParams(area="duna", q="ID_%"))
    assert [item.id for item in items] == [1]
    assert total == 1
    await session.execute(text("DELETE FROM vessel_i18n WHERE vessel_id = 2"))
    await session.execute(
        text("UPDATE vessel SET sort_name = 'hajo_1', callsign = NULL WHERE id = 2")
    )
    items, _, _ = await search(session, SearchParams(area="duna", q="_1"))
    assert [item.id for item in items] == [2]


@pytest.mark.asyncio
async def test_literal_search_preserves_non_latin_diacritics(session):
    await session.execute(text("UPDATE vessel_i18n SET name = 'αλφα%' WHERE vessel_id = 1"))
    for query, expected in (("αλφα%", [1]), ("άλφα%", [])):
        items, _, _ = await search(session, SearchParams(area="duna", q=query))
        assert [item.id for item in items] == expected
        items, _, _ = await list_vessels(session, VesselFilters(area="duna", q=query))
        assert [item.id for item in items] == expected
    for name in ("_ά", "_α\u0301", "_α\u0338", "_α\u034f"):
        await session.execute(
            text("UPDATE vessel_i18n SET name = :name WHERE vessel_id = 1"), {"name": name}
        )
        for query, expected in ((name, [1]), ("_α", [])):
            items, _, _ = await search(session, SearchParams(area="duna", q=query))
            assert [item.id for item in items] == expected
            items, _, _ = await list_vessels(session, VesselFilters(area="duna", q=query))
            assert [item.id for item in items] == expected


@pytest.mark.asyncio
async def test_literal_search_limits_only_verified_matches(session):
    for vessel_id in range(10, 112):
        await session.execute(
            text("""
                INSERT INTO vessel (id, slug, sort_name, vessel_type_code, operating_area, status)
                VALUES (:id, :slug, :sort, 'ship', 'duna', 'active')
            """),
            {"id": vessel_id, "slug": f"candidate-{vessel_id}", "sort": f"{vessel_id:03}"},
        )
        await session.execute(
            text("INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (:id, 'hu', :name)"),
            {"id": vessel_id, "name": "other %" if vessel_id < 110 else "Hajó 50%"},
        )
        await session.execute(
            text("INSERT INTO vessel_verification VALUES (:id, 'name_only', 0)"),
            {"id": vessel_id},
        )
    items, _, more = await search(session, SearchParams(area="duna", q="hajo 50%", limit=1))
    assert [item.id for item in items] == [110]
    assert more
    items, _, more = await list_vessels(
        session,
        VesselFilters(area="duna", q="hajo 50%", page=2, per_page=1, sort="length"),
    )
    assert [item.id for item in items] == [111]
    assert not more


@pytest.mark.asyncio
async def test_catalogue_wildcards_are_literal_with_filters_and_paging(session):
    await session.execute(text("UPDATE vessel_i18n SET name = 'abc def' WHERE vessel_id = 1"))
    await session.execute(text("UPDATE vessel SET sort_name = 'abc def' WHERE id = 1"))
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", q="abc%def"))
    assert items == []
    await session.execute(text("UPDATE vessel SET sort_name = 'abc%def' WHERE id = 1"))
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", q="abc%def"))
    assert items == []
    await session.execute(
        text("UPDATE vessel_i18n SET name = 'Hajó 50%_A' WHERE vessel_id IN (1, 2)")
    )
    await session.execute(text("UPDATE vessel SET sort_name = 'hajo 50  a' WHERE id IN (1, 2)"))
    await session.execute(
        text("INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (1, 'en', 'English ship')")
    )
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", q="hajo 50%", lang="en"))
    assert [item.id for item in items] == [1, 2]
    assert items[0].name == "English ship"
    for sort, order in (("name", "asc"), ("type", "desc"), ("length", "asc")):
        pages = []
        for page in (1, 2):
            items, total, more = await list_vessels(
                session,
                VesselFilters(
                    area="duna",
                    q="hajo 50%",
                    operator_id=1,
                    sort=sort,
                    order=order,
                    page=page,
                    per_page=1,
                ),
            )
            pages.extend(item.id for item in items)
            assert total is None
            assert more == (page == 1)
        assert pages == [1, 2]
    items, _, _ = await list_vessels(
        session, VesselFilters(area="duna", q="hajo 50%", operator_id=2)
    )
    assert items == []
    await session.execute(
        text(
            "INSERT INTO vessel_identifier (id, vessel_id, identifier_type, value, is_primary, valid_to) VALUES (5, 1, 'callsign', 'ID_%', 1, NULL)"
        )
    )
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", q="ID_%"))
    assert [item.id for item in items] == [1]


@pytest.mark.asyncio
async def test_the_catalogue_hides_unnamed_vessels(session):
    """**A NEVETELEN HAJOK ("MMSI ..." fallback) NEM KERULNEK A LISTABA.**

    A `vessel_display_name` fallbackje a "MMSI " + mmsi -> ha nincs
    i18n nev es a `sort_name` is ures, a sor nem jelenik meg sem a
    kataloguslistaban, sem a keresesi talalatok kozott.
    """
    # **A 2. HAJO NEVTELEN** (a `vessel_i18n` torolve, a `sort_name`
    # uresre) -> **nem szabad megjelennie a listaban**.
    await session.execute(text("DELETE FROM vessel_i18n WHERE vessel_id = 2"))
    await session.execute(text("UPDATE vessel SET sort_name = '', mmsi = 243000002 WHERE id = 2"))
    # **A 3. HAJO A BALATON TERULETEN VAN** -> **nem a duna
    # katalogusban** -> **egy negyedik, dunai nevetelen hajot kell**.
    await session.execute(
        text(
            "INSERT INTO vessel (id, slug, sort_name, vessel_type_code,"
            " operating_area, status, verification_level, operator_id,"
            " flag_country_code, updated_at, mmsi)"
            " VALUES (4, 'd', '', 'ship', 'duna', 'active', 'name_only', 1,"
            " 'HU', '2026-01-01 12:00:00', 243000004)"
        )
    )
    await session.execute(text("INSERT INTO vessel_verification VALUES (4, 'name_only', 0)"))

    items, total, _ = await list_vessels(session, VesselFilters(area="duna", lang="hu"))

    # **Csak az 1. (a neve "TESZTHAJÓ A") marad a listaban.**
    assert total == 1
    assert [item.id for item in items] == [1]


@pytest.mark.asyncio
async def test_catalogue_literal_search_uses_sort_name_only_without_a_name(session):
    await session.execute(text("UPDATE vessel SET sort_name = 'abc%def' WHERE id = 1"))
    await session.execute(text("DELETE FROM vessel_i18n WHERE vessel_id = 1"))
    await session.execute(
        text("INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (1, 'en', 'abc def')")
    )
    for lang in ("hu", "en"):
        items, _, _ = await list_vessels(
            session, VesselFilters(area="duna", q="abc%def", lang=lang)
        )
        assert items == []

    await session.execute(text("UPDATE vessel_i18n SET name = ' ' WHERE vessel_id = 1"))
    for lang in ("hu", "en"):
        items, _, _ = await list_vessels(
            session, VesselFilters(area="duna", q="abc%def", lang=lang)
        )
        assert [item.id for item in items] == [1]


@pytest.mark.asyncio
async def test_catalog_reports_only_languages_with_vessel_names(session):
    await session.execute(
        text("INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (1, 'en', 'VESSEL A')")
    )
    await session.execute(
        text("INSERT INTO vessel_i18n (vessel_id, lang, name) VALUES (1, 'de', :blank)"),
        {"blank": "\t\u00a0"},
    )
    items, _, _ = await list_vessels(session, VesselFilters(area="duna"))
    by_id = {item.id: item for item in items}
    assert by_id[1].available_languages == ["hu", "en"]
    assert by_id[2].available_languages == ["hu"]
    german, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="de"))
    assert next(item.name for item in german if item.id == 1) == "VESSEL A"
    detail = await get_vessel_detail(session, 1, "de")
    assert detail is not None
    assert detail.data.name == "VESSEL A"


@pytest.mark.asyncio
async def test_catalog_home_filters_are_area_scoped_and_combined(session):
    await session.execute(text("UPDATE vessel SET home_river_section_id = 5, home_basin_id = 7"))
    await session.execute(text("UPDATE vessel SET home_river_section_id = NULL WHERE id = 2"))
    for filters in (
        VesselFilters(area="duna", section=5, basin=7),
        VesselFilters(area="duna", home_section=5, home_basin=7),
        VesselFilters(area="duna", section=5, home_section=5),
    ):
        items, total, _ = await list_vessels(session, filters)
        assert [item.id for item in items] == [1]
        assert total == 1
    items, total, _ = await list_vessels(
        session, VesselFilters(area="duna", section=5, home_section=6)
    )
    assert items == []
    assert total == 0


@pytest.mark.asyncio
async def test_balaton_passenger_capacity_range_is_inclusive_and_excludes_unknown(session):
    await session.execute(text("UPDATE vessel SET passenger_capacity = 80 WHERE id = 3"))
    await session.execute(
        text("""
            INSERT INTO vessel (id, slug, sort_name, vessel_type_code, operating_area, status,
                                verification_level, operator_id, passenger_capacity)
            VALUES (4, 'four', 'four', 'ship', 'balaton', 'active', 'name_only', 1, 120),
                   (5, 'five', 'five', 'ship', 'balaton', 'active', 'name_only', 1, 121),
                   (6, 'six', 'six', 'ship', 'balaton', 'active', 'name_only', 1, NULL)
        """)
    )
    await session.execute(
        text(
            "INSERT INTO vessel_verification VALUES (4, 'name_only', 0), (5, 'name_only', 0), (6, 'name_only', 0)"
        )
    )
    items, total, _ = await list_vessels(
        session, VesselFilters(area="balaton", min_passengers=80, max_passengers=120)
    )
    assert {item.id for item in items} == {3, 4}
    assert total == 2
    unfiltered, total, _ = await list_vessels(session, VesselFilters(area="balaton"))
    assert {item.id for item in unfiltered} == {3, 4, 5, 6}
    assert total == 4
    zero, _, _ = await list_vessels(session, VesselFilters(area="balaton", max_passengers=0))
    assert zero == []


@pytest.mark.asyncio
async def test_search_identifier_matches_non_displayed_identifier(session):
    items, total, _ = await search(session, SearchParams("duna", "243000001", "en"))
    assert [item.id for item in items] == [1]
    assert total == 1
    items, _, _ = await search(session, SearchParams("duna", "87654321"))
    assert items == []
    items, _, more = await search(session, SearchParams("duna", "teszthajo", limit=1))
    assert len(items) == 1
    assert more


@pytest.mark.asyncio
async def test_display_identifier_preference_by_area_and_active_status(session):
    await session.execute(
        text(
            "INSERT INTO vessel_identifier (id, vessel_id, identifier_type, value, is_primary, valid_to) VALUES (5, 1, 'eni', 'old', 1, '2020-01-01')"
        )
    )
    duna, _, _ = await list_vessels(session, VesselFilters(area="duna"))
    balaton, _, _ = await list_vessels(session, VesselFilters(area="balaton"))
    assert (duna[0].identifier_type, duna[0].identifier) == ("eni", "12345678")
    assert (balaton[0].identifier_type, balaton[0].identifier) == ("national_reg_no", "BAL-1")


@pytest.mark.asyncio
async def test_catalog_and_search_map_the_same_row(session):
    await session.execute(text("UPDATE vessel_verification SET is_stale = 1 WHERE vessel_id = 1"))
    catalog, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="en"))
    results, _, _ = await search(session, SearchParams("duna", "243000001", "en"))
    assert results == [catalog[0]]
    assert results[0].verification_source == "stored_stale"
    assert results[0].available_languages == catalog[0].available_languages


@pytest.mark.asyncio
async def test_ownership_uses_the_same_language_fallback(session):
    await session.execute(text("INSERT INTO vessel_ownership VALUES (1, 1, '2020-01-01', NULL)"))
    hungarian = (await list_ownership(session, 1, "hu"))[0]
    assert hungarian.operator_name == "Magyar"
    assert hungarian.operator_name_translation.model_dump() == {
        "requested": "hu",
        "used": "hu",
        "fallback": False,
        "missing": False,
    }
    await session.execute(
        text("INSERT INTO operator_i18n VALUES (1, 'de', :blank)"), {"blank": "\t\u00a0"}
    )
    german = (await list_ownership(session, 1, "de"))[0]
    assert german.operator_name == "English"
    assert german.operator_name_translation.model_dump() == {
        "requested": "de",
        "used": "en",
        "fallback": True,
        "missing": False,
    }
    await session.execute(text("DELETE FROM operator_i18n WHERE operator_id = 1"))
    missing = (await list_ownership(session, 1, "de"))[0]
    assert missing.operator_name is None
    assert missing.operator_name_translation.model_dump() == {
        "requested": "de",
        "used": None,
        "fallback": False,
        "missing": True,
    }


@pytest.mark.asyncio
async def test_detail_language_fallback_and_location(session):
    detail = await get_vessel_detail(session, 1, "en")
    assert detail is not None
    assert detail.data.name == "TESZTHAJÓ A"
    assert detail.data.vessel_type_code == "ship"
    assert detail.data.vessel_type_name == "Ship"
    assert detail.data.operator_name == "English"
    assert detail.data.operator_id == 1
    assert detail.data.operator_country_code == "DE"
    assert detail.data.flag_country_code == "HU"
    assert detail.data.flag_country_name == "Magyarország"
    assert detail.data.power_kw == 0
    # **A MOTOR LEIRASA** (a `0040` bovites) -> **a szoveges forma a
    # reszletes adatlapon** -> **a szam (a power_kw) mellett**.
    assert detail.data.engine_description == "2x1544 LE"
    assert detail.data.draught_reference is None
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
async def test_detail_uses_nonblank_history_and_excludes_closed_identifiers(session):
    await session.execute(
        text("UPDATE vessel_i18n SET description = 'Magyar történet' WHERE vessel_id = 1")
    )
    await session.execute(
        text("""
            INSERT INTO vessel_i18n (vessel_id, lang, name, description)
            VALUES (1, 'en', 'English ship', 'English history'), (1, 'de', 'Schiff', :blank)
        """),
        {"blank": "\t\n\u00a0"},
    )
    await session.execute(
        text("""
            INSERT INTO vessel_identifier
                (id, vessel_id, identifier_type, value, is_primary, valid_to)
            VALUES (5, 1, 'callsign', 'OLD1', 1, '2020-01-01')
        """)
    )
    detail = await get_vessel_detail(session, 1, "de")
    assert detail is not None
    assert detail.data.description == "English history"
    assert detail.meta.translation_fallback is not None
    assert detail.meta.translation_fallback["description"].used == "en"
    assert detail.meta.translation_fallback["description"].fallback
    assert {identifier.value for identifier in detail.data.identifiers} == {
        "12345678",
        "243000001",
    }
    assert "OLD1" in {identifier.value for identifier in await list_identifiers(session, 1)}
    missing = await get_vessel_detail(session, 2, "de")
    assert missing is not None
    assert missing.data.description is None
    assert missing.meta.translation_fallback is not None
    assert "description" not in missing.meta.translation_fallback


@pytest.mark.asyncio
async def test_location_parts_report_each_language_and_missing_translation(session):
    await session.execute(text("INSERT INTO basin VALUES (7, 6)"))
    await session.execute(text("UPDATE vessel SET home_basin_id = 7 WHERE id = 1"))
    await session.execute(
        text("INSERT INTO river_section_i18n VALUES (5, 'de', :blank)"), {"blank": "\t\u00a0"}
    )
    await session.execute(text("INSERT INTO basin_i18n VALUES (7, 'fr', 'Lac')"))
    detail = await get_vessel_detail(session, 1, "de")
    assert detail is not None
    parts = detail.data.location_parts
    assert [part.kind for part in parts] == ["waterway", "river_km", "section", "basin"]
    assert [part.text for part in parts] == ["Danube", "1642 km", "Szob–Budapest", None]
    assert parts[0].translation is not None
    assert parts[0].translation.model_dump() == {
        "requested": "de",
        "used": "en",
        "fallback": True,
        "missing": False,
    }
    assert parts[1].translation is None
    assert parts[2].translation is not None
    assert parts[2].translation.used == "hu"
    assert parts[2].translation.fallback
    assert parts[3].translation is not None
    assert parts[3].translation.missing
    assert detail.data.location_text == "Danube, 1642 km, Szob–Budapest"
    no_position = await get_vessel_detail(session, 2, "de")
    assert no_position is not None
    assert no_position.data.location_parts == []
    assert no_position.data.location_text is None


@pytest.mark.asyncio
@pytest.mark.parametrize("reference", ["RNW", "lake_operator", "unknown"])
async def test_detail_preserves_draught_reference(session, reference):
    await session.execute(
        text("UPDATE vessel SET draught_reference = :reference WHERE id = 1"),
        {"reference": reference},
    )
    detail = await get_vessel_detail(session, 1)
    assert detail is not None
    assert detail.data.draught_reference == reference


@pytest.mark.asyncio
async def test_detail_translation_metadata_matches_selected_values(session):
    await session.execute(text("UPDATE vessel SET home_port_id = 5 WHERE id = 1"))
    await session.execute(text("INSERT INTO port_i18n VALUES (5, 'hu', 'Kikötő')"))
    await session.execute(
        text("INSERT INTO port_i18n VALUES (5, 'de', :blank)"),
        {"blank": "\t\u00a0"},
    )
    await session.execute(
        text("INSERT INTO operator_i18n VALUES (1, 'de', :blank)"),
        {"blank": "\t\u00a0"},
    )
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
    assert detail.data.home_port_id == 5
    assert detail.meta.translation_fallback["home_port_name"].used == "hu"
    await session.execute(text("UPDATE operator_i18n SET display_name = NULL WHERE lang = 'hu'"))
    nullable = await get_vessel_detail(session, 1, "hu")
    assert nullable is not None and nullable.meta.translation_fallback is not None
    assert nullable.data.operator_name == "English"
    assert nullable.meta.translation_fallback["operator_name"].used == "en"
    assert nullable.meta.translation_fallback["operator_name"].fallback
    await session.execute(text("DELETE FROM vessel_type_i18n"))
    await session.execute(text("DELETE FROM vessel_category_i18n"))
    await session.execute(text("DELETE FROM operator_i18n"))
    await session.execute(text("DELETE FROM port_i18n"))
    missing = await get_vessel_detail(session, 1, "de")
    assert missing is not None and missing.meta.translation_fallback is not None
    assert missing.data.vessel_type_name == "ship"
    assert missing.data.operator_name is None and missing.data.home_port_name is None
    assert missing.data.operator_country_code == "DE"
    await session.execute(text("UPDATE vessel SET operator_id = NULL WHERE id = 1"))
    no_operator = await get_vessel_detail(session, 1, "de")
    assert no_operator is not None
    assert no_operator.data.operator_country_code is None
    for fallback in missing.meta.translation_fallback.values():
        assert fallback.used is None and fallback.missing and not fallback.fallback


def test_invalid_and_unsupported_filters_are_rejected():
    app.dependency_overrides[get_session] = lambda: None
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/vessels?area=invalid").status_code == 422
            assert client.get("/api/v1/vessels?area=duna&season=in_season").status_code == 422
            assert client.get("/api/v1/search?area=invalid&q=test").status_code == 422
            assert client.get("/api/v1/search?area=duna&q=%20%20").status_code == 422
    finally:
        app.dependency_overrides.pop(get_session)


@pytest.mark.asyncio
async def test_catalog_and_detail_report_mmsi_country_code(session):
    await session.execute(text("UPDATE vessel SET mmsi = 243123456 WHERE id = 1"))
    await session.execute(text("UPDATE vessel SET mmsi = 444200817 WHERE id = 2"))
    items, _, _ = await list_vessels(session, VesselFilters(area="duna", lang="hu"))
    by_id = {item.id: item for item in items}
    assert by_id[1].mmsi_country_code == "HU"
    assert by_id[2].mmsi_country_code is None
    results, _, _ = await search(session, SearchParams(area="duna", q="12345678", lang="hu"))
    assert results[0].mmsi_country_code == "HU"
    detail = await get_vessel_detail(session, 1, "hu")
    assert detail is not None
    assert detail.data.mmsi_country_code == "HU"
    invalid = await get_vessel_detail(session, 2, "hu")
    assert invalid is not None
    assert invalid.data.mmsi_country_code is None


@pytest.mark.asyncio
async def test_catalog_updated_sort_uses_the_last_ais_time_with_nulls_last(session):
    # **A `vessel.updated_at` mindketton ugyanaz** -> a sorrend csak a
    # `last_ais_received_at`-bol jon (a napi betolto miatt az `updated_at`
    # gyakorlatilag allando).
    await session.execute(
        text("UPDATE vessel SET last_ais_received_at = '2026-01-01 12:00:00' WHERE id = 1")
    )
    await session.execute(
        text("UPDATE vessel SET last_ais_received_at = '2026-01-02 12:00:00' WHERE id = 2")
    )
    items, _, _ = await list_vessels(
        session, VesselFilters(area="duna", sort="updated_at", order="desc")
    )
    assert [item.id for item in items] == [2, 1]
    items, _, _ = await list_vessels(
        session, VesselFilters(area="duna", sort="updated_at", order="asc")
    )
    assert [item.id for item in items] == [1, 2]
    # **Az AIS-adat nelkuli hajo mindket iranyban a vegere kerul.**
    await session.execute(text("UPDATE vessel SET last_ais_received_at = NULL WHERE id = 2"))
    items, _, _ = await list_vessels(
        session, VesselFilters(area="duna", sort="updated_at", order="desc")
    )
    assert [item.id for item in items] == [1, 2]
    items, _, _ = await list_vessels(
        session, VesselFilters(area="duna", sort="updated_at", order="asc")
    )
    assert [item.id for item in items] == [1, 2]


@pytest.mark.asyncio
async def test_catalog_name_sort_uses_the_sort_name_column(session):
    # **A forditott `sort_name` a rendezes alapja**, nem a korrelalt
    # al-lekerdezes altal adott megjelenitett nev (a magyar nevek
    # sorrendje `TESZTHAJO A` < `TESZTHAJO B` lenne).
    await session.execute(text("UPDATE vessel SET sort_name = 'zzz' WHERE id = 1"))
    await session.execute(text("UPDATE vessel SET sort_name = 'aaa' WHERE id = 2"))
    items, _, _ = await list_vessels(
        session, VesselFilters(area="duna", lang="hu", sort="name", order="asc")
    )
    assert [item.id for item in items] == [2, 1]
    items, _, _ = await list_vessels(
        session, VesselFilters(area="duna", lang="hu", sort="name", order="desc")
    )
    assert [item.id for item in items] == [1, 2]
