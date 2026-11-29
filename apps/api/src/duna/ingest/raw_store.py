"""Transactional persistence of raw AIS messages."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Connection, text

from duna.ingest.dedup import compute_msg_hash


def store_raw_message(
    conn: Connection,
    *,
    source_code: str,
    received_at: datetime,
    raw_nmea: list[str],
    msg_type: int | None = None,
) -> int | None:
    """Insert a raw message or return None for an exact replay.

    The caller must provide a trusted source code and manage the transaction.
    """
    message_hash = compute_msg_hash(raw_nmea, received_at, source_code)
    if msg_type is not None and not 1 <= msg_type <= 27:
        raise ValueError("msg_type must be between 1 and 27")

    source_id = conn.execute(
        text("SELECT id FROM data_source WHERE code = :code AND active"),
        {"code": source_code},
    ).scalar_one_or_none()
    if source_id is None:
        raise ValueError(f"Unknown or inactive data source: {source_code}")

    result = conn.execute(
        text("""
            INSERT INTO ais_message_raw
                (source_id, received_at, msg_type, raw_nmea, msg_hash)
            VALUES
                (:source_id, :received_at, :msg_type, :raw_nmea, :msg_hash)
            ON CONFLICT (msg_hash, received_at) DO NOTHING
            RETURNING id
        """),
        {
            "source_id": source_id,
            "received_at": received_at,
            "msg_type": msg_type,
            "raw_nmea": "\n".join(raw_nmea),
            "msg_hash": message_hash,
        },
    ).scalar_one_or_none()
    return int(result) if result is not None else None
