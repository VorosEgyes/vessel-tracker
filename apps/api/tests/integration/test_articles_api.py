"""Article queries with real PostgreSQL and the public API role."""

import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from duna.repositories.article_repo import get_article, list_article_categories, list_articles

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is not configured"
)


async def test_article_queries_with_public_role():
    url = sa.engine.make_url(os.environ["DATABASE_URL"])
    engine = create_async_engine(url.set(drivername="postgresql+asyncpg"))
    suffix = uuid4().hex
    slug = f"article-{suffix}"
    try:
        async with async_sessionmaker(engine)() as session:
            await session.execute(
                sa.text(
                    "INSERT INTO content_key (key, domain, source_lang) VALUES (:key, 'article', 'hu')"
                ),
                {"key": slug},
            )
            await session.execute(
                sa.text("""
                    INSERT INTO content_text (content_key, lang, text, status)
                    VALUES (:key, 'hu', 'Kategória', 'published'),
                           (:key, 'en', 'Category', 'published'),
                           (:key, 'de', 'Private category', 'draft')
                """),
                {"key": slug},
            )
            category_id = await session.scalar(
                sa.text(
                    "INSERT INTO article_category (code, name_key) VALUES (:code, :code) RETURNING id"
                ),
                {"code": slug},
            )
            article_id = await session.scalar(
                sa.text(
                    "INSERT INTO article (slug, category_id, status) "
                    "VALUES (:slug, :category_id, 'published') RETURNING id"
                ),
                {"slug": slug, "category_id": category_id},
            )
            draft_id = await session.scalar(
                sa.text(
                    "INSERT INTO article (slug, category_id, status) "
                    "VALUES (:slug, :category_id, 'draft') RETURNING id"
                ),
                {"slug": f"{slug}-draft", "category_id": category_id},
            )
            await session.execute(
                sa.text(
                    "INSERT INTO article_i18n (article_id, lang, title, body_md) "
                    "VALUES (:id, 'en', 'English', '# Published'), (:id, 'hu', :blank, NULL)"
                ),
                {"id": article_id, "blank": "\t\u00a0"},
            )
            await session.execute(
                sa.text(
                    "INSERT INTO article_i18n (article_id, lang, title, body_md) "
                    "VALUES (:id, 'en', 'Private', 'Private body')"
                ),
                {"id": draft_id},
            )
            await session.execute(sa.text("SET LOCAL ROLE public_api"))
            article = await get_article(session, slug, "de")
            assert article is not None
            assert article["body_md"] == "# Published"
            assert article["available_languages"] == ["en"]
            assert article["name_fallback"] is True
            assert article["category_name"] == "Category"
            assert article["category_name_translation"] == {
                "requested": "de",
                "used": "en",
                "fallback": True,
                "missing": False,
            }
            assert await get_article(session, f"{slug}-draft", "en") is None
            items, total = await list_articles(session, "de", 1, 200)
            assert total >= 1
            assert all(item["slug"] != f"{slug}-draft" for item in items)
            if total <= 200:
                item = next(item for item in items if item["slug"] == slug)
                assert item["category_name"] == "Category"
                assert item["category_name_translation"] == article["category_name_translation"]
            filtered, filtered_total = await list_articles(session, "de", 1, 1, category=slug)
            assert filtered_total == 1
            assert [item["slug"] for item in filtered] == [slug]
            empty, empty_total = await list_articles(session, "de", 2, 1, category=slug)
            assert empty == []
            assert empty_total == 1
            missing, missing_total = await list_articles(session, "de", 1, 1, category=f"{slug}-x")
            assert missing == []
            assert missing_total == 0
            categories, total_categories = await list_article_categories(session, "de", 1, 200)
            assert total_categories >= 1
            if total_categories <= 200:
                category = next(item for item in categories if item["code"] == slug)
                assert category["name"] == "Category"
                assert category["name_translation"] == article["category_name_translation"]
            await session.rollback()
    finally:
        await engine.dispose()
