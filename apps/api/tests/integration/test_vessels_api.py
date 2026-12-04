"""A katalóguslista integrációs tesztje (a 08 §4.3).

**A `DATABASE_URL` kell** (a CI-ben a PostgreSQL service adja, a
`07` §4.2) → **a `DATABASE_URL` hiányában a teszt KIHAGYJA
magát** (nem hiba).

**A `testcontainers` a `08` §4.3 szerint a komponens tesztekhez kell**
→ **az integrációs teszt a CI service-re épül** (a `07` §4.2) →
**a `pytest` a `pytest-asyncio` miatt async teszteket is futtat.**
"""

import os
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from duna.db.session import get_anon_session, get_session
from duna.main import app

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="a DATABASE_URL nincs beállítva -> az integrációs teszt kihagyva",
)


async def anon_role_session(request: Request):
    factory = request.app.state.session_factory
    async with factory() as session:
        await session.execute(text("SET LOCAL ROLE anon"))
        assert await session.scalar(text("SELECT current_user")) == "anon"
        assert await session.scalar(
            text("SELECT has_table_privilege(current_user, 'feedback', 'INSERT')")
        )
        assert not await session.scalar(
            text("SELECT has_table_privilege(current_user, 'feedback', 'SELECT')")
        )
        assert await session.scalar(
            text("SELECT has_sequence_privilege(current_user, 'feedback_id_seq', 'USAGE')")
        )
        yield session


@pytest.fixture(scope="module")
def client():
    """A FastAPI kliens.

    **A `with` blokk a LIFESPAN-t futtatja** → **az engine és a
    `session_factory` az `app.state`-ben lesz** → **a `get_session`
    függőség megtalálja** (a `duna.db.session` modul docstringje).
    """
    with TestClient(app) as test_client:
        yield test_client


async def test_detail_exposes_latest_position_values_and_source(client: TestClient):
    engine = create_async_engine(os.environ["DATABASE_URL"])
    slug = f"position-test-{uuid4().hex}"
    async with engine.begin() as conn:
        vessel_id = await conn.scalar(
            text("""
                INSERT INTO vessel (slug, sort_name, vessel_type_code)
                VALUES (:slug, :slug, (SELECT code FROM vessel_type LIMIT 1))
                RETURNING id
            """),
            {"slug": slug},
        )
        await conn.execute(
            text("""
                INSERT INTO position (vessel_id, ts, lat_e7, lon_e7, sog_mps, cog_deg,
                                      heading_deg, source_kind)
                VALUES (:id, now() - interval '1 hour', 100000000, 200000000, 5, 100, 110, 'manual'),
                       (:id, now(), 475000000, 190000000, 0, NULL, 90, 'ais')
            """),
            {"id": vessel_id},
        )
    try:
        response = client.get(f"/api/v1/vessels/{vessel_id}")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["last_position_ts"] is not None
        assert data["last_position_lat_e7"] == 475000000
        assert data["last_position_lon_e7"] == 190000000
        assert data["last_position_sog_mps"] == "0.00"
        assert data["last_position_cog_deg"] is None
        assert data["last_position_heading_deg"] == "90.00"
        assert data["last_position_source_kind"] == "ais"
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})
        await engine.dispose()


@pytest.fixture(scope="module")
def seeded_vessel() -> int:
    """Egy teszt-hajó a DB-be (a `vessel` + a `vessel_i18n`).

    **A `ON CONFLICT DO NOTHING`** → **a teszt idempotens** → **a
    `pytest` újrafuttatásakor nem duplikálódik.**
    """
    import asyncio

    async def _seed() -> int:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO vessel (mmsi, eni, slug, sort_name, vessel_type_code,"
                    " operating_area, flag_country_code, status, verification_level,"
                    " length_m, beam_m, draught_max_m, draught_reference,"
                    " draught_reference_text, destination, destination_eta)"
                    " VALUES (243070510, '87654321',"
                    " 'test-hajo', 'TEST HAJO',"
                    " (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),"
                    " 'duna', (SELECT code FROM country LIMIT 1), 'active', 'name_only',"
                    " 85.5, 11.2, 2.5, 'RNW', 'RNW reference', 'Budapest',"
                    " '2026-12-01 10:30:00+00')"
                    " ON CONFLICT (slug) DO NOTHING"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO vessel_i18n (vessel_id, lang, name, description)"
                    " SELECT id, 'hu', 'TESZTHAJO', 'a teszt hajoja' FROM vessel"
                    " WHERE slug = 'test-hajo' ON CONFLICT DO NOTHING"
                )
            )
            # **a masodik hajo** (a lapozasi teszthez kell: a
            # `has_more` csak 2+ elemnél true)
            await conn.execute(
                text(
                    "INSERT INTO vessel (mmsi, eni, slug, sort_name, vessel_type_code,"
                    " operating_area, flag_country_code, status, verification_level,"
                    " length_m, beam_m) VALUES (243070511, '87654322', 'test-hajo-2',"
                    " 'TEST HAJO 2', (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),"
                    " 'duna', (SELECT code FROM country LIMIT 1), 'active', 'ais_identified',"
                    " 42.0, 8.4) ON CONFLICT (slug) DO NOTHING"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO vessel_i18n (vessel_id, lang, name, description)"
                    " SELECT id, 'hu', 'TESZTHAJO 2', 'a masodik teszt hajoja' FROM vessel"
                    " WHERE slug = 'test-hajo-2' ON CONFLICT DO NOTHING"
                )
            )
            # **A `vessel_identifier` (a `vessel_verification` nézet
            # EZEN csoportosít)** -> **az AIS-eredetű ENI** ->
            # **a számított bizonyossági szint `ais_identified`**
            # -> **az 1. hajót `name_only`-t TÁROL, de a számított
            # érték `ais_identified`** (a `stored_stale` eltérés).
            await conn.execute(
                text(
                    "INSERT INTO vessel_identifier (vessel_id, identifier_type,"
                    " value, is_primary, origin) SELECT id, 'eni', '87654321', true,"
                    " 'ais' FROM vessel WHERE slug = 'test-hajo'"
                    " ON CONFLICT DO NOTHING"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO vessel_identifier (vessel_id, identifier_type,"
                    " value, is_primary, origin) SELECT id, 'eni', '87654322', true,"
                    " 'ais' FROM vessel WHERE slug = 'test-hajo-2'"
                    " ON CONFLICT DO NOTHING"
                )
            )
            # **A `vessel_data_origin`** (a F-DET-15) -> **ket forras,
            # ket kulonbozo ertek** -> **a konfliktus latatasahoz**
            await conn.execute(
                text(
                    "INSERT INTO vessel_data_origin (vessel_id, field_name, origin,"
                    " value_snapshot, source_id, observed_at, confidence, is_current)"
                    " SELECT id, 'length_m', 'ais', '85.50',"
                    " (SELECT id FROM data_source LIMIT 1), now(), 0.90, true"
                    " FROM vessel WHERE slug = 'test-hajo'"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO vessel_data_origin (vessel_id, field_name, origin,"
                    " value_snapshot, source_id, observed_at, confidence, is_current)"
                    " SELECT id, 'length_m', 'operator_claimed', '87.00',"
                    " (SELECT id FROM data_source LIMIT 1), now(), 0.80, true"
                    " FROM vessel WHERE slug = 'test-hajo'"
                )
            )
            # **A `vessel_ownership`** (a F-DET-05) -> **a tulajdonosvaltasok**
            await conn.execute(
                text(
                    "INSERT INTO vessel_ownership (vessel_id, operator_id, valid_from,"
                    " valid_to) SELECT id, (SELECT id FROM operator LIMIT 1),"
                    " '2015-01-01', '2020-12-31' FROM vessel WHERE slug = 'test-hajo'"
                    " ON CONFLICT DO NOTHING"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO vessel_ownership (vessel_id, operator_id, valid_from,"
                    " valid_to) SELECT id, (SELECT id FROM operator LIMIT 1),"
                    " '2021-01-01', NULL FROM vessel WHERE slug = 'test-hajo'"
                    " ON CONFLICT DO NOTHING"
                )
            )
            # **A harmadik hajo EKEZETES nevvel** -> **a
            # ekezet-fuggetlen keresest igazolja** (a F-SRCH-03).
            #
            # **A `sort_name`-t NORMALIZALTAN irjuk be** -> **ahogy az
            # alkalmazas a `vessel_service`-ben teszi** (a 02 §8.1a:
            # "a `sort_name`-t az ingest tolti be") -> **a DB-ben a
            # `sort_name` a `lower(unaccent(name))` alakja** ->
            # **a `vessel_sort_name_trgm` index a keresest szolgalja ki**
            # -> **a `kikoto` keresest megtalalja a `KIKÖTŐ HAJÓ`even**.
            await conn.execute(
                text(
                    "INSERT INTO vessel (mmsi, slug, sort_name, vessel_type_code,"
                    " operating_area, flag_country_code, status, verification_level,"
                    " length_m, beam_m) VALUES (243070512, 'kikoto-hajo', 'kikoto hajo',"
                    " (SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1),"
                    " 'duna', (SELECT code FROM country LIMIT 1), 'active', 'name_only',"
                    " 60.0, 9.0) ON CONFLICT (slug) DO NOTHING"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO vessel_i18n (vessel_id, lang, name, description)"
                    " SELECT id, 'hu', 'KIKÖTŐ HAJÓ', 'ekeazetes nevu teszt hajo'"
                    " FROM vessel WHERE slug = 'kikoto-hajo' ON CONFLICT DO NOTHING"
                )
            )
            # **A `vessel_i18n` INSERT TRIGGER-je felulirja a
            # `sort_name`-t** (a `lower(name)`, az `unaccent` nelkul) ->
            # **az alkalmazas UTANA irja vissza a NORMALIZALT alakot**
            # (a `vessel_service` ezt teszi, a 02 §8.1a) ->
            # **a trigger csak az URES `sort_name`-t allitja be** ->
            # **a normalizalt forma megmarad**.
            await conn.execute(
                text("UPDATE vessel SET sort_name = 'kikoto hajo' WHERE slug = 'kikoto-hajo'")
            )
            # **A `vessel_alias`** (a F-DET-05) -> **a LEZART nevek**
            # (a `valid_to IS NOT NULL`) -> **a `test-hajo` aktualis neve
            # a `vessel_i18n`-ben van, nem itt**
            await conn.execute(
                text(
                    "INSERT INTO vessel_alias (vessel_id, name, name_type, valid_from,"
                    " valid_to) SELECT id, 'REGI HAJO', 'former', '2010-01-01',"
                    " '2014-12-31' FROM vessel WHERE slug = 'test-hajo'"
                )
            )
            # **A `vessel_cert`** (a F-DET-02) -> **az aktív + a lezárt
            # engedelyek egyarant** (szures nelkul)
            await conn.execute(
                text(
                    "INSERT INTO vessel_cert (vessel_id, cert_type, authority,"
                    " issued_at, expires_at, document_ref) SELECT id,"
                    " 'passenger_certificate', 'Hajozasi Hatosag',"
                    " '2020-01-01', '2030-01-01', 'DOC-1' FROM vessel"
                    " WHERE slug = 'test-hajo'"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO vessel_cert (vessel_id, cert_type, authority,"
                    " issued_at, expires_at, document_ref) SELECT id,"
                    " 'old_certificate', 'Hajozasi Hatosag',"
                    " '2010-01-01', '2015-01-01', 'DOC-0' FROM vessel"
                    " WHERE slug = 'test-hajo'"
                )
            )
            # **A lezart azonosito** (a F-DET-02) -> **az `/identifiers`
            # szures nelkul mindent ad** (az aktív + a lezárt egyarant)
            await conn.execute(
                text(
                    "INSERT INTO vessel_identifier (vessel_id, identifier_type, value,"
                    " is_primary, origin, valid_from, valid_to) SELECT id, 'callsign',"
                    " 'OLDABC', false, 'official', '2010-01-01', '2014-12-31'"
                    " FROM vessel WHERE slug = 'test-hajo'"
                )
            )
            result = await conn.execute(text("SELECT id FROM vessel WHERE slug = 'test-hajo'"))
            vessel_id = result.scalar_one()
        await engine.dispose()
        return int(vessel_id)

    return asyncio.run(_seed())


def test_a_health_a_db_t_pingeli(client: TestClient):
    """A `/health` a DB elérhetőségét ellenőrzi."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "ok"}


def test_a_kataloguslista_visszaadja_a_hajot(client: TestClient, seeded_vessel: int):
    """A `GET /api/v1/vessels` a seedelt hajót visszaadja."""
    resp = client.get("/api/v1/vessels", params={"area": "duna", "per_page": 50})
    assert resp.status_code == 200
    body = resp.json()

    assert body["meta"]["total"] >= 1
    assert body["meta"]["page"] == 1

    # a seedelt hajo a listaban
    items = {item["id"]: item for item in body["data"]}
    assert seeded_vessel in items
    item = items[seeded_vessel]
    assert item["slug"] == "test-hajo"
    assert item["name"] == "TESZTHAJO"
    assert item["vessel_type_name"] == "utasszállító hajó"
    assert item["operating_area"] == "duna"
    assert item["status"] == "active"


def test_a_bizonyossagi_szint_szamított(client: TestClient, seeded_vessel: int):
    """**A `verification_level` a SZÁMÍTOTT érték** (a 03 §5.2) → **a
    `vessel_verification` nézetből** → **nem a tároltból**.

    **A seedelt hajó `name_only`-t tárol, de AIS-eredetű ENI-ja van**
    → **a számított érték `ais_identified`** → **a
    `verification_source` a `stored_stale`-t jelzi** (az eltérés).
    """
    resp = client.get("/api/v1/vessels", params={"area": "duna", "per_page": 50})
    body = resp.json()
    item = next(i for i in body["data"] if i["slug"] == "test-hajo")

    assert item["verification_level"] == "ais_identified"
    assert item["verification_source"] == "stored_stale"


def test_a_area_szuro_kotelezo(client: TestClient):
    """**Az `area` KÖTELEZŐ** (a 03 §3.1: a F-CAT-01) → **a 422
    FastAPI validációs hiba."""
    resp = client.get("/api/v1/vessels")
    assert resp.status_code == 422


def test_catalog_section_and_basin_filters(client: TestClient, seeded_vessel: int):
    import sqlalchemy as sa

    url = sa.engine.make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql+psycopg")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    with engine.begin() as conn:
        original = conn.execute(
            text("SELECT home_river_section_id, home_basin_id FROM vessel WHERE id = :id"),
            {"id": seeded_vessel},
        ).one()
        section = conn.scalar(text("SELECT id FROM river_section ORDER BY id LIMIT 1"))
        basin = conn.scalar(text("SELECT id FROM basin ORDER BY id LIMIT 1"))
        assert section is not None and basin is not None
        conn.execute(
            text(
                "UPDATE vessel SET home_river_section_id = :section, home_basin_id = :basin "
                "WHERE id = :id"
            ),
            {"section": section, "basin": basin, "id": seeded_vessel},
        )
    try:
        for key, value in (
            ("section", section),
            ("home_section", section),
            ("basin", basin),
            ("home_basin", basin),
        ):
            response = client.get("/api/v1/vessels", params={"area": "duna", key: value})
            assert response.status_code == 200
            assert seeded_vessel in [item["id"] for item in response.json()["data"]]
            for invalid in ("not-an-integer", "9223372036854775808"):
                assert (
                    client.get("/api/v1/vessels", params={"area": "duna", key: invalid}).status_code
                    == 422
                )
        conflict = client.get(
            "/api/v1/vessels",
            params={"area": "duna", "section": section, "home_section": section + 1000000},
        )
        assert conflict.status_code == 200
        assert conflict.json()["data"] == []
        assert conflict.json()["meta"]["total"] == 0
    finally:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE vessel SET home_river_section_id = :section, "
                    "home_basin_id = :basin WHERE id = :id"
                ),
                {"section": original[0], "basin": original[1], "id": seeded_vessel},
            )
        engine.dispose()


def test_catalog_moving_filter_uses_fresh_active_positive_speed(client: TestClient):
    import sqlalchemy as sa

    url = sa.engine.make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql+psycopg")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    slug = f"moving-test-{uuid4().hex}"
    with engine.begin() as conn:
        vessel_id = conn.scalar(
            text("""
                INSERT INTO vessel (slug, sort_name, vessel_type_code, operating_area,
                                    flag_country_code, status)
                VALUES (:slug, :slug, (SELECT code FROM vessel_type LIMIT 1), 'duna',
                        (SELECT code FROM country LIMIT 1), 'active')
                RETURNING id
            """),
            {"slug": slug},
        )
    try:
        cases = [
            ("active", "23 hours 59 minutes", 1, True),
            ("active", "24 hours 1 minute", 1, False),
            ("inactive", "1 minute", 1, False),
            ("active", None, 1, False),
            ("active", "1 minute", 0, False),
            ("active", "1 minute", None, False),
        ]
        for status, age, speed, expected in cases:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE vessel SET status = :status, "
                        "last_position_ts = now() - CAST(:age AS interval) WHERE id = :id"
                    ),
                    {"status": status, "age": age, "id": vessel_id},
                )
                conn.execute(text("DELETE FROM position WHERE vessel_id = :id"), {"id": vessel_id})
                conn.execute(
                    text(
                        "INSERT INTO position (vessel_id, ts, sog_mps) "
                        "VALUES (:id, now() - interval '1 hour', 1)"
                    ),
                    {"id": vessel_id},
                )
                conn.execute(
                    text(
                        "INSERT INTO position (vessel_id, ts, sog_mps) VALUES (:id, now(), :speed)"
                    ),
                    {"id": vessel_id, "speed": speed},
                )
            for moving in (True, False):
                response = client.get(
                    "/api/v1/vessels",
                    params={"area": "duna", "q": slug[-32:], "moving": moving},
                )
                assert response.status_code == 200
                assert (vessel_id in [item["id"] for item in response.json()["data"]]) == (
                    moving == expected
                )
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE vessel SET last_position_ts = now() WHERE id = :id"), {"id": vessel_id}
            )
            conn.execute(text("DELETE FROM position WHERE vessel_id = :id"), {"id": vessel_id})
            conn.execute(
                text(
                    "INSERT INTO position (vessel_id, ts, sog_mps) "
                    "VALUES (:id, now() - interval '25 hours', 1)"
                ),
                {"id": vessel_id},
            )
        for moving in (True, False):
            response = client.get(
                "/api/v1/vessels", params={"area": "duna", "q": slug[-32:], "moving": moving}
            )
            assert response.status_code == 200
            assert (vessel_id in [item["id"] for item in response.json()["data"]]) is not moving
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM position WHERE vessel_id = :id"), {"id": vessel_id})
        for moving in (True, False):
            response = client.get(
                "/api/v1/vessels", params={"area": "duna", "q": slug[-32:], "moving": moving}
            )
            assert response.status_code == 200
            assert (vessel_id in [item["id"] for item in response.json()["data"]]) is not moving
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})
        engine.dispose()


def test_catalog_filters_work_with_public_api_role(client: TestClient, seeded_vessel: int):
    async def public_role_session(request: Request):
        async with request.app.state.session_factory() as session:
            await session.execute(text("SET LOCAL ROLE public_api"))
            assert await session.scalar(text("SELECT current_user")) == "public_api"
            yield session

    app.dependency_overrides[get_session] = public_role_session
    try:
        for filters in ({"section": 1}, {"basin": 1}, {"moving": True}, {"moving": False}):
            response = client.get("/api/v1/vessels", params={"area": "duna", **filters})
            assert response.status_code == 200
    finally:
        app.dependency_overrides.pop(get_session)


def test_a_lapazas_bolto(client: TestClient, seeded_vessel: int):
    """**A lapozás** (a F-CAT-02) → **a `per_page=1` és a `page=2`
    más elemet ad**."""
    r1 = client.get("/api/v1/vessels", params={"area": "duna", "per_page": 1, "page": 1})
    r2 = client.get("/api/v1/vessels", params={"area": "duna", "per_page": 1, "page": 2})
    assert r1.status_code == 200
    assert r2.status_code == 200

    b1 = r1.json()
    b2 = r2.json()
    assert b1["meta"]["per_page"] == 1
    assert b1["meta"]["has_more"] is True
    assert b1["data"] and b2["data"]
    assert b1["data"][0]["id"] != b2["data"][0]["id"]

    # **a `meta.total` a szures UTANI teljes darabszam** (a 03 §5.5)
    assert b1["meta"]["total"] == b2["meta"]["total"]
    assert b1["meta"]["total"] >= 2


def test_a_nagyon_nagy_lapszam_elfogadhato_keres(client: TestClient, seeded_vessel: int):
    """**A `(page-1)*per_page` túlcsordulna a bigintet** -> **a hiba a
    keresőhöz tartozik** -> **422**, nem 500 (a `03` §5.5).
    """
    for path in (
        "/api/v1/vessels",
        "/api/v1/ports",
        "/api/v1/locks",
        "/api/v1/waterways",
        "/api/v1/river-sections",
        "/api/v1/basins",
        "/api/v1/vessel-types",
        "/api/v1/operators",
        "/api/v1/routes",
        "/api/v1/cargo-types",
    ):
        response = client.get(path, params={"page": 9223372036854775807, "per_page": 50})
        assert response.status_code == 422, f"{path}: {response.status_code}"


def test_a_verifikacio_szuro_a_tarolt_ertekre_epul(client: TestClient, seeded_vessel: int):
    """**A `verification` szűrő a TÁROLT értékre épül** (a 03 §3.1:
    a szűrő indexelt → a tárolt `vessel.verification_level`) → **a
    seedelt hajó `name_only`-t tárol** → **a `name_only` szűrő
    megtalálja, az `ais_identified` nem** (az a számított érték).
    """
    r_stored = client.get("/api/v1/vessels", params={"area": "duna", "verification": "name_only"})
    r_computed = client.get(
        "/api/v1/vessels", params={"area": "duna", "verification": "ais_identified"}
    )
    assert r_stored.status_code == 200
    assert r_computed.status_code == 200

    stored_ids = {i["id"] for i in r_stored.json()["data"]}
    computed_ids = {i["id"] for i in r_computed.json()["data"]}
    assert seeded_vessel in stored_ids
    assert seeded_vessel not in computed_ids


def test_az_openapi_sema_elkesz(client: TestClient):
    """**Az OpenAPI séma** (a 03 §5.1a) → **a specifikáció a kódból
    jön** → **a `/api/v1/vessels` a `Page[VesselListItem]` burkolót
    adja**."""
    schema = client.get("/openapi.json").json()
    assert "/api/v1/vessels" in schema["paths"]
    assert "/health" in schema["paths"]

    # a generikus burkolo a `data`/`meta` (a 03 §5.5)
    ref = schema["paths"]["/api/v1/vessels"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    name = ref.split("/")[-1]
    assert name.startswith("Page")


def test_az_adatlap_visszaadja_a_hajot(client: TestClient, seeded_vessel: int):
    """A `GET /api/v1/vessels/{id}` a hajo adatlapjat adja (a F-DET-01)."""
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}")
    assert resp.status_code == 200
    body = resp.json()

    # **a `Data[T]` burkolo** (a 03 §5.5) -> **nem a `Page[T]`**
    assert "data" in body and "meta" in body
    assert body["meta"]["total"] == 1
    type_translation = body["meta"]["translation_fallback"]["vessel_type_name"]
    assert type_translation["requested"] == "hu"
    assert type_translation["fallback"] == (
        type_translation["used"] is not None and type_translation["used"] != "hu"
    )
    assert type_translation["missing"] == (type_translation["used"] is None)

    detail = body["data"]
    assert detail["id"] == seeded_vessel
    assert detail["slug"] == "test-hajo"
    types = client.get("/api/v1/vessel-types", params={"per_page": 200}).json()["data"]
    assert any(item["code"] == detail["vessel_type_code"] for item in types)
    assert "operator_id" in detail
    assert detail["name"] == "TESZTHAJO"
    assert detail["status"] == "active"
    assert detail["operating_area"] == "duna"
    assert detail["destination"] == "Budapest"


def test_catalogue_search_accepts_exact_identifier(client: TestClient, seeded_vessel: int):
    response = client.get("/api/v1/vessels", params={"area": "duna", "q": "87654321"})
    assert response.status_code == 200
    assert seeded_vessel in [item["id"] for item in response.json()["data"]]
    assert response.json()["meta"]["total"] is None
    other_area = client.get("/api/v1/vessels", params={"area": "balaton", "q": "87654321"})
    assert seeded_vessel not in [item["id"] for item in other_area.json()["data"]]


@pytest.mark.asyncio
async def test_balaton_capacity_filter_api(seeded_vessel: int):
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    await session.execute(
                        text(
                            "UPDATE vessel SET operating_area = 'balaton', passenger_capacity = 80, "
                            "has_enclosed_deck = true, has_toilet = false, has_restaurant = true "
                            "WHERE id = :id"
                        ),
                        {"id": seeded_vessel},
                    )

                    async def override_session():
                        yield session

                    app.dependency_overrides[get_session] = override_session
                    try:
                        async with AsyncClient(
                            transport=ASGITransport(app=app), base_url="http://test"
                        ) as client:
                            for minimum, maximum, expected in ((80, 80, True), (81, 120, False)):
                                response = await client.get(
                                    "/api/v1/vessels",
                                    params={
                                        "area": "balaton",
                                        "min_passengers": minimum,
                                        "max_passengers": maximum,
                                    },
                                )
                                assert response.status_code == 200
                                assert (
                                    seeded_vessel
                                    in [item["id"] for item in response.json()["data"]]
                                ) is expected
                            for params in (
                                {"area": "balaton", "min_passengers": -1},
                                {"area": "balaton", "max_passengers": 2147483648},
                                {"area": "balaton", "min_passengers": 100, "max_passengers": 80},
                                {"area": "duna", "min_passengers": 0},
                                {"area": "duna", "has_toilet": "false"},
                                {"area": "duna", "has_enclosed_deck": "true"},
                                {"area": "duna", "has_restaurant": "true"},
                                {"area": "duna", "has_reported_accessibility": "false"},
                                {"has_reported_accessibility": "true"},
                                {"area": "balaton", "has_toilet": "invalid"},
                                {"area": "balaton", "has_restaurant": "unknown"},
                                {"area": "balaton", "has_reported_accessibility": "unknown"},
                            ):
                                response = await client.get("/api/v1/vessels", params=params)
                                assert response.status_code == 422
                            for toilet, expected in (("false", True), ("true", False)):
                                response = await client.get(
                                    "/api/v1/vessels",
                                    params={
                                        "area": "balaton",
                                        "q": "87654321",
                                        "has_enclosed_deck": "true",
                                        "has_toilet": toilet,
                                    },
                                )
                                assert response.status_code == 200
                                assert (
                                    seeded_vessel
                                    in [item["id"] for item in response.json()["data"]]
                                ) is expected
                            detail = await client.get(f"/api/v1/vessels/{seeded_vessel}")
                            assert detail.json()["data"]["has_enclosed_deck"] is True
                            assert detail.json()["data"]["has_toilet"] is False
                            assert detail.json()["data"]["has_restaurant"] is True
                            for value, expected in (("true", True), ("false", False)):
                                response = await client.get(
                                    "/api/v1/vessels",
                                    params={
                                        "area": "balaton",
                                        "q": "87654321",
                                        "has_restaurant": value,
                                    },
                                )
                                assert response.status_code == 200
                                assert (
                                    seeded_vessel
                                    in [item["id"] for item in response.json()["data"]]
                                ) is expected
                            await session.execute(
                                text("UPDATE vessel SET has_restaurant = NULL WHERE id = :id"),
                                {"id": seeded_vessel},
                            )
                            for value in ("true", "false"):
                                response = await client.get(
                                    "/api/v1/vessels",
                                    params={
                                        "area": "balaton",
                                        "q": "87654321",
                                        "has_restaurant": value,
                                    },
                                )
                                assert seeded_vessel not in [
                                    item["id"] for item in response.json()["data"]
                                ]
                            detail = await client.get(f"/api/v1/vessels/{seeded_vessel}")
                            assert detail.json()["data"]["has_restaurant"] is None
                            for stored in (True, False, None):
                                await session.execute(
                                    text(
                                        "UPDATE vessel SET has_reported_accessibility = :value "
                                        "WHERE id = :id"
                                    ),
                                    {"id": seeded_vessel, "value": stored},
                                )
                                for value in (True, False):
                                    response = await client.get(
                                        "/api/v1/vessels",
                                        params={
                                            "area": "balaton",
                                            "q": "87654321",
                                            "min_passengers": 80,
                                            "has_reported_accessibility": str(value).lower(),
                                        },
                                    )
                                    assert response.status_code == 200
                                    assert (
                                        seeded_vessel
                                        in [item["id"] for item in response.json()["data"]]
                                    ) is (stored is value)
                                detail = await client.get(f"/api/v1/vessels/{seeded_vessel}")
                                assert detail.json()["data"]["has_reported_accessibility"] is stored
                    finally:
                        del app.dependency_overrides[get_session]
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_catalogue_search_by_destination_unlocode_postgresql(seeded_vessel: int):
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    port_id = await session.scalar(
                        text("""
                            INSERT INTO port (code, unlocode, port_type, waterway_id, country_code)
                            VALUES (:code, 'ZZQ9Z', 'public_port',
                                    (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU')
                            RETURNING id
                        """),
                        {"code": f"SEARCH-{uuid4().hex}"},
                    )
                    await session.execute(
                        text("UPDATE vessel SET destination_port_id = :port WHERE id = :vessel"),
                        {"port": port_id, "vessel": seeded_vessel},
                    )

                    async def override_session():
                        yield session

                    app.dependency_overrides[get_session] = override_session
                    try:
                        async with AsyncClient(
                            transport=ASGITransport(app=app), base_url="http://test"
                        ) as client:
                            for area, expected in (("duna", True), ("balaton", False)):
                                response = await client.get(
                                    "/api/v1/vessels", params={"area": area, "q": "zzq9z"}
                                )
                                assert response.status_code == 200
                                assert (
                                    seeded_vessel
                                    in [item["id"] for item in response.json()["data"]]
                                ) is expected
                    finally:
                        del app.dependency_overrides[get_session]
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


def test_feedback_submission_is_validated_and_rate_limited(client: TestClient, seeded_vessel: int):
    app.state.feedback_attempts.clear()
    app.dependency_overrides[get_anon_session] = anon_role_session
    try:
        schema = app.openapi()["components"]["schemas"]["FeedbackCreated"]
        assert {"id", "status"} <= set(schema["required"])
        for _ in range(5):
            response = client.post(
                "/api/v1/feedback",
                json={
                    "vessel_id": seeded_vessel,
                    "subject": "data_correction",
                    "category": "data_correction",
                    "body": "  Missing vessel detail  ",
                },
            )
            assert response.status_code == 201
            assert response.json()["status"] == "new"

        limited = client.post(
            "/api/v1/feedback",
            json={
                "vessel_id": seeded_vessel,
                "subject": "data_correction",
                "category": "data_correction",
                "body": "One more correction",
            },
        )
        assert limited.status_code == 429
        assert limited.headers["content-type"] == "application/problem+json"
        assert 0 < int(limited.headers["Retry-After"]) <= 3600
    finally:
        del app.dependency_overrides[get_anon_session]


def test_feedback_rejects_unknown_vessels_and_invalid_payloads(
    client: TestClient, seeded_vessel: int
):
    app.state.feedback_attempts.clear()
    app.dependency_overrides[get_anon_session] = anon_role_session
    try:
        missing_vessel = client.post(
            "/api/v1/feedback",
            json={"vessel_id": 999999999, "body": "Missing vessel"},
        )
        assert missing_vessel.status_code == 404

        whitespace = client.post(
            "/api/v1/feedback",
            json={"vessel_id": seeded_vessel, "body": "   "},
        )
        assert whitespace.status_code == 422

        oversized = client.post(
            "/api/v1/feedback",
            json={"vessel_id": seeded_vessel, "body": "x" * 2001},
        )
        assert oversized.status_code == 422
        missing_id = client.post("/api/v1/feedback", json={"body": "Missing explicit ID"})
        assert missing_id.status_code == 422
    finally:
        del app.dependency_overrides[get_anon_session]


def test_unlinked_feedback_is_persisted_and_shares_the_rate_limit(
    client: TestClient, seeded_vessel: int
):
    import asyncio

    app.state.feedback_attempts.clear()
    app.dependency_overrides[get_anon_session] = anon_role_session
    try:
        response = client.post(
            "/api/v1/feedback", json={"vessel_id": None, "body": "  Missing Danube vessel  "}
        )
        assert response.status_code == 201
        feedback_id = response.json()["id"]

        async def read_feedback():
            engine = create_async_engine(os.environ["DATABASE_URL"])
            try:
                async with engine.connect() as connection:
                    return (
                        await connection.execute(
                            text(
                                "SELECT vessel_id, subject, category, body FROM feedback WHERE id = :id"
                            ),
                            {"id": feedback_id},
                        )
                    ).one()
            finally:
                await engine.dispose()

        assert asyncio.run(read_feedback()) == (
            None,
            "data_correction",
            "data_correction",
            "Missing Danube vessel",
        )
        for _ in range(4):
            response = client.post(
                "/api/v1/feedback",
                json={"vessel_id": seeded_vessel, "body": "A known vessel"},
            )
            assert response.status_code == 201
        limited = client.post(
            "/api/v1/feedback", json={"vessel_id": None, "body": "Another missing vessel"}
        )
        assert limited.status_code == 429
    finally:
        del app.dependency_overrides[get_anon_session]
        app.state.feedback_attempts.clear()


def test_feedback_is_unavailable_without_anonymous_database_role(
    client: TestClient, seeded_vessel: int
):
    anon_factory = app.state.anon_session_factory
    app.state.anon_session_factory = None
    try:
        response = client.post(
            "/api/v1/feedback",
            json={"vessel_id": seeded_vessel, "body": "Missing anon configuration"},
        )
        assert response.status_code == 503
    finally:
        app.state.anon_session_factory = anon_factory


@pytest.mark.asyncio
async def test_detail_power_and_record_updated_with_postgresql(seeded_vessel: int):
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:

                    async def override_session():
                        yield session

                    app.dependency_overrides[get_session] = override_session
                    try:
                        async with AsyncClient(
                            transport=ASGITransport(app=app), base_url="http://test"
                        ) as client:
                            for power in (0, 1250, None):
                                updated = (
                                    await session.execute(
                                        text(
                                            "UPDATE vessel SET power_kw = :power WHERE id = :id "
                                            "RETURNING updated_at"
                                        ),
                                        {"id": seeded_vessel, "power": power},
                                    )
                                ).scalar_one()
                                response = await client.get(f"/api/v1/vessels/{seeded_vessel}")
                                assert response.status_code == 200
                                detail = response.json()["data"]
                                assert detail["power_kw"] == power
                                assert detail["is_self_propelled"] is True
                                assert (
                                    datetime.fromisoformat(
                                        detail["updated_at"].replace("Z", "+00:00")
                                    )
                                    == updated
                                )
                    finally:
                        del app.dependency_overrides[get_session]
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_detail_translation_fallback_with_postgresql(seeded_vessel: int):
    from duna.repositories.vessel_detail_repo import get_vessel_detail

    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    port_id = (
                        await session.execute(
                            text("""
                                INSERT INTO port (code, port_type, waterway_id, country_code)
                                VALUES (:code, 'public_port',
                                        (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU')
                                RETURNING id
                            """),
                            {"code": f"HOME-{uuid4().hex}"},
                        )
                    ).scalar_one()
                    await session.execute(
                        text("""
                            INSERT INTO port_i18n (port_id, lang, name)
                            VALUES (:id, 'en', 'English port'), (:id, 'de', :blank)
                        """),
                        {"id": port_id, "blank": "\t\u00a0"},
                    )
                    destination_id = (
                        await session.execute(
                            text("""
                                INSERT INTO port (code, port_type, waterway_id, country_code)
                                VALUES (:code, 'public_port',
                                        (SELECT id FROM waterway WHERE code = 'DUNA'), 'HU')
                                RETURNING id
                            """),
                            {"code": f"DEST-{uuid4().hex}"},
                        )
                    ).scalar_one()
                    await session.execute(
                        text("""
                            INSERT INTO port_i18n (port_id, lang, name)
                            VALUES (:id, 'en', 'Destination port')
                        """),
                        {"id": destination_id},
                    )
                    await session.execute(
                        text(
                            "UPDATE vessel SET home_port_id = :port, destination_port_id = :dest, "
                            "destination = 'free-text destination' WHERE id = :vessel"
                        ),
                        {"port": port_id, "dest": destination_id, "vessel": seeded_vessel},
                    )
                    operator_id = (
                        await session.execute(
                            text(
                                "INSERT INTO operator (legal_name, country_code) "
                                "VALUES ('Test operator', 'HU') RETURNING id"
                            )
                        )
                    ).scalar_one()
                    await session.execute(
                        text("""
                            INSERT INTO operator_i18n (operator_id, lang, display_name)
                            VALUES (:id, 'en', 'English operator'), (:id, 'de', :blank)
                        """),
                        {"id": operator_id, "blank": "\t\u00a0"},
                    )
                    await session.execute(
                        text("UPDATE vessel SET operator_id = :operator WHERE id = :vessel"),
                        {"operator": operator_id, "vessel": seeded_vessel},
                    )
                    await session.execute(
                        text("""
                            INSERT INTO vessel_ownership (vessel_id, operator_id, valid_from)
                            VALUES (:vessel, :operator, '2031-01-01')
                        """),
                        {"operator": operator_id, "vessel": seeded_vessel},
                    )
                    await session.execute(
                        text(
                            "DELETE FROM vessel_type_i18n WHERE vessel_type_code = "
                            "(SELECT vessel_type_code FROM vessel WHERE id = :id)"
                        ),
                        {"id": seeded_vessel},
                    )
                    await session.execute(
                        text(
                            "INSERT INTO vessel_type_i18n (vessel_type_code, lang, name)"
                            " SELECT vessel_type_code, :lang, :name FROM vessel WHERE id = :id"
                        ),
                        [
                            {"id": seeded_vessel, "lang": "hu", "name": "Magyar típus"},
                            {"id": seeded_vessel, "lang": "en", "name": "English type"},
                            {"id": seeded_vessel, "lang": "de", "name": "\t\u00a0"},
                        ],
                    )
                    for lang, name, used, fallback in [
                        ("hu", "Magyar típus", "hu", False),
                        ("de", "English type", "en", True),
                    ]:
                        result = await get_vessel_detail(session, seeded_vessel, lang)
                        assert result is not None
                        assert result.data.vessel_type_name == name
                        assert result.meta.translation_fallback is not None
                        info = result.meta.translation_fallback["vessel_type_name"]
                        assert (info.requested, info.used, info.fallback, info.missing) == (
                            lang,
                            used,
                            fallback,
                            False,
                        )

                    async def override_session():
                        yield session

                    app.dependency_overrides[get_session] = override_session
                    try:
                        async with AsyncClient(
                            transport=ASGITransport(app=app), base_url="http://test"
                        ) as client:
                            response = await client.get(
                                f"/api/v1/vessels/{seeded_vessel}", params={"lang": "de"}
                            )
                            periods = await client.get(
                                f"/api/v1/vessels/{seeded_vessel}/ownership",
                                params={"lang": "de"},
                            )
                            catalog = await client.get(
                                "/api/v1/vessels",
                                params={"area": "duna", "q": "87654321", "lang": "de"},
                            )
                            search_result = await client.get(
                                "/api/v1/search",
                                params={"area": "duna", "q": "87654321", "lang": "de"},
                            )
                            types = await client.get(
                                "/api/v1/vessel-types", params={"lang": "de", "per_page": 200}
                            )
                        assert response.status_code == 200
                        body = response.json()
                        assert body["data"]["vessel_type_name"] == "English type"
                        for listing in (catalog, search_result):
                            assert listing.status_code == 200
                            item = next(
                                item
                                for item in listing.json()["data"]
                                if item["id"] == seeded_vessel
                            )
                            assert (
                                item["vessel_type_name"],
                                item["vessel_type_name_language"],
                                item["vessel_type_name_fallback"],
                            ) == ("English type", "en", True)
                            assert item["operator_name"] == "English operator"
                            assert item["operator_name_translation"] == {
                                "requested": "de",
                                "used": "en",
                                "fallback": True,
                                "missing": False,
                            }
                        assert types.status_code == 200
                        vessel_type = next(
                            item
                            for item in types.json()["data"]
                            if item["code"] == body["data"]["vessel_type_code"]
                        )
                        assert (vessel_type["name"], vessel_type["name_language"]) == (
                            "English type",
                            "en",
                        )
                        assert body["data"]["home_port_id"] == port_id
                        assert body["data"]["home_port_name"] == "English port"
                        assert body["data"]["destination"] == "free-text destination"
                        assert body["data"]["destination_port_id"] == destination_id
                        assert body["data"]["destination_port_name"] == "Destination port"
                        assert (
                            body["meta"]["translation_fallback"]["destination_port_name"]["used"]
                            == "en"
                        )
                        assert body["data"]["operator_name"] == "English operator"
                        expected_period = {
                            "operator_name": "English operator",
                            "operator_name_translation": {
                                "requested": "de",
                                "used": "en",
                                "fallback": True,
                                "missing": False,
                            },
                            "valid_from": "2031-01-01",
                            "valid_to": None,
                        }
                        assert body["data"]["ownership"][0] == expected_period
                        assert periods.status_code == 200
                        assert periods.json()["data"][0] == expected_period
                        assert body["meta"]["translation_fallback"]["operator_name"]["used"] == "en"
                        assert (
                            body["meta"]["translation_fallback"]["home_port_name"]["used"] == "en"
                        )
                        assert body["meta"]["translation_fallback"]["vessel_type_name"] == {
                            "requested": "de",
                            "used": "en",
                            "fallback": True,
                            "missing": False,
                        }
                    finally:
                        del app.dependency_overrides[get_session]
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


def test_a_decimal_stringkent_megy_ki(client: TestClient, seeded_vessel: int):
    """**A `Decimal` -> `string`** (a `prof` reviewer M-4 findingje) ->
    **a JSON-ban nem a `85.5` float, hanem a `"85.50"` string** ->
    **a `length_m` a tipusa is `str | None`**.
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}")
    detail = resp.json()["data"]

    assert isinstance(detail["length_m"], str)
    assert detail["length_m"] == "85.50"
    assert isinstance(detail["beam_m"], str)
    assert detail["draught_max_m"] == "2.50"
    assert detail["draught_reference"] == "RNW"
    assert detail["draught_reference_text"] == "RNW reference"
    assert detail["destination_eta"] == "2026-12-01T10:30:00Z"


def test_a_bizonyossagi_szint_a_szamított(client: TestClient, seeded_vessel: int):
    """**A `verification_level` a SZÁMÍTOTT érték** (a 03 §5.4) ->
    **a `vessel_verification` nézetből** -> **a tárolt `name_only`
    ellenére `ais_identified`** (az AIS-eredetű ENI miatt).
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}")
    detail = resp.json()["data"]

    assert detail["verification_level"] == "ais_identified"
    assert detail["verification_source"] == "stored_stale"


def test_a_mezonekenti_eredet_a_konfliktust_lattatja(client: TestClient, seeded_vessel: int):
    """**A `vessel_data_origin`** (the F-DET-15) -> **a ket forras, a ket
    kulonbozo ertek** -> **a konfliktus LATTHATO** (a `prof` reviewer
    C-3 findingje).
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}")
    detail = resp.json()["data"]

    origins = detail["origins"]
    assert len(origins) == 2

    by_origin = {o["origin"]: o for o in origins}
    assert "ais" in by_origin
    assert "operator_claimed" in by_origin
    assert by_origin["ais"]["value_snapshot"] == "85.50"
    assert by_origin["operator_claimed"]["value_snapshot"] == "87.00"
    assert by_origin["ais"]["observed_at"]
    assert by_origin["ais"]["confidence"] == 0.9


@pytest.mark.asyncio
async def test_catalog_and_search_return_selected_vessel_name_language(seeded_vessel: int):
    from duna.repositories.search_repo import SearchParams, search
    from duna.repositories.vessel_repo import VesselFilters, list_vessels

    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    await session.execute(
                        text(
                            "INSERT INTO language (code, name_native, name_en) "
                            "VALUES ('fr', 'Français', 'French') "
                            "ON CONFLICT (code) DO NOTHING"
                        )
                    )
                    scenarios = [
                        ([("de", "Deutsch"), ("en", "English")], "Deutsch", "de", False),
                        ([("de", "\u00a0 "), ("en", "English")], "English", "en", True),
                        ([("fr", "Français")], "Français", "fr", True),
                        ([("de", "\u00a0 ")], None, None, True),
                    ]
                    for names, expected, language, fallback in scenarios:
                        await session.execute(
                            text("DELETE FROM vessel_i18n WHERE vessel_id = :id"),
                            {"id": seeded_vessel},
                        )
                        for name_lang, name in names:
                            await session.execute(
                                text(
                                    "INSERT INTO vessel_i18n (vessel_id, lang, name) "
                                    "VALUES (:id, :lang, :name)"
                                ),
                                {"id": seeded_vessel, "lang": name_lang, "name": name},
                            )
                        if expected is None:
                            expected = await session.scalar(
                                text("SELECT sort_name FROM vessel WHERE id = :id"),
                                {"id": seeded_vessel},
                            )
                        items, _, _ = await list_vessels(
                            session, VesselFilters(area="duna", lang="de", q="87654321")
                        )
                        matches, _, _, _ = await search(
                            session, SearchParams(area="duna", lang="de", q="87654321")
                        )
                        for results in (items, matches):
                            item = next(item for item in results if item.id == seeded_vessel)
                            assert (item.name, item.name_language, item.name_fallback) == (
                                expected,
                                language,
                                fallback,
                            )
                            if language == "fr" or language is None:
                                assert item.available_languages == []
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_unnamed_vessel_uses_mmsi_in_catalog_search_and_detail(seeded_vessel: int):
    from duna.repositories.search_repo import SearchParams, search
    from duna.repositories.vessel_detail_repo import get_vessel_detail
    from duna.repositories.vessel_repo import VesselFilters, list_vessels

    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    await session.execute(
                        text(
                            "INSERT INTO vessel_identifier "
                            "(vessel_id, identifier_type, value, is_primary, origin) "
                            "VALUES (:id, 'mmsi', '243070510', true, 'ais')"
                        ),
                        {"id": seeded_vessel},
                    )
                    await session.execute(
                        text("DELETE FROM vessel_i18n WHERE vessel_id = :id"), {"id": seeded_vessel}
                    )
                    await session.execute(
                        text(
                            "UPDATE vessel SET sort_name = '', "
                            "last_ais_received_at = '2026-11-30 13:00:00+00' WHERE id = :id"
                        ),
                        {"id": seeded_vessel},
                    )
                    items, _, _ = await list_vessels(
                        session, VesselFilters(area="duna", lang="hu", q="87654321")
                    )
                    matches, _, _, _ = await search(
                        session, SearchParams(area="duna", lang="hu", q="87654321")
                    )
                    for results in (items, matches):
                        item = next(item for item in results if item.id == seeded_vessel)
                        assert (item.name, item.name_language, item.available_languages) == (
                            "MMSI 243070510",
                            None,
                            [],
                        )
                    detail = await get_vessel_detail(session, seeded_vessel, "hu")
                    assert detail is not None
                    assert detail.data.name == "MMSI 243070510"
                    assert detail.data.last_ais_received_at is not None
                    assert (
                        detail.data.last_ais_received_at.isoformat() == "2026-11-30T13:00:00+00:00"
                    )
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_receiver_observation_does_not_override_the_stored_area(seeded_vessel: int):
    """**A terület-szivárgás lezárva:** az AIS-vétel nem vonja át a hajót a másik területre.

    **A funkcióleírás szerint a balatoni adatok az R1-ben nem publikálódnak**
    -> a másik területre jelölt hajó a másik terület katalógusában marad, akkor
    is, ha a vevő észlelte.
    """
    from duna.repositories.search_repo import SearchParams, search
    from duna.repositories.vessel_repo import VesselFilters, list_vessels

    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    await session.execute(
                        text("""
                            UPDATE vessel SET operating_area = 'balaton',
                                last_ais_received_at = '2026-11-30 13:00:00+00'
                            WHERE id = :id
                        """),
                        {"id": seeded_vessel},
                    )
                    filters = VesselFilters(area="duna", lang="hu", q="87654321")
                    params = SearchParams(area="duna", lang="hu", q="87654321")
                    items, _, _ = await list_vessels(session, filters)
                    matches, _, _, _ = await search(session, params)
                    assert all(item.id != seeded_vessel for item in items)
                    assert all(item.id != seeded_vessel for item in matches)

                    lake_filters = VesselFilters(area="balaton", lang="hu", q="87654321")
                    lake_params = SearchParams(area="balaton", lang="hu", q="87654321")
                    lake, _, _ = await list_vessels(session, lake_filters)
                    lake_matches, _, _, _ = await search(session, lake_params)
                    assert any(item.id == seeded_vessel for item in lake)
                    assert any(item.id == seeded_vessel for item in lake_matches)
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


async def test_catalog_search_and_detail_regressions_postgresql(seeded_vessel: int):
    """Multiple identifiers, fallback and position work against the real schema."""
    from duna.repositories.search_repo import SearchParams, search
    from duna.repositories.vessel_detail_repo import get_vessel_detail
    from duna.repositories.vessel_repo import VesselFilters, list_vessels

    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    before, total_before, _ = await list_vessels(
                        session, VesselFilters(area="duna", q="teszthajo")
                    )
                    identifier = f"regression-{seeded_vessel}"
                    await session.execute(
                        text(
                            "INSERT INTO vessel_identifier"
                            " (vessel_id, identifier_type, value, is_primary, origin)"
                            " VALUES (:id, 'internal_code', :value, false, 'official')"
                        ),
                        {"id": seeded_vessel, "value": identifier},
                    )
                    after, total_after, _ = await list_vessels(
                        session, VesselFilters(area="duna", q="teszthajo")
                    )
                    assert [item.id for item in before] == [item.id for item in after]
                    assert total_before == total_after
                    found, total, _, _ = await search(
                        session, SearchParams(area="duna", q=identifier, lang="en")
                    )
                    assert [item.id for item in found] == [seeded_vessel]
                    assert total == 1
                    found, _, hint, _ = await search(
                        session, SearchParams(area="balaton", q=identifier)
                    )
                    assert not found
                    assert hint
                    found, _, hint, _ = await search(
                        session, SearchParams(area="duna", q="%%", lang="hu")
                    )
                    assert not found
                    assert not hint
                    await session.execute(
                        text("UPDATE vessel SET callsign = 'TEST_%' WHERE id = :id"),
                        {"id": seeded_vessel},
                    )
                    found, _, _, _ = await search(
                        session, SearchParams(area="duna", q="ST_%", lang="hu")
                    )
                    assert [item.id for item in found] == [seeded_vessel]
                    found, _, hint, _ = await search(
                        session, SearchParams(area="balaton", q="ST_%", lang="hu")
                    )
                    assert not found
                    assert hint
                    await session.execute(
                        text(
                            "UPDATE vessel_i18n SET name = 'Hajó 50%_A' WHERE vessel_id = :id AND lang = 'hu'"
                        ),
                        {"id": seeded_vessel},
                    )
                    await session.execute(
                        text("UPDATE vessel SET sort_name = 'hajo 50  a' WHERE id = :id"),
                        {"id": seeded_vessel},
                    )
                    found, _, _, _ = await search(
                        session, SearchParams(area="duna", q="hajo 50%", lang="hu")
                    )
                    assert [item.id for item in found] == [seeded_vessel]
                    found, _, more = await list_vessels(
                        session,
                        VesselFilters(area="duna", q="hajo 50%", lang="en", per_page=1),
                    )
                    assert [item.id for item in found] == [seeded_vessel]
                    assert not more
                    found, _, _ = await list_vessels(
                        session, VesselFilters(area="duna", q="hajo%50")
                    )
                    assert not found
                    await session.execute(
                        text(
                            "UPDATE vessel_i18n SET name = 'αλφα%' WHERE vessel_id = :id AND lang = 'hu'"
                        ),
                        {"id": seeded_vessel},
                    )
                    for query, expected in (("αλφα%", [seeded_vessel]), ("άλφα%", [])):
                        found, _, _, _ = await search(
                            session, SearchParams(area="duna", q=query, lang="hu")
                        )
                        assert [item.id for item in found] == expected
                        found, _, _ = await list_vessels(
                            session, VesselFilters(area="duna", q=query, lang="hu")
                        )
                        assert [item.id for item in found] == expected
                    await session.execute(
                        text(
                            "UPDATE vessel_i18n SET name = '_ά' WHERE vessel_id = :id AND lang = 'hu'"
                        ),
                        {"id": seeded_vessel},
                    )
                    for query, expected in (("_ά", [seeded_vessel]), ("_α", [])):
                        found, _, _, _ = await search(
                            session, SearchParams(area="duna", q=query, lang="hu")
                        )
                        assert [item.id for item in found] == expected
                        found, _, _ = await list_vessels(
                            session, VesselFilters(area="duna", q=query, lang="hu")
                        )
                        assert [item.id for item in found] == expected
                    await session.execute(
                        text(
                            "UPDATE vessel_i18n SET name = 'TESZTHAJO' WHERE vessel_id = :id AND lang = 'hu'"
                        ),
                        {"id": seeded_vessel},
                    )
                    await session.execute(
                        text(
                            "INSERT INTO position (vessel_id, ts, river_km)"
                            " VALUES (:id, now(), 1642)"
                        ),
                        {"id": seeded_vessel},
                    )
                    detail = await get_vessel_detail(session, seeded_vessel, "en")
                    assert detail is not None
                    assert detail.data.name == "TESZTHAJO"
                    assert detail.data.location_text == "1642 km"
                    assert [part.model_dump() for part in detail.data.location_parts] == [
                        {"kind": "river_km", "text": "1642 km", "translation": None}
                    ]
                    section_id = await session.scalar(
                        text("SELECT id FROM river_section WHERE code = 'DUNA-01'")
                    )
                    await session.execute(
                        text("DELETE FROM river_section_i18n WHERE river_section_id = :id"),
                        {"id": section_id},
                    )
                    await session.execute(
                        text("""
                            INSERT INTO river_section_i18n (river_section_id, lang, name)
                            VALUES (:id, 'hu', 'Magyar szakasz'), (:id, 'de', :blank)
                        """),
                        {"id": section_id, "blank": "\t\u00a0"},
                    )
                    await session.execute(
                        text("""
                            INSERT INTO position (vessel_id, ts, river_km, river_section_id)
                            VALUES (:id, now() + interval '1 second', 1642, :section)
                        """),
                        {"id": seeded_vessel, "section": section_id},
                    )
                    detail = await get_vessel_detail(session, seeded_vessel, "de")
                    assert detail is not None
                    section = next(p for p in detail.data.location_parts if p.kind == "section")
                    assert section.text == "Magyar szakasz"
                    assert section.translation is not None
                    assert section.translation.used == "hu"
                    assert section.translation.fallback
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


def test_a_tulajdonosvaltasok_a_legutolso_elol(client: TestClient, seeded_vessel: int):
    """**A `vessel_ownership`** (a F-DET-05) -> **a datumtartomannyal**
    -> **a legutolso elol** (a jelenlegi a legelso).
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}")
    detail = resp.json()["data"]

    ownership = detail["ownership"]
    assert len(ownership) == 2
    assert ownership[0]["valid_from"] == "2021-01-01"
    assert ownership[0]["valid_to"] is None
    assert ownership[1]["valid_from"] == "2015-01-01"
    assert ownership[1]["valid_to"] == "2020-12-31"


def test_a_nem_letezo_hajo_404(client: TestClient):
    """**A 404**, ha nincs ilyen hajo (the F-DET-01)."""
    resp = client.get("/api/v1/vessels/99999999")
    assert resp.status_code == 404


@pytest.mark.parametrize(
    "resource", ["aliases", "ownership", "certificates", "identifiers", "data-origin"]
)
def test_a_nem_letezo_hajo_aleroforrasai_404(client: TestClient, resource: str):
    resp = client.get(f"/api/v1/vessels/99999999/{resource}")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "a hajo nem talalhato"}


@pytest.fixture(scope="module")
def empty_vessel():
    import asyncio
    from uuid import uuid4

    async def _seed() -> int:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as conn:
                result = await conn.execute(
                    text(
                        "INSERT INTO vessel "
                        "(slug, sort_name, vessel_type_code, operating_area, "
                        "flag_country_code, status, verification_level) "
                        "VALUES (:slug, 'TEST URES HAJO', "
                        "(SELECT code FROM vessel_type WHERE ais_type_code = 60 LIMIT 1), "
                        "'duna', (SELECT code FROM country LIMIT 1), 'active', 'name_only') "
                        "RETURNING id"
                    ),
                    {"slug": f"test-ures-hajo-{uuid4().hex}"},
                )
                return result.scalar_one()
        finally:
            await engine.dispose()

    async def _cleanup(vessel_id: int) -> None:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as conn:
                await conn.execute(text("DELETE FROM vessel WHERE id = :id"), {"id": vessel_id})
        finally:
            await engine.dispose()

    vessel_id = asyncio.run(_seed())
    try:
        yield vessel_id
    finally:
        asyncio.run(_cleanup(vessel_id))


@pytest.mark.parametrize(
    "resource", ["aliases", "ownership", "certificates", "identifiers", "data-origin"]
)
def test_ures_hajo_aleroforrasai_sikeresek(client: TestClient, empty_vessel: int, resource: str):
    resp = client.get(f"/api/v1/vessels/{empty_vessel}/{resource}")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


def test_a_kereso_azonosito_egyezes(client: TestClient, seeded_vessel: int):
    """**A pontos azonosító-egyezés** (a F-SRCH-02) -> **a
    `vessel_identifier`-ben** (az ENI) -> **a `meta.total` a PONTOS
    darabszám** (a trigram-alapú néven keresésnél `None`).
    """
    resp = client.get("/api/v1/search", params={"q": "87654321", "area": "duna"})
    assert resp.status_code == 200
    body = resp.json()

    assert body["meta"]["total"] == 1
    ids = [item["id"] for item in body["data"]]
    assert seeded_vessel in ids


def test_a_kereso_nev_egyezes_ekezet_fuggetlen(client: TestClient, seeded_vessel: int):
    """**A név-egyezés ékezet-független** (a F-SRCH-03) -> **a
    `sort_name` a triggerben `lower(unaccent(name))`** ->
    **a `TESZTHAJO` hajót a `teszthajo` (kisbetűvel)
    is megtaláljuk**.
    """
    resp = client.get("/api/v1/search", params={"q": "teszthajo", "area": "duna"})
    assert resp.status_code == 200
    body = resp.json()

    ids = [item["id"] for item in body["data"]]
    assert seeded_vessel in ids

    # **a trigram-alapú néven keresésnél a `meta.total` `None`**
    # (a 03 §5.5: nem indexelhető a számláláshoz)
    assert body["meta"]["total"] is None


def test_a_kereso_a_masik_teruleten_is_keres(client: TestClient):
    """**A terület szűkít** (a F-SRCH-04, a F-SRCH-07) -> **a `duna`
    keresés NEM találhat balatoni hajót** -> **az üres eredmény mellett
    a `meta.area_hint` jelzi, hogy a másik területen van találat**
    (a `bori` reviewer H-2 findingje) -> **a darabszám NÉLKÜL**
    (a terület-szivárgás tiltása).
    """
    resp = client.get("/api/v1/search", params={"q": "teszthajo", "area": "balaton"})
    assert resp.status_code == 200
    body = resp.json()

    # **a balatoni katalogusban nincs a hajo**
    assert body["data"] == []

    hint = body["meta"]["area_hint"]
    assert hint is not None
    assert hint["other_area"] == "duna"
    assert hint["has_matches"] is True


def test_a_kereso_rovid_q_422(client: TestClient):
    """**A `q` minimális hossza 2 karakter** (a 03 §3.2) -> **a 422
    `validation-error`**.
    """
    resp = client.get("/api/v1/search", params={"q": "a", "area": "duna"})
    assert resp.status_code == 422


def test_a_kereso_area_kotelezo(client: TestClient):
    """**Az `area` KÖTELEZŐ** (a `prof` reviewer M-5 findingje) ->
    **a 422 `validation-error`**.
    """
    resp = client.get("/api/v1/search", params={"q": "teszthajo"})
    assert resp.status_code == 422


def test_a_kereso_ekezet_fuggetlen_ekeazetes_nevre(
    client: TestClient,
):
    """**Az ékezet-független keresés** (a F-SRCH-03) -> **a
    `KIKÖTŐ HAJÓ` hajót a `kikoto` (ékezet nélkül, kisbetűvel)
    megtaláljuk** -> **a `sort_name` a triggerben
    `lower(unaccent(name))`**.

    **A fejlesztői `pgserver`-ben nincs `unaccent`** → **a
    `vessel_i18n.name` normalizált alakjára is keresünk** → **a két
    forma OR-ja mindkét környezetben ékezet-független keresést ad.**
    """
    resp = client.get("/api/v1/search", params={"q": "kikoto", "area": "duna"})
    assert resp.status_code == 200
    body = resp.json()

    slugs = [item["slug"] for item in body["data"]]
    assert "kikoto-hajo" in slugs


def test_az_aliasok_a_torteneti_nevek(client: TestClient, seeded_vessel: int):
    """**A `/aliases` a LEZÁRT neveket adja** (a F-DET-05, a 03 §3.1)
    -> **a `valid_to IS NOT NULL`** -> **a jelenlegi név a
    `vessel_i18n`-ből jön, nem duplikálódik itt.**
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}/aliases")
    assert resp.status_code == 200
    body = resp.json()

    assert body["meta"]["total"] == 1
    alias = body["data"][0]
    assert alias["name"] == "REGI HAJO"
    assert alias["name_type"] == "former"
    assert alias["valid_to"] == "2014-12-31"


def test_a_tulajdonosvaltasok_al_vegpont(client: TestClient, seeded_vessel: int):
    """**A `/ownership` a tulajdonosváltásokat adja** (a F-DET-05) ->
    **a dátumtartománnyal** -> **a legújabb elöl.**
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}/ownership")
    assert resp.status_code == 200
    body = resp.json()

    assert body["meta"]["total"] == 2
    assert body["data"][0]["valid_from"] == "2021-01-01"
    assert body["data"][0]["valid_to"] is None
    assert body["data"][1]["valid_to"] == "2020-12-31"


def test_az_engelyek_szures_nelkul(client: TestClient, seeded_vessel: int):
    """**A `/certificates` szűrés NÉLKÜL mindent ad** (a 03 §3.1) ->
    **az aktív + a lezárt engedély egyaránt** -> **a lejárton
    legrégebbi elöl.**
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}/certificates")
    assert resp.status_code == 200
    body = resp.json()

    assert body["meta"]["total"] == 2
    types = [c["cert_type"] for c in body["data"]]
    assert "passenger_certificate" in types
    assert "old_certificate" in types

    # **a lejaraton legregebbi elol**
    assert body["data"][0]["expires_at"] == "2015-01-01"


async def test_public_source_codes_on_detail_and_subresources(seeded_vessel: int):
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(bind=connection) as session:
                    code = f"source-{uuid4().hex}"
                    source_id = await session.scalar(
                        text("""
                            INSERT INTO data_source (code, name, license_ref)
                            VALUES (:code, 'Source name', 'private-license') RETURNING id
                        """),
                        {"code": code},
                    )
                    await session.execute(
                        text("""
                            UPDATE vessel_identifier SET source_id = :source
                            WHERE vessel_id = :vessel AND value = '87654321'
                        """),
                        {"source": source_id, "vessel": seeded_vessel},
                    )
                    await session.execute(
                        text("""
                            INSERT INTO vessel_data_origin
                                (vessel_id, field_name, origin, observed_at, is_current, source_id)
                            VALUES (:vessel, 'test_field', 'official', now(), true, :source),
                                   (:vessel, 'unlinked_field', 'official', now(), true, NULL)
                        """),
                        {"source": source_id, "vessel": seeded_vessel},
                    )

                    async def override_session():
                        yield session

                    app.dependency_overrides[get_session] = override_session
                    try:
                        async with AsyncClient(
                            transport=ASGITransport(app=app), base_url="http://test"
                        ) as client:
                            detail = await client.get(f"/api/v1/vessels/{seeded_vessel}")
                            origins = await client.get(
                                f"/api/v1/vessels/{seeded_vessel}/data-origin"
                            )
                            identifiers = await client.get(
                                f"/api/v1/vessels/{seeded_vessel}/identifiers"
                            )
                        assert (
                            detail.status_code
                            == origins.status_code
                            == identifiers.status_code
                            == 200
                        )
                        for entries in (detail.json()["data"]["origins"], origins.json()["data"]):
                            by_field = {item["field_name"]: item for item in entries}
                            assert (
                                by_field["test_field"]["source_name"],
                                by_field["test_field"]["source_code"],
                            ) == ("Source name", code)
                            assert by_field["unlinked_field"]["source_code"] is None
                            assert "license_ref" not in by_field["test_field"]
                        by_value = {item["value"]: item for item in identifiers.json()["data"]}
                        assert (
                            by_value["87654321"]["source_name"],
                            by_value["87654321"]["source_code"],
                        ) == ("Source name", code)
                        assert by_value["OLDABC"]["source_code"] is None
                        assert "license_ref" not in by_value["87654321"]
                    finally:
                        app.dependency_overrides.pop(get_session, None)
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


def test_az_azonositok_szures_nelkul(client: TestClient, seeded_vessel: int):
    """**Az `/identifiers` szűrés NÉLKÜL mindent ad** (a 03 §3.1) ->
    **az aktív + a lezárt azonosító egyaránt** -> **a `valid_to`
    megmutatja, melyik aktív.**
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}/identifiers")
    assert resp.status_code == 200
    body = resp.json()

    assert body["meta"]["total"] >= 2
    values = {i["value"]: i for i in body["data"]}

    # **a lezart azonosito is itt van**
    assert "OLDABC" in values
    assert values["OLDABC"]["valid_to"] == "2014-12-31"
    assert values["OLDABC"]["origin"] == "official"

    # **az aktiv azonosito**
    assert "87654321" in values
    assert values["87654321"]["valid_to"] is None


def test_a_mezonekenti_eredet_al_vegpont(client: TestClient, seeded_vessel: int):
    """**A `/data-origin` a mezőnkénti eredetet adja** (a F-DET-15) ->
    **csak az AKTUÁLIS források** (`is_current`) -> **a konfliktus
    látható.**
    """
    resp = client.get(f"/api/v1/vessels/{seeded_vessel}/data-origin")
    assert resp.status_code == 200
    body = resp.json()

    assert body["meta"]["total"] == 2
    by_origin = {o["origin"]: o for o in body["data"]}
    assert by_origin["ais"]["value_snapshot"] == "85.50"
    assert by_origin["operator_claimed"]["value_snapshot"] == "87.00"
