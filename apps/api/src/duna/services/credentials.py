"""Lookup of local credentials before password verification."""

from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.db.session import require_private_parameters


@dataclass(frozen=True)
class LocalCredential:
    user_id: int
    password_hash: str = field(repr=False)
    auth_revision: int


def normalize_local_email(email: str) -> str:
    """Normalize the same local-account identifier used by provisioning."""
    email = email.strip().lower()
    if (
        len(email) > 254
        or email.count("@") != 1
        or any(char.isspace() or not char.isascii() or ord(char) < 33 for char in email)
        or not all(email.split("@"))
    ):
        raise ValueError("Provide a non-empty ASCII email address")
    return email


async def read_local_credential(
    factory: async_sessionmaker[AsyncSession], email: str
) -> LocalCredential | None:
    """Read the hash and revision together; this does not verify a password."""
    normalized = normalize_local_email(email)
    require_private_parameters(factory)
    async with factory() as session:
        row = (
            await session.execute(
                text("""
                    SELECT id, password_hash, auth_revision
                    FROM public.app_user
                    WHERE email = :email AND auth_provider = 'local'
                      AND status = 'active' AND role IN ('editor', 'admin')
                """),
                {"email": normalized},
            )
        ).one_or_none()
    if row is None:
        return None
    if row.password_hash is None or row.auth_revision < 0:
        raise RuntimeError("The local credential record is invalid")
    return LocalCredential(
        user_id=row.id,
        password_hash=row.password_hash,
        auth_revision=row.auth_revision,
    )
