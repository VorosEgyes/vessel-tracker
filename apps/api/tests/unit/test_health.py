"""A `/health` egyszeri, timeoutos ellenőrzése és a 503-as JSON hiba."""

import sqlalchemy as sa
from fastapi.testclient import TestClient

import duna.db.session as session_module
from duna.main import app, create_app


class _FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, _statement) -> None:
        return None


class _FakeEngine:
    def __init__(self) -> None:
        self.connections = 0

    def connect(self) -> _FakeConnection:
        self.connections += 1
        return _FakeConnection()


def test_healthcheck_uses_one_bounded_engine_per_database_url(monkeypatch):
    created: list[tuple[str, dict[str, object]]] = []

    def fake_create_engine(url: str, **kwargs: object) -> object:
        created.append((url, kwargs))
        return object()

    monkeypatch.setattr(session_module, "_health_engine", None)
    monkeypatch.setattr(session_module, "_health_engine_url", None)
    monkeypatch.setattr(session_module.sa, "create_engine", fake_create_engine)

    first = session_module._health_engine_for("postgresql+psycopg://user:pw@db/duna")
    second = session_module._health_engine_for("postgresql+psycopg://user:pw@db/duna")
    assert first is second
    assert len(created) == 1
    _, kwargs = created[0]
    assert kwargs["poolclass"] is sa.pool.NullPool
    connect_args = kwargs["connect_args"]
    assert connect_args["connect_timeout"] == session_module.HEALTH_TIMEOUT_SECONDS
    assert (
        f"statement_timeout={session_module.HEALTH_TIMEOUT_SECONDS * 1000}"
        in connect_args["options"]
    )


def test_healthcheck_reports_success_and_failure_without_raising(monkeypatch):
    fake = _FakeEngine()
    monkeypatch.setattr(session_module, "_health_engine_for", lambda _url: fake)
    assert session_module.healthcheck() == {"status": "ok", "database": "ok"}
    assert fake.connections == 1

    def broken(_url: str):
        raise RuntimeError("database down")

    monkeypatch.setattr(session_module, "_health_engine_for", broken)
    assert session_module.healthcheck() == {
        "status": "unavailable",
        "database": "unavailable",
    }


def test_health_endpoint_returns_503_json_when_the_database_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        "duna.main.healthcheck",
        lambda: {"status": "unavailable", "database": "unavailable"},
    )
    with TestClient(create_app()) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}


def test_health_endpoint_returns_200_ok(monkeypatch):
    monkeypatch.setattr("duna.main.healthcheck", lambda: {"status": "ok", "database": "ok"})
    with TestClient(create_app()) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_route_declares_the_503_response():
    assert "503" in app.openapi()["paths"]["/health"]["get"]["responses"]
