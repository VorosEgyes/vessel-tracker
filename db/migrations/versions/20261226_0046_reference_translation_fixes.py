"""A referencia-forditasok helyesirasi es terminologiai javitasa.

**Az angol es nemet tartalom atvizsgalasa (2026-12-26) utan:**

- **a hajotipus-nevek** -> az angol `pusher towing ...` helyett
  `pusher pushing ...` (a tolohajo eloretol, nem vontat) -> 19 sor;
  az `ERI_8443` angol neve `river cruise ship` (a `cruise ship`
  tul altalanos), a `SOLAS_55` angol neve `law enforcement vessel`;
  az `ERI_8445` nemet neve `schnelles Tagesausflugsschiff`, a
  `SOLAS_55` nemet neve `Strafverfolgungsboot`;
- **a rakomanytipusok** -> az angol `GENERAL` kisbetus (`general
  cargo`), a magyar sorok ekezetei (`Száraz teher`, `Konténer`,
  `Üres`, `Általános teher`, `Folyadék`);
- **a medence- es vizterulet-nevek** -> a magyar medence-nevek
  (`Alsó-Duna`, `Középső-Duna`, `Felső-Duna`), a Duna es a Balaton
  magyar leirasa (`A Duna folyó`, `A Balaton tó`);
- **a kategoria** -> a nemet `Unbekannt oder Sonstiges`;
- **az uzemeltetok** -> az elso ot seed nev ekezetei es a
  `Hajózati`/`Hajózási` irasmod, a `Zártkörűen` helyett a teljes
  `Zártkörűen Működő Részvénytársaság`; a megjelenitett nevek
  `Fonyódi Hajózati Zrt.`, `Balatoni Hajózási Zrt.`,
  `Hajózási Szolgáltatók`.

**Minden frissites a regi ertekre szur** -> **ujrafuttatva nem ir
felul kesobbi szerkesztest** -> **a `downgrade` a regi erteket
allitja vissza**.

**Az `operator` tablan van az audit-trigger** -> **a migracio nem
szerkesztoi esemeny** -> **a trigger kikapcsolasa nelkul audit-sorok
irnának** -> **a `0043` mintajara a trigger itt ki van kapcsolva**.

**A `0001` migracio FAGYASZTOTT** -> **minden valtozas uj migracio**.
"""

from alembic import op

revision = "20261226_0046"
down_revision = "20261225_0045"
branch_labels = None
depends_on = None

# **A hajotipus-forditasok** -> (kod, nyelv, regi nev, uj nev).
VESSEL_TYPE_FIXES = (
    ("ERI_8210", "en", "pusher towing one cargo barge", "pusher pushing one cargo barge"),
    ("ERI_8220", "en", "pusher towing two cargo barges", "pusher pushing two cargo barges"),
    (
        "ERI_8230",
        "en",
        "pusher towing three cargo barges",
        "pusher pushing three cargo barges",
    ),
    ("ERI_8240", "en", "pusher towing four cargo barges", "pusher pushing four cargo barges"),
    ("ERI_8250", "en", "pusher towing five cargo barges", "pusher pushing five cargo barges"),
    ("ERI_8260", "en", "pusher towing six cargo barges", "pusher pushing six cargo barges"),
    ("ERI_8270", "en", "pusher towing seven cargo barges", "pusher pushing seven cargo barges"),
    ("ERI_8280", "en", "pusher towing eight cargo barges", "pusher pushing eight cargo barges"),
    ("ERI_8290", "en", "pusher towing nine or more barges", "pusher pushing nine or more barges"),
    (
        "ERI_8310",
        "en",
        "pusher towing one tank/gas barge",
        "pusher pushing one tank/gas barge",
    ),
    (
        "ERI_8320",
        "en",
        "pusher towing at least two tank/gas barges",
        "pusher pushing at least two tank/gas barges",
    ),
    (
        "ERI_8330",
        "en",
        "pusher towing at least three tank/gas barges",
        "pusher pushing at least three tank/gas barges",
    ),
    (
        "ERI_8340",
        "en",
        "pusher towing at least four tank/gas barges",
        "pusher pushing at least four tank/gas barges",
    ),
    (
        "ERI_8350",
        "en",
        "pusher towing at least five tank/gas barges",
        "pusher pushing at least five tank/gas barges",
    ),
    (
        "ERI_8360",
        "en",
        "pusher towing at least six tank/gas barges",
        "pusher pushing at least six tank/gas barges",
    ),
    (
        "ERI_8370",
        "en",
        "pusher towing at least seven tank/gas barges",
        "pusher pushing at least seven tank/gas barges",
    ),
    (
        "ERI_8380",
        "en",
        "pusher towing at least eight tank/gas barges",
        "pusher pushing at least eight tank/gas barges",
    ),
    (
        "ERI_8390",
        "en",
        "pusher towing at least nine tank/gas barges",
        "pusher pushing at least nine tank/gas barges",
    ),
    ("ERI_8430", "en", "pusher towing one barge", "pusher pushing one barge"),
    ("ERI_8443", "en", "cruise ship", "river cruise ship"),
    ("SOLAS_55", "en", "law enforcement", "law enforcement vessel"),
    (
        "ERI_8445",
        "de",
        "schnelles Tagesfahrgastschiff",
        "schnelles Tagesausflugsschiff",
    ),
    ("SOLAS_55", "de", "Strafverfolgungsfahrzeug", "Strafverfolgungsboot"),
)

# **A rakomanytipus-forditasok** -> (kod, nyelv, regi nev, uj nev).
CARGO_TYPE_FIXES = (
    ("GENERAL", "en", "General cargo", "general cargo"),
    ("BULK", "hu", "Szaraz teher", "Száraz teher"),
    ("CONTAINER", "hu", "Kontener", "Konténer"),
    ("EMPTY", "hu", "Ures", "Üres"),
    ("GENERAL", "hu", "Altalanos teher", "Általános teher"),
    ("LIQUID", "hu", "Folyadek", "Folyadék"),
)

# **A medence-forditasok** -> (kod, nyelv, regi nev, uj nev).
BASIN_FIXES = (
    ("DUNA-LOWER", "hu", "Dunakozsog", "Alsó-Duna"),
    ("DUNA-MIDDLE", "hu", "Duna-kozep", "Középső-Duna"),
    ("DUNA-UPPER", "hu", "Dunakulcs", "Felső-Duna"),
)

# **A vizterulet-leirasok** -> (kod, nyelv, regi leiras, uj leiras).
WATERWAY_FIXES = (
    ("DUNA", "hu", "A Duna folyo", "A Duna folyó"),
    ("BALATON", "hu", "A Balaton to", "A Balaton tó"),
)

# **A hajokategoria-forditas** -> (kod, nyelv, regi nev, uj nev).
CATEGORY_FIXES = (("unknown", "de", "unbekannt oder sonstiges", "Unbekannt oder Sonstiges"),)

# **Az uzemelteto jogi neve** -> (id, regi nev, uj nev).
OPERATOR_LEGAL_FIXES = (
    (1, "Magyarorszagi Allami Hajozasi Tarsasag", "Magyarországi Állami Hajózási Társaság"),
    (
        2,
        "Budapesti Hahozasi Zartkoruen",
        "Budapesti Hajózási Zártkörűen Működő Részvénytársaság",
    ),
    (3, "Fonyodi Hahozati Zartkoruen", "Fonyódi Hajózati Zártkörűen Működő Részvénytársaság"),
    (4, "Balatoni Hahozati Zartkoruen", "Balatoni Hajózási Zártkörűen Működő Részvénytársaság"),
    (5, "Hajozasi Szolgaltatok", "Hajózási Szolgáltatók"),
)

# **Az uzemelteto megjelenitett neve** -> (id, regi nev, uj nev).
OPERATOR_DISPLAY_FIXES = (
    (3, "Fonyodi Hahozati Zrt.", "Fonyódi Hajózati Zrt."),
    (4, "Balatoni Hahozati Zrt.", "Balatoni Hajózási Zrt."),
    (5, "Hajozasi Szolgaltatok", "Hajózási Szolgáltatók"),
)


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _apply(reverse: bool) -> None:
    """**A javitasok alkalmazasa** -> `reverse=True` a downgrade (a
    regi ertekek visszaallitasa) -> **minden UPDATE a forras ertekre
    szur**, igy az ujrafuttatas nem ir felul kesobbi szerkesztest."""
    for code, lang, old, new in VESSEL_TYPE_FIXES:
        source, target = (new, old) if reverse else (old, new)
        op.execute(
            f"UPDATE public.vessel_type_i18n SET name = {_quote(target)} "
            f"WHERE vessel_type_code = {_quote(code)} AND lang = {_quote(lang)} "
            f"AND name = {_quote(source)}"
        )
    for code, lang, old, new in CARGO_TYPE_FIXES:
        source, target = (new, old) if reverse else (old, new)
        op.execute(
            f"UPDATE public.cargo_type_i18n SET name = {_quote(target)} "
            f"WHERE cargo_type_code = {_quote(code)} AND lang = {_quote(lang)} "
            f"AND name = {_quote(source)}"
        )
    for code, lang, old, new in BASIN_FIXES:
        source, target = (new, old) if reverse else (old, new)
        op.execute(
            "UPDATE public.basin_i18n AS bi SET name = "
            f"{_quote(target)} FROM public.basin AS b "
            f"WHERE b.id = bi.basin_id AND b.code = {_quote(code)} "
            f"AND bi.lang = {_quote(lang)} AND bi.name = {_quote(source)}"
        )
    for code, lang, old, new in WATERWAY_FIXES:
        source, target = (new, old) if reverse else (old, new)
        op.execute(
            "UPDATE public.waterway_i18n AS wi SET description = "
            f"{_quote(target)} FROM public.waterway AS w "
            f"WHERE w.id = wi.waterway_id AND w.code = {_quote(code)} "
            f"AND wi.lang = {_quote(lang)} AND wi.description = {_quote(source)}"
        )
    for code, lang, old, new in CATEGORY_FIXES:
        source, target = (new, old) if reverse else (old, new)
        op.execute(
            f"UPDATE public.vessel_category_i18n SET name = {_quote(target)} "
            f"WHERE category_code = {_quote(code)} AND lang = {_quote(lang)} "
            f"AND name = {_quote(source)}"
        )
    op.execute("ALTER TABLE public.operator DISABLE TRIGGER trg_operator_audit")
    try:
        for operator_id, old, new in OPERATOR_LEGAL_FIXES:
            source, target = (new, old) if reverse else (old, new)
            op.execute(
                f"UPDATE public.operator SET legal_name = {_quote(target)} "
                f"WHERE id = {operator_id} AND legal_name = {_quote(source)}"
            )
        for operator_id, old, new in OPERATOR_DISPLAY_FIXES:
            source, target = (new, old) if reverse else (old, new)
            op.execute(
                f"UPDATE public.operator_i18n SET display_name = {_quote(target)} "
                f"WHERE operator_id = {operator_id} AND display_name = {_quote(source)}"
            )
    finally:
        op.execute("ALTER TABLE public.operator ENABLE TRIGGER trg_operator_audit")


def upgrade() -> None:
    _apply(reverse=False)


def downgrade() -> None:
    _apply(reverse=True)
