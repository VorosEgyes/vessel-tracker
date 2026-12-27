"""A hiányzó német referenciafordítások pótlása (P2 „Tartalom”).

**A hiba:** a referencia-táblák német (`de`) sorai hiányoztak:
- `river_section_i18n` (11 szakasz),
- `basin_i18n` (4 medence),
- `cargo_type_i18n` (8 teherfajta),
- `operator_i18n` (5 üzemeltető),
valamint a `basin.*` tartalmi kulcsokhoz egyáltalán nem tartozott
`content_text` sor (a `just content-report` hiányzóként jelölte).

**A javítás:** a hiányzó `de` sorok pótlása (a meglévő sorokat a
`ON CONFLICT DO NOTHING` nem írja felül), a `basin.*` kulcsok
`content_text` sorai mindhárom nyelven (a rendszeraktor a szerző és a
lektor, a szöveg `published`), és a `basin.*` leírások elgépeléseinek
javítása.
"""

from alembic import op

revision = "20261231_0056"
down_revision = "20261231_0055"
branch_labels = None
depends_on = None

RIVER_SECTIONS = (
    ("DUNA-06", "Baja - Mohács"),
    ("DUNA-05", "Szekszárd - Baja"),
    ("DUNA-04", "Dunaföldvár - Szekszárd"),
    ("DUNA-03", "Adony - Dunaföldvár"),
    ("DUNA-02", "Csepel - Adony"),
    ("DUNA-01", "Budapest - Csepel"),
    ("BAL-05", "Szarvas"),
    ("BAL-04", "Tihany"),
    ("BAL-03", "Balatonfüred"),
    ("BAL-02", "Siófok"),
    ("BAL-01", "Keszthely"),
)

BASINS = (
    ("DUNA-LOWER", "Untere Donau"),
    ("DUNA-MIDDLE", "Mittlere Donau"),
    ("DUNA-UPPER", "Obere Donau"),
    ("BALATON", "Balatonbecken"),
)

CARGO_TYPES = (
    ("BULK", "Trockenfracht"),
    ("CONTAINER", "Container"),
    ("EMPTY", "Leer"),
    ("GENERAL", "Allgemeine Fracht"),
    ("LIQUID", "Flüssigfracht"),
    ("MIXED", "Gemischt"),
    ("PASSENGER", "Fahrgäste"),
    ("RO_RO", "Ro-Ro"),
)

OPERATORS = (
    ("Magyarországi Állami Hajózási Társaság", "MAHAB"),
    ("Budapesti Hajózási Zártkörűen Működő Részvénytársaság", "BAH"),
    ("Fonyódi Hajózati Zártkörűen Működő Részvénytársaság", "Fonyódi Hajózati Zrt."),
    ("Balatoni Hajózási Zártkörűen Működő Részvénytársaság", "Balatoni Hajózási Zrt."),
    ("Hajózási Szolgáltatók", "Schifffahrtsdienstleister"),
)

CONTENT_TEXTS = (
    ("basin.duna_upper", "hu", "Felső-Duna"),
    ("basin.duna_upper", "en", "Upper Danube"),
    ("basin.duna_upper", "de", "Obere Donau"),
    ("basin.duna_middle", "hu", "Középső-Duna"),
    ("basin.duna_middle", "en", "Middle Danube"),
    ("basin.duna_middle", "de", "Mittlere Donau"),
    ("basin.duna_lower", "hu", "Alsó-Duna"),
    ("basin.duna_lower", "en", "Lower Danube"),
    ("basin.duna_lower", "de", "Untere Donau"),
    ("basin.balaton", "hu", "Balatoni medence"),
    ("basin.balaton", "en", "Lake Balaton basin"),
    ("basin.balaton", "de", "Balatonbecken"),
)

CONTENT_KEY_DESCRIPTIONS = (
    ("basin.duna_upper", "A Dunakulcs medence neve", "A Felső-Duna medence neve"),
    ("basin.duna_middle", "A Duna-kozep medence neve", "A Középső-Duna medence neve"),
    ("basin.duna_lower", "A Dunakozsog medence neve", "Az Alsó-Duna medence neve"),
    ("basin.balaton", "A Balatoni medence neve", "A Balatoni medence neve"),
)


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _values(rows: tuple[tuple[str, str], ...]) -> str:
    return ", ".join(f"({_quote(first)}, {_quote(second)})" for first, second in rows)


def upgrade() -> None:
    op.execute(f"""
        INSERT INTO river_section_i18n (river_section_id, lang, name, description)
        SELECT r.id, 'de', v.name, NULL
        FROM (VALUES {_values(RIVER_SECTIONS)}) AS v(code, name)
        JOIN river_section r ON r.code = v.code
        ON CONFLICT (river_section_id, lang) DO NOTHING
    """)
    op.execute(f"""
        INSERT INTO basin_i18n (basin_id, lang, name)
        SELECT b.id, 'de', v.name
        FROM (VALUES {_values(BASINS)}) AS v(code, name)
        JOIN basin b ON b.code = v.code
        ON CONFLICT (basin_id, lang) DO NOTHING
    """)
    op.execute(f"""
        INSERT INTO cargo_type_i18n (cargo_type_code, lang, name, description)
        SELECT v.code, 'de', v.name, NULL
        FROM (VALUES {_values(CARGO_TYPES)}) AS v(code, name)
        JOIN cargo_type c ON c.code = v.code
        ON CONFLICT (cargo_type_code, lang) DO NOTHING
    """)
    op.execute(f"""
        INSERT INTO operator_i18n (operator_id, lang, display_name, description)
        SELECT o.id, 'de', v.display_name, NULL
        FROM (VALUES {_values(OPERATORS)}) AS v(legal_name, display_name)
        JOIN operator o ON o.legal_name = v.legal_name
        ON CONFLICT (operator_id, lang) DO NOTHING
    """)
    for key, _old, new in CONTENT_KEY_DESCRIPTIONS:
        op.execute(f"UPDATE content_key SET description = {_quote(new)} WHERE key = {_quote(key)}")
    content_values = ", ".join(
        f"({_quote(key)}, {_quote(lang)}, {_quote(text)})" for key, lang, text in CONTENT_TEXTS
    )
    op.execute(f"""
        INSERT INTO content_text (content_key, lang, text, status, author_id, reviewed_by)
        SELECT v.key, v.lang, v.text, 'published', u.id, u.id
        FROM (VALUES {content_values}) AS v(key, lang, text)
        JOIN app_user u ON u.email = 'system@vessel-tracker.local'
        ON CONFLICT (content_key, lang) DO NOTHING
    """)


def downgrade() -> None:
    content_values = ", ".join(
        f"({_quote(key)}, {_quote(lang)}, {_quote(text)})" for key, lang, text in CONTENT_TEXTS
    )
    op.execute(f"""
        DELETE FROM content_text USING
            (VALUES {content_values}) AS v(key, lang, text)
        WHERE content_text.content_key = v.key
          AND content_text.lang = v.lang
          AND content_text.text = v.text
          AND content_text.status = 'published'
    """)
    for key, old, _new in CONTENT_KEY_DESCRIPTIONS:
        op.execute(f"UPDATE content_key SET description = {_quote(old)} WHERE key = {_quote(key)}")
    op.execute(f"""
        DELETE FROM operator_i18n USING operator o,
            (VALUES {_values(OPERATORS)}) AS v(legal_name, display_name)
        WHERE operator_i18n.operator_id = o.id
          AND o.legal_name = v.legal_name
          AND operator_i18n.lang = 'de'
          AND operator_i18n.display_name = v.display_name
    """)
    op.execute(f"""
        DELETE FROM cargo_type_i18n USING
            (VALUES {_values(CARGO_TYPES)}) AS v(code, name)
        WHERE cargo_type_i18n.cargo_type_code = v.code
          AND cargo_type_i18n.lang = 'de'
          AND cargo_type_i18n.name = v.name
    """)
    op.execute(f"""
        DELETE FROM basin_i18n USING basin b,
            (VALUES {_values(BASINS)}) AS v(code, name)
        WHERE basin_i18n.basin_id = b.id
          AND b.code = v.code
          AND basin_i18n.lang = 'de'
          AND basin_i18n.name = v.name
    """)
    op.execute(f"""
        DELETE FROM river_section_i18n USING river_section r,
            (VALUES {_values(RIVER_SECTIONS)}) AS v(code, name)
        WHERE river_section_i18n.river_section_id = r.id
          AND r.code = v.code
          AND river_section_i18n.lang = 'de'
          AND river_section_i18n.name = v.name
    """)
