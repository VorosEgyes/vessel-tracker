"""A lapozás közös szerződése (a `03` §5.5).

**A `page`/`per_page` a DB `OFFSET`-re fordul** -> **a PostgreSQL
`OFFSET` bigint** -> **a `(page-1)*per_page` túlcsordulhat** ->
**a `asyncpg` hibaval dob** -> **a nyers `DBAPIError` 500 lenne**.

**Ez a modul egy helyen tartja a tipusokat ES a hatar-ellenorzest** ->
**a minden lapozott vegponton ugyanaz a guard fut** (a korábbi
`if (page - 1) * per_page > 9223372036854775807` masolas helyett).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import HTTPException, Query

from duna.domain.limits import MAX_INT64
from duna.schemas.common import PageMeta

PageNumber = Annotated[int, Query(ge=1, le=MAX_INT64)]
PageSize = Annotated[int, Query(ge=1, le=200)]


def validate_page_offset(page: int, per_page: int) -> None:
    """A lapozasi eltolas ellenorzese -> **a tul nagy lapszam 422**.

    **A hiba a keresohoz tartozik** (a rossz bemenet) -> **nem 500**.
    """
    if (page - 1) * per_page > MAX_INT64:
        raise HTTPException(status_code=422, detail="a lapeltolas tul nagy")


def paginate[T](items: list[T], page: int, per_page: int) -> tuple[list[T], PageMeta]:
    """Slice a fetched list so every endpoint returns a real page and metadata."""
    start = (page - 1) * per_page
    page_items = items[start : start + per_page]
    return page_items, PageMeta(
        total=len(items),
        page=page,
        per_page=per_page,
        has_more=start + len(page_items) < len(items),
    )
