"""A lifespan táblázatvezérelt engine-beállításának unit tesztjei."""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI

from duna import main
from duna.config import Settings


class FakeEngine:
    def __init__(self) -> None:
        self.disposed = 0

    async def dispose(self) -> None:
        self.disposed += 1


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


@pytest.mark.asyncio
async def test_lifespan_without_extra_roles_only_creates_and_disposes_the_base_engine(
    monkeypatch,
):
    base = FakeEngine()
    monkeypatch.setattr(main, "get_settings", lambda: _settings())
    monkeypatch.setattr(main, "create_engine", lambda: base)
    monkeypatch.setattr(main, "create_session_factory", lambda engine: ("factory", engine))
    app = FastAPI()
    async with main.lifespan(app):
        assert app.state.engine is base
        assert app.state.session_factory == ("factory", base)
        assert app.state.anon_session_factory is None
        assert app.state.admin_session_factory is None
        assert app.state.feedback_reader_session_factory is None
        assert app.state.translation_reader_session_factory is None
        assert app.state.feedback_review_session_factory is None
        assert app.state.user_admin_session_factory is None
        assert app.state.vessel_editor_session_factory is None
        assert app.state.translation_editor_session_factory is None
        assert app.state.operator_editor_session_factory is None
        assert app.state.vessel_import_session_factory is None
        assert app.state.password_change is None
    assert base.disposed == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("setting", "factory_name", "state_attr"),
    [
        (
            "translation_reader_database_url",
            "create_translation_reader_engine",
            "translation_reader_session_factory",
        ),
        (
            "feedback_review_database_url",
            "create_feedback_review_engine",
            "feedback_review_session_factory",
        ),
        ("user_admin_database_url", "create_user_admin_engine", "user_admin_session_factory"),
        (
            "vessel_editor_database_url",
            "create_vessel_editor_engine",
            "vessel_editor_session_factory",
        ),
        (
            "translation_editor_database_url",
            "create_translation_editor_engine",
            "translation_editor_session_factory",
        ),
        (
            "operator_editor_database_url",
            "create_operator_editor_engine",
            "operator_editor_session_factory",
        ),
        (
            "vessel_import_database_url",
            "create_vessel_import_engine",
            "vessel_import_session_factory",
        ),
    ],
)
async def test_configured_role_engine_is_created_and_disposed(
    monkeypatch, setting, factory_name, state_attr
):
    base = FakeEngine()
    role_engine = FakeEngine()
    created: list[str] = []

    def fake_factory(url: str) -> FakeEngine:
        created.append(url)
        return role_engine

    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: _settings(**{setting: "postgresql+asyncpg://role_user:pw@localhost/duna"}),
    )
    monkeypatch.setattr(main, "create_engine", lambda: base)
    monkeypatch.setattr(main, "create_session_factory", lambda engine: ("factory", engine))
    monkeypatch.setattr(main, factory_name, fake_factory)
    app = FastAPI()
    async with main.lifespan(app):
        assert created == ["postgresql+asyncpg://role_user:pw@localhost/duna"]
        assert getattr(app.state, state_attr) == ("factory", role_engine)
    assert role_engine.disposed == 1
    assert base.disposed == 1


@pytest.mark.asyncio
async def test_shared_login_is_rejected_and_nothing_is_created(monkeypatch, caplog):
    base = FakeEngine()
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: _settings(
            vessel_editor_database_url="postgresql+asyncpg://postgres:pw@localhost/duna"
        ),
    )
    monkeypatch.setattr(main, "create_engine", lambda: base)
    monkeypatch.setattr(main, "create_session_factory", lambda engine: ("factory", engine))
    monkeypatch.setattr(
        main,
        "create_vessel_editor_engine",
        lambda url: pytest.fail("the conflicting role engine must not be created"),
    )
    app = FastAPI()
    with caplog.at_level(logging.ERROR):
        async with main.lifespan(app):
            assert app.state.vessel_editor_session_factory is None
    assert "Invalid vessel editor configuration" in caplog.text
    assert base.disposed == 1


@pytest.mark.asyncio
async def test_invalid_url_driver_is_rejected(monkeypatch, caplog):
    base = FakeEngine()
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: _settings(user_admin_database_url="postgresql+psycopg://admin:pw@localhost/duna"),
    )
    monkeypatch.setattr(main, "create_engine", lambda: base)
    monkeypatch.setattr(main, "create_session_factory", lambda engine: ("factory", engine))
    monkeypatch.setattr(
        main,
        "create_user_admin_engine",
        lambda url: pytest.fail("an invalid role URL must not reach the engine factory"),
    )
    app = FastAPI()
    with caplog.at_level(logging.ERROR):
        async with main.lifespan(app):
            assert app.state.user_admin_session_factory is None
    assert "Invalid account administration configuration" in caplog.text
    assert base.disposed == 1


@pytest.mark.asyncio
async def test_password_change_creates_both_engines_and_flow(monkeypatch):
    base = FakeEngine()
    change_engine = FakeEngine()
    limiter_engine = FakeEngine()
    secret = "s" * 32
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: _settings(
            password_change_database_url="postgresql+asyncpg://changer:pw@localhost/duna",
            login_limiter_database_url="postgresql+asyncpg://limiter:pw@localhost/duna",
            login_limiter_secret=secret,
        ),
    )
    monkeypatch.setattr(main, "create_engine", lambda: base)
    monkeypatch.setattr(main, "create_session_factory", lambda engine: ("factory", engine))
    monkeypatch.setattr(main, "create_password_change_engine", lambda url: change_engine)
    monkeypatch.setattr(main, "create_login_limiter_engine", lambda url: limiter_engine)
    app = FastAPI()
    async with main.lifespan(app):
        flow = app.state.password_change
        assert flow is not None
        assert flow.factory == ("factory", change_engine)
        assert flow.limiter == ("factory", limiter_engine)
        assert flow.limiter_secret == secret.encode()
    assert change_engine.disposed == 1
    assert limiter_engine.disposed == 1
    assert base.disposed == 1
