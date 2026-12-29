"""Az AIS vevo nyilvanos koordinataja: migracio, jogosultsag es vegpont."""

import math
import os
from pathlib import Path
from uuid import uuid4

import pgserver
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from duna.config import Settings
from duna.db import session as db_session
from duna.main import create_app


def _distance_m(lat1, lon1, lat2, lon2):
    radius = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def _geom_expression(conn, lon, lat):
    postgis = conn.scalar(sa.text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'"))
    if postgis:
        return f"ST_SetSRID(ST_MakePoint({lon}, {lat}), 4326)"
    return f"'POINT({lon} {lat})'"


@pytest.fixture(scope="module")
def database():
    root = Path(__file__).resolve().parents[4]
    directory = root / f".ais-receiver-public-db-{uuid4().hex[:8]}"
    server = pgserver.get_server(directory, cleanup_mode="delete")
    url = sa.engine.make_url(server.get_uri()).set(drivername="postgresql+psycopg")
    owner = sa.create_engine(url, poolclass=sa.pool.NullPool)
    previous_url = os.environ.get("DATABASE_URL")
    try:
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("path_separator", "os")
        command.upgrade(config, "head")
        yield owner, url.render_as_string(hide_password=False)
    finally:
        if previous_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous_url
        owner.dispose()
        server.cleanup()


def test_public_position_is_offset_and_hidden_from_public_role(database):
    owner, _ = database
    with owner.begin() as conn:
        row = conn.execute(
            sa.text("""
                SELECT public_lat, public_lon
                FROM public.ais_receiver_site
                WHERE code = 'bud01'
            """)
        ).one()
        assert abs(row.public_lat - 47.5751) < 0.01
        assert abs(row.public_lon - 19.0468) < 0.01
        distance = _distance_m(47.5751, 19.0468, row.public_lat, row.public_lon)
        assert 245 <= distance <= 505
        assert (row.public_lat, row.public_lon) != (47.5751, 19.0468)
        expression = _geom_expression(conn, 19.05, 47.5)
        conn.execute(
            sa.text(f"""
                UPDATE public.ais_receiver_site
                SET geom = {expression}
                WHERE code = 'bud01'
            """)
        )
        moved = conn.execute(
            sa.text("""
                SELECT public_lat, public_lon
                FROM public.ais_receiver_site
                WHERE code = 'bud01'
            """)
        ).one()
        moved_distance = _distance_m(47.5, 19.05, moved.public_lat, moved.public_lon)
        assert 245 <= moved_distance <= 505
        assert abs(moved.public_lat - 47.5) < 0.01
        assert abs(moved.public_lon - 19.05) < 0.01
        assert (moved.public_lat, moved.public_lon) != (
            row.public_lat,
            row.public_lon,
        )
    with owner.connect() as conn:
        for column in ("public_lat", "public_lon"):
            assert conn.scalar(
                sa.text(
                    "SELECT has_column_privilege('public_api', 'ais_receiver_site', "
                    ":column, 'SELECT')"
                ),
                {"column": column},
            )
        assert not conn.scalar(
            sa.text(
                "SELECT has_column_privilege('public_api', 'ais_receiver_site', 'geom', 'SELECT')"
            )
        )
        conn.exec_driver_sql("SET ROLE public_api")
        visible = conn.execute(
            sa.text("""
                SELECT code, public_lat, public_lon
                FROM public.ais_receiver_site WHERE code = 'bud01'
            """)
        ).one()
        assert visible.code == "bud01"
        assert visible[1] is not None and visible[2] is not None
    with owner.connect() as conn:
        conn.exec_driver_sql("SET ROLE public_api")
        with pytest.raises(sa.exc.ProgrammingError):
            conn.execute(sa.text("SELECT geom FROM public.ais_receiver_site"))


def test_public_receiver_endpoint_returns_the_offset_coordinates(database, monkeypatch):
    owner, owner_url = database
    with owner.begin() as conn:
        stored = conn.execute(
            sa.text("""
                SELECT public_lat, public_lon
                FROM public.ais_receiver_site WHERE code = 'bud01'
            """)
        ).one()
    settings = Settings(
        _env_file=None,
        database_url=owner_url,
        login_enabled=False,
        login_origins=[],
        cors_origins=["https://receiver.example.test"],
    )
    monkeypatch.setattr("duna.main.get_settings", lambda: settings)
    monkeypatch.setattr(db_session, "get_settings", lambda: settings)
    with TestClient(create_app(), base_url="https://receiver.example.test") as client:
        response = client.get("/api/v1/ais-receivers")
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["meta"]["total"] == 1
        receiver = payload["data"][0]
        assert receiver["code"] == "bud01"
        assert receiver["name"] == "Budapest - bud01"
        assert receiver["status"] == "active"
        assert receiver["position_offset_max_m"] == 500
        assert receiver["latitude"] == pytest.approx(stored.public_lat, abs=1e-6)
        assert receiver["longitude"] == pytest.approx(stored.public_lon, abs=1e-6)
