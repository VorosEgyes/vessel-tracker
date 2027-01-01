"""A nyilvános visszajelzés kérésméret-korlátja."""

from fastapi.testclient import TestClient

from duna.main import FEEDBACK_MAX_BODY_BYTES, FeedbackBodyLimitMiddleware, app


def _scope(path: str = "/api/v1/feedback", method: str = "POST") -> dict[str, object]:
    return {"type": "http", "method": method, "path": path, "headers": []}


def test_the_feedback_limit_fits_the_largest_photo_request():
    # **a legnagyobb (5 MB) kép base64-kódolva + a szöveg és a forrás**
    largest_base64 = ((5_000_000 + 2) // 3) * 4
    assert largest_base64 + 20_000 <= FEEDBACK_MAX_BODY_BYTES


async def test_the_middleware_rejects_a_streamed_body_over_the_limit():
    called = False

    async def inner(scope, receive, send):
        nonlocal called
        called = True

    sent: list[dict[str, object]] = []

    async def send(message):
        sent.append(message)

    messages = iter(
        [
            {"type": "http.request", "body": b"12345", "more_body": True},
            {"type": "http.request", "body": b"678901", "more_body": False},
        ]
    )

    async def receive():
        return next(messages)

    await FeedbackBodyLimitMiddleware(inner, limit=10)(_scope(), receive, send)
    assert not called
    assert sent[0]["status"] == 413
    headers = dict(sent[0]["headers"])
    assert headers[b"content-type"] == b"application/problem+json"
    body = b"".join(message.get("body", b"") for message in sent[1:])
    assert b"Payload Too Large" in body


async def test_the_middleware_rejects_a_declared_oversized_body_early():
    called = False

    async def inner(scope, receive, send):
        nonlocal called
        called = True

    async def receive():
        raise AssertionError("the body must not be read after the declared limit")

    sent: list[dict[str, object]] = []

    async def send(message):
        sent.append(message)

    scope = _scope()
    scope["headers"] = [(b"content-length", b"11")]
    await FeedbackBodyLimitMiddleware(inner, limit=10)(scope, receive, send)
    assert not called
    assert sent[0]["status"] == 413


async def test_the_middleware_replays_a_small_body_unchanged():
    observed: list[bytes] = []

    async def inner(scope, receive, send):
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                break
            body.extend(message.get("body", b""))
            if not message.get("more_body", False):
                break
        observed.append(bytes(body))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    sent: list[dict[str, object]] = []

    async def send(message):
        sent.append(message)

    messages = iter(
        [
            {"type": "http.request", "body": b"abc", "more_body": True},
            {"type": "http.request", "body": b"def", "more_body": False},
        ]
    )

    async def receive():
        return next(messages)

    await FeedbackBodyLimitMiddleware(inner, limit=10)(_scope(), receive, send)
    assert observed == [b"abcdef"]
    assert sent[0]["status"] == 200


async def test_the_middleware_leaves_other_paths_untouched():
    async def inner(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    sent: list[dict[str, object]] = []

    async def send(message):
        sent.append(message)

    async def receive():
        raise AssertionError("the body must not be buffered for other paths")

    await FeedbackBodyLimitMiddleware(inner, limit=1)(_scope("/api/v1/vessels"), receive, send)
    assert sent[0]["status"] == 204


def test_an_oversized_feedback_request_gets_problem_json_with_cors_headers():
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/feedback",
            json={"vessel_id": None, "body": "x" * (FEEDBACK_MAX_BODY_BYTES + 1)},
            headers={"Origin": "http://localhost:4321"},
        )
    assert response.status_code == 413
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == 413
    assert response.headers["access-control-allow-origin"] == "http://localhost:4321"


def test_a_chunked_oversized_feedback_request_is_rejected():
    def chunks():
        yield b'{"vessel_id": null, "body": "'
        yield b"x" * (FEEDBACK_MAX_BODY_BYTES + 1)
        yield b'"}'

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/feedback",
            content=chunks(),
            headers={"Content-Type": "application/json"},
        )
    assert response.status_code == 413
