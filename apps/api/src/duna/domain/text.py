"""Search normalization used by the application.

The application writes normalized Hungarian names to ``sort_name``. The database
trigger only fills an empty ``sort_name`` with ``lower(name)``, so imported or
trigger-filled values do not necessarily match this normalization. Localized
names are not covered by the Hungarian sort key.
"""

from __future__ import annotations

NAME_WHITESPACE = (
    " \t\n\r\v\f\x1c\x1d\x1e\x1f\u0085\u00a0\u1680\u2000\u2001\u2002\u2003"
    "\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
)

_ACCENT_MAP = str.maketrans(
    {
        "á": "a",
        "à": "a",
        "â": "a",
        "ä": "a",
        "ã": "a",
        "å": "a",
        "é": "e",
        "è": "e",
        "ê": "e",
        "ë": "e",
        "í": "i",
        "ì": "i",
        "î": "i",
        "ï": "i",
        "ó": "o",
        "ò": "o",
        "ô": "o",
        "ö": "o",
        "õ": "o",
        "ő": "o",
        "ú": "u",
        "ù": "u",
        "û": "u",
        "ü": "u",
        "ű": "u",
        "ý": "y",
        "ÿ": "y",
        "ç": "c",
        "ć": "c",
        "č": "c",
        "š": "s",
        "ś": "s",
        "ž": "z",
        "ź": "z",
        "ż": "z",
        "ł": "l",
        "đ": "d",
        "ð": "d",
        "þ": "th",
        "ß": "ss",
        "æ": "ae",
        "œ": "oe",
        "ø": "o",
        "ñ": "n",
    }
)
_LATIN_DIACRITICS = frozenset(
    "\u0300\u0301\u0302\u0303\u0304\u0306\u0307\u0308\u030a\u030b\u030c\u031b\u0327\u0328"
)


def normalize_search_text(value: str) -> str:
    """Case-fold, transliterate and decompose text, replacing punctuation with spaces."""
    folded = value.casefold()
    unaccented = folded.translate(_ACCENT_MAP)
    import unicodedata

    stripped = "".join(
        ch for ch in unicodedata.normalize("NFKD", unaccented) if not unicodedata.combining(ch)
    )
    # **a nem betu/nem szam -> szokoz** (a keresés a szokozre is
    # illeszkodik)
    return "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in stripped).strip()


def normalize_literal_search_text(value: str) -> str:
    """Fold case and accents without changing punctuation or symbols."""
    import unicodedata

    folded = value.casefold().translate(_ACCENT_MAP)
    result: list[str] = []
    after_letter = False
    for ch in unicodedata.normalize("NFD", folded):
        if unicodedata.combining(ch):
            if not after_letter or ch not in _LATIN_DIACRITICS:
                result.append(ch)
        else:
            result.append(ch)
            after_letter = ch.isalpha() and unicodedata.name(ch, "").startswith("LATIN ")
    return unicodedata.normalize("NFC", "".join(result))


def literal_search_matches(value: str, normalized_query: str) -> bool:
    """Match without splitting a retained combining sequence."""
    import unicodedata

    text = normalize_literal_search_text(value)
    start = 0
    while (index := text.find(normalized_query, start)) != -1:
        end = index + len(normalized_query)
        if (
            end == len(text)
            or not unicodedata.category(text[end]).startswith("M")
            or not (
                normalized_query[-1].isalpha()
                or unicodedata.category(normalized_query[-1]).startswith("M")
            )
        ):
            return True
        start = index + 1
    return False


def is_identifier_like(value: str) -> bool:
    """**A `q` azonosító-szerű?** (a F-SRCH-02: a pontos azonosító-egyezés)

    **Csak számok** (az ENI, az MMSI, az IMO) → **a hívójell
    (`HGXC`) nem az** → **a hívójell a név-egyezésre kerül.**
    """
    return bool(value) and value.isdigit()


_AIS_NAME_PUNCTUATION = frozenset(" .'&+/-")


def is_valid_ais_name(value: str) -> bool:
    """Az AIS-ból származó hajónév ellenőrzése.

    A vevő az AIS szövegmezőket nyers 6 bites kódolásból dekódolja; egyes
    hibás/sérült adókészülékek értelmetlen karaktereket küldenek (pl.
    ``CSANAD"``, ``I +O#...``, ``PALN;.AA``). Az ilyen érték nem hajónév:
    a betöltők nem írhatják be a `vessel_i18n`-be, és nem generálhatnak
    belőle slugot/sort_name-et.

    Az elfogadott karakterek: betűk, számjegyek, szóköz, valamint a
    gyakori névjelölők (`.`, `-`, `'`, `&`, `+`, `/`); legalább két
    betű/számjegy kell.
    """
    name = value.strip()
    if sum(ch.isalnum() for ch in name) < 2:
        return False
    return all(ch.isalnum() or ch in _AIS_NAME_PUNCTUATION for ch in name)
