"""RFC 9457 problem+json helpers for the API error responses."""

from __future__ import annotations

from typing import Any

from duna.schemas.common import ProblemDetail

PROBLEM_MEDIA_TYPE = "application/problem+json"


def problem_responses(
    descriptions: dict[int, str],
    *,
    headers: dict[int, dict[str, Any]] | None = None,
) -> dict[int | str, dict[str, Any]]:
    """Describe problem+json error responses for OpenAPI route declarations."""
    schema = ProblemDetail.model_json_schema(by_alias=True)
    responses: dict[int | str, dict[str, Any]] = {}
    for code, description in descriptions.items():
        response: dict[str, Any] = {
            "description": description,
            "content": {PROBLEM_MEDIA_TYPE: {"schema": schema}},
        }
        if headers and code in headers:
            response["headers"] = headers[code]
        responses[code] = response
    return responses
