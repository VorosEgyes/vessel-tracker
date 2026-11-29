"""Stable identity for raw AIS messages."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime


def compute_msg_hash(raw_nmea: list[str], received_at: datetime, source_code: str) -> bytes:
    """Hash ordered NMEA sentences, receiver time in epoch milliseconds, and source."""
    if received_at.tzinfo is None or received_at.utcoffset() is None:
        raise ValueError("received_at must include a timezone")
    if not raw_nmea or any(
        not sentence or "\n" in sentence or "\r" in sentence for sentence in raw_nmea
    ):
        raise ValueError("raw_nmea must contain nonempty individual sentences")
    if not source_code or any(char in source_code for char in "|\r\n"):
        raise ValueError("source_code must be nonempty and contain no separators")

    delta = received_at.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    microseconds = (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
    epoch_ms = microseconds // 1000 if microseconds >= 0 else -((-microseconds) // 1000)
    value = "\n".join(raw_nmea) + f"|{epoch_ms}|{source_code}"
    return hashlib.sha256(value.encode("utf-8")).digest()
