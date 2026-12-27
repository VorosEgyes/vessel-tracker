"""A burkoló modellek (a 03 §5.5).

**Két típus van a `data` mezőnek** — lista-válaszon `list[T]`,
objektum-válaszon `T` → **egyetlen `Page[T]` nem elég** (a `prof`
reviewer L-4 findingje) → **két generikus burkoló.**
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PageMeta(BaseModel):
    """A lapozás metaadatai."""

    model_config = ConfigDict(from_attributes=True)

    total: int | None = Field(
        default=None,
        description=(
            "a szűrés UTÁNI teljes darabszám (a lapozás nélkül); "
            "a trigram-alapú q-keresésnél null (nem indexelhető)"
        ),
    )
    page: int = Field(default=1, description="az oldalszám (1-alapú)")
    per_page: int = Field(default=50, description="az oldal elemszáma")
    has_more: bool = Field(default=False, description="van-e a következő oldal")


class TranslationFallback(BaseModel):
    """A fordítás-fallback jelölése (a 03 §6.3 — a F-INTL-05).

    **A `meta`-ban van**, nem a `data`-ban → **a kliens nem keveri a
    "nincs adat" és a "nincs fordítás" esetet.**

    **A `missing: true` a F-DET-16 "adat nélkül" jelölése** → **a UI
    üres helyett ezt mutatja.**
    """

    model_config = ConfigDict(from_attributes=True)

    requested: str = Field(description="a kert nyelv")
    used: str | None = Field(default=None, description="a hasznalt nyelv")
    fallback: bool = Field(default=False, description="a szoveg a kert nyelven helyett jott")
    missing: bool = Field(default=False, description="nincs forditas sem a lancban (a F-DET-16)")


class ObjectMeta(BaseModel):
    """Az objektum-válasz metaadatai (a lapozás nélkül)."""

    model_config = ConfigDict(from_attributes=True)

    total: int | None = Field(default=None)
    translation_fallback: dict[str, TranslationFallback] | None = Field(
        default=None,
        description="a mezonkenti forditas-fallback jelolese (a 03 §6.3)",
    )


class ProblemDetail(BaseModel):
    """RFC 9457 problem+json hiba (a szerverhiba és a korlátok válasza)."""

    type: str = Field(default="about:blank", description="a problématípus URI-ja")
    title: str = Field(description="a rövid, gépi cím")
    status: int = Field(description="a HTTP státuszkód")
    detail: str | None = Field(default=None, description="az emberi részletezés")
    instance: str | None = Field(default=None, description="a kérés útvonala")


class HealthStatus(BaseModel):
    """A `/health` válasza: 200-cal ok, 503-cal elérhetetlen adatbázis."""

    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unavailable"]


class Page[T](BaseModel):
    """A lista-válasz burkolója."""

    model_config = ConfigDict(from_attributes=True)

    data: list[T]
    meta: PageMeta


class Data[T](BaseModel):
    """Az objektum-válasz burkolója."""

    model_config = ConfigDict(from_attributes=True)

    data: T
    meta: ObjectMeta
