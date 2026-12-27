"""Public, published article endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from duna.api.params import SupportedLanguage
from duna.api.v1.pagination import PageNumber, PageSize, validate_page_offset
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


@lookup_router.get("/article-categories", response_model=Page[ArticleCategory])
async def article_categories(
    session: Session, lang: SupportedLanguage = "hu", page: PageNumber = 1, per_page: PageSize = 50
) -> Page[ArticleCategory]:
    validate_page_offset(page, per_page)
    items, total = await list_article_categories(session, lang, page, per_page)
    return Page(
        data=[ArticleCategory.model_validate(item) for item in items],
        meta=PageMeta(page=page, per_page=per_page, total=total, has_more=page * per_page < total),
    )


@router.get("", response_model=Page[ArticleSummary])
async def articles(
    session: Session,
    lang: SupportedLanguage = "hu",
    page: PageNumber = 1,
    per_page: PageSize = 50,
    category: Annotated[
        str | None, Query(description="Pontos kategoriakod; csak publikus cikkek kozott szur.")
    ] = None,
) -> Page[ArticleSummary]:
    validate_page_offset(page, per_page)
    items, total = await list_articles(session, lang, page, per_page, category=category)
    return Page(
        data=[ArticleSummary.model_validate(item) for item in items],
        meta=PageMeta(page=page, per_page=per_page, total=total, has_more=page * per_page < total),
    )


@router.get("/{slug:path}", response_model=Data[ArticleDetail])
async def article(
    session: Session, slug: str, lang: SupportedLanguage = "hu"
) -> Data[ArticleDetail]:
    result = await get_article(session, slug, lang)
    if result is None:
        raise HTTPException(status_code=404, detail="a cikk nem talalhato")
    return Data(data=ArticleDetail.model_validate(result), meta=ObjectMeta(total=1))


@lookup_router.get("/article", response_model=Data[ArticleDetail])
async def article_by_slug_query(
    session: Session, slug: Annotated[str, Query()], lang: SupportedLanguage = "hu"
) -> Data[ArticleDetail]:
    return await article(session, slug, lang)
