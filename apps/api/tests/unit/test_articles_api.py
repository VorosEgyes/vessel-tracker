"""Published article API behavior using an isolated SQL database."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession

from duna.db.session import get_session
from duna.main import app


@pytest.fixture
def client_and_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    connection = engine.connect()
    for sql in (
        "CREATE TABLE article_category (id INTEGER, code TEXT, name_key TEXT)",
        "CREATE TABLE content_text (content_key TEXT, lang TEXT, text TEXT, status TEXT)",
        "CREATE TABLE article (id INTEGER, slug TEXT, category_id INTEGER, status TEXT, published_at TEXT)",
        "CREATE TABLE article_i18n (article_id INTEGER, lang TEXT, title TEXT, summary TEXT, body_md TEXT, meta_title TEXT, meta_description TEXT)",
        "INSERT INTO article_category VALUES (1, 'news', 'category.news')",
        """INSERT INTO content_text VALUES
            ('category.news', 'hu', 'Hírek', 'published'),
            ('category.news', 'en', 'News', 'published'),
            ('category.news', 'de', 'Secret draft category', 'draft')""",
        """INSERT INTO article VALUES
            (1, 'published', 1, 'published', '2026-01-02T10:00:00Z'),
            (2, 'draft', 1, 'draft', '2026-01-03T10:00:00Z'),
            (3, 'review', 1, 'review', NULL),
            (4, 'archived', 1, 'archived', NULL),
            (5, 'de-only', 1, 'published', NULL),
            (6, 'blank', 1, 'published', NULL),
            (7, 'news/2026', 1, 'published', '2026-01-01T10:00:00Z'),
            (8, 'empty-body', 1, 'published', NULL),
            (9, '..', 1, 'published', NULL)""",
        """INSERT INTO article_i18n VALUES
            (1, 'hu', 'Magyar', 'Összefoglaló', '# Tartalom', NULL, NULL),
            (1, 'en', 'English', 'Summary', '<script>raw</script>', 'Metadata', 'Description'),
            (2, 'hu', 'Secret draft', NULL, 'Secret draft body', NULL, NULL),
            (3, 'hu', 'Secret review', NULL, NULL, NULL, NULL),
            (4, 'hu', 'Secret archive', NULL, NULL, NULL, NULL),
            (1, 'de', 'Incomplete', NULL, NULL, NULL, NULL),
            (5, 'de', 'Deutsch', NULL, 'Inhalt', NULL, NULL),
            (7, 'hu', 'Older', NULL, 'Older body', NULL, NULL),
            (9, 'hu', 'Dot segment', NULL, 'Body', NULL, NULL)""",
    ):
        connection.exec_driver_sql(sql)
    connection.exec_driver_sql(
        "INSERT INTO article_i18n VALUES (?, ?, ?, NULL, NULL, NULL, NULL)",
        (6, "hu", "\t\u00a0\n"),
    )
    connection.exec_driver_sql(
        "INSERT INTO article_i18n VALUES (?, ?, ?, NULL, ?, NULL, NULL)",
        (8, "hu", "Title", "\t\u00a0\n"),
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = connection.execute
    app.dependency_overrides[get_session] = lambda: session
    try:
        with TestClient(app) as test_client:
            yield test_client, connection
    finally:
        app.dependency_overrides.pop(get_session)
        connection.close()
        engine.dispose()


@pytest.fixture
def client(client_and_db):
    return client_and_db[0]


def test_list_paginates_only_published_localizable_articles(client):
    response = client.get("/api/v1/articles", params={"lang": "de", "per_page": 1})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    first = response.json()
    assert first["meta"]["total"] == 4
    assert first["meta"]["has_more"] is True
    assert first["data"][0]["slug"] == "published"
    assert first["data"][0]["title"] == "English"
    assert first["data"][0]["name_language"] == "en"
    assert first["data"][0]["name_fallback"] is True
    assert first["data"][0]["category_name"] == "News"
    assert first["data"][0]["category_name_translation"] == {
        "requested": "de",
        "used": "en",
        "fallback": True,
        "missing": False,
    }
    assert first["data"][0]["available_languages"] == ["hu", "en"]
    assert "body_md" not in first["data"][0]
    second = client.get("/api/v1/articles", params={"lang": "de", "per_page": 1, "page": 2})
    assert second.json()["data"][0]["slug"] == "news/2026"
    last = client.get("/api/v1/articles", params={"lang": "de", "per_page": 1, "page": 3})
    assert last.json()["data"][0]["slug"] == ".."
    fourth = client.get("/api/v1/articles", params={"lang": "de", "per_page": 1, "page": 4})
    assert fourth.json()["data"][0]["slug"] == "de-only"
    empty = client.get("/api/v1/articles", params={"lang": "de", "page": 9})
    assert empty.json()["data"] == []
    assert empty.json()["meta"]["total"] == 4


def test_category_filter_is_exact_and_applied_before_pagination(client_and_db):
    client, connection = client_and_db
    connection.exec_driver_sql(
        "INSERT INTO article_category VALUES (2, ?, 'category.news')", ("news & 'other'",)
    )
    connection.exec_driver_sql(
        "INSERT INTO article VALUES (10, 'other', 2, 'published', '2026-01-04T10:00:00Z')"
    )
    connection.exec_driver_sql(
        "INSERT INTO article_i18n VALUES (10, 'en', 'Other', NULL, 'Body', NULL, NULL)"
    )
    filtered = client.get(
        "/api/v1/articles", params={"lang": "de", "category": "news", "per_page": 1}
    ).json()
    assert filtered["meta"]["total"] == 4
    assert filtered["meta"]["has_more"] is True
    assert filtered["data"][0]["slug"] == "published"
    other = client.get(
        "/api/v1/articles", params={"category": "news & 'other'", "lang": "en"}
    ).json()
    assert other["meta"]["total"] == 1
    assert [item["slug"] for item in other["data"]] == ["other"]
    empty = client.get("/api/v1/articles", params={"category": "unknown"}).json()
    assert empty["data"] == []
    assert empty["meta"]["total"] == 0


def test_categories_include_only_articles_visible_in_requested_language(client_and_db):
    client, connection = client_and_db
    connection.exec_driver_sql(
        "INSERT INTO article_category VALUES (2, 'german', 'missing'), (3, 'private', 'missing')"
    )
    connection.exec_driver_sql(
        "INSERT INTO article VALUES (10, 'german-only', 2, 'published', NULL), "
        "(11, 'private-only', 3, 'draft', NULL)"
    )
    connection.exec_driver_sql(
        "INSERT INTO article_i18n VALUES (10, 'de', 'Titel', NULL, 'Inhalt', NULL, NULL), "
        "(11, 'en', 'Private', NULL, 'Private', NULL, NULL)"
    )
    hu = client.get("/api/v1/article-categories", params={"lang": "hu"})
    assert hu.headers["cache-control"] == "no-store"
    assert [item["code"] for item in hu.json()["data"]] == ["news"]
    first = client.get("/api/v1/article-categories", params={"lang": "de", "per_page": 1}).json()
    assert first["meta"]["total"] == 2
    assert first["meta"]["has_more"] is True
    assert first["data"][0]["code"] == "german"
    assert first["data"][0]["name_translation"]["missing"] is True
    second = client.get(
        "/api/v1/article-categories", params={"lang": "de", "page": 2, "per_page": 1}
    ).json()
    assert second["data"][0]["code"] == "news"
    assert second["data"][0]["name_translation"]["used"] == "en"
    assert second["data"][0]["name_translation"]["fallback"] is True
    assert client.get("/api/v1/article-categories", params={"page": 0}).status_code == 422


def test_detail_returns_one_translation_without_mixing_fields(client):
    response = client.get("/api/v1/articles/published", params={"lang": "de"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["name_language"] == "en"
    assert data["body_md"] == "<script>raw</script>"
    assert data["meta_title"] == "Metadata"
    assert data["category_name"] == "News"
    assert client.get("/api/v1/articles/de-only", params={"lang": "hu"}).status_code == 404
    assert client.get("/api/v1/articles/de-only", params={"lang": "de"}).status_code == 200
    assert client.get("/api/v1/articles/news%2F2026").json()["data"]["title"] == "Older"
    assert client.get("/api/v1/article", params={"slug": ".."}).json()["data"]["title"] == (
        "Dot segment"
    )
    assert client.get("/api/v1/article", params={"slug": "draft"}).status_code == 404


def test_category_translation_excludes_blank_and_unpublished_content(client_and_db):
    client, connection = client_and_db
    connection.exec_driver_sql("UPDATE content_text SET text = ? WHERE lang = 'en'", ("\t\u00a0",))
    fallback = client.get("/api/v1/article", params={"slug": "published", "lang": "de"}).json()[
        "data"
    ]
    assert fallback["category_name"] == "Hírek"
    assert fallback["category_name_translation"]["used"] == "hu"
    connection.exec_driver_sql("UPDATE content_text SET status = 'review' WHERE lang = 'hu'")
    missing = client.get("/api/v1/article", params={"slug": "published", "lang": "de"}).json()[
        "data"
    ]
    assert missing["category_name"] == "news"
    assert missing["category_name_translation"] == {
        "requested": "de",
        "used": None,
        "fallback": False,
        "missing": True,
    }


@pytest.mark.parametrize("slug", ["draft", "review", "archived", "blank", "empty-body", "missing"])
def test_unpublished_or_untranslatable_detail_is_not_found(client, slug):
    response = client.get(f"/api/v1/articles/{slug}")
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "params",
    [{"lang": "fr"}, {"per_page": 201}, {"page": 0}, {"page": 9223372036854775809}, {"q": "x"}],
)
def test_invalid_list_parameters_are_rejected(client, params):
    assert client.get("/api/v1/articles", params=params).status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/articles",
        "/api/v1/articles/example",
        "/api/v1/article?slug=example",
        "/api/v1/article-categories",
    ],
)
def test_unexpected_article_errors_are_logged_and_not_cached(path):
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = RuntimeError("article database failure")
    app.dependency_overrides[get_session] = lambda: session
    try:
        with (
            patch("duna.main.logger.error") as log_error,
            TestClient(app, raise_server_exceptions=False) as test_client,
        ):
            response = test_client.get(path)
        assert response.status_code == 500
        assert response.headers["cache-control"] == "no-store"
        log_error.assert_called_once()
        assert isinstance(log_error.call_args.kwargs["exc_info"], RuntimeError)
    finally:
        app.dependency_overrides.pop(get_session)
