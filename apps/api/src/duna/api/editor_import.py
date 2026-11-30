"""The editor-only CSV import of the vessel list."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.api.auth import EditorIdentity, require_editor_csrf
from duna.services.csv_import import import_vessel_csv

router = APIRouter(tags=["editor import"])
logger = logging.getLogger(__name__)
# **A feltoltesi meretkorlat** (a validator `MAX_BYTES` erteke).
MAX_IMPORT_BYTES = 20_000_000


class ImportIssue(BaseModel):
    """Egy kihagyott sor hibaja (a hibakod nem tartalmaz erteket)."""

    record_index: int | None = None
    field: str | None = None
    code: str


class ImportResultView(BaseModel):
    """Az import eredmenye."""

    written: int = Field(description="a beirt hajok szama")
    skipped: int = Field(description="a kihagyott sorok szama")
    records: int = Field(description="a fajlban ellenorzott sorok szama")
    errors: list[ImportIssue] = Field(default_factory=list, description="a kihagyott sorok hibai")


def get_vessel_import_factory(
    request: Request,
) -> async_sessionmaker[AsyncSession]:
    """Return the restricted connection used for the CSV import."""
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "vessel_import_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="The CSV import is not configured")
    return factory


@router.post(
    "/imports",
    response_model=ImportResultView,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        413: {"description": "The CSV is too large"},
        503: {"description": "The CSV import is unavailable"},
    },
)
async def import_vessel_list(
    request: Request,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_import_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
) -> ImportResultView:
    """Write the usable rows of the uploaded CSV and report the skipped ones."""
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_IMPORT_BYTES:
            raise HTTPException(status_code=413, detail="The CSV is too large")
        body.extend(chunk)
    try:
        result = await import_vessel_csv(factory, data=bytes(body), actor_id=_identity.id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("The CSV import is unavailable")
        raise HTTPException(status_code=503, detail="The CSV import is unavailable") from None
    return ImportResultView(
        written=result.written,
        skipped=result.skipped,
        records=result.records,
        errors=[ImportIssue(**error) for error in result.errors],
    )
