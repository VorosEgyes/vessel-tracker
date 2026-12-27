"""Authenticated access to feedback for editors."""

import hashlib
import logging
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, Security
from pydantic import BaseModel, ConfigDict, Field, computed_field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.api.auth import (
    EditorIdentity,
    editor_session_cookie,
    get_current_editor,
    require_editor_csrf,
)
from duna.db.session import get_feedback_reader_session
from duna.schemas.common import Data, ObjectMeta, Page, PageMeta
from duna.services.feedback_review import FeedbackDecision, review_feedback

router = APIRouter(prefix="/feedback", tags=["editor feedback"])
logger = logging.getLogger(__name__)
FeedbackStatus = Literal["new", "accepted", "rejected"]
FeedbackId = (
    Annotated[int, Field(gt=0, le=9_223_372_036_854_775_807)]
    | Annotated[str, Field(pattern=r"^[1-9][0-9]{0,18}$")]
)


class EditorFeedback(BaseModel):
    id: int
    vessel_id: int | None
    subject: str
    category: str
    body: str
    status: FeedbackStatus
    created_at: datetime
    handled_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def id_text(self) -> str:
        return str(self.id)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def vessel_id_text(self) -> str | None:
        return str(self.vessel_id) if self.vessel_id is not None else None


class FeedbackReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: FeedbackDecision


def get_feedback_review_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "feedback_review_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Feedback review is not configured")
    return factory


@router.patch(
    "/{feedback_id}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Feedback not found"},
        409: {"description": "Feedback was already handled"},
        503: {"description": "Feedback review unavailable"},
    },
)
async def decide_editor_feedback(
    payload: FeedbackReviewRequest,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_feedback_review_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    feedback_id: Annotated[
        FeedbackId,
        Path(
            union_mode="left_to_right",
            description="Positive PostgreSQL bigint, at most 9223372036854775807.",
        ),
    ],
    token: Annotated[str | None, Security(editor_session_cookie)] = None,
) -> Response:
    numeric_id = int(feedback_id)
    if numeric_id < 1 or numeric_id > 9_223_372_036_854_775_807:
        raise HTTPException(status_code=422, detail="Feedback ID is out of range")
    if token is None:
        raise HTTPException(status_code=401, detail="Invalid editor session")
    session_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    try:
        result = await review_feedback(
            factory,
            session_hash=session_hash,
            feedback_id=numeric_id,
            decision=payload.decision,
            require_restricted_login=True,
        )
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Feedback review unavailable")
        raise HTTPException(status_code=503, detail="Feedback review unavailable") from None
    if result == "unauthorized":
        raise HTTPException(status_code=401, detail="Invalid editor session")
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Feedback not found")
    if result == "already_handled":
        raise HTTPException(status_code=409, detail="Feedback was already handled")
    return Response(status_code=204)


@router.get(
    "",
    response_model=Page[EditorFeedback],
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        503: {"description": "Editor feedback reading unavailable"},
    },
)
async def list_editor_feedback(
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    session: Annotated[AsyncSession, Depends(get_feedback_reader_session)],
    status: FeedbackStatus | None = None,
    page: Annotated[int, Query(ge=1, le=9_223_372_036_854_775_807)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[EditorFeedback]:
    offset = (page - 1) * per_page
    if offset > 9_223_372_036_854_775_807:
        raise HTTPException(status_code=422, detail="Feedback page offset is too large")
    rows = (
        (
            await session.execute(
                text("""
                    SELECT id, vessel_id, subject, category, body, status, created_at, handled_at
                    FROM public.feedback
                    WHERE (CAST(:status AS text) IS NULL OR status = :status)
                    ORDER BY id DESC
                    LIMIT :limit OFFSET :offset
                """),
                {"status": status, "limit": per_page + 1, "offset": offset},
            )
        )
        .mappings()
        .all()
    )
    # a teljes darabszam a szures utan, a lapozas nelkul (a dashboard
    # ezt olvassa `per_page=1` mellett)
    total = await session.scalar(
        text("""
            SELECT count(*)
            FROM public.feedback
            WHERE (CAST(:status AS text) IS NULL OR status = :status)
        """),
        {"status": status},
    )
    return Page(
        data=[EditorFeedback.model_validate(row) for row in rows[:per_page]],
        meta=PageMeta(
            total=int(total or 0),
            page=page,
            per_page=per_page,
            has_more=len(rows) > per_page,
        ),
    )


@router.get(
    "/{feedback_id}",
    response_model=Data[EditorFeedback],
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        404: {"description": "Feedback not found"},
        503: {"description": "Editor feedback reading unavailable"},
    },
)
async def get_editor_feedback(
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    session: Annotated[AsyncSession, Depends(get_feedback_reader_session)],
    feedback_id: Annotated[
        FeedbackId,
        Path(
            union_mode="left_to_right",
            description="Positive PostgreSQL bigint, at most 9223372036854775807.",
        ),
    ],
) -> Data[EditorFeedback]:
    numeric_id = int(feedback_id)
    if numeric_id < 1 or numeric_id > 9_223_372_036_854_775_807:
        raise HTTPException(status_code=422, detail="Feedback ID is out of range")
    row = (
        (
            await session.execute(
                text("""
                    SELECT id, vessel_id, subject, category, body, status, created_at, handled_at
                    FROM public.feedback WHERE id = :id
                """),
                {"id": numeric_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Feedback not found")
    return Data(data=EditorFeedback.model_validate(row), meta=ObjectMeta())
