import pytest
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError
from argon2.profiles import RFC_9106_LOW_MEMORY

from duna.services.passwords import hash_password, verify_password


def test_argon2id_password_verification():
    encoded = hash_password("a sufficiently long test password")
    assert encoded.startswith("$argon2id$")
    assert verify_password("a sufficiently long test password", encoded)
    assert not verify_password("a different test password", encoded)
    assert not verify_password("x" * 1025, encoded)


@pytest.mark.parametrize("password", ["too short", "á" * 513])
def test_rejects_unsuitable_new_passwords(password):
    with pytest.raises(ValueError):
        hash_password(password)


def test_rejects_invalid_or_wrong_algorithm_hashes():
    with pytest.raises(InvalidHashError):
        verify_password("irrelevant", "not-a-hash")
    other = PasswordHasher(type=Type.I).hash("a sufficiently long test password")
    with pytest.raises(ValueError, match="Argon2id"):
        verify_password("a sufficiently long test password", other)
    excessive = hash_password("a sufficiently long test password").replace(
        f"m={RFC_9106_LOW_MEMORY.memory_cost}", f"m={RFC_9106_LOW_MEMORY.memory_cost + 1}"
    )
    with pytest.raises(ValueError, match="supported limits"):
        verify_password("a sufficiently long test password", excessive)
