import sys

import pytest
from scripts.bootstrap_local_admin import main


def test_requires_explicit_database_url(monkeypatch, capsys):
    monkeypatch.delenv("VT_BOOTSTRAP_DATABASE_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["bootstrap", "--email", "admin@example.org"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "VT_BOOTSTRAP_DATABASE_URL" in capsys.readouterr().err


def test_refuses_noninteractive_password_entry(monkeypatch, capsys):
    monkeypatch.setenv("VT_BOOTSTRAP_DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.setattr(sys, "argv", ["bootstrap", "--email", "admin@example.org"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "interactive terminal" in capsys.readouterr().err
