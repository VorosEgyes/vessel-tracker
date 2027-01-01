"""Editor-only corrections of the vessel fields."""

import asyncio
import logging
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from duna.api.auth import EditorIdentity, get_current_editor, require_editor_csrf
from duna.api.params import LanguageCode
from duna.schemas.common import Page, PageMeta
from duna.schemas.vessel import (
    VESSEL_DESCRIPTION_MAX_LENGTH,
    ClaimDetail,
    ClaimSummary,
    VesselConflict,
    VesselEditingView,
)
from duna.services.claim_editor import (
    approve_claim,
    list_claims,
    read_claim,
    read_claim_photo,
    reject_claim,
)
from duna.services.vessel_editor import (
    InvalidFieldValueError,
    add_vessel_certificate,
    decide_conflict,
    delete_vessel,
    list_conflicts,
    patch_vessel_fields,
    patch_vessel_translations,
    read_vessel_editing_view,
    read_vessel_origins,
    record_vessel_origin,
    remove_vessel_certificate,
)
from duna.services.vessel_photo import InvalidPhotoError, decode_photo, remove_photo, save_photo

router = APIRouter(prefix="/vessels", tags=["editor vessels"])
conflict_router = APIRouter(prefix="/conflicts", tags=["editor conflicts"])
claim_router = APIRouter(prefix="/claims", tags=["editor claims"])
logger = logging.getLogger(__name__)


class VesselPhotoUpload(BaseModel):
    """Photo contents as base64, with the source and publication rights."""

    model_config = ConfigDict(extra="forbid")

    content: str
    source: str = Field(min_length=1, max_length=500)
    rights: str = Field(min_length=1, max_length=500)

    @field_validator("source", "rights", mode="before")
    @classmethod
    def strip_metadata(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class VesselTranslationUpdate(BaseModel):
    """A fordulhato mezok javitasa egy nyelven."""

    model_config = ConfigDict(extra="forbid")

    lang: LanguageCode
    name: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=VESSEL_DESCRIPTION_MAX_LENGTH)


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

    decision: Literal["ais", "operator_claimed", "official", "editorial", "both"]


class VesselFieldUpdate(BaseModel):
    """A részleges mezőmódosítás (a JSON Merge Patch szemantika)."""

    model_config = ConfigDict(extra="forbid")

    # **A decimális mezok stringként jonnek** -> **a szoveges forma
    # megorzi a szamjegyeket** (a kimenet is igy adja vissza).
    length_m: str | None = Field(default=None, max_length=64)
    beam_m: str | None = Field(default=None, max_length=64)
    draught_max_m: str | None = Field(default=None, max_length=64)
    power_kw: int | None = None
    engine_description: str | None = Field(default=None, max_length=500)
    passenger_capacity: int | None = None
    build_year: int | None = None
    draught_reference: Literal["RNW", "lake_operator", "unknown"] | None = None
    category_code: str | None = Field(default=None, max_length=64)
    # **A kapcsolatok** (az uzemetleto es a kikotok) -> **a F-ADM-01
    # a "uzemelteto" javitasat is kozvetlen ulvonja.**
    operator_id: int | None = Field(default=None, ge=0)
    home_port_id: int | None = Field(default=None, ge=0)
    # **A besorolas mezoi** (a szerkesztoi adatlap minden mezoje) ->
    # **a statusz, a hajotipus, a vizterulet es a zaszloorszag**.
    status: Literal["active", "excluded", "inactive", "scrapped"] | None = None
    vessel_type_code: str | None = Field(default=None, max_length=64)
    operating_area: Literal["duna", "balaton"] | None = None
    flag_country_code: str | None = Field(default=None, max_length=2)
    # **Az azonositok** -> **a `vessel_identifier` kanonikus tablaban
    # elnek** -> **a szovleges ertek (a null torli az aktivat)**.
    mmsi: str | None = Field(default=None, max_length=16)
    eni: str | None = Field(default=None, max_length=20)
    imo: str | None = Field(default=None, max_length=20)
    callsign: str | None = Field(default=None, max_length=32)
    # **Az optimista zaras** -> **a `GET /vessels/{id}` `updated_at`-jet
    # kell visszakuldeni** -> **el avult adatlappal a mentes 409**.
    expected_updated_at: datetime | None = None


def get_vessel_editor_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """Return the restricted connection used for the editor vessel writes."""
    factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "vessel_editor_session_factory", None
    )
    if factory is None:
        raise HTTPException(status_code=503, detail="Vessel editing is not configured")
    return factory


@router.put(
    "/{vessel_id}/photos/{position}",
    status_code=204,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": VesselPhotoUpload.model_json_schema()}},
        }
    },
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Vessel not found"},
        413: {"description": "Photo request is too large"},
        422: {"description": "Invalid photo or metadata"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def upload_vessel_photo(
    request: Request,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[int, Path(ge=1, le=9_223_372_036_854_775_807)],
    position: Annotated[int, Path(ge=1, le=3)],
) -> Response:
    """A kep feltoltese a megadott helyre (a `0039` bovites).

    **A `position` 1 a FO KEP**, **a 2-3 a galeria** -> **a feltoltes a
    helyet foglalja el** (a regi kep lecserelodik).
    """
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 6_680_000:
            raise HTTPException(status_code=413, detail="Photo request is too large")
        body.extend(chunk)
    try:
        payload = VesselPhotoUpload.model_validate_json(body)
        content, media_type = await asyncio.to_thread(decode_photo, payload.content)
    except (ValidationError, InvalidPhotoError):
        raise HTTPException(status_code=422, detail="Invalid photo or metadata") from None
    try:
        saved = await save_photo(
            factory,
            vessel_id=vessel_id,
            actor_id=identity.id,
            content=content,
            media_type=media_type,
            source=payload.source,
            rights=payload.rights,
            position=position,
        )
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel photo upload unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if not saved:
        raise HTTPException(status_code=404, detail="Vessel not found")
    return Response(status_code=204)


@router.delete(
    "/{vessel_id}/photos/{position}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Photo not found"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def delete_vessel_photo(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[int, Path(ge=1, le=9_223_372_036_854_775_807)],
    position: Annotated[int, Path(ge=1, le=3)],
) -> Response:
    """A kep torlese a megadott helyrol."""
    try:
        removed = await remove_photo(
            factory, vessel_id=vessel_id, actor_id=identity.id, position=position
        )
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel photo removal unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if not removed:
        raise HTTPException(status_code=404, detail="Photo not found")
    return Response(status_code=204)


@router.delete(
    "/{vessel_id}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Vessel not found"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def delete_vessel_endpoint(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Delete the vessel and everything attached to it."""
    try:
        result = await delete_vessel(factory, vessel_id=vessel_id, actor_id=identity.id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel deletion unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Vessel not found")
    return Response(status_code=204)


@router.patch(
    "/{vessel_id}",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Vessel not found"},
        409: {"description": "The vessel was modified by another editor"},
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
    values = payload.model_dump(exclude_unset=True, exclude={"expected_updated_at"})
    if not values:
        raise HTTPException(status_code=422, detail="At least one field is required")
    try:
        result = await patch_vessel_fields(
            factory,
            vessel_id=vessel_id,
            values=values,
            actor_id=_identity.id,
            expected_updated_at=payload.expected_updated_at,
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Invalid field value") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Vessel not found")
    if result == "conflict":
        raise HTTPException(status_code=409, detail="Vessel was modified by another editor")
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
        conflicts, total = await list_conflicts(factory, limit=per_page + 1, offset=offset)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    data = [VesselConflict.model_validate(item) for item in conflicts[:per_page]]
    return Page(
        data=data,
        meta=PageMeta(
            total=total,
            page=page,
            per_page=per_page,
            has_more=len(conflicts) > per_page,
        ),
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
    """Resolve a conflicting field: one present origin wins, or both stay current."""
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


class ClaimDecision(BaseModel):
    """A keres jovahagyasa vagy elutasitasa."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)
    values: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    photo_position: Literal[1, 2, 3] | None = None


@claim_router.get(
    "",
    response_model=Page[ClaimSummary],
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        503: {"description": "Claim handling unavailable"},
    },
)
async def list_open_claims(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    page: Annotated[int, Query(ge=1, le=9_223_372_036_854_775_807)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[ClaimSummary]:
    """List the open operator claims."""
    offset = (page - 1) * per_page
    if offset > 9_223_372_036_854_775_807:
        raise HTTPException(status_code=422, detail="Claim page offset is too large")
    try:
        claims, total = await list_claims(factory, limit=per_page + 1, offset=offset)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Claim handling unavailable")
        raise HTTPException(status_code=503, detail="Claim handling unavailable") from None
    data = [ClaimSummary.model_validate(item) for item in claims[:per_page]]
    return Page(
        data=data,
        meta=PageMeta(
            total=total,
            page=page,
            per_page=per_page,
            has_more=len(claims) > per_page,
        ),
    )


@claim_router.get(
    "/{claim_id}",
    response_model=ClaimDetail,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        404: {"description": "Claim not found"},
        503: {"description": "Claim handling unavailable"},
    },
)
async def read_open_claim(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    claim_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> ClaimDetail:
    """Read one claim with the current values of the vessel."""
    try:
        detail = await read_claim(factory, claim_id=claim_id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Claim handling unavailable")
        raise HTTPException(status_code=503, detail="Claim handling unavailable") from None
    if detail is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    return ClaimDetail.model_validate(detail)


@claim_router.get(
    "/{claim_id}/photo",
    response_class=Response,
    responses={
        200: {
            "description": "Pending claim photo",
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in ("image/jpeg", "image/png", "image/webp")
            },
        },
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        404: {"description": "Claim photo not found"},
        503: {"description": "Claim handling unavailable"},
    },
)
async def read_open_claim_photo(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    claim_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Read the pending photo attached to an open claim."""
    try:
        photo = await read_claim_photo(factory, claim_id=claim_id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Claim handling unavailable")
        raise HTTPException(status_code=503, detail="Claim handling unavailable") from None
    if photo is None:
        raise HTTPException(status_code=404, detail="Claim photo not found")
    content, media_type = photo
    return Response(
        content=content,
        media_type=media_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )


@claim_router.post(
    "/{claim_id}/approve",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Claim not found"},
        409: {"description": "The claim was already handled"},
        422: {"description": "The values or the reason are invalid"},
        503: {"description": "Claim handling unavailable"},
    },
)
async def approve_open_claim(
    payload: ClaimDecision,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    claim_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Apply the claimed values and record the operator claimed origin."""
    try:
        result = await approve_claim(
            factory,
            claim_id=claim_id,
            values=dict(payload.values),
            reason=payload.reason,
            actor_id=_identity.id,
            photo_position=payload.photo_position,
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Invalid value or reason") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Claim handling unavailable")
        raise HTTPException(status_code=503, detail="Claim handling unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Claim not found")
    if result == "already_handled":
        raise HTTPException(status_code=409, detail="The claim was already handled")
    return Response(status_code=204)


@claim_router.post(
    "/{claim_id}/reject",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Claim not found"},
        409: {"description": "The claim was already handled"},
        422: {"description": "The reason is invalid"},
        503: {"description": "Claim handling unavailable"},
    },
)
async def reject_open_claim(
    payload: ClaimDecision,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    claim_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Reject the claim with a justification."""
    try:
        result = await reject_claim(
            factory, claim_id=claim_id, reason=payload.reason, actor_id=_identity.id
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Invalid reason") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Claim handling unavailable")
        raise HTTPException(status_code=503, detail="Claim handling unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Claim not found")
    if result == "already_handled":
        raise HTTPException(status_code=409, detail="The claim was already handled")
    return Response(status_code=204)


class OriginRecord(BaseModel):
    """Egy mező eredetének rögzítése (a F-ADM-03)."""

    model_config = ConfigDict(extra="forbid")

    field_name: str = Field(min_length=1, max_length=100)
    origin: Literal["ais", "operator_claimed", "official", "editorial"]
    source_code: str | None = Field(default=None, max_length=100)
    confidence: float | None = Field(default=None, ge=0, le=1)


class VesselOrigin(BaseModel):
    """Egy mező eredete."""

    field_name: str
    origin: Literal["ais", "operator_claimed", "official", "editorial"]
    value_snapshot: str | None = None
    observed_at: datetime
    confidence: float | None = None
    is_current: bool = True


class DataSourceOption(BaseModel):
    """Egy forras, amit a szerkeszto megjelolhat."""

    id: int
    code: str
    name: str


class VesselConflictField(BaseModel):
    """Egy mező, ahol tobb aktualis eredet van."""

    field_name: str
    origin_count: int
    origins: list[str]


class VesselOrigins(BaseModel):
    """A hajo mezonkenti eredetei es a konfliktusai."""

    vessel_id: int
    origins: list[VesselOrigin]
    conflicts: list[VesselConflictField]
    sources: list[DataSourceOption] = Field(default_factory=list)


@router.get(
    "/{vessel_id}/origins",
    response_model=VesselOrigins,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Password change required"},
        404: {"description": "Vessel not found"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def read_vessel_field_origins(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(get_current_editor)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> VesselOrigins:
    """Read the field origins of a vessel and the conflicts between them."""
    try:
        result = await read_vessel_origins(factory, vessel_id=vessel_id)
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result is None:
        raise HTTPException(status_code=404, detail="Vessel not found")
    return VesselOrigins.model_validate(result)


@router.post(
    "/{vessel_id}/origins",
    status_code=204,
    responses={
        401: {"description": "Invalid or expired editor session"},
        403: {"description": "Invalid CSRF token or password change required"},
        404: {"description": "Vessel not found"},
        422: {"description": "The field, the origin or the confidence is invalid"},
        503: {"description": "Vessel editing unavailable"},
    },
)
async def record_vessel_field_origin(
    payload: OriginRecord,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_vessel_editor_factory)],
    _identity: Annotated[EditorIdentity, Depends(require_editor_csrf)],
    vessel_id: Annotated[
        int,
        Path(ge=1, le=9_223_372_036_854_775_807, description="Positive PostgreSQL bigint."),
    ],
) -> Response:
    """Record the origin of a manually entered value."""
    try:
        result = await record_vessel_origin(
            factory,
            vessel_id=vessel_id,
            field_name=payload.field_name,
            origin=payload.origin,
            source_code=payload.source_code,
            confidence=payload.confidence,
            actor_id=_identity.id,
        )
    except InvalidFieldValueError:
        raise HTTPException(status_code=422, detail="Invalid origin record") from None
    except (SQLAlchemyError, OSError, RuntimeError, ValueError):
        logger.error("Vessel editing unavailable")
        raise HTTPException(status_code=503, detail="Vessel editing unavailable") from None
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Vessel not found")
    return Response(status_code=204)
