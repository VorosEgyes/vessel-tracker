"""Editor-only corrections of the vessel fields."""

import logging
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.api.auth import EditorIdentity, get_current_editor, require_editor_csrf
from duna.schemas.common import Page, PageMeta
from duna.schemas.vessel import VesselConflict, VesselEditingView
from duna.services.vessel_editor import (
    InvalidFieldValueError,
    add_vessel_certificate,
    decide_conflict,
    list_conflicts,
    patch_vessel_fields,
    patch_vessel_translations,
    read_vessel_editing_view,
    remove_vessel_certificate,
)

router = APIRouter(prefix="/vessels", tags=["editor vessels"])
conflict_router = APIRouter(prefix="/conflicts", tags=["editor conflicts"])
logger = logging.getLogger(__name__)


class VesselTranslationUpdate(BaseModel):
    """A fordulhato mezok javitasa egy nyelven."""

    model_config = ConfigDict(extra="forbid")

    lang: str = Field(min_length=2, max_length=2)
    name: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=500)


class VesselCertificateInput(BaseModel):
    """Egy hajoengely."""

    model_config = ConfigDict(extra="forbid")

    cert_type: str = Field(min_length=1, max_length=100)
    authority: str | None = Field(default=None, max_length=200)
    issued_at: date | None = None
    expires_at: date | None = None
    document_ref: str | None = Field(default=None, max_length=200)


class ConflictDecision(BaseModel):
    """A szerkeszto dontese egy konfliktusos mezore."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["ais", "operator_claimed", "both"]


class VesselFieldUpdate(BaseModel):
    """A részleges mezőmódosítás (a JSON Merge Patch szemantika)."""

    model_config = ConfigDict(extra="forbid")

    # **A decimális mezok stringként jonnek** -> **a szoveges forma
    # megorzi a szamjegyeket** (a kimenet is igy adja vissza).
    length_m: str | None = Field(default=None, max_length=64)
    beam_m: str | None = Field(default=None, max_length=64)
    draught_max_m: str | None = Field(default=None, max_length=64)
    gross_tonnage: str | None = Field(default=None, max_length=64)
    deadweight_t: str | None = Field(default=None, max_length=64)
    power_kw: int | None = None
    teu: int | None = None
    passenger_capacity: int | None = None
    build_year: int | None = None
    has_enclosed_deck: bool | None = None
    has_toilet: bool | None = None
    has_restaurant: bool | None = None
    has_reported_accessibility: bool | None = None
    is_passenger_certified: bool | None = None
    destination: str | None = Field(default=None, max_length=500)
    draught_reference_text: str | None = Field(default=None, max_length=500)
    draught_reference: Literal["RNW", "lake_operator", "unknown"] | None = None
    destination_eta: datetime | None = None


def get_vessel_editor_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """Return the restricted connection used for the editor vessel writes."""
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "vessel_editor_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Vessel editing is not configured")
    return factory


@router.patch(
    "/{vessel_id}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Vessel not found"},
        422: {"description": "No field was given or a field value is invalid"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def update_vessel_fields(
    payload: VesselFieldUpdate,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Correct the vessel fields and record the editorial origin of each change."""
    values = payload.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(status_code=422, detail="At least one field is required")
    try:
        result = await patch_vessel_fields(
            factory, vessel_id=vessel_id, values=values, actor_id=_identity.id
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Invalid field value") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Vessel not found")
    return Response(status_code=204)


@router.patch(
    "/{vessel_id}/i18n",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Vessel not found"},
        422: {"description": "No field was given or a field value is invalid"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def update_vessel_translation(
    payload: VesselTranslationUpdate,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Correct the translatable fields of one language and record the origins."""
    values = payload.model_dump(exclude_unset=True, exclude={"lang"})
    if not values:
        raise HTTPException(status_code=422, detail="At least one field is required")
    try:
        result = await patch_vessel_translations(
            factory,
            vessel_id=vessel_id,
            lang=payload.lang,
            values=values,
            actor_id=_identity.id,
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Invalid field value") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Vessel not found")
    if result == "unknown_language":
        raise HTTPException(status_code=422, detail="Unknown language")
    if result == "name_required":
        raise HTTPException(status_code=422, detail="The name is required for a new translation")
    return Response(status_code=204)


@router.get(
    "/{vessel_id}",
    response_model=VesselEditingView,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        404: {"description": "Vessel not found"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def read_vessel_for_editing(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> VesselEditingView:
    """Read the editable fields, every translation and the field origins."""
    try:
        view = await read_vessel_editing_view(factory, vessel_id=vessel_id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if view is None:
        raise HTTPException(status_code=404, detail="Vessel not found")
    return view


@router.post(
    "/{vessel_id}/certificates",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Vessel not found"},
        422: {"description": "The certificate type is missing or too long"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def add_vessel_certificate_endpoint(
    payload: VesselCertificateInput,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Add a certificate to the vessel."""
    try:
        result = await add_vessel_certificate(
            factory,
            vessel_id=vessel_id,
            cert_type=payload.cert_type,
            authority=payload.authority,
            issued_at=payload.issued_at,
            expires_at=payload.expires_at,
            document_ref=payload.document_ref,
            actor_id=_identity.id,
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Invalid certificate value") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Vessel not found")
    return Response(status_code=204)


@router.delete(
    "/{vessel_id}/certificates/{cert_id}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Certificate not found"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def remove_vessel_certificate_endpoint(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
    cert_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Delete one certificate of the vessel."""
    try:
        result = await remove_vessel_certificate(
            factory, vessel_id=vessel_id, cert_id=cert_id, actor_id=_identity.id
        )
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Certificate not found")
    return Response(status_code=204)


@conflict_router.get(
    "",
    response_model=Page[VesselConflict],
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def list_vessel_conflicts(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    page: Annotated[int, Query(ge=1, le=9_223_372_036_854_775_807)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[VesselConflict]:
    """List the fields with more than one current origin."""
    offset = (page - 1) * per_page
    if offset > 9_223_372_036_854_775_807:
        raise HTTPException(status_code=422, detail="Conflict page offset is too large")
    try:
        conflicts, _total = await list_conflicts(factory, limit=per_page + 1, offset=offset)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    data = [VesselConflict.model_validate(item) for item in conflicts[:per_page]]
    return Page(
        data=data,
        meta=PageMeta(page=page, per_page=per_page, has_more=len(conflicts) > per_page),
    )


@conflict_router.post(
    "/{vessel_id}/{field_name}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "No conflict for the field"},
        422: {"description": "The field or the decision is not known"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def decide_vessel_conflict(
    payload: ConflictDecision,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
    field_name: Annotated[str, Path(min_length=1, max_length=100)],
) -> Response:
    """Resolve a conflicting field: the AIS value, the operator claim, or both."""
    try:
        result = await decide_conflict(
            factory,
            vessel_id=vessel_id,
            field_name=field_name,
            decision=payload.decision,
            actor_id=_identity.id,
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Unknown field or decision") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="No conflict for the field")
    return Response(status_code=204)
