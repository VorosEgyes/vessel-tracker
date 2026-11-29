"""Published article responses."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from duna.schemas.common import TranslationFallback


class ArticleCategory(BaseModel):
    code: str
    name: str
    name_translation: TranslationFallback


class ArticleSummary(BaseModel):
    id: int
    slug: str
    category: str
    category_name: str
    category_name_translation: TranslationFallback
    published_at: datetime | None
    title: str
    summary: str | None
    name_language: str
    name_fallback: bool
    available_languages: list[Literal["hu", "en", "de"]]


class ArticleDetail(ArticleSummary):
    body_md: str
    meta_title: str | None
    meta_description: str | None
