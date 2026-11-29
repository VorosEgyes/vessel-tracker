"""Raw AIS message identities remain stable across replays."""

from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256

import pytest

from duna.ingest.dedup import compute_msg_hash


def test_hash_uses_ordered_sentences_receiver_epoch_and_source() -> None:
    received_at = datetime(2026, 1, 1, 12, 0, 0, 123456, tzinfo=UTC)
    sentences = ["!AIVDM,first", "!AIVDM,second"]
    expected = sha256(b"!AIVDM,first\n!AIVDM,second|1767268800123|receiver-1").digest()
    result = compute_msg_hash(sentences, received_at, "receiver-1")

    assert result == expected
    assert result == compute_msg_hash(
        sentences, received_at.astimezone(timezone(timedelta(hours=1))), "receiver-1"
    )
    assert result == compute_msg_hash(
        sentences, received_at.replace(microsecond=123999), "receiver-1"
    )
    assert result != compute_msg_hash(sentences[::-1], received_at, "receiver-1")
    assert result != compute_msg_hash(sentences, received_at, "receiver-2")
    assert result != compute_msg_hash(
        sentences, received_at + timedelta(milliseconds=1), "receiver-1"
    )


@pytest.mark.parametrize(
    ("sentences", "received_at", "source"),
    [
        ([], datetime(2026, 1, 1, tzinfo=UTC), "site"),
        ([""], datetime(2026, 1, 1, tzinfo=UTC), "site"),
        (["line1\nline2"], datetime(2026, 1, 1, tzinfo=UTC), "site"),
        (["line"], datetime(2026, 1, 1), "site"),
        (["line"], datetime(2026, 1, 1, tzinfo=UTC), ""),
        (["line"], datetime(2026, 1, 1, tzinfo=UTC), "bad|site"),
    ],
)
def test_invalid_inputs_are_rejected(sentences, received_at, source) -> None:
    with pytest.raises(ValueError):
        compute_msg_hash(sentences, received_at, source)
