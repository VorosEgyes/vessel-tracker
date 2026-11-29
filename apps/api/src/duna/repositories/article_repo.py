"""Read published articles without exposing unpublished records."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from duna.domain.text import NAME_WHITESPACE


def _article_query(*, detail: bool) -> str:
    extra = ", t.body_md, t.meta_title, t.meta_description" if detail else ""
    availability = "".join(
        f", EXISTS (SELECT 1 FROM article_i18n i WHERE i.article_id = a.id "
        f"AND i.lang = '{language}' AND trim(i.title, :whitespace) <> '' "
        f"AND trim(i.body_md, :whitespace) <> '') AS has_{language}"
        for language in ("hu", "en", "de")
    )
    return f"""
        SELECT a.id, a.slug, c.code AS category,
               COALESCE(ct.text, c.code) AS category_name, ct.lang AS category_language,
               a.published_at, t.title, t.summary,
               t.lang AS name_language {availability} {extra}
        FROM article a
        JOIN article_category c ON c.id = a.category_id
        LEFT JOIN content_text ct ON ct.content_key = c.name_key AND ct.lang = (
            SELECT translation.lang FROM content_text translation
            WHERE translation.content_key = c.name_key AND translation.status = 'published'
              AND translation.lang IN (:lang, 'en', 'hu')
              AND trim(translation.text, :whitespace) <> ''
            ORDER BY CASE WHEN translation.lang = :lang THEN 0
                          WHEN translation.lang = 'en' THEN 1 ELSE 2 END
            LIMIT 1
        )
        JOIN article_i18n t ON t.article_id = a.id AND t.lang = (
            SELECT i.lang FROM article_i18n i
            WHERE i.article_id = a.id AND i.lang IN (:lang, 'en', 'hu')
              AND trim(i.title, :whitespace) <> ''
              AND trim(i.body_md, :whitespace) <> ''
            ORDER BY CASE WHEN i.lang = :lang THEN 0 WHEN i.lang = 'en' THEN 1 ELSE 2 END
            LIMIT 1
        )
        WHERE a.status = 'published'
    """


def _map_article(row: Any, lang: str) -> dict[str, Any]:
    result = dict(row)
    result["name_fallback"] = result["name_language"] != lang
    category_language = result.pop("category_language")
    result["category_name_translation"] = {
        "requested": lang,
        "used": category_language,
        "fallback": category_language is not None and category_language != lang,
        "missing": category_language is None,
    }
    result["available_languages"] = [
        language for language in ("hu", "en", "de") if result.pop(f"has_{language}")
    ]
    return result


async def list_articles(
    session: AsyncSession, lang: str, page: int, per_page: int, *, category: str | None = None
) -> tuple[list[dict[str, Any]], int]:
    params = {
        "lang": lang,
        "whitespace": NAME_WHITESPACE,
        "limit": per_page,
        "offset": (page - 1) * per_page,
        "category": category,
    }
    category_filter = "AND c.code = :category" if category is not None else ""
    sql = f"""
        WITH published AS (
            {_article_query(detail=False)}
            {category_filter}
        ),
        page AS (
            SELECT * FROM published
            ORDER BY CASE WHEN published_at IS NULL THEN 1 ELSE 0 END, published_at DESC, id DESC
            LIMIT :limit OFFSET :offset
        )
        SELECT (SELECT count(*) FROM published) AS total, page.*
        FROM (SELECT 1) sentinel LEFT JOIN page ON 1 = 1
        ORDER BY CASE WHEN page.published_at IS NULL THEN 1 ELSE 0 END,
                 page.published_at DESC, page.id DESC
    """
    rows = (await session.execute(text(sql), params)).mappings().all()
    total = rows[0]["total"]
    return [
        _map_article({key: value for key, value in row.items() if key != "total"}, lang)
        for row in rows
        if row["id"] is not None
    ], total


async def list_article_categories(
    session: AsyncSession, lang: str, page: int, per_page: int
) -> tuple[list[dict[str, Any]], int]:
    sql = f"""
        WITH published AS ({_article_query(detail=False)}),
        categories AS (
            SELECT DISTINCT category, category_name, category_language FROM published
        ),
        page AS (
            SELECT * FROM categories ORDER BY category LIMIT :limit OFFSET :offset
        )
        SELECT (SELECT count(*) FROM categories) AS total, page.*
        FROM (SELECT 1) sentinel LEFT JOIN page ON 1 = 1 ORDER BY page.category
    """
    rows = (
        (
            await session.execute(
                text(sql),
                {
                    "lang": lang,
                    "whitespace": NAME_WHITESPACE,
                    "limit": per_page,
                    "offset": (page - 1) * per_page,
                },
            )
        )
        .mappings()
        .all()
    )
    categories = []
    for row in rows:
        if row["category"] is None:
            continue
        language = row["category_language"]
        categories.append(
            {
                "code": row["category"],
                "name": row["category_name"],
                "name_translation": {
                    "requested": lang,
                    "used": language,
                    "fallback": language is not None and language != lang,
                    "missing": language is None,
                },
            }
        )
    return categories, rows[0]["total"]


async def get_article(session: AsyncSession, slug: str, lang: str) -> dict[str, Any] | None:
    sql = f"{_article_query(detail=True)} AND a.slug = :slug"
    row = (
        (
            await session.execute(
                text(sql), {"slug": slug, "lang": lang, "whitespace": NAME_WHITESPACE}
            )
        )
        .mappings()
        .one_or_none()
    )
    return _map_article(row, lang) if row is not None else None
