from http.cookies import SimpleCookie
from secrets import token_urlsafe
from types import SimpleNamespace
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI, Response
from fastapi.testclient import TestClient

from duna.api.auth import (
    EditorIdentity,
    get_current_editor,
    require_login_origin,
    set_editor_session_cookie,
)
from duna.config import Settings
from duna.main import create_app


def test_session_cookie_is_host_only_secure_and_not_cacheable():
    response = Response()
    token = token_urlsafe(32)
    set_editor_session_cookie(response, token)
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    morsel = cookie["vt_session"]
    assert morsel.value == token
    assert morsel["path"] == "/"
    assert morsel["secure"] and morsel["httponly"]
    assert morsel["samesite"].lower() == "lax"
    assert not morsel["domain"] and not morsel["max-age"] and not morsel["expires"]
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("token", ["", "invalid", "a" * 42, "a" * 44, "x" * 42 + ";"])
def test_invalid_session_cookie_token_is_rejected(token):
    response = Response()
    with pytest.raises(ValueError, match="Invalid editor session token"):
        set_editor_session_cookie(response, token)
    assert "set-cookie" not in response.headers


def test_unconfigured_editor_authentication_is_unavailable():
    app = FastAPI()

    @app.get("/editor")
    async def editor(identity: Annotated[EditorIdentity, Depends(get_current_editor)]):
        return {"role": identity.role}

    with TestClient(app) as client:
        assert client.get("/editor").status_code == 503


def test_editor_authentication_rejects_wildcard_cors(monkeypatch):
    monkeypatch.setattr(
        "duna.main.get_settings",
        lambda: SimpleNamespace(admin_database_url="configured", cors_origins=["*"]),
    )
    with pytest.raises(RuntimeError, match="explicit CORS origins"):
        create_app()


def test_login_origin_guard_requires_one_exact_origin(monkeypatch):
    monkeypatch.setattr(
        "duna.api.auth.get_settings",
        lambda: SimpleNamespace(login_origins=["https://editor.example", "http://localhost:4321"]),
    )
    app = FastAPI()

    @app.post("/login")
    async def login(_origin: Annotated[None, Depends(require_login_origin)]):
        return {"ok": True}

    with TestClient(app) as client:
        for origin in ("https://editor.example", "http://localhost:4321"):
            assert client.post("/login", headers={"Origin": origin}).status_code == 200
        for origin in (
            "null",
            "https://editor.example.evil",
            "http://editor.example",
            "https://editor.example:443",
            "https://editor.example, https://evil.example",
        ):
            assert client.post("/login", headers={"Origin": origin}).status_code == 403
        assert client.post("/login").status_code == 403
        assert (
            client.post(
                "/login",
                headers=[("Origin", "https://editor.example"), ("Origin", "https://evil.example")],
            ).status_code
            == 403
        )


def test_login_origins_are_loaded_from_json_environment(monkeypatch):
    monkeypatch.setenv("LOGIN_ORIGINS", '["https://editor.example","http://localhost:4321"]')
    assert Settings(_env_file=None).login_origins == [
        "https://editor.example",
        "http://localhost:4321",
    ]


@pytest.mark.parametrize(
    "origins",
    [
        [],
        ["*"],
        ["null"],
        ["https://editor.example/path"],
        ["https://editor.example?"],
        ["https://user@editor.example"],
        ["https://editor.example", "https://*.example"],
        ["http://localhost:99999"],
    ],
)
def test_login_origin_guard_fails_closed_for_invalid_configuration(monkeypatch, origins):
    monkeypatch.setattr(
        "duna.api.auth.get_settings", lambda: SimpleNamespace(login_origins=origins)
    )
    app = FastAPI()

    @app.post("/login")
    async def login(_origin: Annotated[None, Depends(require_login_origin)]):
        return {"ok": True}

    with TestClient(app) as client:
        assert (
            client.post("/login", headers={"Origin": "https://editor.example"}).status_code == 503
        )
