"""Public, rate-limited vessel correction submissions."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from duna.db.models import Vessel
from duna.db.session import get_anon_session, get_session
from duna.schemas.vessel import FeedbackCreate, FeedbackCreated

router = APIRouter(prefix="/feedback", tags=["feedback"])
WINDOW_SECONDS = 60 * 60
MAX_REQUESTS_PER_WINDOW = 5
MAX_TRACKED_CLIENTS = 10_000


async def feedback_retry_after(request: Request) -> int | None:
    client = request.client
    address = client.host if client is not None else "unknown"
    attempts: dict[str, deque[float]] = request.app.state.feedback_attempts
    lock: asyncio.Lock = request.app.state.feedback_rate_lock
    now = time.monotonic()

    async with lock:
        client_attempts = attempts.get(address)
        if client_attempts is None:
            if len(attempts) >= MAX_TRACKED_CLIENTS:
                for tracked_address, tracked_attempts in list(attempts.items()):
                    while tracked_attempts and now - tracked_attempts[0] >= WINDOW_SECONDS:
                        tracked_attempts.popleft()
                    if not tracked_attempts:
                        del attempts[tracked_address]
                    if len(attempts) < MAX_TRACKED_CLIENTS:
                        break
                if len(attempts) >= MAX_TRACKED_CLIENTS:
                    return WINDOW_SECONDS
            client_attempts = attempts[address] = deque()

        while client_attempts and now - client_attempts[0] >= WINDOW_SECONDS:
            client_attempts.popleft()
        if len(client_attempts) >= MAX_REQUESTS_PER_WINDOW:
            return max(1, int(WINDOW_SECONDS - (now - client_attempts[0])))
        client_attempts.append(now)
        return None


@router.post("", response_model=FeedbackCreated, status_code=201)
async def create_feedback(
    payload: FeedbackCreate,
    public_session: Annotated[AsyncSession, Depends(get_session)],
    anon_session: Annotated[AsyncSession, Depends(get_anon_session)],
) -> FeedbackCreated:
    exists = await public_session.scalar(select(Vessel.id).where(Vessel.id == payload.vessel_id))
    if exists is None:
        raise HTTPException(status_code=404, detail="Vessel not found")

    await anon_session.execute(
        text(
            "INSERT INTO feedback (vessel_id, subject, category, body) "
            "VALUES (:vessel_id, :subject, :category, :body)"
        ),
        {
            "vessel_id": payload.vessel_id,
            "subject": payload.subject,
            "category": payload.category,
            "body": payload.body,
        },
    )
    feedback_id = await anon_session.scalar(text("SELECT currval('feedback_id_seq')"))
    if feedback_id is None:
        raise RuntimeError("Feedback insert did not advance its identity sequence")
    await anon_session.commit()
    return FeedbackCreated(id=feedback_id)
