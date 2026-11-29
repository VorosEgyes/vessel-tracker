import pytest

from duna.services.feedback_limit import _client_key


def test_feedback_key_normalizes_and_separates_clients() -> None:
    secret = b"a test-only secret with 32 bytes"
    key = _client_key(secret, "192.0.2.1")
    assert key == _client_key(secret, "::ffff:192.0.2.1")
    assert key != _client_key(secret, "192.0.2.2")
    assert len(key) == 64


@pytest.mark.parametrize(
    "secret,address", [(b"short", "192.0.2.1"), (b"x" * 32, "invalid"), (b"x" * 32, "fe80::1%en0")]
)
def test_feedback_key_rejects_bad_inputs(secret: bytes, address: str) -> None:
    with pytest.raises(ValueError):
        _client_key(secret, address)
