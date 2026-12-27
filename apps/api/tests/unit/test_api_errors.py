"""Az 500-as hiba problem+json formája és a CORS-fejlécek."""

from fastapi.testclient import TestClient

from duna.db.session import get_session
from duna.main import create_app


def _boom_app(path: str):
    app = create_app()

    @app.get(path)
    def boom() -> dict[str, str]:
        raise RuntimeError("private server detail")

    return app


def test_unexpected_error_is_problem_json_with_cors_headers():
    with TestClient(_boom_app("/api/v1/boom"), raise_server_exceptions=False) as client:
        response = client.get("/api/v1/boom", headers={"Origin": "http://localhost:4321"})
    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "about:blank",
        "title": "Internal Server Error",
        "status": 500,
        "detail": "Internal Server Error",
        "instance": "/api/v1/boom",
    }
    assert response.headers["access-control-allow-origin"] == "http://localhost:4321"
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "Origin" in response.headers["vary"]
    assert "private server detail" not in response.text


def test_unexpected_error_does_not_reflect_an_untrusted_origin():
    with TestClient(_boom_app("/api/v1/boom"), raise_server_exceptions=False) as client:
        response = client.get("/api/v1/boom", headers={"Origin": "https://evil.example"})
    assert response.status_code == 500
    assert "access-control-allow-origin" not in response.headers
    assert "Origin" in response.headers["vary"]


def test_editor_and_article_errors_keep_their_cache_headers_and_vary():
    with TestClient(_boom_app("/api/admin/v1/boom"), raise_server_exceptions=False) as client:
        editor = client.get("/api/admin/v1/boom", headers={"Origin": "http://localhost:4321"})
    assert editor.status_code == 500
    assert editor.headers["cache-control"] == "no-store"
    assert editor.headers["vary"] == "Cookie, Origin"
    assert editor.headers["access-control-allow-origin"] == "http://localhost:4321"

    def refuse_session() -> None:
        raise RuntimeError("private server detail")

    app = create_app()
    app.dependency_overrides[get_session] = refuse_session
    with TestClient(app, raise_server_exceptions=False) as client:
        article = client.get("/api/v1/articles/boom", headers={"Origin": "http://localhost:4321"})
    assert article.status_code == 500
    assert article.headers["cache-control"] == "no-store"
    assert "Origin" in article.headers["vary"]
    assert article.headers["access-control-allow-origin"] == "http://localhost:4321"
