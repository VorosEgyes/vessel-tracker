"""Add the English reference names and fix the accented place names.

**A `02` – DDL-terv §12.4 seedje csak a magyar neveket tartalmazza** ->
**az angol (és a német) oldalon a hajtípusok, a folyószakaszok, az
üzemeltetők és a rakománytípusok neve nincs** -> **a `release-terv` §3.5
„minden hajótípus lefordítva három nyelvre" feltétele nem teljesül**.

**Az angol nevek forrása** (a `02` §5.1 megadja):
- a **8000–8519-es ERI (belvízi) kódok** -> **a CESNI
  `L_dir_syst_auto_ident_en_1.pdf`** (a nemzetközi angol hajótípus-lista);
- az **1–99-es SOLAS kódok** -> **az UN-IMO hajótípus-megfeleltetés**
  (a `ECE/TRANS/SC.3/WP.3/2020/22`).

**A német NEM ebben a migrációban van** -> **a `07` §10 Q szerint a
német fordítás a tartalomcsapat feladata** -> **a maradék dokumentált
hiány** (a `just reference-translation-report` felsorolja).

**A magyar helységnevek accentusa a seedben elveszett** (a
`Dunafoldvar` helyesen `Dunaföldvár`) -> **a nyilvános magyar oldalon
személynevként jött ki** -> **itt javítva**.
"""

from alembic import op

revision = "20261130_0031"
down_revision = "20261130_0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # **A hajtípusok angol nevei** (a `vessel_type_i18n`).
    op.execute("""
        INSERT INTO vessel_type_i18n (vessel_type_code, lang, name, description)
        VALUES
            ('UNKNOWN', 'en', 'unknown type', NULL),
            ('ERI_8000', 'en', 'vessel type unknown (inland)', NULL),
            ('ERI_8010', 'en', 'motor cargo ship', NULL),
            ('ERI_8020', 'en', 'motor tanker', NULL),
            ('ERI_8021', 'en', 'motor tanker, liquid, N-type', NULL),
            ('ERI_8022', 'en', 'motor tanker, liquid, C-type', NULL),
            ('ERI_8023', 'en', 'motor tanker, dry cargo, carried as liquid', NULL),
            ('ERI_8030', 'en', 'container ship', NULL),
            ('ERI_8040', 'en', 'gas tanker', NULL),
            ('ERI_8050', 'en', 'motor cargo ship, towing', NULL),
            ('ERI_8060', 'en', 'motor tanker, towing', NULL),
            ('ERI_8070', 'en', 'motor cargo ship, one or more barges alongside', NULL),
            ('ERI_8080', 'en', 'motor cargo ship with tanker', NULL),
            ('ERI_8090', 'en', 'motor cargo ship pushing one or more cargo ships', NULL),
            ('ERI_8100', 'en', 'motor cargo ship pushing at least one tanker', NULL),
            ('ERI_8110', 'en', 'tug towing cargo ship', NULL),
            ('ERI_8120', 'en', 'tug towing tanker', NULL),
            ('ERI_8130', 'en', 'tug towing cargo ship, connected', NULL),
            ('ERI_8140', 'en', 'tug towing cargo ship/tanker, connected', NULL),
            ('ERI_8150', 'en', 'cargo barge', NULL),
            ('ERI_8160', 'en', 'tank barge', NULL),
            ('ERI_8161', 'en', 'tank barge, liquid, N-type', NULL),
            ('ERI_8162', 'en', 'tank barge, liquid, C-type', NULL),
            ('ERI_8163', 'en', 'tank barge, dry cargo, carried as liquid', NULL),
            ('ERI_8170', 'en', 'cargo barge with containers', NULL),
            ('ERI_8180', 'en', 'gas tank barge', NULL),
            ('ERI_8210', 'en', 'pusher towing one cargo barge', NULL),
            ('ERI_8220', 'en', 'pusher towing two cargo barges', NULL),
            ('ERI_8230', 'en', 'pusher towing three cargo barges', NULL),
            ('ERI_8240', 'en', 'pusher towing four cargo barges', NULL),
            ('ERI_8250', 'en', 'pusher towing five cargo barges', NULL),
            ('ERI_8260', 'en', 'pusher towing six cargo barges', NULL),
            ('ERI_8270', 'en', 'pusher towing seven cargo barges', NULL),
            ('ERI_8280', 'en', 'pusher towing eight cargo barges', NULL),
            ('ERI_8290', 'en', 'pusher towing nine or more barges', NULL),
            ('ERI_8310', 'en', 'pusher towing one tank/gas barge', NULL),
            ('ERI_8320', 'en', 'pusher towing at least two tank/gas barges', NULL),
            ('ERI_8330', 'en', 'pusher towing at least three tank/gas barges', NULL),
            ('ERI_8340', 'en', 'pusher towing at least four tank/gas barges', NULL),
            ('ERI_8350', 'en', 'pusher towing at least five tank/gas barges', NULL),
            ('ERI_8360', 'en', 'pusher towing at least six tank/gas barges', NULL),
            ('ERI_8370', 'en', 'pusher towing at least seven tank/gas barges', NULL),
            ('ERI_8380', 'en', 'pusher towing at least eight tank/gas barges', NULL),
            ('ERI_8390', 'en', 'pusher towing at least nine tank/gas barges', NULL),
            ('ERI_8400', 'en', 'tug towing one barge', NULL),
            ('ERI_8410', 'en', 'tug towing one or more barges', NULL),
            ('ERI_8420', 'en', 'auxiliary tug', NULL),
            ('ERI_8430', 'en', 'pusher towing one barge', NULL),
            ('ERI_8440', 'en', 'passenger ship, ferry, Red Cross ship', NULL),
            ('ERI_8441', 'en', 'ferry', NULL),
            ('ERI_8442', 'en', 'Red Cross ship', NULL),
            ('ERI_8443', 'en', 'cruise ship', NULL),
            ('ERI_8444', 'en', 'passenger ship without accommodation', NULL),
            ('ERI_8445', 'en', 'one-day fast passenger ship', NULL),
            ('ERI_8446', 'en', 'one-day hydrofoil', NULL),
            ('ERI_8447', 'en', 'sailing cruise ship', NULL),
            ('ERI_8448', 'en', 'sailing passenger ship without accommodation', NULL),
            ('ERI_8450', 'en', 'auxiliary ship, police, port service', NULL),
            ('ERI_8451', 'en', 'auxiliary ship', NULL),
            ('ERI_8452', 'en', 'police patrol vessel', NULL),
            ('ERI_8453', 'en', 'port service vessel', NULL),
            ('ERI_8454', 'en', 'navigation control vessel', NULL),
            ('ERI_8460', 'en', 'work ship, maintenance, floating crane, cable ship, buoy ship, hopper', NULL),
            ('ERI_8470', 'en', 'towed object, other', NULL),
            ('ERI_8480', 'en', 'fishing vessel', NULL),
            ('ERI_8490', 'en', 'bunker vessel', NULL),
            ('ERI_8500', 'en', 'barge, tanker, chemical', NULL),
            ('ERI_8510', 'en', 'object, other', NULL),
            ('SOLAS_30', 'en', 'fishing vessel', NULL),
            ('SOLAS_31', 'en', 'towing', NULL),
            ('SOLAS_33', 'en', 'dredging or underwater ops', NULL),
            ('SOLAS_35', 'en', 'military ops', NULL),
            ('SOLAS_36', 'en', 'sailing', NULL),
            ('SOLAS_37', 'en', 'pleasure craft', NULL),
            ('SOLAS_40', 'en', 'high speed craft', NULL),
            ('SOLAS_41', 'en', 'containership', NULL),
            ('SOLAS_42', 'en', 'tanker', NULL),
            ('SOLAS_43', 'en', 'container/ro-ro', NULL),
            ('SOLAS_44', 'en', 'ro-ro (container)', NULL),
            ('SOLAS_45', 'en', 'ro-ro', NULL),
            ('SOLAS_50', 'en', 'pilot vessel', NULL),
            ('SOLAS_51', 'en', 'search and rescue vessel', NULL),
            ('SOLAS_52', 'en', 'tug', NULL),
            ('SOLAS_53', 'en', 'port tender', NULL),
            ('SOLAS_55', 'en', 'law enforcement', NULL),
            ('SOLAS_58', 'en', 'medical transport', NULL),
            ('SOLAS_60', 'en', 'passenger ship', NULL),
            ('SOLAS_70', 'en', 'cargo ship', NULL),
            ('SOLAS_79', 'en', 'cargo ship (no additional information)', NULL),
            ('SOLAS_80', 'en', 'tanker', NULL),
            ('SOLAS_89', 'en', 'tanker (no additional information)', NULL),
            ('SOLAS_90', 'en', 'other type', NULL),
            ('SOLAS_99', 'en', 'other type (no additional information)', NULL)
        ON CONFLICT (vessel_type_code, lang) DO UPDATE
        SET name = EXCLUDED.name
    """)
    # **A folyószakaszok angol nevei** (a helységnevek -> **ugyanaz a
    # név az angol oldalon**, csak a helyes spellingssel).
    op.execute("""
        INSERT INTO river_section_i18n (river_section_id, lang, name, description)
        SELECT r.id, 'en', v.name, NULL
        FROM (VALUES
            ('BAL-01', 'Keszthely'),
            ('BAL-02', 'Siófok'),
            ('BAL-03', 'Balatonfűred'),
            ('BAL-04', 'Tihany'),
            ('BAL-05', 'Szarvas'),
            ('DUNA-02', 'Csepel - Adony'),
            ('DUNA-03', 'Adony - Dunaföldvár'),
            ('DUNA-04', 'Dunaföldvár - Szekszárd'),
            ('DUNA-05', 'Szekszárd - Baja'),
            ('DUNA-06', 'Baja - Mohács')
        ) AS v(code, name)
        JOIN river_section r ON r.code = v.code
        ON CONFLICT (river_section_id, lang) DO UPDATE
        SET name = EXCLUDED.name
    """)
    # **A magyar helységnevek accentusa** (a seedben elveszett).
    op.execute("""
        UPDATE river_section_i18n t SET name = v.name
        FROM (VALUES
            ('BAL-02', 'Siófok'),
            ('BAL-03', 'Balatonfűred'),
            ('DUNA-03', 'Adony - Dunaföldvár'),
            ('DUNA-04', 'Dunaföldvár - Szekszárd'),
            ('DUNA-05', 'Szekszárd - Baja'),
            ('DUNA-06', 'Baja - Mohács')
        ) AS v(code, name)
        JOIN river_section r ON r.code = v.code
        WHERE t.river_section_id = r.id AND t.lang = 'hu'
    """)
    # **Az üzemeltetők angol neve** -> **a magyarországi cégek a
    # magyar nevüket viszik** (a nemzetközi megjelenített név ugyanaz).
    op.execute("""
        INSERT INTO operator_i18n (operator_id, lang, display_name, description)
        SELECT o.id, 'en', v.name, NULL
        FROM (VALUES
            ('Budapesti Hahozasi Zartkoruen', 'BAH'),
            ('Fonyodi Hahozati Zartkoruen', 'Fonyodi Hahozati Zrt.'),
            ('Balatoni Hahozati Zartkoruen', 'Balatoni Hahozati Zrt.'),
            ('Hajozasi Szolgaltatok', 'Hajozasi Szolgaltatok')
        ) AS v(legal_name, name)
        JOIN operator o ON o.legal_name = v.legal_name
        ON CONFLICT (operator_id, lang) DO UPDATE
        SET display_name = EXCLUDED.display_name
    """)
    # **A rakománytípusok angol nevei**.
    op.execute("""
        INSERT INTO cargo_type_i18n (cargo_type_code, lang, name, description)
        VALUES
            ('BULK', 'en', 'dry cargo', NULL),
            ('CONTAINER', 'en', 'container', NULL),
            ('EMPTY', 'en', 'empty', NULL),
            ('LIQUID', 'en', 'liquid', NULL),
            ('MIXED', 'en', 'mixed', NULL),
            ('PASSENGER', 'en', 'passenger', NULL),
            ('RO_RO', 'en', 'ro-ro', NULL)
        ON CONFLICT (cargo_type_code, lang) DO UPDATE
        SET name = EXCLUDED.name
    """)


def downgrade() -> None:
    # **A TÖRLÉS SZŰK** -> **a seedben maradt angol sorok (a
    # `cargo_type_i18n` GENERAL, a `river_section_i18n` DUNA-01, a
    # `basin_i18n` mind a négy, az `operator_i18n` MAHAB, a
    # `waterway_i18n` DUNA és BALATON) NEM törlődnek**.
    op.execute("""
        DELETE FROM cargo_type_i18n WHERE lang = 'en'
          AND cargo_type_code IN ('BULK','CONTAINER','EMPTY','LIQUID','MIXED','PASSENGER','RO_RO')
    """)
    op.execute("""
        DELETE FROM operator_i18n WHERE lang = 'en'
          AND operator_id IN (
              SELECT id FROM operator WHERE legal_name IN (
                  'Budapesti Hahozasi Zartkoruen',
                  'Fonyodi Hahozati Zartkoruen',
                  'Balatoni Hahozati Zartkoruen',
                  'Hajozasi Szolgaltatok'
              )
          )
    """)
    op.execute("""
        DELETE FROM river_section_i18n WHERE lang = 'en'
          AND river_section_id IN (
              SELECT id FROM river_section WHERE code IN (
                  'BAL-01','BAL-02','BAL-03','BAL-04','BAL-05',
                  'DUNA-02','DUNA-03','DUNA-04','DUNA-05','DUNA-06'
              )
          )
    """)
    op.execute("DELETE FROM vessel_type_i18n WHERE lang = 'en'")
    # **A magyar helységnevek visszaallasa** (a seedben elveszett accentus).
    op.execute("""
        UPDATE river_section_i18n t SET name = v.name
        FROM (VALUES
            ('BAL-02', 'Siofok'),
            ('BAL-03', 'Balatonfured'),
            ('DUNA-03', 'Adony - Dunafoldvar'),
            ('DUNA-04', 'Dunafoldvar - Szekszard'),
            ('DUNA-05', 'Szekszard - Baja'),
            ('DUNA-06', 'Baja - Mohacs')
        ) AS v(code, name)
        JOIN river_section r ON r.code = v.code
        WHERE t.river_section_id = r.id AND t.lang = 'hu'
    """)
