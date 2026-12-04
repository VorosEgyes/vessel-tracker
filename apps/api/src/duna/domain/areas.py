"""A nyilvánosan publikált terület (az R1 hatókör).

**Az R1-ben EGYETLEN terület publikálódik: a Duna.** A
[funkcióleírás](../../../../../../docs/funkcio-leiras.md) §1 szerint
„nincs vevő a Balatonon, ezért nincs balatoni katalógus, balatoni
szűrő vagy balatoni adatlap", a [kiadási feltételek](../../../../../../docs/release-terv.md)
§3.3 szerint pedig „a Balaton-adatok megmaradnak, de **nem
publikálódnak**".

**A `PUBLISHED_AREA` az egyetlen forrás erre** -> **a katalógus, a
kereső, a hajóadatlap és a kikötőn keresztüli listák mind ezt
szűrjük** -> **a balatoni hajó ID alapján sem kérdezhető le**.

**A Balaton ADATAI megmaradnak** (a `vessel.operating_area` =
`'balaton'`) -> **ez a modul sem töröl semmit**, csak a publikálási
határt húzza meg egyetlen helyen.
"""

from __future__ import annotations

from typing import Final

#: Az R1-ben nyilvánosan publikált terület (a `funkcio-leiras` §1).
PUBLISHED_AREA: Final[str] = "duna"

#: A publikált területek halmaza (a `Literal` a routerben ebből épül).
PUBLISHED_AREAS: Final[tuple[str, ...]] = (PUBLISHED_AREA,)
