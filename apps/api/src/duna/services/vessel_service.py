"""A hajók lekérdezése (a 03 §5.1).

**A router nem ír SQL-t** -> **a service tartja a lekérdezést**, a
repository pedig a SQLAlchemy query-ket. A szerkesztői write-oldal a
`services/vessel_editor.py`-ben van.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from duna.repositories.vessel_detail_repo import get_vessel_detail
from duna.repositories.vessel_repo import VesselFilters, list_vessels, vessel_exists
from duna.repositories.vessel_sub_repo import (
    list_aliases,
    list_certificates,
    list_data_origins,
    list_identifiers,
    list_ownership,
)
from duna.schemas.common import Data
from duna.schemas.vessel import (
    FieldOrigin,
    OwnershipPeriod,
    VesselAlias,
    VesselCertDetail,
    VesselDetail,
    VesselIdentifierDetail,
    VesselListItem,
)


async def list_catalog(
    session: AsyncSession, filters: VesselFilters
) -> tuple[list[VesselListItem], int | None, bool]:
    """A katalóguslista (a F-CAT-02)."""
    return await list_vessels(session, filters)


async def get_detail(
    session: AsyncSession, vessel_id: int, lang: str = "hu"
) -> Data[VesselDetail] | None:
    """A hajóadatlap (a F-DET-01…16)."""
    return await get_vessel_detail(session, vessel_id, lang)


async def exists(session: AsyncSession, vessel_id: int) -> bool:
    return await vessel_exists(session, vessel_id)


async def get_aliases(session: AsyncSession, vessel_id: int) -> list[VesselAlias]:
    """A történeti nevek (a F-DET-05)."""
    return await list_aliases(session, vessel_id)


async def get_ownership(
    session: AsyncSession, vessel_id: int, lang: str = "hu"
) -> list[OwnershipPeriod]:
    """A tulajdonosváltások (a F-DET-05)."""
    return await list_ownership(session, vessel_id, lang)


async def get_certificates(session: AsyncSession, vessel_id: int) -> list[VesselCertDetail]:
    """A hajó engedélyei (a F-DET-02)."""
    return await list_certificates(session, vessel_id)


async def get_identifiers(session: AsyncSession, vessel_id: int) -> list[VesselIdentifierDetail]:
    """A hajó azonosítói (a F-DET-02, a F-DET-15)."""
    return await list_identifiers(session, vessel_id)


async def get_origins(session: AsyncSession, vessel_id: int) -> list[FieldOrigin]:
    """A mezőnkénti eredet (a F-DET-15)."""
    return await list_data_origins(session, vessel_id)
