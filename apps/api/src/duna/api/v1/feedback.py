"""Public, rate-limited data correction submissions."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from duna.api.problems import problem_responses
from duna.db.models import Vessel
from duna.db.session import get_anon_session, get_session
from duna.domain.areas import PUBLISHED_AREA
from duna.schemas.vessel import FeedbackCreate, FeedbackCreated
from duna.services.client_ip import login_client_ip
from duna.services.feedback_limit import reserve_feedback_attempt
from duna.services.vessel_photo import (
    UPLOADER_RIGHTS_DECLARATION,
    InvalidPhotoError,
    decode_photo,
)

router = APIRouter(prefix="/feedback", tags=["feedback"])
WINDOW_SECONDS = 60 * 60
MAX_REQUESTS_PER_WINDOW = 5
MAX_TRACKED_CLIENTS = 10_000
logger = logging.getLogger(__name__)


class FeedbackLimiterUnavailableError(RuntimeError):
    """Feedback quota cannot be checked safely."""


async def feedback_retry_after(request: Request) -> int | None:
    if request.app.state.feedback_limiter_mode != "local":
        factory = request.app.state.feedback_limiter_session_factory
        secret = request.app.state.feedback_limiter_secret
        if factory is None or secret is None or request.client is None:
            raise FeedbackLimiterUnavailableError("Shared feedback limiter unavailable")
        try:
            engine = factory.kw["bind"]
            if engine.sync_engine.logger.isEnabledFor(logging.INFO):
                raise ValueError("SQL logging is enabled")
            address = login_client_ip(
                request.client.host,
                request.headers.getlist("x-forwarded-for"),
                request.app.state.feedback_limiter_trusted_proxies,
            )
            return await reserve_feedback_attempt(
                factory, secret=secret, address=address, require_restricted_login=True
            )
        except (ValueError, RuntimeError, SQLAlchemyError, OSError) as exc:
            logger.warning("Shared feedback limiter unavailable")
            raise FeedbackLimiterUnavailableError("Shared feedback limiter unavailable") from exc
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


@router.post(
    "",
    response_model=FeedbackCreated,
    status_code=201,
    responses={
        404: {"description": "Vessel not found"},
        **problem_responses(
            {
                413: "Feedback request too large",
                429: "Feedback limit exceeded",
            },
            headers={
                429: {
                    "Retry-After": {
                        "description": "Seconds until the next allowed submission",
                        "schema": {"type": "integer"},
                    }
                }
            },
        ),
        503: {"description": "Feedback limiter or submission storage is unavailable"},
    },
)
async def create_feedback(
    payload: FeedbackCreate,
    public_session: Annotated[AsyncSession, Depends(get_session)],
    anon_session: Annotated[AsyncSession, Depends(get_anon_session)],
) -> FeedbackCreated:
    if payload.vessel_id is not None:
        exists = await public_session.scalar(
            select(Vessel.id).where(
                Vessel.id == payload.vessel_id,
                Vessel.operating_area == PUBLISHED_AREA,
            )
        )
        if exists is None:
            raise HTTPException(status_code=404, detail="Vessel not found")

    photo_content: bytes | None = None
    photo_media_type: str | None = None
    photo_source: str | None = None
    photo_rights: str | None = None
    if payload.photo is not None:
        try:
            photo_content, photo_media_type = await asyncio.to_thread(
                decode_photo, payload.photo.content
            )
        except InvalidPhotoError:
            raise HTTPException(status_code=422, detail="Invalid photo or metadata") from None
        photo_source = payload.photo.source
        photo_rights = UPLOADER_RIGHTS_DECLARATION

    await anon_session.execute(
        text(
            "INSERT INTO feedback (vessel_id, subject, category, body, claimed_values, "
            "photo_content, photo_media_type, photo_source, photo_rights) "
            "VALUES (:vessel_id, :subject, :category, :body, "
            "CAST(:claimed_values AS jsonb), "
            ":photo_content, :photo_media_type, :photo_source, :photo_rights)"
        ),
        {
            "vessel_id": payload.vessel_id,
            "subject": payload.subject,
            "category": payload.category,
            "body": payload.body,
            "claimed_values": (
                json.dumps(payload.claimed_values, sort_keys=True)
                if payload.claimed_values
                else None
            ),
            "photo_content": photo_content,
            "photo_media_type": photo_media_type,
            "photo_source": photo_source,
            "photo_rights": photo_rights,
        },
    )
    feedback_id = await anon_session.scalar(text("SELECT currval('feedback_id_seq')"))
    if feedback_id is None:
        raise RuntimeError("Feedback insert did not advance its identity sequence")
    await anon_session.commit()
    return FeedbackCreated(id=feedback_id, status="new")
