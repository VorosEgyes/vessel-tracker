"""A hajóképek betöltője egy elutasított képen nem áll meg."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[4] / "scripts/dev/load_photos.py"
spec = importlib.util.spec_from_file_location("load_photos", SCRIPT)
assert spec is not None and spec.loader is not None
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)


class _FakeEngine:
    async def dispose(self) -> None:
        return None


def _install_duna_stubs(monkeypatch, save_photo_impl) -> None:
    """A `duna` modulok hamis változatai -> a loader DB nélkül is fut."""

    def create_vessel_editor_engine(url: str) -> _FakeEngine:
        return _FakeEngine()

    def create_session_factory(engine: _FakeEngine) -> object:
        return object()

    def decode_photo(encoded: str) -> tuple[bytes, str]:
        return b"image-bytes", "image/jpeg"

    db_session = types.ModuleType("duna.db.session")
    db_session.create_session_factory = create_session_factory
    db_session.create_vessel_editor_engine = create_vessel_editor_engine
    vessel_photo = types.ModuleType("duna.services.vessel_photo")
    vessel_photo.decode_photo = decode_photo
    vessel_photo.save_photo = save_photo_impl

    class InvalidPhotoError(ValueError):
        pass

    vessel_photo.InvalidPhotoError = InvalidPhotoError
    monkeypatch.setitem(sys.modules, "duna.db.session", db_session)
    monkeypatch.setitem(sys.modules, "duna.services.vessel_photo", vessel_photo)


def test_a_rejected_photo_is_counted_and_the_run_continues(monkeypatch, tmp_path, capsys) -> None:
    """**A DB megszorítása miatt elutasított kép nem buktatja el a
    feltöltést** (a `vessel_photo_source_check` 500 karakteres korlátja) ->
    a hibás sor kiesik, a többi kép betöltődik, a futás a végén jelzi a
    hibát."""
    from sqlalchemy.exc import IntegrityError

    saved: list[int] = []

    async def save_photo(
        factory, *, vessel_id, actor_id, content, media_type, source, rights, position
    ):
        if vessel_id == 2:
            raise IntegrityError(
                "INSERT", {}, Exception("value too long for type character varying(500)")
            )
        saved.append(vessel_id)
        return True

    _install_duna_stubs(monkeypatch, save_photo)

    photos = []
    for vessel_id in (1, 2, 3):
        path = tmp_path / f"{vessel_id}.jpg"
        path.write_bytes(b"jpeg-bytes")
        photos.append(
            {
                "vessel_id": vessel_id,
                "file": str(path),
                "source": f"https://example.test/{vessel_id}",
                "rights": "CC BY-SA 4.0",
            }
        )

    failures = asyncio.run(loader.load_photos(photos, "postgresql://stub", 1, False))

    assert failures == 1
    assert saved == [1, 3]
    error = capsys.readouterr().err
    assert "hajó 2" in error


def test_the_dry_run_does_not_write_anything(monkeypatch, tmp_path) -> None:
    """**A `--dry-run` csak ellenőriz** -> a DB-hívás nem történik meg."""
    called = False

    async def save_photo(factory, **kwargs):
        nonlocal called
        called = True
        return True

    _install_duna_stubs(monkeypatch, save_photo)

    path = tmp_path / "1.jpg"
    path.write_bytes(b"jpeg-bytes")
    photos = [
        {
            "vessel_id": 1,
            "file": str(path),
            "source": "https://example.test/1",
            "rights": "CC BY-SA 4.0",
        }
    ]

    failures = asyncio.run(loader.load_photos(photos, "postgresql://stub", 1, True))

    assert failures == 0
    assert called is False


def test_a_malformed_manifest_entry_does_not_stop_the_upload(monkeypatch, tmp_path, capsys) -> None:
    """**A hibás manifest-sor kiesik, a többi kép betöltődik** -> nem
    áll meg a feltöltés egy hiányzó vagy nem olvasható mezőn."""
    saved: list[int] = []

    async def save_photo(
        factory, *, vessel_id, actor_id, content, media_type, source, rights, position
    ):
        saved.append(vessel_id)
        return True

    _install_duna_stubs(monkeypatch, save_photo)

    path = tmp_path / "1.jpg"
    path.write_bytes(b"jpeg-bytes")
    photos = [
        {"vessel_id": 1, "file": str(path)},
        {"vessel_id": "nope", "file": str(path), "source": "x", "rights": "y"},
        "not a mapping",
        {
            "vessel_id": 3,
            "file": str(path),
            "source": "https://example.test/3",
            "rights": "CC BY-SA 4.0",
        },
    ]

    failures = asyncio.run(loader.load_photos(photos, "postgresql://stub", 1, False))

    assert failures == 3
    assert saved == [3]
    error = capsys.readouterr().err
    assert error.count("manifest-sor érvénytelen") == 3
