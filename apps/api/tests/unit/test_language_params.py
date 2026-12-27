"""Az egységes, kisbetűsítő nyelvi paramétertípus."""

from typing import Annotated

import pytest
from fastapi import FastAPI, Query
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from duna.api.params import LanguageCode, SupportedLanguage
from duna.main import app


def test_language_code_normalizes_case_and_rejects_invalid_codes():
    adapter = TypeAdapter(LanguageCode)
    assert adapter.validate_python("DE") == "de"
    assert adapter.validate_python(" hu ") == "hu"
    assert adapter.validate_python("fr") == "fr"
    for invalid in ("eng", "1a", "", "h"):
        with pytest.raises(ValidationError):
            adapter.validate_python(invalid)


def test_supported_language_normalizes_case_but_keeps_the_three_product_languages():
    tiny = FastAPI()

    @tiny.get("/x")
    def x(lang: SupportedLanguage = "hu") -> dict[str, str]:
        return {"lang": lang}

    client = TestClient(tiny)
    assert client.get("/x", params={"lang": "DE"}).json() == {"lang": "de"}
    assert client.get("/x", params={"lang": "fr"}).status_code == 422


def test_query_parameters_use_the_shared_lowercasing_type():
    tiny = FastAPI()
    shared = Annotated[LanguageCode, Query()]

    @tiny.get("/query")
    def query(lang: shared = "hu") -> dict[str, str]:
        return {"lang": lang}

    client = TestClient(tiny)
    assert client.get("/query", params={"lang": " HU "}).json() == {"lang": "hu"}
    assert client.get("/query", params={"lang": "hungarian"}).status_code == 422


def test_openapi_language_parameters_share_the_schema():
    schema = app.openapi()

    def lang_schema(path: str, method: str = "get") -> dict[str, object]:
        parameters = schema["paths"][path][method].get("parameters", [])
        parameter = next(item for item in parameters if item["name"] == "lang")
        return parameter["schema"]

    for path in ("/api/v1/vessels", "/api/v1/vessels/{id}", "/api/v1/content/{key}"):
        assert lang_schema(path)["pattern"] == "^[a-z]{2}$"
    for path in ("/api/v1/ports", "/api/v1/locks", "/api/v1/operators"):
        assert lang_schema(path)["pattern"] == "^[a-z]{2}$"
    assert lang_schema("/api/v1/articles")["enum"] == ["hu", "en", "de"]
    assert lang_schema("/api/v1/article")["enum"] == ["hu", "en", "de"]
    path_lang = lang_schema("/api/admin/v1/translations/{key}/{lang}", "get")
    assert path_lang["pattern"] == "^[a-z]{2}$"
