"""Argon2id password handling for local editor accounts."""

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import VerifyMismatchError
from argon2.profiles import RFC_9106_LOW_MEMORY

_hasher = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)
_MAX_PASSWORD_BYTES = 1024


def validate_password(password: str) -> None:
    """Check the server password policy without spending an Argon2 slot."""
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")
    if len(password.encode("utf-8")) > _MAX_PASSWORD_BYTES:
        raise ValueError("Password is too long")


def hash_password(password: str) -> str:
    """Hash a new password without silently truncating it."""
    validate_password(password)
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify an Argon2id hash; malformed or unsupported hashes are errors."""
    if len(password.encode("utf-8")) > _MAX_PASSWORD_BYTES:
        return False
    params = extract_parameters(password_hash)
    if params.type is not Type.ID:
        raise ValueError("Only Argon2id password hashes are supported")
    if (
        params.memory_cost > RFC_9106_LOW_MEMORY.memory_cost
        or params.time_cost > RFC_9106_LOW_MEMORY.time_cost
        or params.parallelism > RFC_9106_LOW_MEMORY.parallelism
    ):
        raise ValueError("Argon2id password hash parameters exceed the supported limits")
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
