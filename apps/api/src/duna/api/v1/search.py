"""A kereső router (a 03 §3.2 — a F-SRCH-01…07).

**A `GET /api/v1/search`** → **a globális kereső** → **az `area`
KÖTELEZŐ** (a `prof` reviewer M-5 findingje) → **a `q` minimális
hossza 2 karakter** (a `Query(min_length=2)` → **a 422
`validation-error`**).

**AZ R1-BEN CSAK A DUNA PUBLIKÁLÓDIK** (a `funkcio-leiras` §1) → **a
`area` csak `duna` lehet** → **a másik terület létezése sem
árulkodhat** → **a `meta.area_hint` ELTŰNT** (a korábbi, a Balaton
létezését fedi fel) → **az üres eredmény egyszerűen üres eredmény.**
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from duna.db.session import get_session
from duna.schemas.common import Page, PageMeta
from duna.schemas.vessel import VesselListItem
from duna.services import search_service

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=Page[VesselListItem])
async def search_endpoint(
    session: Annotated[AsyncSession, Depends(get_session)],
    q: Annotated[str, Query(min_length=2, description="a keresoszove")],
    area: Annotated[Literal["duna"], Query(description="a terulet")],
    lang: Annotated[str, Query(description="a nyelv kódja")] = "hu",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[VesselListItem]:
    """A globális kereső (a F-SRCH-01…07).

    **A sorrend** (a 03 §3.2): **először a pontos azonosító-egyezés**
    (a `vessel_identifier`-ben) → **aztán a név-egyezés** (a
    `vessel.sort_name`-en, ékezet-független).

    **A `meta.total`** a trigram-alapú néven keresésnél `None` → **a
    pontos azonosító-egyezésnél a pontos darabszám.**
    """
    if len(q.strip()) < 2:
        raise HTTPException(status_code=422, detail="a keresoszoveg legalabb 2 karakter legyen")
    items, total, has_more = await search_service.search_vessels(
        session, area=area, q=q, lang=lang, limit=limit
    )

    return Page[VesselListItem](
        data=items,
        meta=PageMeta(
            total=total,
            page=1,
            per_page=limit,
            has_more=has_more,
        ),
    )
