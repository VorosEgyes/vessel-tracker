"""Public, published article endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from duna.api.v1.reference import reject_unknown_query_parameters
from duna.db.session import get_session
from duna.repositories.article_repo import get_article, list_article_categories, list_articles
from duna.schemas.article import ArticleCategory, ArticleDetail, ArticleSummary
from duna.schemas.common import Data, ObjectMeta, Page, PageMeta

router = APIRouter(
    prefix="/articles", tags=["articles"], dependencies=[Depends(reject_unknown_query_parameters)]
)
lookup_router = APIRouter(
    tags=["articles"], dependencies=[Depends(reject_unknown_query_parameters)]
)
Session = Annotated[AsyncSession, Depends(get_session)]
Language = Annotated[Literal["hu", "en", "de"], Query()]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=200)]


@lookup_router.get("/article-categories", response_model=Page[ArticleCategory])
async def article_categories(
    session: Session, lang: Language = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[ArticleCategory]:
    if (page - 1) * per_page > 9223372036854775807:
        raise HTTPException(status_code=422, detail="a lapeltolas tul nagy")
    items, total = await list_article_categories(session, lang, page, per_page)
    return Page(
        data=[ArticleCategory.model_validate(item) for item in items],
        meta=PageMeta(page=page, per_page=per_page, total=total, has_more=page * per_page < total),
    )


@router.get("", response_model=Page[ArticleSummary])
async def articles(
    session: Session,
    lang: Language = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
    category: Annotated[
        str | None, Query(description="Pontos kategoriakod; csak publikus cikkek kozott szur.")
    ] = None,
) -> Page[ArticleSummary]:
    if (page - 1) * per_page > 9223372036854775807:
        raise HTTPException(status_code=422, detail="a lapeltolas tul nagy")
    items, total = await list_articles(session, lang, page, per_page, category=category)
    return Page(
        data=[ArticleSummary.model_validate(item) for item in items],
        meta=PageMeta(page=page, per_page=per_page, total=total, has_more=page * per_page < total),
    )


@router.get("/{slug:path}", response_model=Data[ArticleDetail])
async def article(session: Session, slug: str, lang: Language = "hu") -> Data[ArticleDetail]:
    result = await get_article(session, slug, lang)
    if result is None:
        raise HTTPException(status_code=404, detail="a cikk nem talalhato")
    return Data(data=ArticleDetail.model_validate(result), meta=ObjectMeta(total=1))


@lookup_router.get("/article", response_model=Data[ArticleDetail])
async def article_by_slug_query(
    session: Session, slug: Annotated[str, Query()], lang: Language = "hu"
) -> Data[ArticleDetail]:
    return await article(session, slug, lang)
