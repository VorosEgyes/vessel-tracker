"""Shared request parameter types.

**Egyetlen `lang` típus** minden végpontnak: a kért nyelvkódot a validáció
előtt kisbetűsíti és levágja a környező szóközöket, majd kétbetűs, kisbetűs
ISO 639-1 kódra ellenőrzi. A publikus tartalmi végpontok (cikkek) csak a
termék három nyelvét (`hu`, `en`, `de`) fogadják el, ezt a
`SupportedLanguage` típus adja.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Path, Query
from pydantic import BeforeValidator, StringConstraints


def normalize_language(value: object) -> object:
    """Trim and lowercase a requested language code before validation."""
    if isinstance(value, str):
        return value.strip().lower()
    return value


LanguageCode = Annotated[
    str,
    StringConstraints(min_length=2, max_length=2, pattern=r"^[a-z]{2}$"),
    BeforeValidator(normalize_language),
]
Language = Annotated[LanguageCode, Query(description="a nyelv kódja (kétbetűs, kisbetű)")]
LanguagePath = Annotated[LanguageCode, Path(description="a nyelv kódja (kétbetűs, kisbetű)")]
SupportedLanguage = Annotated[
    Literal["hu", "en", "de"],
    BeforeValidator(normalize_language),
    Query(description="a nyelv kódja (hu | en | de)"),
]
