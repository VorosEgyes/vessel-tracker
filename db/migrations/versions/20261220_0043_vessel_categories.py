"""A megjelenítési hajókategóriák, a német hajótípus-nevek és a hibás magyar nevek.

**A hajótípus-rendszer átvizsgálása (2026-12-20) után:**

- **a megjelenítés az AIS/ERI/SOLAS kódok fölött álló
  gyűjtőkategóriát mutatja** (`vessel_category` +
  `vessel_category_i18n`) -> **minden hajótípus egy kategóriához
  tartozik** (`vessel_type.category_code`);
- **a szerkesztői hajófajta** (`vessel.category_code`) felülírja a
  típusból számított kategóriát -> **NULL = a típusból számított
  érték**;
- **a 9 hibás magyar SOLAS név javítása** (a `0031` angol listájából
  fordítva: a „towing", a „dredging", a „sailing", a „pleasure craft",
  a „high speed craft", a „tug", a „port tender", a „law enforcement"
  és a „medical transport" magyar neve hibás volt);
- **a 93 német hajótípus-név** pótlása (a `07` §10 szerint a német
  fordítás hiányzott).

**A `0001` migráció FAGYASZTOTT** -> **minden változás új migráció**.
**A `downgrade` a régi magyar neveket és a régi sémát állítja vissza**
(a német sorok törlődnek).
"""

from alembic import op

revision = "20261220_0043"
down_revision = "20261219_0042"
branch_labels = None
depends_on = None

# **A megjelenítési kategóriák** (a gyűjtőkategóriák, a sorrend a
# megjelenítés sorrendje) -> **a kód a kulcs**, a fordítás a
# `vessel_category_i18n`-ben.
CATEGORIES = (
    ("cruise_ship", 10, "szállodahajó", "cruise ship", "Flusskreuzfahrtschiff"),
    ("passenger_ship", 20, "személyhajó", "passenger ship", "Fahrgastschiff"),
    ("ferry", 30, "komp", "ferry", "Fähre"),
    ("cargo_ship", 40, "teherhajó", "cargo ship", "Frachtschiff"),
    ("tanker", 50, "tankhajó", "tanker", "Tankschiff"),
    ("tug", 60, "vontató", "tug", "Schlepper"),
    ("pusher", 70, "tolóhajó", "pusher", "Schubschiff"),
    ("barge", 80, "uszály", "barge", "Schubleichter"),
    ("service_ship", 90, "szolgálati hajó", "service vessel", "Dienstschiff"),
    ("fishing_ship", 100, "halászhajó", "fishing vessel", "Fischereifahrzeug"),
    ("pleasure_craft", 110, "kedvtelési hajó", "pleasure craft", "Freizeitboot"),
    ("floating_object", 120, "úszó létesítmény", "floating object", "schwimmendes Objekt"),
    ("unknown", 130, "ismeretlen vagy egyéb", "unknown or other", "unbekannt oder sonstiges"),
)

# **A hajótípus -> kategória leképezés** (minden `vessel_type.code`).
TYPE_CATEGORIES: dict[str, str] = {
    "UNKNOWN": "unknown",
    "ERI_8000": "unknown",
    "ERI_8010": "cargo_ship",
    "ERI_8020": "tanker",
    "ERI_8021": "tanker",
    "ERI_8022": "tanker",
    "ERI_8023": "tanker",
    "ERI_8030": "cargo_ship",
    "ERI_8040": "tanker",
    "ERI_8050": "cargo_ship",
    "ERI_8060": "tanker",
    "ERI_8070": "cargo_ship",
    "ERI_8080": "cargo_ship",
    "ERI_8090": "cargo_ship",
    "ERI_8100": "cargo_ship",
    "ERI_8110": "tug",
    "ERI_8120": "tug",
    "ERI_8130": "tug",
    "ERI_8140": "tug",
    "ERI_8150": "barge",
    "ERI_8160": "barge",
    "ERI_8161": "barge",
    "ERI_8162": "barge",
    "ERI_8163": "barge",
    "ERI_8170": "barge",
    "ERI_8180": "barge",
    "ERI_8210": "pusher",
    "ERI_8220": "pusher",
    "ERI_8230": "pusher",
    "ERI_8240": "pusher",
    "ERI_8250": "pusher",
    "ERI_8260": "pusher",
    "ERI_8270": "pusher",
    "ERI_8280": "pusher",
    "ERI_8290": "pusher",
    "ERI_8310": "pusher",
    "ERI_8320": "pusher",
    "ERI_8330": "pusher",
    "ERI_8340": "pusher",
    "ERI_8350": "pusher",
    "ERI_8360": "pusher",
    "ERI_8370": "pusher",
    "ERI_8380": "pusher",
    "ERI_8390": "pusher",
    "ERI_8400": "tug",
    "ERI_8410": "tug",
    "ERI_8420": "tug",
    "ERI_8430": "pusher",
    "ERI_8440": "passenger_ship",
    "ERI_8441": "ferry",
    "ERI_8442": "service_ship",
    "ERI_8443": "cruise_ship",
    "ERI_8444": "passenger_ship",
    "ERI_8445": "passenger_ship",
    "ERI_8446": "passenger_ship",
    "ERI_8447": "cruise_ship",
    "ERI_8448": "passenger_ship",
    "ERI_8450": "service_ship",
    "ERI_8451": "service_ship",
    "ERI_8452": "service_ship",
    "ERI_8453": "service_ship",
    "ERI_8454": "service_ship",
    "ERI_8460": "service_ship",
    "ERI_8470": "floating_object",
    "ERI_8480": "fishing_ship",
    "ERI_8490": "tanker",
    "ERI_8500": "barge",
    "ERI_8510": "floating_object",
    "SOLAS_30": "fishing_ship",
    "SOLAS_31": "tug",
    "SOLAS_33": "service_ship",
    "SOLAS_35": "service_ship",
    "SOLAS_36": "pleasure_craft",
    "SOLAS_37": "pleasure_craft",
    "SOLAS_40": "passenger_ship",
    "SOLAS_41": "cargo_ship",
    "SOLAS_42": "tanker",
    "SOLAS_43": "cargo_ship",
    "SOLAS_44": "cargo_ship",
    "SOLAS_45": "cargo_ship",
    "SOLAS_50": "service_ship",
    "SOLAS_51": "service_ship",
    "SOLAS_52": "tug",
    "SOLAS_53": "service_ship",
    "SOLAS_55": "service_ship",
    "SOLAS_58": "service_ship",
    "SOLAS_60": "passenger_ship",
    "SOLAS_70": "cargo_ship",
    "SOLAS_79": "cargo_ship",
    "SOLAS_80": "tanker",
    "SOLAS_89": "tanker",
    "SOLAS_90": "unknown",
    "SOLAS_99": "unknown",
}

# **A német hajótípus-nevek** (a `vessel_type_i18n`, a `lang='de'`).
GERMAN_NAMES: dict[str, str] = {
    "UNKNOWN": "unbekannter Typ",
    "ERI_8000": "Schiffstyp unbekannt (Binnenschiff)",
    "ERI_8010": "Motorfrachtschiff",
    "ERI_8020": "Motortankschiff",
    "ERI_8021": "Motortankschiff, flüssig, Typ N",
    "ERI_8022": "Motortankschiff, flüssig, Typ C",
    "ERI_8023": "Motortankschiff, Trockenfracht, als Flüssigkeit befördert",
    "ERI_8030": "Containerschiff",
    "ERI_8040": "Gastankschiff",
    "ERI_8050": "Motorfrachtschiff, schleppend",
    "ERI_8060": "Motortankschiff, schleppend",
    "ERI_8070": "Motorfrachtschiff, ein oder mehrere Leichter längsseits",
    "ERI_8080": "Motorfrachtschiff mit Tankschiff",
    "ERI_8090": "Motorfrachtschiff, ein oder mehrere Frachtschiffe schiebend",
    "ERI_8100": "Motorfrachtschiff, mindestens ein Tankschiff schiebend",
    "ERI_8110": "Schlepper, Frachtschiff schleppend",
    "ERI_8120": "Schlepper, Tankschiff schleppend",
    "ERI_8130": "Schlepper, Frachtschiff schleppend, gekuppelt",
    "ERI_8140": "Schlepper, Frachtschiff/Tankschiff schleppend, gekuppelt",
    "ERI_8150": "Frachtkahn",
    "ERI_8160": "Tankkahn",
    "ERI_8161": "Tankkahn, flüssig, Typ N",
    "ERI_8162": "Tankkahn, flüssig, Typ C",
    "ERI_8163": "Tankkahn, Trockenfracht, als Flüssigkeit befördert",
    "ERI_8170": "Frachtkahn mit Containern",
    "ERI_8180": "Gastankkahn",
    "ERI_8210": "Schubschiff, einen Frachtkahn schiebend",
    "ERI_8220": "Schubschiff, zwei Frachtkähne schiebend",
    "ERI_8230": "Schubschiff, drei Frachtkähne schiebend",
    "ERI_8240": "Schubschiff, vier Frachtkähne schiebend",
    "ERI_8250": "Schubschiff, fünf Frachtkähne schiebend",
    "ERI_8260": "Schubschiff, sechs Frachtkähne schiebend",
    "ERI_8270": "Schubschiff, sieben Frachtkähne schiebend",
    "ERI_8280": "Schubschiff, acht Frachtkähne schiebend",
    "ERI_8290": "Schubschiff, neun oder mehr Kähne schiebend",
    "ERI_8310": "Schubschiff, einen Tank-/Gaskahn schiebend",
    "ERI_8320": "Schubschiff, mindestens zwei Tank-/Gaskähne schiebend",
    "ERI_8330": "Schubschiff, mindestens drei Tank-/Gaskähne schiebend",
    "ERI_8340": "Schubschiff, mindestens vier Tank-/Gaskähne schiebend",
    "ERI_8350": "Schubschiff, mindestens fünf Tank-/Gaskähne schiebend",
    "ERI_8360": "Schubschiff, mindestens sechs Tank-/Gaskähne schiebend",
    "ERI_8370": "Schubschiff, mindestens sieben Tank-/Gaskähne schiebend",
    "ERI_8380": "Schubschiff, mindestens acht Tank-/Gaskähne schiebend",
    "ERI_8390": "Schubschiff, mindestens neun Tank-/Gaskähne schiebend",
    "ERI_8400": "Schlepper, einen Kahn schleppend",
    "ERI_8410": "Schlepper, einen oder mehrere Kähne schleppend",
    "ERI_8420": "Hilfsschlepper",
    "ERI_8430": "Schubschiff, einen Kahn schiebend",
    "ERI_8440": "Fahrgastschiff, Fähre, Rotes-Kreuz-Schiff",
    "ERI_8441": "Fähre",
    "ERI_8442": "Rotes-Kreuz-Schiff",
    "ERI_8443": "Flusskreuzfahrtschiff",
    "ERI_8444": "Fahrgastschiff ohne Übernachtung",
    "ERI_8445": "schnelles Tagesfahrgastschiff",
    "ERI_8446": "Tragflügelboot (Tagesausflug)",
    "ERI_8447": "segelndes Flusskreuzfahrtschiff",
    "ERI_8448": "segelndes Fahrgastschiff ohne Übernachtung",
    "ERI_8450": "Hilfsschiff, Polizei, Hafendienst",
    "ERI_8451": "Hilfsschiff",
    "ERI_8452": "Polizeistreifenboot",
    "ERI_8453": "Hafendienstschiff",
    "ERI_8454": "Schifffahrtsaufsichtsboot",
    "ERI_8460": "Arbeitsschiff, Instandhaltung, Schwimmkran, Kabelschiff, Tonnenleger, Schüttgutprahm",
    "ERI_8470": "geschlepptes Objekt, sonstiges",
    "ERI_8480": "Fischereifahrzeug",
    "ERI_8490": "Bunkerschiff",
    "ERI_8500": "Kahn, Tankschiff, Chemikalien",
    "ERI_8510": "Objekt, sonstiges",
    "SOLAS_30": "Fischereifahrzeug",
    "SOLAS_31": "Schleppen",
    "SOLAS_33": "Bagger- oder Unterwasserarbeiten",
    "SOLAS_35": "militärische Einsätze",
    "SOLAS_36": "Segeln",
    "SOLAS_37": "Freizeitfahrzeug",
    "SOLAS_40": "Schnellfahrzeug",
    "SOLAS_41": "Containerschiff",
    "SOLAS_42": "Tankschiff",
    "SOLAS_43": "Container-/Ro-Ro-Schiff",
    "SOLAS_44": "Ro-Ro-Schiff (Container)",
    "SOLAS_45": "Ro-Ro-Schiff",
    "SOLAS_50": "Lotsenboot",
    "SOLAS_51": "Such- und Rettungsfahrzeug",
    "SOLAS_52": "Schlepper",
    "SOLAS_53": "Hafendienstboot",
    "SOLAS_55": "Strafverfolgungsfahrzeug",
    "SOLAS_58": "Krankentransportschiff",
    "SOLAS_60": "Fahrgastschiff",
    "SOLAS_70": "Frachtschiff",
    "SOLAS_79": "Frachtschiff (ohne weitere Angaben)",
    "SOLAS_80": "Tankschiff",
    "SOLAS_89": "Tankschiff (ohne weitere Angaben)",
    "SOLAS_90": "sonstiger Typ",
    "SOLAS_99": "sonstiger Typ (ohne weitere Angaben)",
}

# **A javított magyar SOLAS nevek** (a `0031` angol listájából) ->
# **a downgrade a `0038` utáni (hibás) neveket állítja vissza**.
HUNGARIAN_FIXES: dict[str, tuple[str, str]] = {
    "SOLAS_31": ("vontatás", "halászhajó (túzhalog)"),
    "SOLAS_33": ("kotrási vagy víz alatti tevékenység", "sócsaró"),
    "SOLAS_36": ("vitorlázás", "sétáló"),
    "SOLAS_37": ("kedvtelési hajó", "kis vitorlázó"),
    "SOLAS_40": ("gyorsjáratú hajó", "nagyhajó"),
    "SOLAS_52": ("vontató", "hulladékszállító"),
    "SOLAS_53": ("kikötői kiszolgálóhajó", "kórházhajó"),
    "SOLAS_55": ("rendészeti hajó", "joghajó"),
    "SOLAS_58": ("egészségügyi szállítóhajó", "személyszállító hajó"),
}


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.vessel_category (
            code       text PRIMARY KEY,
            sort_order smallint NOT NULL DEFAULT 0
        )
    """)
    op.execute("""
        CREATE TABLE public.vessel_category_i18n (
            category_code text NOT NULL REFERENCES public.vessel_category(code) ON DELETE CASCADE,
            lang          char(2) NOT NULL REFERENCES public.language(code),
            name          text NOT NULL,
            description   text,
            PRIMARY KEY (category_code, lang)
        )
    """)
    category_rows = ",\n".join(
        f"    ({_quote(code)}, {order})" for code, order, _, _, _ in CATEGORIES
    )
    op.execute(f"INSERT INTO public.vessel_category (code, sort_order) VALUES\n{category_rows}")
    i18n_rows = ",\n".join(
        f"    ({_quote(code)}, {_quote(lang)}, {_quote(name)}, NULL)"
        for code, _, hu, en, de in CATEGORIES
        for lang, name in (("hu", hu), ("en", en), ("de", de))
    )
    op.execute(
        "INSERT INTO public.vessel_category_i18n (category_code, lang, name, description) "
        f"VALUES\n{i18n_rows}"
    )
    op.execute(
        "ALTER TABLE public.vessel_type ADD COLUMN category_code text "
        "REFERENCES public.vessel_category(code)"
    )
    op.execute(
        "ALTER TABLE public.vessel ADD COLUMN category_code text "
        "REFERENCES public.vessel_category(code)"
    )
    mapping_rows = ",\n".join(
        f"    ({_quote(code)}, {_quote(category)})" for code, category in TYPE_CATEGORIES.items()
    )
    # **A `vessel_type` táblán van az audit-trigger** -> **a migráció
    # nem szerkesztői esemény** -> **a trigger kikapcsolása nélkül a 93
    # UPDATE audit-sorokat irna** -> **azok a `0032` rendszer-aktorjára
    # hivatkoznának** -> **a `0032` downgrade (a rendszeraktor törlése)
    # a FK-sértés miatt elbukna** -> **ezért a trigger itt kikapcsol.**
    op.execute("ALTER TABLE public.vessel_type DISABLE TRIGGER trg_vessel_type_audit")
    op.execute(f"""
        UPDATE public.vessel_type AS vt
           SET category_code = mapping.category_code
          FROM (VALUES
{mapping_rows}
          ) AS mapping(code, category_code)
         WHERE vt.code = mapping.code
    """)
    op.execute("ALTER TABLE public.vessel_type ENABLE TRIGGER trg_vessel_type_audit")
    op.execute("ALTER TABLE public.vessel_type ALTER COLUMN category_code SET NOT NULL")
    german_rows = ",\n".join(
        f"    ({_quote(code)}, 'de', {_quote(name)}, NULL)"
        for code, name in GERMAN_NAMES.items()
    )
    op.execute(f"""
        INSERT INTO public.vessel_type_i18n (vessel_type_code, lang, name, description)
        VALUES
{german_rows}
        ON CONFLICT (vessel_type_code, lang) DO UPDATE
        SET name = EXCLUDED.name
    """)
    for code, (new_name, _) in HUNGARIAN_FIXES.items():
        op.execute(
            "UPDATE public.vessel_type_i18n SET name = "
            f"{_quote(new_name)} WHERE vessel_type_code = {_quote(code)} AND lang = 'hu'"
        )
    # **A PUBLIKUS API OLVASHATJA** -> **a katalógus és a hajóadatlap
    # a kategóriákat a referencia-végpontból és a hajó mezőiből kapja.**
    op.execute("""
        GRANT SELECT ON public.vessel_category, public.vessel_category_i18n TO public_api
    """)
    op.execute("""
        GRANT SELECT, UPDATE ON public.vessel_category, public.vessel_category_i18n TO admin_api
    """)
    op.execute("""
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON public.vessel_category, public.vessel_category_i18n TO editor
    """)
    # **A SZERKESZTOI JOG** -> **a `vt_vessel_editor` oszlopszintu
    # SELECT es UPDATE jogot oszloponként kap** -> **az uj oszlop
    # utan a joglista is bovul**.
    op.execute("""
        GRANT SELECT (category_code), UPDATE (category_code)
        ON public.vessel TO vt_vessel_editor
    """)


def downgrade() -> None:
    for code, (_, old_name) in HUNGARIAN_FIXES.items():
        op.execute(
            "UPDATE public.vessel_type_i18n SET name = "
            f"{_quote(old_name)} WHERE vessel_type_code = {_quote(code)} AND lang = 'hu'"
        )
    op.execute("DELETE FROM public.vessel_type_i18n WHERE lang = 'de'")
    op.execute("ALTER TABLE public.vessel DROP COLUMN category_code")
    op.execute("ALTER TABLE public.vessel_type DROP COLUMN category_code")
    op.execute("DROP TABLE public.vessel_category_i18n")
    op.execute("DROP TABLE public.vessel_category")
