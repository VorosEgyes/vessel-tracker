import pytest

from duna.services.login_limit import _attempt_keys


def test_login_keys_normalize_and_do_not_contain_identifiers() -> None:
    secret = b"a test-only secret with 32 bytes"
    keys = _attempt_keys(secret, "192.0.2.1", " Admin@Example.org ")
    assert keys == _attempt_keys(secret, "::ffff:192.0.2.1", "admin@example.org")
    assert keys != _attempt_keys(secret, "192.0.2.2", "admin@example.org")
    assert all(len(key) == 64 for key in keys)
    assert all("admin" not in key for key in keys)


def test_login_keys_reject_invalid_configuration_and_clients() -> None:
    with pytest.raises(ValueError, match="secret"):
        _attempt_keys(b"short", "192.0.2.1", "admin")
    with pytest.raises(ValueError):
        _attempt_keys(b"x" * 32, "not-an-address", "admin")
    with pytest.raises(ValueError, match="too long"):
        _attempt_keys(b"x" * 32, "192.0.2.1", "a" * 1025)
