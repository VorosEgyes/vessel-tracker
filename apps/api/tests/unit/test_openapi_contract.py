"""Az OpenAPI-szerződés: cookie-s security scheme és a hibaválaszok."""

from duna.main import app

SCHEMA = app.openapi()


def test_the_editor_session_is_a_cookie_security_scheme():
    schemes = SCHEMA["components"]["securitySchemes"]
    assert schemes["EditorSession"] == {
        "type": "apiKey",
        "description": "A szerkesztői munkamenet HttpOnly, Secure sütije.",
        "in": "cookie",
        "name": "vt_session",
    }


def test_editor_endpoints_require_the_session_scheme_but_login_does_not():
    for path, method in (
        ("/api/admin/v1/csrf", "get"),
        ("/api/admin/v1/feedback", "get"),
        ("/api/admin/v1/feedback/{feedback_id}", "get"),
        ("/api/admin/v1/feedback/{feedback_id}", "patch"),
        ("/api/admin/v1/translations/{key}/{lang}", "get"),
        ("/api/admin/v1/vessels/{vessel_id}", "get"),
        ("/api/admin/v1/vessels/{vessel_id}/certificates", "post"),
        ("/api/admin/v1/claims", "get"),
        ("/api/admin/v1/conflicts", "get"),
        ("/api/admin/v1/imports", "post"),
    ):
        operation = SCHEMA["paths"][path][method]
        assert operation.get("security") == [{"EditorSession": []}], f"{method} {path}"
        parameters = operation.get("parameters", [])
        assert all(parameter.get("in") != "cookie" for parameter in parameters)
    assert "security" not in SCHEMA["paths"]["/api/admin/v1/login"]["post"]


def test_the_documented_error_responses_are_present():
    assert sorted(SCHEMA["paths"]["/api/v1/feedback"]["post"]["responses"]) == [
        "201",
        "404",
        "413",
        "422",
        "429",
        "503",
    ]
    assert sorted(SCHEMA["paths"]["/api/admin/v1/login"]["post"]["responses"]) == [
        "204",
        "401",
        "403",
        "413",
        "422",
        "429",
        "503",
    ]
    assert set(SCHEMA["paths"]["/api/admin/v1/csrf"]["get"]["responses"]) == {
        "200",
        "401",
        "503",
    }
    for path, method in (
        ("/api/admin/v1/feedback", "get"),
        ("/api/admin/v1/feedback/{feedback_id}", "get"),
    ):
        responses = SCHEMA["paths"][path][method]["responses"]
        assert {"401", "403", "503"} <= set(responses)
    assert "503" in SCHEMA["paths"]["/health"]["get"]["responses"]


def test_bigint_parameters_have_an_upper_bound():
    maximum = 9_223_372_036_854_775_807

    def find(path: str, method: str, name: str, location: str) -> dict:
        parameters = SCHEMA["paths"][path][method].get("parameters", [])
        return next(
            parameter
            for parameter in parameters
            if parameter["name"] == name and parameter["in"] == location
        )

    for path in (
        "/api/v1/vessels/{id}",
        "/api/v1/vessels/{id}/aliases",
        "/api/v1/vessels/{id}/ownership",
        "/api/v1/vessels/{id}/certificates",
        "/api/v1/vessels/{id}/identifiers",
        "/api/v1/vessels/{id}/data-origin",
        "/api/v1/vessels/{id}/photos/{photo_id}",
    ):
        schema = find(path, "get", "id", "path")["schema"]
        assert schema["maximum"] == maximum, path
    for path in ("/api/v1/ports/{id}", "/api/v1/locks/{id}"):
        assert find(path, "get", "id", "path")["schema"]["maximum"] == maximum

    def bounds(schema: dict) -> dict:
        if "maximum" in schema:
            return schema
        return next(part for part in schema["anyOf"] if part.get("type") == "integer")

    operator = find("/api/v1/vessels", "get", "operator", "query")["schema"]
    assert bounds(operator)["maximum"] == maximum
    waterway = find("/api/v1/ports", "get", "waterway_id", "query")["schema"]
    assert bounds(waterway)["maximum"] == maximum


def test_sub_resource_endpoints_document_real_pagination():
    for path in (
        "/api/v1/vessels/{id}/aliases",
        "/api/v1/vessels/{id}/ownership",
        "/api/v1/vessels/{id}/certificates",
        "/api/v1/vessels/{id}/identifiers",
        "/api/v1/vessels/{id}/data-origin",
    ):
        parameters = SCHEMA["paths"][path]["get"].get("parameters", [])
        names = {parameter["name"] for parameter in parameters}
        assert {"page", "per_page"} <= names, path
