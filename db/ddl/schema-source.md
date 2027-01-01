# A séma's gépi forrása

**Ez a fájl a séma kanonikus, gépi forrása.** A `db/ddl/schema-v1.1.sql`
ebből generálódik (`db/tools/gen_ddl.py`); a DDL-validátor, a hajótípus-CASE
generátor és a mérési betöltő a referenciaadat-seedet is innen olvassa.

**A séma a teljes adatbázis-sémát tartalmazza** — a Balaton- és a
folyószakasz-táblákkal együtt. Ezek kivétele a termékhatókörből
adatbázis-migráció nélkül nem lehetséges; a hatókör szabályai:
[funkcio-leiras.md](../../docs/funkcio-leiras.md).

**Ha módosítod:** a SQL blokkokat szerkeszd, majd futtasd a `just ddl-generate`
parancsot (a `db/ddl/schema-v1.1.sql` frissül), és ellenőrizd a `just ddl-diff`
kapuval.

A blokkok sorrendje és szövege változatlanul a korábbi DDL-tervből származik.

```sql
CREATE TABLE language (
    code        char(2) PRIMARY KEY,          -- 'hu', 'de', 'en'
    name_native text NOT NULL,
    name_en     text NOT NULL,
    is_rtl      boolean NOT NULL DEFAULT false
);
```

```sql
-- A forrás-nyilvántartás: a legkorábbi tabla, mert
-- sok mas tabla source_id-je erre mutat (FK-ordering)
CREATE TABLE data_source (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code           text NOT NULL UNIQUE,       -- 'own-ais-budapest', 'spi'
    name           text NOT NULL,
    provider       text,
    license_type   text NOT NULL DEFAULT 'unknown'
                   CHECK (license_type IN
                     ('public','own','contractual','unknown')),
    license_ref    text,                       -- a szerződés vagy a licenc hivatkozása
    coverage_desc  text,
    quality_tier   text NOT NULL DEFAULT 'c'
                   CHECK (quality_tier IN ('a','b','c')),
    is_primary     boolean NOT NULL DEFAULT false,
    active         boolean NOT NULL DEFAULT true
);

-- A nyelvfüggetlen tartalmi kulcs (pl. 'map.legend.locks').
-- **A `name_key` FK-k miatt ez a tabla KORAN jön** — a `basin`,
-- a `notice_type`, az `event_type` és az `article_category` erre
-- mutat (M-3).
CREATE TABLE content_key (
    key             text PRIMARY KEY,
    domain          text NOT NULL,         -- 'ui' | 'vessel' | 'port' | 'article'
    description     text,
    source_lang     char(2) NOT NULL REFERENCES language(code),
    is_placeholder  boolean NOT NULL DEFAULT false
);
CREATE INDEX content_key_domain_idx ON content_key (domain);
```

```sql
CREATE TABLE app_user (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         text UNIQUE,
    display_name  text,
    locale        char(2) NOT NULL DEFAULT 'hu' REFERENCES language(code),
    unit_system   text NOT NULL DEFAULT 'metric'
                  CHECK (unit_system IN ('metric','imperial','nautical')),
    -- A 'system' provider a **hatterben futo szolgaltatasfiók**
    -- (a dedikalt 'system' aktor az audit-hoz, a cron jobok) —
    -- ezeknek nincs jelszavuk, ezert a `password_hash` CHECK
    -- nem vonatkozik ra (P1-14).
    auth_provider text NOT NULL DEFAULT 'local'
                  CHECK (auth_provider IN ('local','oidc','system')),
    auth_subject  text,
    -- **V-N-7: a `role` oszlopot a szerkeszto NEM valtozthatja** —
    -- kulonben magat adminna emelhetne. A DB-szintu vedelem: a
    -- trigger a `role` oszlop változásat csak a `admin` szerep
    -- számára engedi.
    role          text NOT NULL DEFAULT 'editor'
                  CHECK (role IN ('editor','admin')),
    password_hash text,               -- Argon2id; a 'local' providerhez
    password_change_required boolean NOT NULL DEFAULT false,
    auth_revision bigint NOT NULL DEFAULT 0 CHECK (auth_revision >= 0),
    session_token_hash text UNIQUE,   -- a session cookie SHA-256-ja
    session_expires_at timestamptz,
    status        text NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active','disabled')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz,
    last_login_at timestamptz,
    UNIQUE (auth_provider, auth_subject),
    -- A 'local' providerhez a jelszó-hash KOTELEZO (P1-14): kulonben
    -- egy hash nelkuli 'local' felhasznalo be lehet jelentkezni?
    -- nem — de a belepites utan nem tud jelszot valtani, es a
    -- hiba a belepiteskor nem derul ki.
    CHECK (auth_provider <> 'local' OR password_hash IS NOT NULL)
);
```

```sql
CREATE TABLE login_attempt_limit (
    scope text NOT NULL CHECK (scope IN ('ip', 'account', 'password_change')),
    key_hash text NOT NULL CHECK (key_hash ~ '^[0-9a-f]{64}$'),
    attempts integer NOT NULL CHECK (attempts > 0),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (scope, key_hash)
);
CREATE INDEX login_attempt_limit_expiry_idx ON login_attempt_limit (expires_at);
REVOKE ALL ON login_attempt_limit FROM PUBLIC;
```

```sql
CREATE TABLE feedback_attempt_limit (
    key_hash text PRIMARY KEY CHECK (key_hash ~ '^[0-9a-f]{64}$'),
    attempts timestamptz[] NOT NULL
        CHECK (cardinality(attempts) BETWEEN 1 AND 5
               AND array_position(attempts, NULL) IS NULL),
    expires_at timestamptz NOT NULL
);
CREATE INDEX feedback_attempt_limit_expiry_idx ON feedback_attempt_limit (expires_at);
REVOKE ALL ON feedback_attempt_limit FROM PUBLIC;
```

```sql
CREATE TABLE country (
    code       char(2) PRIMARY KEY,          -- ISO 3166-1 alpha-2
    name_local text NOT NULL,
    eu_member  boolean NOT NULL DEFAULT false
);

CREATE TABLE waterway (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code         text NOT NULL UNIQUE,        -- 'Duna', 'Sava', 'RMD'
    waterway_type text NOT NULL
                 CHECK (waterway_type IN ('main','tributary','canal','lake')),
    length_km    numeric(8,2),
    is_active    boolean NOT NULL DEFAULT true
);

CREATE TABLE waterway_i18n (
    waterway_id bigint NOT NULL REFERENCES waterway(id) ON DELETE CASCADE,
    lang        char(2) NOT NULL REFERENCES language(code),
    name        text NOT NULL,
    description text,
    PRIMARY KEY (waterway_id, lang)
);

-- A folyószakasz: km-tartomány + kockázati szint
CREATE TABLE river_section (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    waterway_id  bigint NOT NULL REFERENCES waterway(id),
    code         text NOT NULL UNIQUE,
    km_from      numeric(8,3) NOT NULL,        -- a Duna km-skálája: Sulina = 0
    km_to        numeric(8,3) NOT NULL,
    country_code char(2) NOT NULL REFERENCES country(code),
    risk_level   text NOT NULL DEFAULT 'low'
                  CHECK (risk_level IN ('low','medium','high')),
    max_draft_m  numeric(4,2),
    fairway_code text,                          -- 2019/1744/EU fairway section code
    CHECK (km_to > km_from)
);

CREATE INDEX river_section_waterway_km_idx
    ON river_section (waterway_id, km_from, km_to);
CREATE INDEX river_section_country_idx ON river_section (country_code);

-- A folyoszakasz neve fordul (C-3): a F-DET-06 szoveges helye
-- ("Szob-Budapest szakasz") innen jon.
CREATE TABLE river_section_i18n (
    river_section_id bigint NOT NULL REFERENCES river_section(id) ON DELETE CASCADE,
    lang            char(2) NOT NULL REFERENCES language(code),
    name            text NOT NULL,
    description     text,
    PRIMARY KEY (river_section_id, lang)
);
```

```sql
CREATE TABLE waterway_corridor (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    waterway_id bigint NOT NULL REFERENCES waterway(id) ON DELETE CASCADE,
    code        text NOT NULL UNIQUE,
    geom        geometry(MultiPolygon,4326) NOT NULL,   -- a folyó korridorja
    buffer_m    numeric(6,1) NOT NULL DEFAULT 500,       -- a középvonalból számított szélesség
    source_id   bigint REFERENCES data_source(id),
    is_active   boolean NOT NULL DEFAULT true
);
CREATE INDEX waterway_corridor_geom_gix ON waterway_corridor USING GIST (geom);
```

```sql
CREATE TABLE gauge (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code         text NOT NULL UNIQUE,
    waterway_id  bigint NOT NULL REFERENCES waterway(id),
    river_km     numeric(8,3) NOT NULL,
    country_code char(2) NOT NULL REFERENCES country(code),
    -- A nulla-pont: MINDIG meg kell adni (H-8), mert a szint
    -- enelkul nem ertelmezheto (abszolut vagy a nullapont felett).
    datum_type   text NOT NULL DEFAULT 'zero_datum'
                 CHECK (datum_type IN ('zero_datum','actl','normal')),
    datum        text NOT NULL,                  -- a nulla-pont leirasa
    datum_value_cm numeric(8,2),                -- a nullapont erteke cm-ben
    geom         geometry(Point,4326)
);
CREATE INDEX gauge_geom_gix ON gauge USING GIST (geom);

-- A merestallomas neve a fordithato *-i18n tablaban van (C-3):
-- a `code` a kod, a nev fordul.
CREATE TABLE gauge_i18n (
    gauge_id    bigint NOT NULL REFERENCES gauge(id) ON DELETE CASCADE,
    lang        char(2) NOT NULL REFERENCES language(code),
    name        text NOT NULL,
    description text,
    PRIMARY KEY (gauge_id, lang)
);
```

```sql
CREATE TABLE port (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code         text NOT NULL UNIQUE,          -- 'PT-0147'
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    unlocode     char(5) UNIQUE,                -- UN/LOCODE, nullable
    port_type    text NOT NULL
                 CHECK (port_type IN
                   ('public_port','terminal','lock','anchorage',
                    'shipyard','fuel','bunkering','marina')),
    waterway_id  bigint NOT NULL REFERENCES waterway(id),
    country_code char(2) NOT NULL REFERENCES country(code),
    river_km     numeric(8,3),
    geom         geometry(Point,4326),
    is_active    boolean NOT NULL DEFAULT true,
    CHECK (unlocode IS NULL OR unlocode ~ '^[A-Z]{2}[A-Z0-9]{3}$')
);
CREATE INDEX port_geom_gix ON port USING GIST (geom);
CREATE INDEX port_waterway_km_idx ON port (waterway_id, river_km);
CREATE INDEX port_type_idx ON port (port_type) WHERE is_active;

CREATE TABLE port_i18n (
    port_id    bigint NOT NULL REFERENCES port(id) ON DELETE CASCADE,
    lang       char(2) NOT NULL REFERENCES language(code),
    name       text NOT NULL,
    address    text,
    description text,
    PRIMARY KEY (port_id, lang)
);
-- A F-CAT-09 a kikötőnév keresését is kéri (a UN/LOCODE mellett)
CREATE INDEX port_i18n_name_trgm ON port_i18n
    USING GIN (lower(name) gin_trgm_ops);

CREATE TABLE operator (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    legal_name   text NOT NULL,
    country_code char(2) NOT NULL REFERENCES country(code),
    website      text,
    founded      smallint
);
CREATE INDEX operator_legal_name_trgm ON operator
    USING GIN (lower(legal_name) gin_trgm_ops);

CREATE TABLE operator_i18n (
    operator_id bigint NOT NULL REFERENCES operator(id) ON DELETE CASCADE,
    lang        char(2) NOT NULL REFERENCES language(code),
    display_name text,
    description text,
    PRIMARY KEY (operator_id, lang)
);

CREATE TABLE berth (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    port_id       bigint NOT NULL REFERENCES port(id) ON DELETE CASCADE,
    code          text NOT NULL,
    length_m      numeric(6,2),
    depth_m       numeric(5,2),
    max_draft_m   numeric(4,2),
    unload_rate_t_h numeric(8,2),
    UNIQUE (port_id, code)
);

CREATE TABLE terminal (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    port_id             bigint NOT NULL REFERENCES port(id) ON DELETE CASCADE,
    operator_id         bigint REFERENCES operator(id),
    annual_capacity_t   numeric(12,2),
    storage_capacity_t  numeric(12,2),
    rail_access         boolean NOT NULL DEFAULT false,
    gear_types          text[]
);
CREATE INDEX terminal_port_idx ON terminal (port_id);

CREATE TABLE lock (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    port_id            bigint NOT NULL REFERENCES port(id) ON DELETE CASCADE,
    code               text NOT NULL UNIQUE,
    chamber_count      smallint,
    chamber_length_m   numeric(6,2),
    chamber_width_m    numeric(6,2),
    max_draft_m        numeric(4,2),
    operator_id        bigint REFERENCES operator(id),
    avg_transit_min    smallint,
    river_km           numeric(8,3),
    geom               geometry(Point,4326)
);
CREATE INDEX lock_geom_gix ON lock USING GIST (geom);
CREATE INDEX lock_port_idx ON lock (port_id);

-- A zsilip neve fordul (C-3): a Gabcikovo, Zezelj, Iron Gate
-- a katalogus "legyogu valaszai".
CREATE TABLE lock_i18n (
    lock_id     bigint NOT NULL REFERENCES lock(id) ON DELETE CASCADE,
    lang        char(2) NOT NULL REFERENCES language(code),
    name        text NOT NULL,
    description text,
    PRIMARY KEY (lock_id, lang)
);
```

```sql
-- A megjelenítési hajókategória (a gyűjtőkategória) a részletes
-- AIS/ERI/SOLAS hajótípusok fölött. **A megjelenítés ezt mutatja**,
-- a pontos hajótípus-kód a műszaki adatokban marad.
CREATE TABLE vessel_category (
    code       text PRIMARY KEY,
    sort_order smallint NOT NULL DEFAULT 0
);

CREATE TABLE vessel_category_i18n (
    category_code text NOT NULL REFERENCES vessel_category(code) ON DELETE CASCADE,
    lang          char(2) NOT NULL REFERENCES language(code),
    name          text NOT NULL,
    description   text,
    PRIMARY KEY (category_code, lang)
);

-- A hajótípus: a README szerint a 'code' a PK (nem az 'id')
CREATE TABLE vessel_type (
    code              text PRIMARY KEY,      -- 'INLAND_CARGO_TANKER'
    un_code_28        text,                  -- UN/CEFACT kód
    ais_type_code     smallint,              -- az AIS típuskód
    cargo_category    text,
    is_self_propelled boolean NOT NULL DEFAULT true,
    operating_area    text NOT NULL DEFAULT 'duna'
                      CHECK (operating_area IN ('duna','balaton')),
    category_code     text NOT NULL REFERENCES vessel_category(code)
);

CREATE TABLE vessel_type_i18n (
    vessel_type_code text NOT NULL REFERENCES vessel_type(code) ON DELETE CASCADE,
    lang             char(2) NOT NULL REFERENCES language(code),
    name             text NOT NULL,
    description      text,
    PRIMARY KEY (vessel_type_code, lang)
);


--
-- A `ais_type_code` a **nemzetközi AIS típuskód** (a SOLAS 1–99 és a
-- belvízi UNECE-ERI 8000–8519). A mérés (2026-11-22, a bud01 vevő)
-- **15-féle** kódot mutatott:
--
--   8444 (15 hajó)  8443 (14)  8440 (11)  8000 (8)  60 (8)  69 (7)
--   80 (3)  8450 (3)  0 (1)  90 (1)  51 (2)  8430 (1)  8460 (1)
--   8220 (1)  + 2 null
--
-- **A 8xxx-as sorozat a belvízi (ERI) kódrendszer** — a UNECE
-- SC.3/WP.3 egyezmény és a CESNI ITU-R M.1371 kiegészítése; az
-- 1–99-es a SOLAS (nemzetközi) kódok.
--
-- A `code` a belső kulcs (a `vessel.vessel_type_code` FK-ja mutat
-- erre); az `ais_type_code` az AIS-ből érkező nyers szám.
--
-- A hajótípus-nevek a `vessel_type_i18n` táblába mennek (magyar, angol,
-- német — a seed a migrációk végállapotát tartalmazza; lásd lejjebb).
--
-- FORRÁS: ECE/TRANS/SC.3/WP.3/2020/22 (az UN–IMO hajótípus-
-- megfeleltetés) + a CESNI L_dir_syst_auto_ident_en_1.pdf.



-- Az útvonalak (R1 a 01-es terv §8.1 szerint)
CREATE TABLE route (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code                text NOT NULL UNIQUE,          -- 'RTM-BUD'
    origin_port_id      bigint NOT NULL REFERENCES port(id),
    dest_port_id        bigint NOT NULL REFERENCES port(id),
    distance_km         numeric(8,2),
    typical_duration_h  numeric(6,2),
    -- A rakomanytípusok a `cargo_type.code` ertekei (P1-17: a szabad
    -- szoveges tomb helyett ellenorizott lista).
    --
    -- **A CHECK constraint NEM hasznalhat subquery-t** (a PostgreSQL
    -- ezt nem engedi) -> a validalast a `validate_route_cargo_types`
    -- trigger vegezi (a trigger resze §8.1c).
    cargo_types         text[]
);
CREATE INDEX route_origin_idx ON route (origin_port_id);
CREATE INDEX route_dest_idx ON route (dest_port_id);

CREATE TABLE route_stop (
    route_id         bigint NOT NULL REFERENCES route(id) ON DELETE CASCADE,
    seq              smallint NOT NULL,
    port_id          bigint NOT NULL REFERENCES port(id),
    typical_offset_h numeric(6,2),
    PRIMARY KEY (route_id, seq)
);

CREATE TABLE route_i18n (
    route_id    bigint NOT NULL REFERENCES route(id) ON DELETE CASCADE,
    lang        char(2) NOT NULL REFERENCES language(code),
    name        text NOT NULL,
    description text,
    PRIMARY KEY (route_id, lang)
);

-- A rakománytípus (a README szerint a 'code' a PK)
CREATE TABLE cargo_type (
    code          text PRIMARY KEY,
    nst_code      text,
    adn_code      text,
    imdg_code     text,
    is_bulk       boolean NOT NULL DEFAULT false,
    is_container  boolean NOT NULL DEFAULT false
);

CREATE TABLE cargo_type_i18n (
    cargo_type_code text NOT NULL REFERENCES cargo_type(code) ON DELETE CASCADE,
    lang            char(2) NOT NULL REFERENCES language(code),
    name            text NOT NULL,
    description     text,
    PRIMARY KEY (cargo_type_code, lang)
);

CREATE TABLE basin (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    waterway_id  bigint NOT NULL REFERENCES waterway(id) ON DELETE CASCADE,
    code         text NOT NULL UNIQUE,          -- 'nyugati', 'kozepso', 'keleti'
    name_key     text NOT NULL REFERENCES content_key(key),  -- i18n kulcs
    geo_extent   geometry(Polygon,4326),
    UNIQUE (waterway_id, code)
);

CREATE TABLE basin_i18n (
    basin_id bigint NOT NULL REFERENCES basin(id) ON DELETE CASCADE,
    lang     char(2) NOT NULL REFERENCES language(code),
    name     text NOT NULL,
    PRIMARY KEY (basin_id, lang)
);

CREATE TABLE marina (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    port_id               bigint NOT NULL REFERENCES port(id) ON DELETE CASCADE,
    operator_id           bigint REFERENCES operator(id),
    anchoring_allowed     boolean NOT NULL DEFAULT false,
    protected_shore       boolean NOT NULL DEFAULT false,
    berth_count           smallint,
    notice_ref            bigint,               -- a kikötőrend hivatkozása
    UNIQUE (port_id)
);
-- A `notice_ref` FK-ja a `notice` táblához — a `notice` a
-- `0009_content_tables.sql`-ban jon, ezert a constraint is ott
-- all (a `ALTER TABLE ... ADD CONSTRAINT` a `0009` vegein).
```

```sql
CREATE TABLE vessel (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- Az MMSI a kulcs (AIS-ből mindig jön), az ENI enrichment
    -- Az azonositok NULL-elhetoek (a Balatoni hajoknak nincs ENI),
    -- ezert NEM `UNIQUE` constraint, hanem partial unique index
    -- (lásd §5.2) — a `UNIQUE` a NULL-okon nem mukodne.
    mmsi                    integer,
    eni                     char(8),
    imo                     char(7),
    callsign                text,
    -- A URL-bari azonosito (F-CAT-07: /{lang}/hajos/{slug}).
    -- A nevbol generalodik, nem tobbpeletes unikalitassal: a
    -- "TESZTHAJO" es a "TESZTHÁJÓ" ugyanaz a hajo, ezert a slug
    -- a nev normalizalt (ascii, kis-nagybetu-ekeze-elhagyo) alakja.
    slug                    text NOT NULL UNIQUE,
    -- A rendezesi nevet denormalizalva (H-4): a hajonev NEM fordul
    -- (a 01-es terv §5.8.4), ezért a latin hivatalos nevet itt is
    -- taroljuk, hogy a kataloguslista ne JOIN-oljon a vessel_i18n-re.
    sort_name               text NOT NULL DEFAULT '',
    vessel_type_code        text NOT NULL REFERENCES vessel_type(code),
    -- **A szerkesztői hajófajta** -> **ha ki van töltve, ez a
    -- megjelenítési kategória** -> **NULL = a típusból számított
    -- gyűjtőkategória**.
    category_code           text REFERENCES vessel_category(code),
    operating_area          text NOT NULL DEFAULT 'duna'
                            CHECK (operating_area IN ('duna','balaton')),
    flag_country_code       char(2) REFERENCES country(code), -- NULL = nem ismert
    operator_id             bigint REFERENCES operator(id),
    home_port_id            bigint REFERENCES port(id),
    build_year              smallint,
    length_m                numeric(6,2),
    beam_m                  numeric(5,2),
    draught_max_m           numeric(4,2),
    draught_reference       text,        -- mire vonatkozik a merülés
                            -- 'RNW' (a Duna szabályos alacsony vízállása),
                            -- 'lake_operator' (a Balaton: az üzemeltető adata),
                            -- 'unknown' (a forras nem ad meg referenciat)
    power_kw                integer,
    -- **A MOTOR LEIRASA** (a pl. "2x1544 LE") -> **a szabad szoveges
    -- forma** -> **a szamitos `power_kw` MELLETT** (a szam a szuresre
    -- es az osszehasonlitasra, a szoveg a megjelenitesre) -> **a UI a
    -- szoveget mutatja, ha van, egyebkent a kW-ot**.
    engine_description      text,
    status                  text NOT NULL DEFAULT 'active'
                            CHECK (status IN
                              ('active','excluded','inactive','scrapped')),
    -- A bizonyossági badge (F-DET-14, F-CAT-14). **A F-NF-12
    -- "jogi: minden adathoz a forrás" miatt ez NEM szabadon
    -- beirható ertek legyen** (H-10) — a `vessel_verification`
    -- nezet SZAMOLJA ki a `vessel_identifier` es a
    -- `vessel_data_origin` alapjan. A DB-szintu CHECK a gyakorlatban
    -- nem tamogathato (cross-table), ezert a nezeten keresztul
    -- ellenorizhető (a CI egy minta-adat ellenoriz).
    verification_level      text NOT NULL DEFAULT 'name_only'
                            CHECK (verification_level IN
                              ('ais_identified','ais_partial',
                               'operator_claimed','name_only',
                               'unverified')),
    passenger_capacity      integer,
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    -- **Az utolso AIS-vetel idopontja** (a `0033` migracio adja hozza)
    -- -> **a poziciotol fuggetlenul** (a hajo akkor is "friss", ha
    -- nincs uj pozicioja) -> **NULL = nem ismert**.
    last_ais_received_at    timestamptz,
    CHECK (draught_reference IS NULL OR draught_reference IN
           ('RNW','lake_operator','unknown'))
);
```

```sql
CREATE UNIQUE INDEX vessel_mmsi_uniq ON vessel (mmsi) WHERE mmsi IS NOT NULL;
CREATE UNIQUE INDEX vessel_eni_uniq  ON vessel (eni)  WHERE eni  IS NOT NULL;
CREATE UNIQUE INDEX vessel_imo_uniq  ON vessel (imo)  WHERE imo  IS NOT NULL;

-- **A `vessel_eni_uniq` INDEX MEGYARAD** (a `0037` migracio utan) ->
-- **a `vessel.eni` oszlop is MARAD** (a static import es a minosegi
-- riport olvassa) -> **az ENI egyedi a lapos oszlopon is** ->
-- **a `vessel_identifier_active_uniq` index a tablan beluli
-- egyedisget orizi**.

-- **A katalóguslista indexei** (H-4: a F-CAT-02 rendezhető lista,
-- a F-CAT-08 szűrők, a F-CAT-14 a bizonyossági szint). A tipikus
-- R1-es lekérdezés:
--   WHERE operating_area='duna' AND status='active'
--   ORDER BY <név> LIMIT 50 OFFSET n
CREATE INDEX vessel_area_status_verification_idx
    ON vessel (operating_area, status, verification_level);
CREATE INDEX vessel_area_operator_idx
    ON vessel (operating_area, operator_id);
CREATE INDEX vessel_area_type_idx
    ON vessel (operating_area, vessel_type_code);

-- **A rendezés indexe** (a `preshaz` reviewer H-4 findingje után):
-- a F-CAT-02 szerint az alapertelmezett rendezes a hajonev szerinti
-- abc — a `vessel.sort_name` oszlopon (a hajonev NEM fordul, ezert
-- denormalizalva). **Ennelkul a rendezes filesort**, minden lapozott
-- keresre.
CREATE INDEX vessel_area_sort_name_idx
    ON vessel (operating_area, sort_name);
-- **A KERESO TRIGRAM-INDEXE** (a 02 v1.11 — a F-SRCH-03):
-- **a `sort_name` a triggerben `lower(unaccent(name))`** (a
-- `sync_vessel_sort_name`) -> **a hajonev NORMALIZALT, ekezet- es
-- kis-nagybetu-fuggetlen alakja** -> **a kereso erre epul** ->
-- **a trigram index a szubstring-keresesre** (a `%q%` alak).
--
-- **MIERT NEM A `vessel_i18n.name`?** -> **az `unaccent` NEM
-- IMMUTABLE** (a 2026-11-25-i javitas) -> **a `lower(unaccent(name))`
-- nem lehet index-kifejezes** -> **a `sort_name` oszlop a megoldas**
-- (a triggerben kell az `unaccent`, ott NEM kell IMMUTABLE-nak lennie).
CREATE INDEX vessel_sort_name_trgm ON vessel
    USING GIN (sort_name gin_trgm_ops);

-- A mas rendezesek (a `sort=length|updated_at|operator|type`) —
-- a F-CAT-02 szerint a hajonev az alapertelmezett, ezek S-os
-- prioritásuak.
CREATE INDEX vessel_area_length_idx
    ON vessel (operating_area, length_m) WHERE length_m IS NOT NULL;
CREATE INDEX vessel_area_updated_idx
    ON vessel (operating_area, updated_at DESC);
```

```sql
CREATE TABLE vessel_i18n (
    vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    lang        char(2) NOT NULL REFERENCES language(code),
    name        text NOT NULL,      -- a hivatalos latin név (nem fordul, §5.8.4)
    description text,               -- ez fordul
    PRIMARY KEY (vessel_id, lang)
);
-- **H-6: a F-SRCH-03 szerint a kereses ekezet- es kis-nagybetu-
-- fuggetlen.** A pg_trgm trigram operatorok alaperttelmezetten
-- ERZEKET-ERZEKENYEK, ezért a `unaccent` + `lower()` kifejezes-index
-- kell — es a LEKERDEZES oldalan is ugyanez a kifejezes (külonben az
-- index nem hasznalodik). A 03-as API-terv ezt orokli.
CREATE INDEX vessel_i18n_name_trgm ON vessel_i18n
    USING GIN (lower(name) gin_trgm_ops);

-- **A rendezés** (H-4): a katalóguslista a névre rendez (a F-CAT-02
-- alapértelmezés: hajónév szerinti ábécé). A `vessel_i18n` PK-ja
-- `(vessel_id, lang)` — ez NEM szolgálja a rendezést, kell egy
-- `(lang, name, vessel_id)` index.
CREATE INDEX vessel_i18n_lang_name_idx
    ON vessel_i18n (lang, name, vessel_id);

CREATE TABLE vessel_alias (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id  bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    name       text NOT NULL,
    name_type  text NOT NULL CHECK (name_type IN ('former','official','shipyard')),
    valid_from date,
    valid_to   date
);
CREATE INDEX vessel_alias_name_trgm ON vessel_alias
    USING GIN (lower(name) gin_trgm_ops);
CREATE INDEX vessel_alias_vessel_idx ON vessel_alias (vessel_id);

-- A területenként eltérő azonosítók (README 2.10 b)
CREATE TABLE vessel_identifier (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id    bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    identifier_type text NOT NULL
                 CHECK (identifier_type IN
                   ('eni','imo','mmsi','callsign','national_reg_no','internal_code')),
    value        text NOT NULL,
    -- **A KITOLTO ERTEK TILOS** (a 04 §4.4a — a MarineTraffic
    -- support-dokumentacioja a CESNI Inland AIS iranyelv alapjan):
    -- a kényelmes hajoknál az ENI helyett `00000000` jon. Ha ez
    -- bekerülne, (a) a keresö 8 nullas ENI-t talalna, (b) a
    -- `vessel_identifier_active_uniq` unikus indexen minden ilyen
    -- hajo ütközne -> **a minta import elbukna**.
    -- A parser a kitolto erteket `NULL`-ra csereli (nem hajthatja be).
    CONSTRAINT vessel_identifier_value_check
        CHECK (value <> '00000000'),
    is_primary   boolean NOT NULL DEFAULT false,
    origin       text NOT NULL
                 CHECK (origin IN ('ais','official','operator_claimed','editorial')),
    valid_from   date,
    valid_to     date,
    source_id    bigint REFERENCES data_source(id)
);
CREATE INDEX vessel_identifier_vessel_idx ON vessel_identifier (vessel_id);
CREATE INDEX vessel_identifier_value_trgm ON vessel_identifier
    USING GIN (lower(value) gin_trgm_ops);

-- **M-4: az egyediség IDŐBELI.** A `UNIQUE (identifier_type, value)`
-- a TORTENETI sorokat is betiltana — egy elront ENI javitasa lehetetlen
-- lenne (a regi sor lezarasa utan sem lehetne ugyanaz az ertek).
-- Az egyediseg csak az AKTIV (valid_to IS NULL) ertekekre vonatkozik.
CREATE UNIQUE INDEX vessel_identifier_active_uniq
    ON vessel_identifier (identifier_type, value) WHERE valid_to IS NULL;

-- "Egy tipusra egy aktiv ertek" (a README 3.3/B)
CREATE UNIQUE INDEX vessel_identifier_primary_uniq
    ON vessel_identifier (vessel_id, identifier_type)
    WHERE is_primary AND valid_to IS NULL;

-- Mezőnkénti eredet (F-DET-15, R1 DoD)
CREATE TABLE vessel_data_origin (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id      bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    field_name     text NOT NULL,      -- 'length_m', 'operator_id', …
    origin         text NOT NULL
                   CHECK (origin IN ('ais','operator_claimed','official','editorial')),
    value_snapshot text,
    source_id      bigint REFERENCES data_source(id),
    observed_at    timestamptz NOT NULL DEFAULT now(),
    confidence     numeric(3,2) CHECK (confidence BETWEEN 0 AND 1),
    is_current     boolean NOT NULL DEFAULT true
);
CREATE INDEX vessel_data_origin_vessel_field_idx
    ON vessel_data_origin (vessel_id, field_name, observed_at DESC);

-- **A konfliktus TÁROLHATÓ** (a README 3.3/B: "Egy mezőnek több
-- eredete lehet (AIS + üzemeltetői állítás); a konfliktus a felületen
-- látható"). Az egyediség a FORRÁSRA vonatkozik, nem az értékre:
-- egy mezőnél egy forrás csak egyszer lehet aktív.
CREATE UNIQUE INDEX vessel_data_origin_active_uniq
    ON vessel_data_origin (vessel_id, field_name, origin)
    WHERE is_current;

-- Az "aktuális érték" nézete: a legfrissebb, legbizalmasabb eredet.
CREATE VIEW vessel_data_origin_current AS
SELECT DISTINCT ON (vessel_id, field_name)
       vessel_id, field_name, origin, value_snapshot,
       source_id, observed_at, confidence
FROM vessel_data_origin
WHERE is_current
ORDER BY vessel_id, field_name, confidence DESC NULLS LAST, observed_at DESC;

-- A KONFLIKTUS FELOLDÁSA (a "mindkettő" döntés, a F-ADM-09) -> a
-- mező a feloldás után nem látszik a konfliktuslistában, amíg újabb
-- (a `resolved_at` utáni) aktív eredet nem keletkezik.
CREATE TABLE vessel_conflict_resolution (
    vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    field_name  text NOT NULL,
    decision    text NOT NULL
                CHECK (decision IN ('ais','operator_claimed','official','editorial','both')),
    resolved_by bigint REFERENCES app_user(id) ON DELETE SET NULL,
    resolved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (vessel_id, field_name)
);

-- A KONFLIKTUS nézete: azok a mezők, ahol egynél több forrás van
CREATE VIEW vessel_data_origin_conflicts AS
SELECT conflict.vessel_id, conflict.field_name,
       conflict.origin_count, conflict.origins
FROM (
    SELECT vessel_id, field_name, count(*) AS origin_count,
           array_agg(DISTINCT origin) AS origins,
           max(observed_at) AS last_observed_at
    FROM vessel_data_origin
    WHERE is_current
    GROUP BY vessel_id, field_name
    HAVING count(*) > 1
) AS conflict
WHERE NOT EXISTS (
    SELECT 1 FROM vessel_conflict_resolution resolution
    WHERE resolution.vessel_id = conflict.vessel_id
      AND resolution.field_name = conflict.field_name
      AND resolution.resolved_at >= conflict.last_observed_at
);

-- A **tulajdonosvaltasok** (H-7: a F-DET-05 "hajotortenet blokk"
-- a tulajdonosvaltasokat is keri, datumtartomannyal).
-- A `vessel.operator_id` az AKTUALIS ertek (gyors olvasas),
-- ez a tabla a PREDMENET.
CREATE TABLE vessel_ownership (
    vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    operator_id bigint NOT NULL REFERENCES operator(id),
    valid_from  date NOT NULL,
    valid_to    date,
    source_id   bigint REFERENCES data_source(id),
    PRIMARY KEY (vessel_id, valid_from),
    CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
CREATE INDEX vessel_ownership_operator_idx ON vessel_ownership (operator_id);

CREATE TABLE vessel_cert (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    cert_type   text NOT NULL,
    authority   text,
    issued_at   date,
    expires_at  date,
    document_ref text
);
CREATE INDEX vessel_cert_vessel_idx ON vessel_cert (vessel_id);
CREATE INDEX vessel_cert_expiry_idx ON vessel_cert (expires_at)
    WHERE expires_at IS NOT NULL;

-- A Balatoni szezon (R1-ben a Balaton-katalógushoz kell)
CREATE TABLE vessel_service_period (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id      bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    season_start   date,
    season_end     date,
    service_status text NOT NULL DEFAULT 'year_round'
                   CHECK (service_status IN ('seasonal','year_round','suspended')),
    source_id      bigint REFERENCES data_source(id)
);
CREATE INDEX vessel_service_period_vessel_idx ON vessel_service_period (vessel_id);
```

```sql
-- A **szerkesztoi fenykep** (a `0034` migracio, a `0039` bovites) ->
-- **hajonkent legfeljebb harom kep** (a `position` 1-3, a
-- `(vessel_id, position)` egyedi) -> **az 1-es pozicio a FO KEP** (a
-- hero) -> **a 2-es es a 3-as a galeria** -> **a sajat `id` a
-- primary key** (a `vessel_id` csak az osszekoteles) -> **a hajo
-- torlesekor a kepek is torlodnek** (a `ON DELETE CASCADE`).
CREATE TABLE vessel_photo (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    position    smallint NOT NULL CHECK (position BETWEEN 1 AND 3),
    content     bytea NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 5000000),
    media_type  text NOT NULL CHECK (media_type IN ('image/jpeg', 'image/png', 'image/webp')),
    source      text NOT NULL CHECK (length(trim(source)) BETWEEN 1 AND 500),
    rights      text NOT NULL CHECK (length(trim(rights)) BETWEEN 1 AND 500),
    uploaded_by bigint NOT NULL REFERENCES app_user(id),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (vessel_id, position)
);
```

```sql
CREATE TABLE convoy (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lead_vessel_id bigint NOT NULL REFERENCES vessel(id),
    convoy_type   text,
    formed_at     timestamptz,
    dissolved_at  timestamptz,
    status        text NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active','dissolved')),
    -- Az R1-ben nincs voyage_id (az a voyage R2, §7)
    CHECK (dissolved_at IS NULL OR formed_at IS NULL OR dissolved_at >= formed_at),
    -- A statusz es az idok osszhangja (P1-19): a 'dissolved' konvojnak
    -- kell egy dissolved_at, az 'active'-nak nem lehet.
    CHECK ((status = 'dissolved' AND dissolved_at IS NOT NULL)
           OR (status = 'active' AND dissolved_at IS NULL))
);
CREATE INDEX convoy_lead_vessel_idx ON convoy (lead_vessel_id);

CREATE TABLE convoy_member (
    convoy_id        bigint NOT NULL REFERENCES convoy(id) ON DELETE CASCADE,
    vessel_id        bigint NOT NULL REFERENCES vessel(id),
    role             text NOT NULL
                     CHECK (role IN ('lead','push','barge','towed')),
    position_in_unit smallint,
    PRIMARY KEY (convoy_id, vessel_id)
);
CREATE INDEX convoy_member_vessel_idx ON convoy_member (vessel_id);
```

```sql
-- **A pozíció-előzmény megszűnt** (a `0036` migráció).
--
-- Az R1 katalógusnak a hajók **LEGUTALSÓ** pozíciója kell, nem a
-- mozgásuk története: a hatókörben nincs térkép és nincs útvonal-
-- tervezés, és minden `position`-t használó lekérdezés a legújabb
-- sort kéri (a `vessel_last_position` nézet, a `moving` szűrő, a
-- hajóadatlap).
--
-- A három költség, amit a megtartás okozott:
--   1. a tábla 1 488 831 sor volt, havonta ~27 millió sorral nőtt ->
--      **a VPS lemezmérete kiadási blokkoló lett**;
--   2. a `PRIMARY KEY (vessel_id, ts)` **elhajította a második vevő
--      másodpercenkénti jelentését** -> az átfedő telephelyek adatot
--      veszítettek;
--   3. a `DISTINCT ON` nézet minden katalógus-lekérdezést egy
--      partíción át húzott.
--
-- A legutolsó állapot a **`vessel` táblára** kerül (a `last_*` mezők).
-- A vevő (az AIS-catcher) **már most is előállítja** ezt az állapotot
-- (az `ais_state` táblája) -> az ingest hajónként egy sort ír, nem
-- millió pozíciósort.
--
-- Az upsert a **frissebb** megfigyelést tartja meg: egy régebbi
-- jelentés nem írja felül az újabbat.
--
-- **A migráció NEM fordítható vissza a sorokkal**: a `downgrade` az
-- üres `position` táblát állítja vissza -> **a történethez a mentés
-- visszaállítása kell.**
```

```sql
-- **A `position` egységjelölője megszűnt** (a `0036` migráció) ->
-- **a tábla eldobva** -> a `sog_mps` most a `vessel.last_sog_mps`
-- **és az is m/s-ben van** (a `0035` konverziója után) ->
-- **a `0035` migráció a `position`-ön futott -> **az új betöltő
-- **m/s-ben ír** (a `1852/3600` arány) -> **nincs konverzió a
-- **`vessel` mezőin**.
```

```sql
-- **A `position` partíciók megszűntek** (a `0036` migráció) ->
-- **a tábla és a partíciók együtt dobjuk el** -> **a `vessel`
-- **táblán egy sor van hajónként** -> **nincs partíció, nincs
-- **TTL, nincs `drop_expired_partitions` hívás.**
```

```sql
-- **A `position_default` törlés megszűnt** (a `0036` migráció) ->
-- **a `position` tábla és a partíciói együtt dobjuk el** ->
-- **a szűrésnek nincs mit törölnie.**
```

```sql
CREATE TABLE ais_message_raw (
    id           bigint GENERATED ALWAYS AS IDENTITY,
    vessel_id    bigint REFERENCES vessel(id) ON DELETE SET NULL,
    received_at  timestamptz NOT NULL,
    msg_type     smallint,
    raw_nmea     text NOT NULL,
    -- **A dedup-kulcs** (V-N-5): az `id` mindig uj
    -- (`GENERATED ALWAYS AS IDENTITY`), ezert a nyers uzenetek
    -- deduplicacioja nem arra epulhet. A README 6.2 dedup-kulcsa
    -- `(mmsi, ts, msg_type, sog, cog, lat, lon)` **nyers uzenetnel
    -- nem elerheto** (a parser meg nem bontotta) — a nyers NMEA
    -- tartalma alapjan szamitunk egy hash-t.
    --
    -- **A hash-t az INGEST szamitja** (a service retegen,
    -- Python `hashlib.sha256`), nem a DB. A DB-beli generalt
    -- oszlop nem mukodne: a `timestamptz::text` a session
    -- timezone-tol fugg (nem immutable), a `digest()`-hoz pedig a
    -- `pgcrypto` extension kellene. A hash a `raw_nmea` +
    -- `received_at` (epoch) + `source_id` elemeiből jon.
    msg_hash     bytea NOT NULL,
    source_id    bigint REFERENCES data_source(id),
    PRIMARY KEY (id, received_at)
) PARTITION BY RANGE (received_at);

-- **A dedup egyedisegi indexe eldobva** (a `0055` migracio) ->
-- a `(msg_hash, received_at)` egyedisegi index a particios kulcsot
-- (`received_at`) is tartalmazza -> ket azonos hash-u uzenet kulon
-- `received_at`-tel nem utkozik -> nem deduplikal. A dedup a P3 elo
-- ingest tervezésének része (a nyers `ais_message_raw` iras
-- ujraepul); addig nincs egyedisegi index a nyers tablan.

-- **A DEFAULT partíció KÖTELEZŐ** (V-C-1): a havi partíciókat a
-- `pg_cron` hozza létre, de az első INSERT előtt (vagy a partíciók
-- eldobása után) a tába üres partíció nélkül marad -> az ingest
-- "no partition of relation found for row" hibával elbukik.
-- A DEFAULT partíció ezt megelezi.
CREATE TABLE ais_message_raw_default PARTITION OF ais_message_raw DEFAULT;
```

```sql
-- A vízállás-mérések (R1: a kikötő-adatlapokhoz kell a szinttörténet)
CREATE TABLE water_level (
    gauge_id  bigint NOT NULL REFERENCES gauge(id) ON DELETE CASCADE,
    ts        timestamptz NOT NULL,
    level_cm  numeric(8,2) NOT NULL,
    PRIMARY KEY (gauge_id, ts)
) PARTITION BY RANGE (ts);
CREATE INDEX water_level_brin ON water_level USING BRIN (ts);

-- A DEFAULT particio (V-C-1) — lásd az ais_message_raw-nál
CREATE TABLE water_level_default PARTITION OF water_level DEFAULT;

-- A zsilip karbantartási / zárási idősor (R1: a kikötőrendhez tartozik)
CREATE TABLE lock_status (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lock_id    bigint NOT NULL REFERENCES lock(id) ON DELETE CASCADE,
    status     text NOT NULL
               CHECK (status IN ('open','closed','maintenance','restricted')),
    valid_from timestamptz NOT NULL,
    valid_to   timestamptz,
    note       text,
    source     text NOT NULL DEFAULT 'notice'
               CHECK (source IN ('notice','operator','manual'))
);
CREATE INDEX lock_status_lock_idx ON lock_status (lock_id, valid_from DESC);

-- A Balatoni heti menetrend (a README szerint R3)
CREATE TABLE vessel_schedule (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id      bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    route_id       bigint NOT NULL REFERENCES route(id),
    weekday        smallint NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    departure_time time NOT NULL,
    valid_from     date,
    valid_to       date
);
CREATE INDEX vessel_schedule_vessel_idx ON vessel_schedule (vessel_id, weekday);

-- A közösségi pozíció-jelentés (R2: a figyelőlistával együtt)
CREATE TABLE position_report (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     bigint NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    observed_ts timestamptz NOT NULL,
    geom        geometry(Point,4326),
    note        text,
    status      text NOT NULL DEFAULT 'new'
                CHECK (status IN ('new','accepted','rejected'))
);
CREATE INDEX position_report_status_idx ON position_report (status, observed_ts DESC);
```

```sql
CREATE VIEW vessel_verification AS
SELECT
    v.id AS vessel_id,
    CASE
        -- AIS-azonosított: van ENI vagy IMO, AIS-eredetű
        -- (**A `mmsi` NEM benne** -> különben az `ais_partial` ág
        -- halott kód lenne, lásd a megjegyzést alább)
        WHEN EXISTS (
            SELECT 1 FROM vessel_identifier i
            WHERE i.vessel_id = v.id
              AND i.valid_to IS NULL
              AND i.identifier_type IN ('eni','imo')
              AND i.origin = 'ais'
        ) THEN 'ais_identified'
        -- AIS-részleges: van MMSI, de nincs ENI/IMO
        WHEN EXISTS (
            SELECT 1 FROM vessel_identifier i
            WHERE i.vessel_id = v.id
              AND i.valid_to IS NULL
              AND i.identifier_type = 'mmsi'
              AND i.origin = 'ais'
        ) THEN 'ais_partial'
        -- Üzemeltető igazolta: van operator_claimed eredet
        WHEN EXISTS (
            SELECT 1 FROM vessel_data_origin o
            WHERE o.vessel_id = v.id
              AND o.is_current
              AND o.origin = 'operator_claimed'
        ) THEN 'operator_claimed'
        -- Név alapján (a mérésben a hajók 99,6%-a ez)
        WHEN v.sort_name <> '' THEN 'name_only'
        -- Forrás nélkül
        ELSE 'unverified'
    END::text AS computed_verification_level,
    -- az eltérés, ha a beirt ertek nem egyezik a szamitottal
    (v.verification_level <>
     CASE
        WHEN EXISTS (SELECT 1 FROM vessel_identifier i
                     WHERE i.vessel_id = v.id AND i.valid_to IS NULL
                       AND i.identifier_type IN ('eni','imo')
                       AND i.origin = 'ais') THEN 'ais_identified'
        WHEN EXISTS (SELECT 1 FROM vessel_identifier i
                     WHERE i.vessel_id = v.id AND i.valid_to IS NULL
                       AND i.identifier_type = 'mmsi'
                       AND i.origin = 'ais') THEN 'ais_partial'
        WHEN EXISTS (SELECT 1 FROM vessel_data_origin o
                     WHERE o.vessel_id = v.id AND o.is_current
                       AND o.origin = 'operator_claimed') THEN 'operator_claimed'
        WHEN v.sort_name <> '' THEN 'name_only'
        ELSE 'unverified'
     END) AS is_stale
FROM vessel v;
```



```sql
ALTER TABLE vessel ADD COLUMN last_position_ts timestamptz;
ALTER TABLE vessel ADD COLUMN last_river_km numeric(8,3);

-- **A „leggyakoribb vízi szakasz"** (a `prof` reviewer C-1 findingje
-- után). A F-CAT-08 (M, R1) a „vízterület (Duna-szakasz /
-- Balaton-medence)" szűrőt kéri, de a `vessel` táblában eddig nem
-- volt szakasz-hivatkozás — a `position` pedig 90 napos TTL-lel
-- particionált (a szűrő a szezon vége felé üres eredményt adna).
-- Az ingest ezt a két mezőt tölti be, ugyanabban a tranzakcióban,
-- mint a `last_position_ts`/`last_river_km`.
ALTER TABLE vessel ADD COLUMN home_river_section_id bigint
    REFERENCES river_section(id);
ALTER TABLE vessel ADD COLUMN home_basin_id bigint
    REFERENCES basin(id);

-- A vízi terület szűrőjének indexe (a F-CAT-08)
CREATE INDEX vessel_area_home_section_idx
    ON vessel (operating_area, home_river_section_id)
    WHERE home_river_section_id IS NOT NULL;
CREATE INDEX vessel_area_home_basin_idx
    ON vessel (operating_area, home_basin_id)
    WHERE home_basin_id IS NOT NULL;

-- **A legutolsó pozíció a `vessel` táblán** (a `0036` migráció).
--
-- A `position` előzménytábla helyett a hajó maga hordozza a legfrissebb
-- állapotát -> **egy sor hajónként, nem millió pozíciósor**.
--
-- A `last_position_ts` a **pozíció** frissessége, a
-- `last_ais_received_at` a **vétel** frissessége (a `0033` migráció óta
-- van) -> **külön mezők, mert a hajó pozíciója régebbi lehet, mint a
-- legutóbbi üzenete**.
--
-- A `last_geom` a PostGIS pont (a térképes kereséshez) -> **a
-- `CREATE EXTENSION postgis` a `0001` migrációban már megtörtént**.
ALTER TABLE vessel ADD COLUMN last_lat_e7       integer;
ALTER TABLE vessel ADD COLUMN last_lon_e7       integer;
ALTER TABLE vessel ADD COLUMN last_sog_mps     numeric(5,2);
ALTER TABLE vessel ADD COLUMN last_cog_deg     numeric(5,2);
ALTER TABLE vessel ADD COLUMN last_heading_deg numeric(5,2);
ALTER TABLE vessel ADD COLUMN last_nav_status  integer;
ALTER TABLE vessel ADD COLUMN last_geom        geometry(Point,4326);

-- **A fizikai határok ellenőrzése** (a `position` CHECK-jeinek
-- megfelelően) -> **a hibás AIS-üzenet ne kerülhessen be**.
ALTER TABLE vessel ADD CONSTRAINT vessel_last_sog_check
    CHECK (last_sog_mps IS NULL OR last_sog_mps BETWEEN 0 AND 60);
ALTER TABLE vessel ADD CONSTRAINT vessel_last_cog_check
    CHECK (last_cog_deg IS NULL OR last_cog_deg >= 0 AND last_cog_deg < 360);
ALTER TABLE vessel ADD CONSTRAINT vessel_last_heading_check
    CHECK (last_heading_deg IS NULL OR last_heading_deg >= 0 AND last_heading_deg < 360);
ALTER TABLE vessel ADD CONSTRAINT vessel_last_lat_check
    CHECK (last_lat_e7 IS NULL OR last_lat_e7 BETWEEN -900000000 AND 900000000);
ALTER TABLE vessel ADD CONSTRAINT vessel_last_lon_check
    CHECK (last_lon_e7 IS NULL OR last_lon_e7 BETWEEN -1800000000 AND 1800000000);
```

```sql
-- **A legfrissebb pozíció hajónként** (a `0036` migráció utána a
-- `vessel` soraira mutat -> **a `DISTINCT ON` megszűnik** -> a
-- katalógus-lekérdezések gyorsabbak).
--
-- A `river_km` a folyó-km (a `last_river_km`) -> **az R1-ben NULL**
-- (a folyó-km nem R1) -> **a szűrő NULL-ra nem esik**.
CREATE VIEW vessel_last_position AS
SELECT id AS vessel_id,
       last_position_ts AS ts,
       last_geom AS geom,
       last_sog_mps AS sog_mps,
       last_river_km AS river_km,
       home_river_section_id AS river_section_id,
       home_basin_id AS basin_id,
       NULL::numeric AS shoreline_km,
       'ais'::text AS source_kind,
       now() - last_position_ts AS age,
       last_lat_e7 AS lat_e7,
       last_lon_e7 AS lon_e7,
       last_cog_deg AS cog_deg,
       last_heading_deg AS heading_deg,
       last_nav_status AS nav_status
FROM vessel;
```


```sql
-- A kulcs nyelvenkenti szovege + a publikalasi munkafolyamat
CREATE TABLE content_text (
    content_key  text NOT NULL REFERENCES content_key(key) ON DELETE CASCADE,
    lang         char(2) NOT NULL REFERENCES language(code),
    text         text NOT NULL,
    status       text NOT NULL DEFAULT 'draft'
                 CHECK (status IN ('draft','review','published')),
    author_id    bigint REFERENCES app_user(id),
    reviewed_by  bigint REFERENCES app_user(id),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (content_key, lang)
);
CREATE INDEX content_text_status_idx ON content_text (status);

-- A forditoi feladatlista
CREATE TABLE translation_task (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    content_key  text NOT NULL REFERENCES content_key(key) ON DELETE CASCADE,
    lang         char(2) NOT NULL REFERENCES language(code),
    status       text NOT NULL DEFAULT 'open'
                 CHECK (status IN ('open','in_progress','done','rejected')),
    assignee_id  bigint REFERENCES app_user(id),
    due_at       timestamptz,
    -- Egy kulcs-nyelv parra csak EGY forditoi feladat (P1-20)
    UNIQUE (content_key, lang)
);
CREATE INDEX translation_task_open_idx
    ON translation_task (status, due_at) WHERE status IN ('open','in_progress');

-- A kódkatalógusok (a README FK-val hivatkozik nekik)
CREATE TABLE notice_type (
    code       text PRIMARY KEY,
    name_key   text NOT NULL REFERENCES content_key(key),
    severity_default text NOT NULL DEFAULT 'info'
               CHECK (severity_default IN ('info','warning','error','critical'))
);

CREATE TABLE event_type (
    code       text PRIMARY KEY,
    name_key   text NOT NULL REFERENCES content_key(key),
    severity_default text NOT NULL DEFAULT 'info'
               CHECK (severity_default IN ('info','warning','error','critical'))
);

CREATE TABLE article_category (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code       text NOT NULL UNIQUE,
    name_key   text NOT NULL REFERENCES content_key(key)
);

-- A hivatalos ertesites (kikotorend, vizallasi hirdemeny)
CREATE TABLE notice (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    notice_type     text NOT NULL REFERENCES notice_type(code),
    source_authority text,
    source_url      text,
    reference_no    text,
    valid_from      timestamptz,
    valid_to        timestamptz,
    river_km_from   numeric(8,3),
    river_km_to     numeric(8,3),
    geom            geometry(Point,4326),
    severity        text NOT NULL DEFAULT 'info'
                    CHECK (severity IN ('info','warning','error','critical')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX notice_valid_idx ON notice (valid_from, valid_to);
CREATE INDEX notice_geom_gix ON notice USING GIST (geom);
CREATE INDEX notice_type_idx ON notice (notice_type);

CREATE TABLE notice_i18n (
    notice_id bigint NOT NULL REFERENCES notice(id) ON DELETE CASCADE,
    lang      char(2) NOT NULL REFERENCES language(code),
    title     text NOT NULL,
    body      text,
    PRIMARY KEY (notice_id, lang)
);

-- Az esemeny (fajlagos esemeny: kozlekedesi, vizallasi, karbantartas)
CREATE TABLE event (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_type text NOT NULL REFERENCES event_type(code),
    severity   text NOT NULL DEFAULT 'info'
               CHECK (severity IN ('info','warning','error','critical')),
    geom       geometry(Point,4326),
    river_km   numeric(8,3),
    starts_at  timestamptz NOT NULL,
    ends_at    timestamptz,
    port_id    bigint REFERENCES port(id),
    vessel_id  bigint REFERENCES vessel(id),
    source     text NOT NULL DEFAULT 'notice'
               CHECK (source IN ('notice','operator','manual','ais_derived')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (ends_at IS NULL OR ends_at >= starts_at)
);
CREATE INDEX event_starts_idx ON event (starts_at DESC);
CREATE INDEX event_geom_gix ON event USING GIST (geom);
CREATE INDEX event_port_vessel_idx ON event (port_id, vessel_id);

CREATE TABLE event_i18n (
    event_id    bigint NOT NULL REFERENCES event(id) ON DELETE CASCADE,
    lang        char(2) NOT NULL REFERENCES language(code),
    title       text NOT NULL,
    description text,
    PRIMARY KEY (event_id, lang)
);

-- A blog / cikk
CREATE TABLE article (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug              text NOT NULL UNIQUE,
    category_id       bigint NOT NULL REFERENCES article_category(id),
    author_id         bigint REFERENCES app_user(id),
    published_at      timestamptz,
    hero_image_url    text,
    status            text NOT NULL DEFAULT 'draft'
                      CHECK (status IN ('draft','review','published','archived')),
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX article_status_idx ON article (status, published_at DESC);
CREATE INDEX article_category_idx ON article (category_id);

CREATE TABLE article_i18n (
    article_id       bigint NOT NULL REFERENCES article(id) ON DELETE CASCADE,
    lang             char(2) NOT NULL REFERENCES language(code),
    title            text NOT NULL,
    summary          text,
    body_md          text,
    meta_title       text,
    meta_description text,
    PRIMARY KEY (article_id, lang)
);
CREATE INDEX article_i18n_title_trgm ON article_i18n USING GIN (title gin_trgm_ops);
```

```sql
-- A mértékegységek (a hajóméretek SI-alapúak, de a formázás
-- kliensoldali — a README 4.6; ez a tábla a formázás
-- referencia-halmaza, nem a konverzió motorja)
CREATE TABLE unit (
    code         text PRIMARY KEY,        -- 'm', 'km', 't', 'kw', 'TEU'
    name_key     text NOT NULL,
    quantity_kind text NOT NULL
                 CHECK (quantity_kind IN
                   ('length','mass','volume','power','capacity','speed')),
    to_base      numeric(12,6) NOT NULL DEFAULT 1,
    decimals     smallint NOT NULL DEFAULT 2
);

-- A pénznem (az R1-ben nincs pénznem-alapú adat — a README 2.8
-- a devizaárfolyamot említi, de a hajóadatok nem pénzügyiek;
-- a tábla a jövőbeli B2B API (R5) számára van, nem R1-kötelező)
CREATE TABLE currency (
    code          char(3) PRIMARY KEY,     -- ISO 4217
    name_key      text NOT NULL,
    decimals      smallint NOT NULL DEFAULT 2
);

CREATE TABLE fx_rate (
    base_currency  char(3) NOT NULL REFERENCES currency(code),
    quote_currency char(3) NOT NULL REFERENCES currency(code),
    rate_date      date NOT NULL,
    rate           numeric(18,8) NOT NULL,
    source_id      bigint REFERENCES data_source(id),
    PRIMARY KEY (base_currency, quote_currency, rate_date)
);
```

```sql
CREATE TABLE ais_gap (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vessel_id   bigint NOT NULL REFERENCES vessel(id) ON DELETE CASCADE,
    from_ts     timestamptz NOT NULL,
    to_ts       timestamptz,
    reason      text NOT NULL
                CHECK (reason IN
                  ('no_signal','in_port','out_of_coverage',
                   'receiver_failure','parser_error','unknown')),
    detected_at timestamptz NOT NULL DEFAULT now(),
    CHECK (to_ts IS NULL OR to_ts >= from_ts)
);
CREATE INDEX ais_gap_vessel_idx ON ais_gap (vessel_id, from_ts DESC);
CREATE INDEX ais_gap_open_idx ON ais_gap (detected_at DESC)
    WHERE to_ts IS NULL;
```

```sql
-- A saját AIS vevőhálózat telephelyei
CREATE TABLE ais_receiver_site (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code              text NOT NULL UNIQUE,     -- 'BUD-TETO'
    name              text NOT NULL,
    waterway_id       bigint NOT NULL REFERENCES waterway(id),
    river_km          numeric(8,3),
    geom              geometry(Point,4326),
    antenna_height_m  numeric(5,1),
    installed_at      date,
    operator_name     text,
    status            text NOT NULL DEFAULT 'planned'
                      CHECK (status IN ('planned','active','maintenance','retired')),
    last_seen_at      timestamptz,               -- a heartbeatből
    coverage_note     text,
    source_id         bigint REFERENCES data_source(id)
);
CREATE INDEX ais_receiver_site_geom_gix ON ais_receiver_site USING GIST (geom);
CREATE INDEX ais_receiver_site_status_idx ON ais_receiver_site (status);

-- A kozremukodo nem szerkesztoi felhasznalo. Az azonosito nem publikus profil.
CREATE TABLE ais_contributor (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE CHECK (length(trim(code)) > 0),
    status      text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'active', 'suspended', 'withdrawn')),
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Egy node egy telephelyhez tartozik; NULL contributor_id jeloli a kozponti node-ot.
CREATE TABLE ais_receiver_node (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code              text NOT NULL UNIQUE CHECK (length(trim(code)) > 0),
    site_id           bigint NOT NULL REFERENCES ais_receiver_site(id) ON DELETE RESTRICT,
    contributor_id    bigint REFERENCES ais_contributor(id) ON DELETE RESTRICT,
    status            text NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'active', 'suspended', 'retired')),
    firmware_version  text,
    last_contact_at   timestamptz,
    last_data_at      timestamptz,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ais_receiver_node_site_idx ON ais_receiver_node (site_id);
CREATE INDEX ais_receiver_node_contributor_idx ON ais_receiver_node (contributor_id);

-- A korabbi adatokhoz nincs megbizhato node-azonosito, ezert maradhat NULL.
ALTER TABLE ais_message_raw ADD COLUMN node_id bigint
    REFERENCES ais_receiver_node(id) ON DELETE RESTRICT;

-- A hibák nem esnek el csendben (README 6.2): a dead-letter
-- A `job_run` a `data_quality_event` ELOTT jön (FK-ordering: a
-- dead-letter a futashoz kotthet)
CREATE TABLE job_run (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_name   text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    ended_at   timestamptz,
    status     text NOT NULL DEFAULT 'running'
               CHECK (status IN ('running','success','failed','partial')),
    rows_in    integer,
    rows_out   integer,
    error_text text
);
CREATE INDEX job_run_name_idx ON job_run (job_name, started_at DESC);
CREATE INDEX job_run_failed_idx ON job_run (started_at DESC)
    WHERE status IN ('failed','partial');

CREATE TABLE data_quality_event (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- A kapcsolodo feldolgozasi futas (P1-26): a dead-letter sorok
    -- a futashoz kotthetok — anelkul nem derul ki, melyik ingest
    -- futas hagyott maga utan hibas sorokat.
    job_run_id   bigint REFERENCES job_run(id) ON DELETE SET NULL,
    source_id   bigint REFERENCES data_source(id),
    entity_type text,
    entity_id   bigint,
    severity    text NOT NULL DEFAULT 'warning'
                CHECK (severity IN ('info','warning','error','critical')),
    detected_at timestamptz NOT NULL DEFAULT now(),
    -- **A `reason` NEM külön oszlop** — a hiba nemét a `severity`
    -- hordozza, a konkrét okot (pl. 'parser_error: checksum mismatch')
    -- a `detail` szabad szövegben. (A 04-es terv C-4 findingje:
    -- a `reason='parser_error'` írás `column does not exist` hibával
    -- elhalna.)
    detail      text,
    resolved_at timestamptz
);
CREATE INDEX data_quality_event_open_idx
    ON data_quality_event (severity, detected_at DESC) WHERE resolved_at IS NULL;

-- A feldolgozasi futasok naploja
-- A feature flag-ek (a keszitesi fokozatokhoz)
CREATE TABLE feature_flag (
    key         text PRIMARY KEY,
    enabled     boolean NOT NULL DEFAULT false,
    rollout_pct smallint NOT NULL DEFAULT 100
               CHECK (rollout_pct BETWEEN 0 AND 100),
    variants    jsonb
);
```

```sql
-- A visszajelzes (F-DET-11): az anonim kozossegi jelzes is ide fut
CREATE TABLE feedback (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    bigint REFERENCES app_user(id) ON DELETE SET NULL,
    -- Konkrét hajóhoz kötött és még nem azonosított hajóról szóló
    -- észrevétel is tárolható; az utóbbinál a vessel_id NULL.
    vessel_id  bigint REFERENCES vessel(id) ON DELETE SET NULL,
    -- A `subject` a VISSZAJELZES targya (a `category` a tipusa) —
    -- a ketto kulonboztes a 06-os terv Q2-je szerint.
    subject    text NOT NULL DEFAULT 'other'
               CHECK (subject IN
                 ('data_correction','translation','map','source',
                  'feature','other')),
    category   text NOT NULL DEFAULT 'other'
               CHECK (category IN
                 ('data_correction','translation','map','source',
                  'feature','other')),
    body       text NOT NULL,
    -- **A kérelemben megadott mezőértékek** (a F-ADM-08) ->
    -- **a szerkesztő a jóváhagyáskor ezeket alkalmazza** ->
    -- **a szabad szöveg mellett a konkrét állítás is megmarad.**
    claimed_values jsonb,
    -- **A képfeltöltés** (a `0064` bővítés) -> **a látogató a
    -- visszajelzéshez képet is csatolhat** -> **a jóváhagyásig itt
    -- marad** -> **a jóváhagyás után a `vessel_photo`-ba kerül** ->
    -- **a négy oszlop vagy mind NULL, vagy mind kitöltött**.
    photo_content bytea
        CHECK (photo_content IS NULL
               OR octet_length(photo_content) BETWEEN 1 AND 5000000),
    photo_media_type text
        CHECK (photo_media_type IS NULL
               OR photo_media_type IN ('image/jpeg', 'image/png', 'image/webp')),
    photo_source text
        CHECK (photo_source IS NULL
               OR length(trim(photo_source)) BETWEEN 1 AND 500),
    photo_rights text
        CHECK (photo_rights IS NULL
               OR length(trim(photo_rights)) BETWEEN 1 AND 500),
    status     text NOT NULL DEFAULT 'new'
               CHECK (status IN ('new','accepted','rejected')),
    created_at timestamptz NOT NULL DEFAULT now(),
    handled_by bigint REFERENCES app_user(id),
    handled_at timestamptz,
    -- a statusz es a kezeles osszhangja
    CHECK ((status = 'new' AND handled_at IS NULL)
           OR (status <> 'new' AND handled_at IS NOT NULL)),
    CONSTRAINT feedback_photo_complete CHECK (
        (photo_content IS NULL AND photo_media_type IS NULL
         AND photo_source IS NULL AND photo_rights IS NULL)
        OR (photo_content IS NOT NULL AND photo_media_type IS NOT NULL
            AND photo_source IS NOT NULL AND photo_rights IS NOT NULL)
    )
);
CREATE INDEX feedback_open_idx ON feedback (created_at DESC)
    WHERE handled_at IS NULL;
CREATE INDEX feedback_vessel_idx ON feedback (vessel_id)
    WHERE vessel_id IS NOT NULL;
CREATE INDEX feedback_claims_idx ON feedback (created_at DESC)
    WHERE category = 'data_correction' AND status = 'new';

CREATE TABLE audit_log (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id   bigint REFERENCES app_user(id),
    action     text NOT NULL
               CHECK (action IN ('INSERT','UPDATE','DELETE','IMPORT')),
    entity_type text NOT NULL,
    entity_id   bigint,
    before      jsonb,
    after       jsonb,
    at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_entity_idx ON audit_log (entity_type, entity_id, at DESC);
CREATE INDEX audit_log_actor_idx ON audit_log (actor_id, at DESC);
```

```sql
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_vessel_updated_at
    BEFORE UPDATE ON vessel
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_port_updated_at
    BEFORE UPDATE ON port
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_notice_updated_at
    BEFORE UPDATE ON notice
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_article_updated_at
    BEFORE UPDATE ON article
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_content_text_updated_at
    BEFORE UPDATE ON content_text
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
```

```sql
CREATE OR REPLACE FUNCTION validate_route_cargo_types() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_invalid text;
BEGIN
    IF NEW.cargo_types IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT array_agg(c ORDER BY c) INTO v_invalid
    FROM unnest(NEW.cargo_types) AS c
    WHERE NOT EXISTS (SELECT 1 FROM cargo_type WHERE code = c);

    IF v_invalid IS NOT NULL THEN
        RAISE EXCEPTION
            'Ismeretlen rakomanytipus a route.cargo_types-ben: % '
            '(a cargo_type.code ertekek hasznalhatok)',
            v_invalid;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_route_cargo_types_valid
    BEFORE INSERT OR UPDATE OF cargo_types ON route
    FOR EACH ROW EXECUTE FUNCTION validate_route_cargo_types();
```

```sql
CREATE OR REPLACE FUNCTION guard_role_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.role IS DISTINCT FROM OLD.role THEN
        -- az admin szerep allitja be a sessionben
        IF current_setting('app.user_role', true) IS DISTINCT FROM 'admin' THEN
            RAISE EXCEPTION
                'A szerepváltas csak az admin szamara engedélyezett '
                '(a beallitott szerep: %)',
                COALESCE(current_setting('app.user_role', true), '<nincs>');
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_app_user_guard_role
    BEFORE UPDATE OF role ON app_user
    FOR EACH ROW EXECUTE FUNCTION guard_role_change();
```

```sql
CREATE FUNCTION revoke_disabled_user_session() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'disabled' THEN
        NEW.session_token_hash := NULL;
        NEW.session_expires_at := NULL;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER app_user_revoke_disabled_session
    BEFORE INSERT OR UPDATE ON app_user
    FOR EACH ROW EXECUTE FUNCTION revoke_disabled_user_session();

CREATE FUNCTION update_auth_revision() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF ROW(NEW.email, NEW.auth_provider, NEW.auth_subject, NEW.password_hash,
           NEW.status, NEW.role, NEW.password_change_required)
       IS DISTINCT FROM
       ROW(OLD.email, OLD.auth_provider, OLD.auth_subject, OLD.password_hash,
           OLD.status, OLD.role, OLD.password_change_required) THEN
        NEW.auth_revision := OLD.auth_revision + 1;
    ELSE
        NEW.auth_revision := OLD.auth_revision;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER zzz_app_user_auth_revision
    BEFORE UPDATE ON app_user FOR EACH ROW EXECUTE FUNCTION update_auth_revision();
```

```sql
-- A vessel_i18n -> vessel.sort_name szinkron (a hajonev nem fordul,
-- ezért a 'hu' nyelv hivatalos neve az rendezesi kulcs)
CREATE OR REPLACE FUNCTION sync_vessel_sort_name() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.lang = 'hu' THEN
        UPDATE vessel
        -- **A NORMALIZALT FORMA AZ ALKALMAZAS TOLTI BE** (a 02 v1.12 —
        -- a F-SRCH-03): **a `sort_name` a `lower(unaccent(name))`**
        -- (a triggerben az `unaccent` NEM lehet, mert nem IMMUTABLE) ->
        -- **a trigger CSAK akkor allitja, ha az alkalmazas nem
        -- irta be** (a `vessel_service` a normalizalt nevet adja) ->
        -- **a DB a `lower(name)`-re hosszabbodik** (a `unaccent`
        -- nelkul) -> **a ket forma OR-ja a keresoben ekezet-fuggetlen**
        -- (a `vessel_i18n.name` a normalizalt `q`-val is).
        -- **A `sort_name` a DB-ben IGY IS a normalizalt alak** ->
        -- **a `vessel_sort_name_trgm` index a keresest szolgálja ki.**
        SET sort_name = CASE
            WHEN vessel.sort_name IS NULL OR vessel.sort_name = '' THEN lower(NEW.name)
            ELSE vessel.sort_name
        END
        WHERE id = NEW.vessel_id;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_vessel_i18n_sort_name
    AFTER INSERT OR UPDATE OF name ON vessel_i18n
    FOR EACH ROW EXECUTE FUNCTION sync_vessel_sort_name();
```

```sql
-- **A triggerfugveny `SECURITY DEFINER`** (a tulajdonos a `postgres`) ->
-- **a PostGIS 3.7-ben van a `geometry -> jsonb` cast** -> **a
-- `to_jsonb(NEW)` a `spatial_ref_sys`-t olvassa** (a GeoJSON `crs`
-- blokkja miatt) -> **a `20-restrict-public.sql` revoke-allja a
-- PUBLIC-ot a PostGIS-metaadatra** -> **a szuk szerep (a
-- `vt_vessel_editor`, az `etl`) nem latja a tablat** -> **a trigger
-- elhal** -> **a keszulekesztoi felulet 503-at ad, az ETL pedig nem
-- tud irni**. A **`SECURITY DEFINER`** -> **a metaadat-olvasas a
-- trigger tulajdonosának a jogaval tortenik** -> **a szuk szerepeknek
-- NEM kell SELECT a PostGIS-metaadatra** (a hardening megmarad).
-- **A `search_path = pg_catalog, pg_temp`** a hardening -> **a törzs
-- minden objektumot minositett neven hiv** (`public.app_user`,
-- `public.audit_log`, `pg_catalog.to_jsonb`) -> **a hivas utani
-- `search_path` nem hijackolhato**.
CREATE OR REPLACE FUNCTION public.audit_row_change() RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_actor  bigint;
    v_entity bigint;
    v_old    jsonb;
    v_new    jsonb;
BEGIN
    -- A sessionben beallitott felhasznalo (a FastAPI middleware allitja be).
    --
    -- **V-N-6: ha nincs beallitva, a `v_actor` NULL marad** -> az
    -- audit-nyomvonalban nem lenne ki, ki valtozott. Az ingest
    -- (etl) nem a FastAPI-n keresztul jön, ezert a **rendszer
    --aktor** a megoldas: az `app_user` tablaban van egy dedikalt
    -- 'system' felhasznalo (a seed hozza letre), es az ingest
    -- sessionje azt allitja be (`SET app.user_id = <system id>`).
    --
    -- A **kezi szerkesztes** (a szerkesztoi felulet) mindig a
    -- tenyleges felhasznalo id-jet allitja be -> a NULL nem
    -- fordulhat elo.
    -- **A `current_setting` numerikus-biztos olvasasa** (P1-12):
    -- egy hibas session-ertek (`SET app.user_id='abc'`) a
    -- `::bigint` casttal MEGBUKTATNA minden auditot — a hiba
    -- nem a tranzakcioban, hanem a triggerben keletkezne.
    -- A `regexp_match` ellenoriz, a hibas ertek pedig NULL ->
    -- a 'system' aktorhoz esunk.
    v_actor := (
        SELECT (pg_catalog.regexp_match(
            pg_catalog.current_setting('app.user_id', true),
            '^\d+$'
        ))[1]::bigint
    );

    -- A biztonsagi háló: ha a session nem allitotta be, a
    -- dedikalt 'system' aktorhoz esunk (nem NULL).
    IF v_actor IS NULL THEN
        SELECT u.id INTO v_actor FROM public.app_user AS u
        WHERE u.email = 'system@vessel-tracker.local';
    END IF;

    IF TG_OP = 'INSERT' THEN
        v_old := NULL;
        v_new := pg_catalog.to_jsonb(NEW);
    ELSIF TG_OP = 'UPDATE' THEN
        v_old := pg_catalog.to_jsonb(OLD);
        v_new := pg_catalog.to_jsonb(NEW);
        -- csak akkor logolunk, ha valtozott
        IF v_old = v_new THEN
            RETURN NEW;
        END IF;
    ELSE
        v_old := pg_catalog.to_jsonb(OLD);
        v_new := NULL;
    END IF;

    -- **Az entity_id a trigger TG_ARGV[0]-jaban megadott PK-oszlop**
    -- (a 25. pont). A `vessel_i18n`/`port_i18n` nincs `id` oszlopuk
    -- (a PK: (vessel_id, lang) / (port_id, lang)) -> a trigger a
    -- szulő azonositojet adja at. Csak a numerikus ertek kerul a
    -- bigint mezobe; a szoveges PK-jú tablaknal (`content_key`,
    -- `code`) NULL marad.
    v_entity := NULL;
    IF TG_NARGS >= 1 THEN
        v_entity := COALESCE(
            CASE WHEN (pg_catalog.to_jsonb(NEW)->>TG_ARGV[0]) ~ '^[0-9]+$'
                 THEN (pg_catalog.to_jsonb(NEW)->>TG_ARGV[0])::bigint END,
            CASE WHEN (pg_catalog.to_jsonb(OLD)->>TG_ARGV[0]) ~ '^[0-9]+$'
                 THEN (pg_catalog.to_jsonb(OLD)->>TG_ARGV[0])::bigint END
        );
    ELSE
        -- **A TG_ARGV nelkuli (korabbi) triggerek utja** (H-9).
        v_entity := COALESCE(
            (pg_catalog.to_jsonb(NEW)->>'vessel_id')::bigint,
            (pg_catalog.to_jsonb(OLD)->>'vessel_id')::bigint,
            (pg_catalog.to_jsonb(NEW)->>'port_id')::bigint,
            (pg_catalog.to_jsonb(OLD)->>'port_id')::bigint,
            (pg_catalog.to_jsonb(NEW)->>'id')::bigint,
            (pg_catalog.to_jsonb(OLD)->>'id')::bigint
        );
    END IF;

    INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, before, after)
    VALUES (v_actor, TG_OP, TG_TABLE_NAME, v_entity, v_old, v_new);

    RETURN COALESCE(NEW, OLD);
END;
$$
;

-- **A `PUBLIC` EXECUTE-jog visszavonva** -> **a kesz szerepek nem
-- erhetik el a `SECURITY DEFINER` fuggvenyt** -> **a bejelentkezesi
-- ellenorzes (a `prosecdef` fuggvenyek elerhetosegere vonatkozo resze)
-- nem bukik el**.
REVOKE ALL ON FUNCTION public.audit_row_change() FROM PUBLIC;

CREATE TRIGGER trg_vessel_audit
    AFTER INSERT OR UPDATE OR DELETE ON vessel
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_vessel_i18n_audit
    AFTER INSERT OR UPDATE OR DELETE ON vessel_i18n
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('vessel_id');

CREATE TRIGGER trg_port_audit
    AFTER INSERT OR UPDATE OR DELETE ON port
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_port_i18n_audit
    AFTER INSERT OR UPDATE OR DELETE ON port_i18n
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('port_id');

CREATE TRIGGER trg_vessel_cert_audit
    AFTER INSERT OR UPDATE OR DELETE ON vessel_cert
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_vessel_service_period_audit
    AFTER INSERT OR UPDATE OR DELETE ON vessel_service_period
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

-- **A további, kézzel módosítható referenciatáblák** (P1-27):
-- a README 7.4 szerint *minden* felhasználó által módosítható
-- referenciaadat-változás az audit_log-ba kerül. A lista a
-- szerkesztői felület által módosítható entitásokat fedi le
-- (a `06` – Szerkesztői felület terv a teljes listát rögzíti).
CREATE TRIGGER trg_notice_audit
    AFTER INSERT OR UPDATE OR DELETE ON notice
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_notice_i18n_audit
    AFTER INSERT OR UPDATE OR DELETE ON notice_i18n
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('notice_id');

CREATE TRIGGER trg_event_audit
    AFTER INSERT OR UPDATE OR DELETE ON event
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_event_i18n_audit
    AFTER INSERT OR UPDATE OR DELETE ON event_i18n
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('event_id');

CREATE TRIGGER trg_article_audit
    AFTER INSERT OR UPDATE OR DELETE ON article
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_article_i18n_audit
    AFTER INSERT OR UPDATE OR DELETE ON article_i18n
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('article_id');

CREATE TRIGGER trg_content_text_audit
    AFTER INSERT OR UPDATE OR DELETE ON content_text
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('content_key');

CREATE TRIGGER trg_route_audit
    AFTER INSERT OR UPDATE OR DELETE ON route
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_route_i18n_audit
    AFTER INSERT OR UPDATE OR DELETE ON route_i18n
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('route_id');

CREATE TRIGGER trg_basin_audit
    AFTER INSERT OR UPDATE OR DELETE ON basin
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_waterway_audit
    AFTER INSERT OR UPDATE OR DELETE ON waterway
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_operator_audit
    AFTER INSERT OR UPDATE OR DELETE ON operator
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_vessel_type_audit
    AFTER INSERT OR UPDATE OR DELETE ON vessel_type
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('code');

CREATE TRIGGER trg_cargo_type_audit
    AFTER INSERT OR UPDATE OR DELETE ON cargo_type
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('code');

CREATE TRIGGER trg_marina_audit
    AFTER INSERT OR UPDATE OR DELETE ON marina
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_berth_audit
    AFTER INSERT OR UPDATE OR DELETE ON berth
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_terminal_audit
    AFTER INSERT OR UPDATE OR DELETE ON terminal
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_gauge_audit
    AFTER INSERT OR UPDATE OR DELETE ON gauge
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');

CREATE TRIGGER trg_river_section_audit
    AFTER INSERT OR UPDATE OR DELETE ON river_section
    FOR EACH ROW EXECUTE FUNCTION audit_row_change('id');
```

```sql
CREATE OR REPLACE FUNCTION drop_expired_partitions(p_table text, p_keep_days integer)
RETURNS integer
LANGUAGE plpgsql
SET DateStyle = 'ISO, YMD'
AS $$
DECLARE
    parent_oid oid;
    parent_schema text;
    parent_name text;
    time_column text;
    cutoff timestamptz;
    part record;
    upper_bound text;
    dropped integer := 0;
BEGIN
    IF p_keep_days IS NULL OR p_keep_days < 0 THEN
        RAISE EXCEPTION 'Retention days must be non-negative';
    END IF;

    parent_oid := to_regclass(p_table);
    SELECT n.nspname, c.relname, a.attname
      INTO parent_schema, parent_name, time_column
      FROM pg_partitioned_table pt
      JOIN pg_class c ON c.oid = pt.partrelid
      JOIN pg_namespace n ON n.oid = c.relnamespace
      JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = pt.partattrs[0]
     WHERE c.oid = parent_oid AND pt.partstrat = 'r' AND pt.partnatts = 1
       AND a.atttypid = 'timestamptz'::regtype;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Expected a single timestamptz range-partitioned table: %', p_table;
    END IF;

    EXECUTE format('LOCK TABLE %I.%I IN ACCESS EXCLUSIVE MODE', parent_schema, parent_name);
    IF to_regclass(format('%I.%I', parent_schema, parent_name))::oid <> parent_oid THEN
        RAISE EXCEPTION 'Partitioned table changed while acquiring lock: %', p_table;
    END IF;
    cutoff := now() - make_interval(days => p_keep_days);
    FOR part IN
        SELECT child.oid, child.relname, child.relkind, ns.nspname,
               pg_get_expr(child.relpartbound, child.oid) AS bounds
          FROM pg_inherits i
          JOIN pg_class child ON child.oid = i.inhrelid
          JOIN pg_namespace ns ON ns.oid = child.relnamespace
         WHERE i.inhparent = parent_oid
    LOOP
        IF part.relkind <> 'r' THEN
            RAISE EXCEPTION 'Unsupported partition type for %.%', part.nspname, part.relname;
        ELSIF part.bounds = 'DEFAULT' THEN
            EXECUTE format('DELETE FROM %I.%I WHERE %I < $1',
                           part.nspname, part.relname, time_column) USING cutoff;
        ELSIF part.bounds LIKE '% TO (MAXVALUE)' THEN
            CONTINUE;
        ELSE
            upper_bound := substring(part.bounds FROM 'TO \(''([^'']+)''\)$');
            IF upper_bound IS NULL THEN
                RAISE EXCEPTION 'Unsupported partition bound for %.%: %',
                    part.nspname, part.relname, part.bounds;
            END IF;
            IF upper_bound::timestamptz <= cutoff THEN
                EXECUTE format('DROP TABLE %I.%I', part.nspname, part.relname);
                dropped := dropped + 1;
            END IF;
        END IF;
    END LOOP;
    RETURN dropped;
END;
$$;
```

```sql

-- **A `sync_vessel_identifiers`** (a `vessel_identifier` AFTER trigger
-- hívja): UPDATE-el a `vessel` sort — a `vessel` azonosító oszlopait
-- az aktív azonosítókra állítva.
--
-- **A MMSI, AZ ENI, AZ IMO A PRIMER SOROKROL** (`is_primary`) ->
-- **egy hajon egy primer azonosito van** -> **a `max(value)` a
-- kozuluk valo erteket adja**.
--
-- **A HIVOJEL NEM PRIMER** (a `callsign` `is_primary=false`) ->
-- **a hivojel a NEM ZART sorok kozul a legutolobi** ->
-- **a `valid_to IS NULL` es a legnagyobb `id` a legutolobi** ->
-- **a `0037` migracio elott a hivojel NEM JUTOTT a lapos oszlopba**
-- -> **a lapos `vessel.callsign` HALOTT volt** (0 / 477) ->
-- **a hajoadatlap azonosito panelje ures volt, es a hivojelre
-- kereses soha nem talalt**.
CREATE OR REPLACE FUNCTION sync_vessel_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_vessel_id bigint;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_vessel_id := OLD.vessel_id;
    ELSE
        v_vessel_id := NEW.vessel_id;
    END IF;

    UPDATE vessel v
    SET mmsi = src.mmsi, eni = src.eni, imo = src.imo, callsign = src.callsign
    FROM (
        SELECT
            max(value) FILTER (WHERE identifier_type = 'mmsi')::int AS mmsi,
            max(value) FILTER (WHERE identifier_type = 'eni')    AS eni,
            max(value) FILTER (WHERE identifier_type = 'imo')    AS imo,
            -- **A HIVOJEL** -> **nem primer** -> **a legutolobi
            -- aktiv (nem zart) hivojel** -> **a `DISTINCT ON` a
            -- `id` szerint** -> **a legfrissebb nyer** (a
            -- `observed_at` nem a `vessel_identifier` oszlopa).
            (SELECT value FROM (
                SELECT value FROM vessel_identifier
                 WHERE vessel_id = v_vessel_id
                   AND identifier_type = 'callsign'
                   AND valid_to IS NULL
                 ORDER BY id DESC LIMIT 1
             ) latest) AS callsign
        FROM vessel_identifier
        WHERE vessel_id = v_vessel_id
          AND valid_to IS NULL
          AND is_primary
    ) src
    WHERE v.id = v_vessel_id;

    RETURN NULL;   -- AFTER trigger
END;
$$;

-- **A `sync_vessel_from_identifiers`** (a `vessel` BEFORE UPDATE
-- trigger hívja): a NEW-be betölti az aktuális értékeket — így a
-- `vessel` UPDATE no-op, és a lánc nem rekursál.
--
-- **A HIVOJEL IS** (a `0037` javitas) -> **a lapos `vessel.callsign`
-- oszlop a kanonikus tabla aktualis hivojele** -> **a BEFORE
-- trigger a NEW-be irja** -> **a loadernek nem kell a lapos
-- oszlopot kezelnie** (a DB garantalja a konzisztenciat).
CREATE OR REPLACE FUNCTION sync_vessel_from_identifiers() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_mmsi int;
    v_eni text;
    v_imo text;
    v_callsign text;
BEGIN
    SELECT
        max(value) FILTER (WHERE identifier_type = 'mmsi')::int,
        max(value) FILTER (WHERE identifier_type = 'eni'),
        max(value) FILTER (WHERE identifier_type = 'imo')
    INTO v_mmsi, v_eni, v_imo
    FROM vessel_identifier
    WHERE vessel_id = NEW.id
      AND valid_to IS NULL
      AND is_primary;

    -- **Ha nincs aktiv primer azonosito, a lapos oszlop marad**
    -- (kulonben egy tetszoleges `vessel` UPDATE nullazna oket).
    IF v_mmsi IS NOT NULL THEN
        NEW.mmsi := v_mmsi;
    END IF;
    IF v_eni IS NOT NULL THEN
        NEW.eni := v_eni;
    END IF;
    IF v_imo IS NOT NULL THEN
        NEW.imo := v_imo;
    END IF;

    SELECT value INTO v_callsign
    FROM vessel_identifier
    WHERE vessel_id = NEW.id
      AND identifier_type = 'callsign'
      AND valid_to IS NULL
    ORDER BY id DESC
    LIMIT 1;

    IF v_callsign IS NOT NULL THEN
        NEW.callsign := v_callsign;
    END IF;

    RETURN NEW;
END;
$$;
```

```sql

-- **Két trigger, egy irány, NEM rekurzál.**
--
-- A `vessel_identifier` a **kanonikus** tároló (az idősorral),
-- a `vessel` oszlopai a **gyors olvasás**.
--
-- 1. `vessel_identifier` **AFTER** UPDATE/DELETE -> UPDATE-el a
--    `vessel` soron (a `vessel` oszlopai frissulnek)
-- 2. `vessel` **BEFORE** UPDATE -> a NEW-be betolti a
--    `vessel_identifier` aktualis ertekeit
--
-- **Miért nem rekurál?** A 2. trigger a NEW-be irja az aktualis
-- `vessel_identifier` erteket — igy a `vessel` UPDATE **no-op**
-- (az ertek mar ugyanaz), es a PostgreSQL nem indit ujabb
-- `vessel_identifier` triggert. A lan: vessel_identifier UPDATE ->
-- vessel UPDATE (a BEFORE trigger beallitja a NEW-et) -> VEGE.
--
-- **A korábbi ketiranyu megoldas rekuralt**: a `vessel` BEFORE
-- trigger UPDATE-elte a `vessel_identifier`-t, ami ujra meghivta
-- az AFTER triggert. A fenti megoldasban a `vessel` OLDALON nincs
-- ilyen trigger.
--
-- **A `vessel` INSERT** (a hajo letrehozasa) nem futtatja a BEFORE
-- UPDATE triggert -> **az ingest a `vessel_identifier`-be ir**
-- (a service retegen, egy tranzakcioban), es a `vessel` oszlopokat
-- a kod ugyancsak feltolti.

-- (1) a vessel_identifier -> vessel irany
-- A trigger a `vessel_identifier` MINDEN UPDATE-jet lefedi (a
-- `vessel_id` es az `identifier_type` valtozasa is szamit).
CREATE TRIGGER trg_vessel_sync_identifiers
    AFTER INSERT OR UPDATE ON vessel_identifier
    FOR EACH ROW EXECUTE FUNCTION sync_vessel_identifiers();

CREATE TRIGGER trg_vessel_sync_identifiers_del
    AFTER DELETE ON vessel_identifier
    FOR EACH ROW EXECUTE FUNCTION sync_vessel_identifiers();

-- (2) a vessel BEFORE trigger: a NEW-be betolti az aktualis ertekeket
CREATE TRIGGER trg_vessel_from_identifiers
    BEFORE UPDATE ON vessel
    FOR EACH ROW EXECUTE FUNCTION sync_vessel_from_identifiers();
```

```sql
-- A pg_cron extension a custom Docker image-ben van (a 01-es terv §3.2)
CREATE EXTENSION IF NOT EXISTS pg_cron;

-- a nyers AIS-üzenetek 14 napos TTL-je
SELECT cron.schedule('drop-raw-partitions', '17 3 * * 1',
  $$SELECT drop_expired_partitions('ais_message_raw', 14)$$);

-- a vízállás-mérések 90 napos TTL-je
SELECT cron.schedule('drop-water-level-partitions', '23 3 * * 1',
  $$SELECT drop_expired_partitions('water_level', 90)$$);

-- **A `position` partíció-tisztítás megszűnt** (a `0036` migráció) ->
-- **a hajók pozíció-előzménye a `vessel` táblán van** (egy sor hajónként)
-- -> **nincs partíció, nincs TTL, nincs cron-job.**
```

```sql
-- a szerepek (a README 7.3)
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon','public_api','admin_api','app_user_role','editor','admin','etl','api_client']
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
END;
$$;

-- A sessionellenőrzés külön, írásjog nélküli szerepe (0005 migráció).
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_session_reader') THEN
        CREATE ROLE vt_session_reader NOLOGIN NOINHERIT;
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_session_reader;
GRANT SELECT (id, email, role, locale, status, session_token_hash, session_expires_at,
              password_change_required)
    ON app_user TO vt_session_reader;

-- A bejelentkezési limitálás a sessionolvasótól külön szerepet használ.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_login_limiter') THEN
        CREATE ROLE vt_login_limiter NOLOGIN NOINHERIT;
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_login_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON login_attempt_limit TO vt_login_limiter;

-- A feedback-korlátozás külön, csak a saját tábláját kezelő szerepe.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_feedback_limiter') THEN
        CREATE ROLE vt_feedback_limiter NOLOGIN NOINHERIT;
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_feedback_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON feedback_attempt_limit TO vt_feedback_limiter;

-- A watchdog külön, csak-olvasó szerepe (a 6. pont: a superuser jelszó nem
-- kerülhet az API konténerbe) -> a `job_run`, a `data_quality_event`,
-- az `ais_receiver_site` és a `vessel_last_position` nézet olvasása.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_watchdog_reader') THEN
        CREATE ROLE vt_watchdog_reader NOLOGIN NOINHERIT;
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_watchdog_reader;
GRANT SELECT ON job_run, data_quality_event, ais_receiver_site,
    vessel_last_position TO vt_watchdog_reader;
DO $$
BEGIN
    IF to_regclass('public.pg_stat_statements') IS NOT NULL THEN
        EXECUTE 'GRANT SELECT ON public.pg_stat_statements TO vt_watchdog_reader';
    END IF;
END
$$;

-- A szerkesztői feedbackolvasás nem használja a széles editor-szerepet.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_feedback_reader') THEN
        CREATE ROLE vt_feedback_reader NOLOGIN NOINHERIT;
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_feedback_reader;
GRANT SELECT (id, vessel_id, subject, category, body, status, created_at, handled_at)
    ON feedback TO vt_feedback_reader;

-- A mar ellenorzott credentialre korlatozott sessionkiadas kulon szerepe.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_login_session') THEN
        CREATE ROLE vt_login_session NOLOGIN NOINHERIT;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = 'vt_login_session'
          AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
               OR EXISTS (
                   SELECT 1 FROM pg_auth_members m
                   WHERE m.member = r.oid OR m.roleid = r.oid
               ))
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
        WHERE n.nspname = 'public'
          AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_login_session')
          AND a.privilege_type = 'USAGE'
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND has_schema_privilege('vt_login_session', n.oid, 'CREATE')
    ) OR EXISTS (
        SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
        WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_login_session'))
          AND (d.defaclobjtype IN ('r', 'S')
               OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND (
            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
              has_table_privilege(
                'vt_login_session', c.oid,
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
              )
              OR has_any_column_privilege(
                'vt_login_session', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
              )
            ))
            OR (c.relkind = 'S' AND has_sequence_privilege(
              'vt_login_session', c.oid, 'USAGE, SELECT, UPDATE'
            ))
          )
    ) THEN
        RAISE EXCEPTION 'vt_login_session must be a restricted, unprivileged NOLOGIN role';
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_login_session;
GRANT SELECT (id, email, auth_provider, status, role, password_hash, auth_revision),
      UPDATE (session_token_hash, session_expires_at, last_login_at)
    ON app_user TO vt_login_session;
GRANT INSERT (actor_id, action, entity_type, entity_id, after)
    ON audit_log TO vt_login_session;

-- A jelszocsere a sessionkiadastol fuggetlen szerepet igenyel.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_password_change') THEN
        CREATE ROLE vt_password_change NOLOGIN NOINHERIT;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = 'vt_password_change'
          AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
               OR EXISTS (
                   SELECT 1 FROM pg_auth_members m
                   WHERE m.member = r.oid OR m.roleid = r.oid
               ))
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
        WHERE n.nspname = 'public'
          AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_password_change')
          AND a.privilege_type = 'USAGE'
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND has_schema_privilege('vt_password_change', n.oid, 'CREATE')
    ) OR EXISTS (
        SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
        WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_password_change'))
          AND (d.defaclobjtype IN ('r', 'S')
               OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND (
            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
              has_table_privilege(
                'vt_password_change', c.oid,
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
              )
              OR has_any_column_privilege(
                'vt_password_change', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
              )
            ))
            OR (c.relkind = 'S' AND has_sequence_privilege(
              'vt_password_change', c.oid, 'USAGE, SELECT, UPDATE'
            ))
          )
    ) THEN
        RAISE EXCEPTION 'vt_password_change must be a restricted, unprivileged NOLOGIN role';
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_password_change;
GRANT SELECT (id, auth_provider, status, role, password_hash, auth_revision,
              session_token_hash, session_expires_at),
      UPDATE (password_hash, password_change_required, session_token_hash, session_expires_at)
    ON app_user TO vt_password_change;
GRANT INSERT (actor_id, action, entity_type, entity_id, after)
    ON audit_log TO vt_password_change;

-- A fiókletiltas a sessionkiadastol es a jelszocsere szerepetol fuggetlen
-- szerepet igenyel: csak a statuszt (a trigger oldja a sessiont) irhatja.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_user_admin') THEN
        CREATE ROLE vt_user_admin NOLOGIN NOINHERIT;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = 'vt_user_admin'
          AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
               OR EXISTS (
                   SELECT 1 FROM pg_auth_members m
                   WHERE m.member = r.oid OR m.roleid = r.oid
               ))
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
        WHERE n.nspname = 'public'
          AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_user_admin')
          AND a.privilege_type = 'USAGE'
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND has_schema_privilege('vt_user_admin', n.oid, 'CREATE')
    ) OR EXISTS (
        SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
        WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_user_admin'))
          AND (d.defaclobjtype IN ('r', 'S')
               OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND (
            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
              has_table_privilege(
                'vt_user_admin', c.oid,
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
              )
              OR has_any_column_privilege(
                'vt_user_admin', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
              )
            ))
            OR (c.relkind = 'S' AND has_sequence_privilege(
                'vt_user_admin', c.oid, 'USAGE, SELECT, UPDATE'
            ))
          )
    ) THEN
        RAISE EXCEPTION 'vt_user_admin must be a restricted, unprivileged NOLOGIN role';
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_user_admin;
GRANT SELECT (id, auth_provider, status, role, session_token_hash, session_expires_at),
      UPDATE (status, session_token_hash, session_expires_at)
    ON app_user TO vt_user_admin;
GRANT INSERT (actor_id, action, entity_type, entity_id, after)
    ON audit_log TO vt_user_admin;

-- A szerkesztoi hajoadat-iras a publikus olvaso szerepetol fuggetlen
-- szerepet igenyel: a szerkesztheto oszlopokat irhatja, az eredetet
-- rogziti, de a tobbi vessel-adathoz nem nyulhat.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_vessel_editor') THEN
        CREATE ROLE vt_vessel_editor NOLOGIN NOINHERIT;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = 'vt_vessel_editor'
          AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
               OR EXISTS (
                   SELECT 1 FROM pg_auth_members m
                   WHERE m.member = r.oid OR m.roleid = r.oid
               ))
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
        WHERE n.nspname = 'public'
          AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_editor')
          AND a.privilege_type = 'USAGE'
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND has_schema_privilege('vt_vessel_editor', n.oid, 'CREATE')
    ) OR EXISTS (
        SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
        WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_editor'))
          AND (d.defaclobjtype IN ('r', 'S')
               OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND (
            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
              has_table_privilege(
                'vt_vessel_editor', c.oid,
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
              )
              OR has_any_column_privilege(
                'vt_vessel_editor', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
              )
            ))
            OR (c.relkind = 'S' AND has_sequence_privilege(
                'vt_vessel_editor', c.oid, 'USAGE, SELECT, UPDATE'
            ))
          )
    ) THEN
        RAISE EXCEPTION 'vt_vessel_editor must be a restricted, unprivileged NOLOGIN role';
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_vessel_editor;
GRANT SELECT (id, length_m, beam_m, draught_max_m,
              power_kw, engine_description, passenger_capacity, build_year,
              draught_reference, sort_name, category_code,
              slug, status, mmsi, eni, imo, callsign,
              vessel_type_code, operating_area, flag_country_code,
              updated_at),
      -- **a `mmsi`/`eni`/`imo`/`callsign` a `vessel_identifier` kanonikus
      -- ertekbol jon** -> **a BEFORE UPDATE trigger betolti** ->
      -- **a triggerhoz kell a jog**, de az erteket a trigger irja felul.
      -- **A `vessel.eni` OSZLOP NEM LEPTEG** (a `0037` utan) -> **a
      -- GRANT nem hivatkozhat ra**.
      UPDATE (length_m, beam_m, draught_max_m,
              power_kw, engine_description, passenger_capacity, build_year,
              draught_reference, category_code,
              mmsi, eni, imo, callsign, sort_name,
              status, vessel_type_code, operating_area, flag_country_code)
    ON vessel TO vt_vessel_editor;
-- **A `callsign` UPDATE JOG** (a `0037` migracio utan) -> **a javított
-- BEFORE trigger a `NEW.callsign`-t is betolti** (a kanonikus tabla
-- aktiv hivojele) -> **a `0022` migracio csak a `mmsi`, az `eni`, az
-- `imo` oszlopot adott** -> **a trigger nem tudta beirni a hivojelt**
-- -> **a BEFORE trigger elbukott** -> **a szerkesztoi javitas 503-as
-- valasz** -> **a jogot a `0037` adja meg**.
GRANT SELECT (vessel_id, identifier_type, value, valid_to, is_primary,
              origin, valid_from),
      -- **A SZERKESZTOI AZONOSITO-IRAS** (a `0044` migracio) -> **a
      -- regi aktiv sor lezarasa `valid_to`-val es uj sor beszurasa** ->
      -- **a kanonikus tabla a forras, a lapos oszlopokat a trigger
      -- irja**.
      INSERT (vessel_id, identifier_type, value, is_primary,
              origin, valid_from, valid_to),
      UPDATE (valid_to)
    ON vessel_identifier TO vt_vessel_editor;
-- **A hajotipus es az orszag ellenorzese** (a `0044` migracio) -> **a
-- hibas ertek 422 legyen, ne adatbazis-hiba**.
GRANT SELECT (code, category_code, is_self_propelled, operating_area)
    ON vessel_type TO vt_vessel_editor;
GRANT SELECT (code, name_local)
    ON country TO vt_vessel_editor;
-- **Az operator es a kikoto ellenorzese** -> **a hianyzo kapcsolat 422
-- legyen** (a szerkesztő a mező frissítése előtt ellenőrzi az `id`-t).
GRANT SELECT (id)
    ON operator TO vt_vessel_editor;
GRANT SELECT (id)
    ON port TO vt_vessel_editor;
-- **AZ `id` OSZLOP SELECT JOGA** (a `0037` migracio utan) -> **a
-- javított BEFORE trigger a `vessel_identifier` aktiv hivojeleit a
-- `id` szerint rendezve olvassa** (`ORDER BY id DESC`) -> **a `0022`
-- migracio nem adott `id` oszlopjogot** -> **a trigger nem tudott
-- olvasni** -> **a BEFORE trigger elbukott** -> **a szerkesztoi javitas
-- 503-as valasz** -> **a jogot a `0037` adja meg**.
-- **A fordulhato mezok** (a `vessel_i18n`) -> **a `sort_name` a magyar
-- nevebol frissul** -> **a `vessel` `sort_name` oszlopja is kell.**
GRANT SELECT (vessel_id, lang, name, description),
      INSERT (vessel_id, lang, name, description),
      UPDATE (name, description)
    ON vessel_i18n TO vt_vessel_editor;
-- **A nyelvi kod ellenorzese** (hogy a hiba 422 legyen, ne adatbazis-hiba).
GRANT SELECT (code)
    ON language TO vt_vessel_editor;
-- **A hajoengelyek** (a `vessel_cert`) -> **a PostgreSQL-nak nincs
-- oszlopszintu DELETE jog** -> **a torles a tabaszintu DELETE-et
-- igenyli** -> **az API a `vessel_id`-vel is szukiti a torlest.**
GRANT SELECT (id, vessel_id, cert_type, authority, issued_at, expires_at, document_ref),
      INSERT (vessel_id, cert_type, authority, issued_at, expires_at, document_ref)
    ON vessel_cert TO vt_vessel_editor;
GRANT DELETE ON vessel_cert TO vt_vessel_editor;
-- **A hajofenykep** (a `0034` migracio) -> **a szerkeszto feltolti es
-- torli a kepet** -> **a tabaszintu jog kell** (a PostgreSQL-nak nincs
-- oszlopszintu DELETE jog).
GRANT SELECT, INSERT, UPDATE, DELETE ON public.vessel_photo TO vt_vessel_editor;
-- **A konfliktusok** (a F-ADM-09) -> **a nézet a ketto aktualis
-- eredetet mutatja**, a dontes az `is_current` jelolest allitja ->
-- **a `vessel` oszlopra a gyoztes ertek kerul** (a parameter tipusat
-- a PostgreSQL az oszlop tipusa szerint vezeti le).
GRANT SELECT (id, operator_id, home_port_id),
      UPDATE (operator_id, home_port_id)
    ON vessel TO vt_vessel_editor;
GRANT UPDATE (is_current)
    ON vessel_data_origin TO vt_vessel_editor;
GRANT SELECT ON vessel_data_origin_conflicts TO vt_vessel_editor;
-- **A "mindkettő" konfliktusdöntés** -> **a feloldás rögzítése** (a
-- nézet kizárja a feloldott mezőt) -> **a szerkesztő írja és törli**.
GRANT SELECT, INSERT, UPDATE, DELETE
    ON vessel_conflict_resolution TO vt_vessel_editor;
-- **A forras rogzitese** (a `source_id` a `data_source` kodjarabol jon) ->
-- **a forrasok listaja, hogy a szerkeszto ne az azonositot lassa.**
-- (A kapcsolatok javitasanak a joga fent adott: a `0026` migracio.)
GRANT SELECT (source_id),
      INSERT (source_id),
      UPDATE (source_id)
    ON vessel_data_origin TO vt_vessel_editor;
GRANT SELECT (id, code, name, is_primary, active)
    ON data_source TO vt_vessel_editor;
-- **A kezdeményezés (a F-ADM-08) egy `feedback` sor** -> **a
-- szerkeszto a feedback-et olvassa (a kérés tartalma) es a dontessel
-- zarja le** -> **a statusz es a kezeles idobelyege a dontes resze.**
GRANT SELECT (id, vessel_id, subject, category, body, status, created_at, handled_at,
              claimed_values, photo_content, photo_media_type, photo_source,
              photo_rights),
      UPDATE (status, handled_by, handled_at, photo_content, photo_media_type,
              photo_source, photo_rights)
    ON feedback TO vt_vessel_editor;


        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_vessel_import') THEN
                CREATE ROLE vt_vessel_import NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE r.rolname = 'vt_vessel_import'
                  AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
                       OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
                       OR EXISTS (
                           SELECT 1 FROM pg_auth_members m
                           WHERE m.member = r.oid OR m.roleid = r.oid
                       ))
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
                WHERE n.nspname = 'public'
                  AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_import')
                  AND a.privilege_type = 'USAGE'
            ) OR EXISTS (
                SELECT 1 FROM pg_namespace n
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND has_schema_privilege('vt_vessel_import', n.oid, 'CREATE')
            ) OR EXISTS (
                SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
                WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_vessel_import'))
                  AND (d.defaclobjtype IN ('r', 'S')
                       OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
            ) OR EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
                  AND (
                    (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                      has_table_privilege(
                        'vt_vessel_import', c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                      )
                      OR has_any_column_privilege(
                        'vt_vessel_import', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
                      )
                    ))
                    OR (c.relkind = 'S' AND has_sequence_privilege(
                        'vt_vessel_import', c.oid, 'USAGE, SELECT, UPDATE'
                    ))
                  )
            ) THEN
                RAISE EXCEPTION 'vt_vessel_import must be a restricted, unprivileged NOLOGIN role';
            END IF;
        END;
        $$;

-- **A CSV import** (a F-ADM-07) -> **kulon szerep** -> **a hajokat,
-- az azonositokat, az eredeteket es az auditot irhatja** -> **a
-- referenciak (a hajotipus, az uzemetleto) csak olvashato.**
-- **A `vessel.eni` OSZLOP NEM LEPTEG** (a `0037` migracio utan) ->
-- **a GRANT nem hivatkozhat ra** (a PostgreSQL elbukna) -> **az ENI
-- a `vessel_identifier` tablan van** (a `vt_vessel_import` az INSERT
-- jogot már megkapja) -> **a `mmsi`, az `imo` es a `callsign` a
-- trigger miatt kell** -> **ezekre is kell a jog.**
GRANT SELECT (id, eni, slug, sort_name, vessel_type_code, operating_area,
              operator_id, length_m, beam_m, draught_max_m),
      INSERT (eni, slug, sort_name, vessel_type_code, operating_area,
              operator_id, status, verification_level,
              length_m, beam_m, draught_max_m),
      -- **a `sync_vessel_identifiers` trigger a vessel azonositoit
      -- szinkronizalja** -> **ezekre is kell a jog.**
      UPDATE (sort_name, operator_id, length_m, beam_m, draught_max_m,
              mmsi, eni, imo, callsign)
    ON vessel TO vt_vessel_import;
-- **A `callsign` UPDATE JOG** (a `0037` migracio utan) -> **a javított
-- BEFORE trigger a `NEW.callsign`-t is betolti** -> **a `0029`
-- migracio csak a `mmsi`, az `eni`, az `imo` oszlopot adott** ->
-- **a trigger nem tudta beirni a hivojelt** -> **a BEFORE trigger
-- elbukott** -> **a CSV import 503-as valasz** -> **a jogot a `0037`
-- adja meg**.
GRANT SELECT (vessel_id, lang, name, description),
      INSERT (vessel_id, lang, name, description),
      UPDATE (name, description)
    ON vessel_i18n TO vt_vessel_import;
GRANT SELECT (vessel_id, identifier_type, value, is_primary, valid_to),
      INSERT (vessel_id, identifier_type, value, is_primary, origin)
    ON vessel_identifier TO vt_vessel_import;
-- **AZ `id` OSZLOP SELECT JOGA** (a `0037` migracio utan) -> **a
-- javított BEFORE trigger a `vessel_identifier` aktiv hivojeleit a
-- `id` szerint rendezve olvassa** -> **a `0029` migracio nem adott
-- `id` oszlopjogot** -> **a trigger nem tudott olvasni** -> **a BEFORE
-- trigger elbukott** -> **a CSV import 503-as valasz** -> **a jogot a
-- `0037` adja meg**.
GRANT SELECT (vessel_id, field_name, origin, value_snapshot, observed_at,
              confidence, is_current),
      INSERT (vessel_id, field_name, origin, value_snapshot, observed_at,
              confidence, is_current),
      UPDATE (value_snapshot, observed_at, confidence, is_current)
    ON vessel_data_origin TO vt_vessel_import;
GRANT SELECT (code) ON vessel_type TO vt_vessel_import;
GRANT SELECT (id, legal_name) ON operator TO vt_vessel_import;
-- **Az `audit_row_change` trigger** a 'system' aktort az `app_user`
-- tabellabol keresi -> **a szerepnek olvasnia kell.**
GRANT SELECT (id, email) ON app_user TO vt_vessel_import;
GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
    ON audit_log TO vt_vessel_import;

-- A forditasok szerkesztese a hianylistabol: a szoveget a
-- `vt_translation_gap_reader` szándékosan nem latja -> **kulon szerep
-- kell, amely a szoveget irhatja is.**
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_translation_editor') THEN
        CREATE ROLE vt_translation_editor NOLOGIN NOINHERIT;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = 'vt_translation_editor'
          AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
               OR EXISTS (
                   SELECT 1 FROM pg_auth_members m
                   WHERE m.member = r.oid OR m.roleid = r.oid
               ))
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
        WHERE n.nspname = 'public'
          AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_translation_editor')
          AND a.privilege_type = 'USAGE'
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND has_schema_privilege('vt_translation_editor', n.oid, 'CREATE')
    ) OR EXISTS (
        SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
        WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_translation_editor'))
          AND (d.defaclobjtype IN ('r', 'S')
               OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND (
            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
              has_table_privilege(
                'vt_translation_editor', c.oid,
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
              )
              OR has_any_column_privilege(
                'vt_translation_editor', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
              )
            ))
            OR (c.relkind = 'S' AND has_sequence_privilege(
                'vt_translation_editor', c.oid, 'USAGE, SELECT, UPDATE'
            ))
          )
    ) THEN
        RAISE EXCEPTION 'vt_translation_editor must be a restricted, unprivileged NOLOGIN role';
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_translation_editor;
GRANT SELECT (content_key, lang, text, status, author_id, reviewed_by, updated_at),
      INSERT (content_key, lang, text, status, author_id, updated_at),
      UPDATE (text, status, author_id, reviewed_by, updated_at)
    ON content_text TO vt_translation_editor;
GRANT SELECT (key)
    ON content_key TO vt_translation_editor;
GRANT SELECT (code)
    ON language TO vt_translation_editor;
-- **Az `audit_row_change` trigger** a 'system' aktort az `app_user`
-- tabellabol keresi -> **a szerepnek olvasnia kell**.
GRANT SELECT (id, email)
    ON app_user TO vt_translation_editor;
GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
    ON audit_log TO vt_translation_editor;

-- **Az uzemelteto karbantartas kulon szerepe** (a `20261231_0057`
-- migracio) -> **az `operator` es az `operator_i18n` szerkesztheto
-- mezoit irja** -> **csak UPDATE/INSERT, torles nincs** -> **a
-- referencia-ellenorzeshez a `country` es a `language` olvashato**.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vt_operator_editor') THEN
        CREATE ROLE vt_operator_editor NOLOGIN NOINHERIT;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = 'vt_operator_editor'
          AND (r.rolcanlogin OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls OR r.rolinherit
               OR EXISTS (
                   SELECT 1 FROM pg_auth_members m
                   WHERE m.member = r.oid OR m.roleid = r.oid
               ))
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n, LATERAL aclexplode(n.nspacl) a
        WHERE n.nspname = 'public'
          AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = 'vt_operator_editor')
          AND a.privilege_type = 'USAGE'
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace n
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND has_schema_privilege('vt_operator_editor', n.oid, 'CREATE')
    ) OR EXISTS (
        SELECT 1 FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
        WHERE a.grantee IN (0, (SELECT oid FROM pg_roles WHERE rolname = 'vt_operator_editor'))
          AND (d.defaclobjtype IN ('r', 'S')
               OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
          AND (
            (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
              has_table_privilege(
                'vt_operator_editor', c.oid,
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
              )
              OR has_any_column_privilege(
                'vt_operator_editor', c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'
              )
            ))
            OR (c.relkind = 'S' AND has_sequence_privilege(
                'vt_operator_editor', c.oid, 'USAGE, SELECT, UPDATE'
            ))
          )
    ) THEN
        RAISE EXCEPTION 'vt_operator_editor must be a restricted, unprivileged NOLOGIN role';
    END IF;
END;
$$;
GRANT USAGE ON SCHEMA public TO vt_operator_editor;
GRANT SELECT (id, legal_name, country_code, website, founded),
      INSERT (legal_name, country_code, website, founded),
      UPDATE (legal_name, country_code, website, founded)
    ON operator TO vt_operator_editor;
-- **Az uj uzemelteto azonositoja** -> **az `id` identity oszlop** ->
-- **a szekvenciat a szerep hasznalja** (a `20270101_0063` migracio).
GRANT USAGE, SELECT ON SEQUENCE public.operator_id_seq TO vt_operator_editor;
GRANT SELECT (operator_id, lang, display_name, description),
      INSERT (operator_id, lang, display_name, description),
      UPDATE (display_name, description)
    ON operator_i18n TO vt_operator_editor;
GRANT SELECT (code, name_local) ON country TO vt_operator_editor;
GRANT SELECT (code) ON language TO vt_operator_editor;
-- **Az `audit_row_change` trigger** a 'system' aktort az `app_user`
-- tabellabol keresi -> **a szerepnek olvasnia kell**.
GRANT SELECT (id, email)
    ON app_user TO vt_operator_editor;
GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
    ON audit_log TO vt_operator_editor;
-- **Az `ON CONFLICT ... DO UPDATE` miatt a SELECT is kell** ->
-- **a konfliktus-cel egyuttal a `vessel_data_origin` sorokat is olvassa.**
GRANT SELECT (vessel_id, field_name, origin, value_snapshot, observed_at, confidence, is_current),
      INSERT (vessel_id, field_name, origin, value_snapshot, observed_at, confidence, is_current),
      UPDATE (value_snapshot, observed_at, confidence)
    ON vessel_data_origin TO vt_vessel_editor;
-- **Az `audit_row_change` trigger** a `before`/`after` oszlopokat is
-- irja, es a 'system' aktort az `app_user` tabellabol keresi ->
-- **a szerepnek ezekre is kell a jog**.
GRANT SELECT (id, email)
    ON app_user TO vt_vessel_editor;
GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
    ON audit_log TO vt_vessel_editor;

-- a publikus API csak az olvasást és a anonim írást látja
-- **Először mindent visszavonunk** — a `GRANT ... ON ALL TABLES`
-- öröklődne a későbbi migrációkból (a klasszikus hiba).
DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public'
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon', r.tablename);
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM public_api', r.tablename);
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM admin_api', r.tablename);
    END LOOP;
END;
$$;

-- A **`public_api`** szerep: a weboldal DB-kapcsolata.
-- Az `anon` a *felhasználó* (a feedback) — külön szerep, külön jogosultság.
--
-- A publikus olvasás **explicit lista** — NEM `ON ALL TABLES`
-- (az `app_user` password_hash-e és session-hash-e, az
-- `ais_message_raw`, az `audit_log` és a `job_run` így nem publikus).
GRANT SELECT ON vessel, vessel_i18n, vessel_alias, vessel_identifier,
    vessel_type, vessel_type_i18n, vessel_category, vessel_category_i18n, vessel_data_origin,
    vessel_ownership, vessel_cert, vessel_service_period,
    port, port_i18n, berth, terminal, lock, lock_i18n, lock_status,
    operator, operator_i18n,
    basin, basin_i18n, marina, route, route_i18n, route_stop,
    cargo_type, cargo_type_i18n, notice, notice_i18n, notice_type,
    event, event_i18n, event_type, article, article_i18n, article_category,
    content_key, content_text,
    country, waterway, waterway_i18n, river_section, river_section_i18n,
    gauge, gauge_i18n, water_level, data_source
    TO public_api;

-- **Az `admin_api`** (a `06` – szerkesztői-terv §2.1a) — a szerkesztői
-- felület DB-kapcsolata. **A `public_api` NEM olvashatja az
-- `app_user`-t** (a session-hash nem publikus) → **külön szűk szerep**.
--
-- **A `USAGE` a `public` sémára KELL** — különben a szerep nem látja
-- az egyáltalán a táblákat („relation does not exist") → ez a
-- validátor füsttesztje fogta meg (a prof C-4 findingje).
GRANT USAGE ON SCHEMA public TO admin_api;
GRANT USAGE ON SCHEMA public TO public_api;
GRANT USAGE ON SCHEMA public TO anon;
--
-- A `06` §2.1a szerint: a `session_token_hash` és a `session_expires_at`
-- olvasható, a `password_hash` **nem**.
GRANT SELECT (id, email, role, locale, unit_system, status,
               session_token_hash, session_expires_at)
    ON app_user TO admin_api;
-- a belepes a sessiont IRJA (a 06 §2.1 create_session)
GRANT UPDATE (session_token_hash, session_expires_at)
    ON app_user TO admin_api;

-- A `admin_api` a hajodata olvasasa mellett a **szerkesztoi
-- muveleteket** is vegezi (a F-ADM-02) → a hajok, a forrasok, a
-- nevek es a forditasok szinten kezelhetoek.
GRANT SELECT, UPDATE ON vessel, vessel_i18n, vessel_identifier,
    vessel_data_origin, vessel_type, vessel_type_i18n,
    vessel_category, vessel_category_i18n, content_text
    TO admin_api;
GRANT SELECT ON operator, operator_i18n, country, waterway_i18n,
    vessel_verification, vessel_last_position,
    vessel_data_origin_current, vessel_data_origin_conflicts
    TO admin_api;

-- **A NÉZETEKRE** a gronzás **külön kell** — a `GRANT SELECT ON
-- <table>` nem terjed ki a nézetekre (a PostgreSQL a nézetet a
-- definiáló táblák jogosultságait követi, de a `SELECT` közvetlenül
-- a nézetre külön kell).
GRANT SELECT ON vessel_verification, vessel_last_position,
    vessel_data_origin_current, vessel_data_origin_conflicts
    TO public_api;

-- **A `vessel_identifier` SELECT JOGA A `public_api`-nek** (a `0037`
-- migracio utan) -> **a hajoadatlap MOST a `/identifiers` vegpontbol
-- olvas** (a `VesselDetail` API-bol kikerult a lapos
-- `mmsi`/`eni`/`imo`/`callsign`) -> **a `vessel_identifier` a `0001`
-- fagyasztott pillanatkep UTAN jott** (a `0022`/`0029` migracioban)
-- -> **a `GRANT SELECT ON TABLES` (a `0001`-ben) nem fedi le** ->
-- **a `public_api` nem latta a tablat** -> **a `/identifiers` vegpont
-- 403-at adott** -> **a dinamikus hajoadatlap nem toltodott be**.
GRANT SELECT ON vessel_identifier TO public_api;

-- A `position` a `vessel_last_position` nézet alaptáblája — a nézet
-- olvasása a `position` SELECT-jogát is igényli.
-- **A `position` eldobása után** (a `0036` migráció) a
-- `vessel_last_position` nézet a `vessel` táblára mutat -> **a
-- `public_api` a `vessel` SELECT-jogát a `vessel` GRANT-ból kapja**
-- -> **a `position` SELECT-jog megszűnt.**

-- **A hajofenykep** (a `0034` migracio, a `0039` bovites) -> **a publikus API a kepet
-- olvashatja, de a `uploaded_by`-t nem** (az a feltolto belepett
-- felhasznaloja) -> **a `position` is kell** (a fo kep es a galeria
-- megkulonboztetese).
GRANT SELECT (id, vessel_id, position, content, media_type, source, rights, updated_at)
    ON public.vessel_photo TO public_api;

-- Az `anon` **csak** a visszajelzést írhatja (F-DET-11).
-- **A sequence-jogosultság is kell!** — a `feedback.id` GENERATED
-- ALWAYS AS IDENTITY, így az INSERT a `feedback_id_seq` USAGE-ét
-- igényli. Enélkül a `POST /api/v1/feedback` "permission denied"
-- hibával elbukna (a preshaz reviewer C-2 findingje).
GRANT INSERT ON feedback TO anon;
GRANT USAGE ON SEQUENCE feedback_id_seq TO anon;

-- A **`editor`** és az **`admin`**: minden referencia- és fordítási adat.
-- Az `editor` NEM módosíthatja az `app_user`-t (a jelszó-hash) és
-- az `audit_log`-ot (a naplót).
GRANT SELECT, INSERT, UPDATE, DELETE ON vessel, vessel_i18n, vessel_alias,
    vessel_identifier, vessel_data_origin, vessel_cert, vessel_service_period,
    vessel_ownership, vessel_type, vessel_type_i18n,
    vessel_category, vessel_category_i18n,
    port, port_i18n, berth, terminal, lock, lock_i18n,
    basin, basin_i18n, marina, route, route_i18n, route_stop,
    cargo_type, cargo_type_i18n, waterway, waterway_i18n,
    river_section, river_section_i18n, gauge, gauge_i18n,
    content_key, content_text, translation_task,
    notice, notice_i18n, notice_type, event, event_i18n, event_type,
    article, article_i18n, article_category,
    data_source, ais_receiver_site, lock_status, feedback
    TO editor;

-- Az **`admin`**: minden, DE az `audit_log`-ot NEM törölheti
-- (V-C-5) — az audit-nyomvonalat meg kell őrizni. Az `admin`
-- az `audit_log`-ot olvashatja és INSERT-elhet (a trigger miatt),
-- de a DELETE-RE nincs jogosultsága.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO admin;
REVOKE DELETE ON audit_log FROM admin;

-- Az **`etl`**: csak az ingest és az aggregáció (a README 7.3).
-- **Az `audit_log`-ba is írhat** (V-C-3): az `audit_row_change`
-- trigger a `vessel`/`vessel_i18n`/`port`/… módosításakor az
-- `audit_log`-ba ír — ha az `etl` nem tud oda írni, az ingest
-- MINDEN írása elbukik (a trigger hibája megszakítja a statementet).
GRANT SELECT, INSERT, UPDATE ON ais_message_raw, vessel,
    vessel_data_origin, vessel_identifier, job_run, data_quality_event,
    ais_gap, water_level TO etl;
GRANT INSERT ON audit_log TO etl;

-- Az **`app_user`** (a bejelentkezett felhasználó): a saját adatai.
-- **P1-30: a szerepnek volt a null gronzasa** — most van:
-- a felhasznalo a sajat profiljat olvashatja es módosithatja, de
-- az `app_user` TOBB sorát nem (a `WHERE id = current_user_id()`
-- a DB-szintu szűrés helyett a sessionben beállított
-- `app.user_id`-vel mukodik — a lásd §9.1).
GRANT SELECT, UPDATE ON app_user TO app_user_role;

-- Az **`api_client`** (R5, a B2B API): a szűk kimenetre való
-- olvasás. **R1-ben nincs B2B API**, de a szerep a semát
-- elhelyezi (a gronzas az R5-ben lesz konkrét).
GRANT SELECT ON vessel, vessel_i18n, port, port_i18n
    TO api_client;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO editor, admin, etl;

-- **A jövőbeli táblák** alapértelmezett jogosultsága — enélkül egy
-- új migrációban hozzáadott tábla automatikusan jogosítatlan marad
-- (a `GRANT ON ALL TABLES` csak egyszer futtatva fedi le).
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO public_api;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO editor;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO admin;

-- A loginlimiter nem része a széles táblajogosultságoknak.
REVOKE ALL ON login_attempt_limit FROM
    PUBLIC, anon, public_api, admin_api, app_user_role, editor, admin, etl, api_client;
REVOKE ALL ON feedback_attempt_limit FROM
    PUBLIC, anon, public_api, admin_api, app_user_role, editor, admin, etl, api_client;
-- A jovobeli node-regisztracio sajat, szuk jogosultsagot igenyel.
REVOKE ALL ON ais_contributor, ais_receiver_node FROM
    PUBLIC, anon, public_api, admin_api, app_user_role, editor, admin, etl, api_client;
REVOKE ALL ON SEQUENCE ais_contributor_id_seq, ais_receiver_node_id_seq FROM
    PUBLIC, anon, public_api, admin_api, app_user_role, editor, admin, etl, api_client;
```

```sql
-- A WAL-archivum a PITR alapja (a postgresql.conf-ban, nem a DB-ben)
-- archive_mode = on
-- archive_command = 'test ! -f /backup/wal/%f && cp %p /backup/wal/%f'
```

```sql
-- =====================================================================
-- A REFERENCIAADATOK (a seed)
--
-- A schema hasznalhato-e a seed nelkul? NEM: a `vessel_type_i18n`,
-- a `vessel_i18n`, a `port_i18n` stb. mind a `language`-re mutat,
-- es a `vessel.vessel_type_code` a `vessel_type`-ra. A seed nelkul
-- a DB ures marad, es az ingest (a `vessel_type_code` kitoltes) elhal.
--
-- A `language` a legfontosabb: a `vessel_type_i18n` (a hajotipus
-- magyar neve), a `vessel_i18n` (a hajo neve) es a `content_text`
-- mind ezen keresztul fordul a nyelvre.
-- =====================================================================

INSERT INTO language (code, name_native, name_en, is_rtl)
VALUES ('hu', 'magyar', 'Hungarian', false),
       ('en', 'English', 'English', false),
       ('de', 'Deutsch', 'German', false);

-- A rendszeraktor (az audit-trigger `actor_id`-ja; a `0032` migracio
-- is pótolja az Alembic-lancban). A `password_hash` NULL -> a
-- `system` providerhez a CHECK nem kovetel -> a rendszeraktor nem tud
-- bejelentkezni.
INSERT INTO app_user (email, display_name, role, auth_provider, password_hash)
VALUES ('system@vessel-tracker.local', 'System', 'admin', 'system', NULL)
ON CONFLICT (email) DO NOTHING;

-- A vizszonyatok (a 02-es terv 4.1a sza szerint: a szamok a
-- hivatkozott oszlopok)
INSERT INTO data_source
    (code, name, provider, license_type, license_ref, coverage_desc,
     quality_tier, is_primary, active)
VALUES ('own-ais-budapest', 'Sajat AIS-vevo (budapest)',
        'vessel-tracker', 'own', NULL,
        'Budapest, a Duna belso szakasza', 'a', true, true),
       ('own-ais-', 'Sajat AIS-vevo (tovabbi helyszinek)',
        'vessel-tracker', 'own', NULL,
        'A vevohalozat tovabbi telephelyei', 'a', false, true),
       ('operator-claim', 'Uzemeltetoi kozles',
        'a hajok uzemeltetoi', 'contractual', NULL,
        'Az uzemeltetok altal adott adatok', 'b', false, true),
       ('official', 'Hivatalos forras',
        'a hajozasi hatosagok', 'public', NULL,
        'A hivatalos nyilvantartasok', 'a', true, true),
       ('editorial', 'Szerkesztoi',
        'a vessel-tracker szerkesztoi', 'own', NULL,
        'A szerkesztoi munkaja', 'c', false, true);

-- A countries (a MMSI elolagja -> orszag; a 03-as terv szerint)
--
-- MEGJEGYZES: a `country` tablaban NINCS mmsi-prefix oszlop -> az
-- MMSI -> orszag meghatarozasa a `vessel_identifier`-ben (a 02-es
-- terv 5.3) vagy egy kod-tabla segitsegevel tortenik. A `HU` a
-- magyarorszagi, a `DUNA-UPPER` stb. a vizszonyati orszagok.
INSERT INTO country (code, name_local, eu_member)
VALUES ('HU', 'Magyarorszag', true),
       ('AT', 'Ausztria', true),
       ('DE', 'Nemetorszag', true),
       ('NL', 'Hollandia', true),
       ('FI', 'Finnorszag', true),
       ('FR', 'Franciaorszag', true),
       ('LU', 'Luxemburg', true),
       ('UA', 'Ukrajna', false),
       ('HR', 'Horvatorszag', true),
       ('RO', 'Romania', true),
       ('SK', 'Szlovakia', true),
       ('BG', 'Bulgaria', true),
       ('RS', 'Szerbia', false),
       ('SI', 'Szlovenia', true),
       ('BA', 'Bosznia-Hercegovina', false),
       ('GB', 'Egyesult Kiralysag', false),
       ('NO', 'Norvegia', true),
       ('SE', 'Svedorszag', true),
       ('DK', 'Dania', true),
       ('CH', 'Svájc', true),
       ('IT', 'Olaszorszag', true),
       ('CZ', 'Csehorszag', true),
       ('PL', 'Lengyelorszag', true),
       ('MD', 'Moldova', false);

-- A vizszonyatok (a foldrajzi nevtar: az elnevezesek es a szakaszok)
INSERT INTO waterway (code, waterway_type, length_km, is_active)
VALUES ('DUNA', 'main', 2850.0, true),
       ('BALATON', 'lake', 79.7, true);

INSERT INTO waterway_i18n (waterway_id, lang, name, description)
SELECT w.id, v.lang, v.name, v.description
FROM (VALUES
    ('DUNA', 'hu', 'Duna', 'A Duna folyó'),
    ('DUNA', 'en', 'Danube', 'The Danube river'),
    ('DUNA', 'de', 'Donau', 'Die Donau'),
    ('BALATON', 'hu', 'Balaton', 'A Balaton tó'),
    ('BALATON', 'en', 'Lake Balaton', 'Lake Balaton'),
    ('BALATON', 'de', 'Balaton', 'Der Balaton')
) AS v(waterway_code, lang, name, description)
JOIN waterway w ON w.code = v.waterway_code;

-- Az AIS vevo telephelye (a bud01 — a watchdog A3 heartbeatjenek celja;
-- a 0051 migracio is beszurja)
INSERT INTO ais_receiver_site (code, name, waterway_id, status, source_id)
SELECT 'bud01', 'Budapest - bud01', w.id, 'active', s.id
FROM waterway w, data_source s
WHERE w.code = 'DUNA' AND s.code = 'own-ais-budapest'
ON CONFLICT (code) DO NOTHING;

-- A folyoszakaszok (a `river_section` — a hajok hazai szakasza)
INSERT INTO river_section
    (waterway_id, code, km_from, km_to, country_code, risk_level, max_draft_m, fairway_code)
SELECT w.id, v.code, v.km_from, v.km_to, 'HU', v.risk, v.draft, NULL
FROM (VALUES
    ('DUNA-01', 'DUNA', 1650.0, 1660.0, 'low', 9.0),
    ('DUNA-02', 'DUNA', 1660.0, 1690.0, 'low', 9.0),
    ('DUNA-03', 'DUNA', 1690.0, 1720.0, 'low', 8.5),
    ('DUNA-04', 'DUNA', 1720.0, 1750.0, 'low', 8.5),
    ('DUNA-05', 'DUNA', 1750.0, 1780.0, 'medium', 6.0),
    ('DUNA-06', 'DUNA', 1780.0, 1810.0, 'medium', 6.0),
    ('BAL-01', 'BALATON', 0.0, 15.0, 'low', 4.0),
    ('BAL-02', 'BALATON', 15.0, 40.0, 'low', 4.0),
    ('BAL-03', 'BALATON', 40.0, 60.0, 'low', 4.0),
    ('BAL-04', 'BALATON', 60.0, 75.0, 'low', 3.5),
    ('BAL-05', 'BALATON', 75.0, 95.0, 'low', 3.5)
) AS v(code, waterway_code, km_from, km_to, risk, draft)
JOIN waterway w ON w.code = v.waterway_code;

INSERT INTO river_section_i18n (river_section_id, lang, name, description)
SELECT r.id, v.lang, v.name, v.description
FROM (VALUES
    ('DUNA-06', 'hu', 'Baja - Mohács', NULL),
    ('DUNA-06', 'en', 'Baja - Mohács', NULL),
    ('DUNA-06', 'de', 'Baja - Mohács', NULL),
    ('DUNA-05', 'hu', 'Szekszárd - Baja', NULL),
    ('DUNA-05', 'en', 'Szekszárd - Baja', NULL),
    ('DUNA-05', 'de', 'Szekszárd - Baja', NULL),
    ('DUNA-04', 'hu', 'Dunaföldvár - Szekszárd', NULL),
    ('DUNA-04', 'en', 'Dunaföldvár - Szekszárd', NULL),
    ('DUNA-04', 'de', 'Dunaföldvár - Szekszárd', NULL),
    ('DUNA-03', 'hu', 'Adony - Dunaföldvár', NULL),
    ('DUNA-03', 'en', 'Adony - Dunaföldvár', NULL),
    ('DUNA-03', 'de', 'Adony - Dunaföldvár', NULL),
    ('DUNA-02', 'hu', 'Csepel - Adony', NULL),
    ('DUNA-02', 'en', 'Csepel - Adony', NULL),
    ('DUNA-02', 'de', 'Csepel - Adony', NULL),
    ('DUNA-01', 'hu', 'Budapest - Csepel', NULL),
    ('DUNA-01', 'en', 'Budapest - Csepel', NULL),
    ('DUNA-01', 'de', 'Budapest - Csepel', NULL),
    ('BAL-05', 'hu', 'Szarvas', NULL),
    ('BAL-05', 'en', 'Szarvas', NULL),
    ('BAL-05', 'de', 'Szarvas', NULL),
    ('BAL-04', 'hu', 'Tihany', NULL),
    ('BAL-04', 'en', 'Tihany', NULL),
    ('BAL-04', 'de', 'Tihany', NULL),
    ('BAL-03', 'hu', 'Balatonfűred', NULL),
    ('BAL-03', 'en', 'Balatonfűred', NULL),
    ('BAL-03', 'de', 'Balatonfűred', NULL),
    ('BAL-02', 'hu', 'Siófok', NULL),
    ('BAL-02', 'en', 'Siófok', NULL),
    ('BAL-02', 'de', 'Siófok', NULL),
    ('BAL-01', 'hu', 'Keszthely', NULL),
    ('BAL-01', 'en', 'Keszthely', NULL),
    ('BAL-01', 'de', 'Keszthely', NULL)
) AS v(code, lang, name, description)
JOIN river_section r ON r.code = v.code;

-- A medencek (a `basin` — a hajok medenceje)
--
-- A `basin.name_key` a `content_key`-re mutat (nem egy i18n-tabla),
-- ezert a kulcsokat a `content_key` seed-ben kell elhozni (a
-- `content_key` a UI-szovegek, a rendszeruzenetek es a sugo taroloja
-- a README 4.2 szerint).
INSERT INTO content_key (key, domain, description, source_lang, is_placeholder)
VALUES ('basin.duna_upper', 'ui', 'A Felső-Duna medence neve', 'hu', false),
       ('basin.duna_middle', 'ui', 'A Középső-Duna medence neve', 'hu', false),
       ('basin.duna_lower', 'ui', 'Az Alsó-Duna medence neve', 'hu', false),
       ('basin.balaton', 'ui', 'A Balatoni medence neve', 'hu', false);

-- A medence-nevek szovege (a `content_key`-ekhez harom nyelven) ->
-- a `content-report` ne jelezze hianyzonak. A rendszeraktor a
-- lektor (a `reviewed_by` a `content-report` feltetele).
INSERT INTO content_text (content_key, lang, text, status, author_id, reviewed_by)
SELECT v.key, v.lang, v.text, 'published', u.id, u.id
FROM (VALUES
    ('basin.duna_upper', 'hu', 'Felső-Duna'),
    ('basin.duna_upper', 'en', 'Upper Danube'),
    ('basin.duna_upper', 'de', 'Obere Donau'),
    ('basin.duna_middle', 'hu', 'Középső-Duna'),
    ('basin.duna_middle', 'en', 'Middle Danube'),
    ('basin.duna_middle', 'de', 'Mittlere Donau'),
    ('basin.duna_lower', 'hu', 'Alsó-Duna'),
    ('basin.duna_lower', 'en', 'Lower Danube'),
    ('basin.duna_lower', 'de', 'Untere Donau'),
    ('basin.balaton', 'hu', 'Balatoni medence'),
    ('basin.balaton', 'en', 'Lake Balaton basin'),
    ('basin.balaton', 'de', 'Balatonbecken')
) AS v(key, lang, text)
JOIN app_user u ON u.email = 'system@vessel-tracker.local'
ON CONFLICT (content_key, lang) DO NOTHING;

INSERT INTO basin (waterway_id, code, name_key, geo_extent)
SELECT w.id, v.code, v.name_key, NULL
FROM (VALUES
    ('DUNA-UPPER', 'DUNA', 'basin.duna_upper'),
    ('DUNA-MIDDLE', 'DUNA', 'basin.duna_middle'),
    ('DUNA-LOWER', 'DUNA', 'basin.duna_lower'),
    ('BALATON', 'BALATON', 'basin.balaton')
) AS v(code, waterway_code, name_key)
JOIN waterway w ON w.code = v.waterway_code;

-- A `basin_i18n`-nek NINCS description oszlopa (a 02-es terv 5.3)
INSERT INTO basin_i18n (basin_id, lang, name)
SELECT b.id, v.lang, v.name
FROM (VALUES
    ('DUNA-LOWER', 'hu', 'Alsó-Duna'),
    ('DUNA-LOWER', 'en', 'Lower Danube'),
    ('DUNA-LOWER', 'de', 'Untere Donau'),
    ('DUNA-MIDDLE', 'hu', 'Középső-Duna'),
    ('DUNA-MIDDLE', 'en', 'Middle Danube'),
    ('DUNA-MIDDLE', 'de', 'Mittlere Donau'),
    ('DUNA-UPPER', 'hu', 'Felső-Duna'),
    ('DUNA-UPPER', 'en', 'Upper Danube'),
    ('DUNA-UPPER', 'de', 'Obere Donau'),
    ('BALATON', 'hu', 'Balatoni medence'),
    ('BALATON', 'en', 'Lake Balaton basin'),
    ('BALATON', 'de', 'Balatonbecken')
) AS v(code, lang, name)
JOIN basin b ON b.code = v.code;

-- A teherfajtak (a `cargo_type` — a hajok rakomanya)
INSERT INTO cargo_type (code, nst_code, adn_code, imdg_code, is_bulk, is_container)
VALUES ('GENERAL', 'GENERAL', NULL, NULL, false, false),
       ('BULK', 'BULK', NULL, NULL, true, false),
       ('LIQUID', 'LIQUID', NULL, NULL, true, false),
       ('CONTAINER', 'CONTAINER', NULL, NULL, false, true),
       ('RO_RO', 'RO_RO', NULL, NULL, false, false),
       ('PASSENGER', NULL, NULL, NULL, false, false),
       ('EMPTY', NULL, NULL, NULL, false, false),
       ('MIXED', 'MIXED', NULL, NULL, true, false);

INSERT INTO cargo_type_i18n (cargo_type_code, lang, name, description)
VALUES
    ('BULK', 'hu', 'Száraz teher', NULL),
    ('BULK', 'en', 'dry cargo', NULL),
    ('BULK', 'de', 'Trockenfracht', NULL),
    ('CONTAINER', 'hu', 'Konténer', NULL),
    ('CONTAINER', 'en', 'container', NULL),
    ('CONTAINER', 'de', 'Container', NULL),
    ('EMPTY', 'hu', 'Üres', NULL),
    ('EMPTY', 'en', 'empty', NULL),
    ('EMPTY', 'de', 'Leer', NULL),
    ('GENERAL', 'hu', 'Általános teher', NULL),
    ('GENERAL', 'en', 'general cargo', NULL),
    ('GENERAL', 'de', 'Allgemeine Fracht', NULL),
    ('LIQUID', 'hu', 'Folyadék', NULL),
    ('LIQUID', 'en', 'liquid', NULL),
    ('LIQUID', 'de', 'Flüssigfracht', NULL),
    ('MIXED', 'hu', 'Vegyes', NULL),
    ('MIXED', 'en', 'mixed', NULL),
    ('MIXED', 'de', 'Gemischt', NULL),
    ('PASSENGER', 'hu', 'Utas', NULL),
    ('PASSENGER', 'en', 'passenger', NULL),
    ('PASSENGER', 'de', 'Fahrgäste', NULL),
    ('RO_RO', 'hu', 'Ro-ro', NULL),
    ('RO_RO', 'en', 'ro-ro', NULL),
    ('RO_RO', 'de', 'Ro-Ro', NULL);

-- Az uzemeltetok (a `operator` — a hajok uzemeltetoi)
INSERT INTO operator (legal_name, country_code, website, founded)
VALUES
    ('Magyarországi Állami Hajózási Társaság', 'HU', 'https://mahab.hu', 1946),
    ('Budapesti Hajózási Zártkörűen Működő Részvénytársaság', 'HU', NULL, 1850),
    ('Fonyódi Hajózati Zártkörűen Működő Részvénytársaság', 'HU', NULL, 1969),
    ('Balatoni Hajózási Zártkörűen Működő Részvénytársaság', 'HU', NULL, 1970),
    ('Hajózási Szolgáltatók', 'HU', NULL, NULL);

-- Az uzemeltetonek nincs stabil kulcs-oszlopa -> a nevet hasznaljuk
-- az i18n-tablaban a `legal_name` alapjan (a 03-as terv szerint a
-- `operator` a `vessel.operator_id`-re mutat, nem a kodra).
-- Az `operator_i18n` oszlopa `display_name` (nem `name`) — a 02-es
-- terv 5.3 szerint az üzemeltetőnek nincs külön "neve", csak a
-- megjelenített neve.
INSERT INTO operator_i18n (operator_id, lang, display_name, description)
SELECT o.id, v.lang, v.display_name, v.description
FROM (VALUES
    ('Magyarországi Állami Hajózási Társaság', 'hu', 'MAHAB', NULL),
    ('Magyarországi Állami Hajózási Társaság', 'en', 'MAHAB', NULL),
    ('Magyarországi Állami Hajózási Társaság', 'de', 'MAHAB', NULL),
    ('Budapesti Hajózási Zártkörűen Működő Részvénytársaság', 'hu', 'BAH', NULL),
    ('Budapesti Hajózási Zártkörűen Működő Részvénytársaság', 'en', 'BAH', NULL),
    ('Budapesti Hajózási Zártkörűen Működő Részvénytársaság', 'de', 'BAH', NULL),
    ('Fonyódi Hajózati Zártkörűen Működő Részvénytársaság', 'hu', 'Fonyódi Hajózati Zrt.', NULL),
    ('Fonyódi Hajózati Zártkörűen Működő Részvénytársaság', 'en', 'Fonyódi Hajózati Zrt.', NULL),
    ('Fonyódi Hajózati Zártkörűen Működő Részvénytársaság', 'de', 'Fonyódi Hajózati Zrt.', NULL),
    ('Balatoni Hajózási Zártkörűen Működő Részvénytársaság', 'hu', 'Balatoni Hajózási Zrt.', NULL),
    ('Balatoni Hajózási Zártkörűen Működő Részvénytársaság', 'en', 'Balatoni Hajózási Zrt.', NULL),
    ('Balatoni Hajózási Zártkörűen Működő Részvénytársaság', 'de', 'Balatoni Hajózási Zrt.', NULL),
    ('Hajózási Szolgáltatók', 'hu', 'Hajózási Szolgáltatók', NULL),
    ('Hajózási Szolgáltatók', 'en', 'Hajózási Szolgáltatók', NULL),
    ('Hajózási Szolgáltatók', 'de', 'Schifffahrtsdienstleister', NULL)
) AS v(legal_name, lang, display_name, description)
JOIN operator o ON o.legal_name = v.legal_name;

-- =====================================================================

-- A hajótípus-kódok referenciatáblája (a seed).
--
-- Az `ais_type_code` a **nemzetközi AIS típuskód** (a SOLAS 1–99 és
-- a belvízi UNECE-ERI 8000–8519). A mérés (2026-11-22, a bud01
-- vevő) **15-féle** kódot mutatott:
--
--   8444 (15 hajó)  8443 (14)  8440 (11)  8000 (8)  60 (8)  69 (7)
--   80 (3)  8450 (3)  0 (1)  90 (1)  51 (2)  8430 (1)  8460 (1)
--   8220 (1)  + 2 null
--
-- A 8xxx-as sorozat a **belvízi (ERI) kódrendszer** — az UNECE
-- SC.3/WP.3 egyezmény és a CESNI ITU-R M.1371 kiegészítése; az
-- 1–99-es a SOLAS (nemzetközi) kódok.
--
-- A magyar nevek a `vessel_type_i18n` táblába mennek (a `lang='hu'`).
--
-- FORRÁS: ECE/TRANS/SC.3/WP.3/2020/22 (az UN–IMO hajótípus-
-- megfeleltetés) + a CESNI L_dir_syst_auto_ident_en_1.pdf.
--
-- **A `vessel.vessel_type_code` FK-ja erre mutat** — a seed nelkul
-- az ingest (a hajotipus kitoltes) elhalna.

-- A megjelenítési hajókategóriák (a gyűjtőkategóriák) -> **a
-- megjelenítés ezt mutatja**, a pontos hajótípus-kód a műszaki
-- adatokban marad.
INSERT INTO vessel_category (code, sort_order)
VALUES
    ('cruise_ship', 10),
    ('passenger_ship', 20),
    ('ferry', 30),
    ('cargo_ship', 40),
    ('tanker', 50),
    ('tug', 60),
    ('pusher', 70),
    ('barge', 80),
    ('service_ship', 90),
    ('fishing_ship', 100),
    ('pleasure_craft', 110),
    ('floating_object', 120),
    ('unknown', 130);

INSERT INTO vessel_category_i18n (category_code, lang, name, description)
VALUES
    ('cruise_ship', 'hu', 'szállodahajó', NULL),
    ('cruise_ship', 'en', 'cruise ship', NULL),
    ('cruise_ship', 'de', 'Flusskreuzfahrtschiff', NULL),
    ('passenger_ship', 'hu', 'személyhajó', NULL),
    ('passenger_ship', 'en', 'passenger ship', NULL),
    ('passenger_ship', 'de', 'Fahrgastschiff', NULL),
    ('ferry', 'hu', 'komp', NULL),
    ('ferry', 'en', 'ferry', NULL),
    ('ferry', 'de', 'Fähre', NULL),
    ('cargo_ship', 'hu', 'teherhajó', NULL),
    ('cargo_ship', 'en', 'cargo ship', NULL),
    ('cargo_ship', 'de', 'Frachtschiff', NULL),
    ('tanker', 'hu', 'tankhajó', NULL),
    ('tanker', 'en', 'tanker', NULL),
    ('tanker', 'de', 'Tankschiff', NULL),
    ('tug', 'hu', 'vontató', NULL),
    ('tug', 'en', 'tug', NULL),
    ('tug', 'de', 'Schlepper', NULL),
    ('pusher', 'hu', 'tolóhajó', NULL),
    ('pusher', 'en', 'pusher', NULL),
    ('pusher', 'de', 'Schubschiff', NULL),
    ('barge', 'hu', 'uszály', NULL),
    ('barge', 'en', 'barge', NULL),
    ('barge', 'de', 'Schubleichter', NULL),
    ('service_ship', 'hu', 'szolgálati hajó', NULL),
    ('service_ship', 'en', 'service vessel', NULL),
    ('service_ship', 'de', 'Dienstschiff', NULL),
    ('fishing_ship', 'hu', 'halászhajó', NULL),
    ('fishing_ship', 'en', 'fishing vessel', NULL),
    ('fishing_ship', 'de', 'Fischereifahrzeug', NULL),
    ('pleasure_craft', 'hu', 'kedvtelési hajó', NULL),
    ('pleasure_craft', 'en', 'pleasure craft', NULL),
    ('pleasure_craft', 'de', 'Freizeitboot', NULL),
    ('floating_object', 'hu', 'úszó létesítmény', NULL),
    ('floating_object', 'en', 'floating object', NULL),
    ('floating_object', 'de', 'schwimmendes Objekt', NULL),
    ('unknown', 'hu', 'ismeretlen vagy egyéb', NULL),
    ('unknown', 'en', 'unknown or other', NULL),
    ('unknown', 'de', 'Unbekannt oder Sonstiges', NULL);

INSERT INTO vessel_type
    (code, ais_type_code, cargo_category, is_self_propelled, operating_area, category_code)
VALUES
    ('UNKNOWN', NULL, NULL, true, 'duna', 'unknown'),
    ('ERI_8000', 8000, NULL, true, 'duna', 'unknown'),
    ('ERI_8010', 8010, 'general', true, 'duna', 'cargo_ship'),
    ('ERI_8020', 8020, 'liquid', true, 'duna', 'tanker'),
    ('ERI_8021', 8021, 'liquid', true, 'duna', 'tanker'),
    ('ERI_8022', 8022, 'liquid', true, 'duna', 'tanker'),
    ('ERI_8023', 8023, 'dry', true, 'duna', 'tanker'),
    ('ERI_8030', 8030, 'container', true, 'duna', 'cargo_ship'),
    ('ERI_8040', 8040, 'gas', true, 'duna', 'tanker'),
    ('ERI_8050', 8050, 'general', true, 'duna', 'cargo_ship'),
    ('ERI_8060', 8060, 'liquid', true, 'duna', 'tanker'),
    ('ERI_8070', 8070, 'general', true, 'duna', 'cargo_ship'),
    ('ERI_8080', 8080, 'mixed', true, 'duna', 'cargo_ship'),
    ('ERI_8090', 8090, 'general', true, 'duna', 'cargo_ship'),
    ('ERI_8100', 8100, 'mixed', true, 'duna', 'cargo_ship'),
    ('ERI_8110', 8110, 'general', true, 'duna', 'tug'),
    ('ERI_8120', 8120, 'liquid', true, 'duna', 'tug'),
    ('ERI_8130', 8130, 'general', false, 'duna', 'tug'),
    ('ERI_8140', 8140, 'mixed', false, 'duna', 'tug'),
    ('ERI_8150', 8150, 'general', false, 'duna', 'barge'),
    ('ERI_8160', 8160, 'liquid', false, 'duna', 'barge'),
    ('ERI_8161', 8161, 'liquid', false, 'duna', 'barge'),
    ('ERI_8162', 8162, 'liquid', false, 'duna', 'barge'),
    ('ERI_8163', 8163, 'dry', false, 'duna', 'barge'),
    ('ERI_8170', 8170, 'container', false, 'duna', 'barge'),
    ('ERI_8180', 8180, 'gas', false, 'duna', 'barge'),
    ('ERI_8210', 8210, 'general', true, 'duna', 'pusher'),
    ('ERI_8220', 8220, 'general', true, 'duna', 'pusher'),
    ('ERI_8230', 8230, 'general', true, 'duna', 'pusher'),
    ('ERI_8240', 8240, 'general', true, 'duna', 'pusher'),
    ('ERI_8250', 8250, 'general', true, 'duna', 'pusher'),
    ('ERI_8260', 8260, 'general', true, 'duna', 'pusher'),
    ('ERI_8270', 8270, 'general', true, 'duna', 'pusher'),
    ('ERI_8280', 8280, 'general', true, 'duna', 'pusher'),
    ('ERI_8290', 8290, 'general', true, 'duna', 'pusher'),
    ('ERI_8310', 8310, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8320', 8320, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8330', 8330, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8340', 8340, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8350', 8350, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8360', 8360, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8370', 8370, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8380', 8380, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8390', 8390, 'liquid', true, 'duna', 'pusher'),
    ('ERI_8400', 8400, NULL, true, 'duna', 'tug'),
    ('ERI_8410', 8410, NULL, true, 'duna', 'tug'),
    ('ERI_8420', 8420, NULL, true, 'duna', 'tug'),
    ('ERI_8430', 8430, NULL, true, 'duna', 'pusher'),
    ('ERI_8440', 8440, 'passenger', true, 'duna', 'passenger_ship'),
    ('ERI_8441', 8441, 'passenger', true, 'duna', 'ferry'),
    ('ERI_8442', 8442, 'passenger', true, 'duna', 'service_ship'),
    ('ERI_8443', 8443, 'passenger', true, 'duna', 'cruise_ship'),
    ('ERI_8444', 8444, 'passenger', true, 'duna', 'passenger_ship'),
    ('ERI_8445', 8445, 'passenger', true, 'duna', 'passenger_ship'),
    ('ERI_8446', 8446, 'passenger', true, 'duna', 'passenger_ship'),
    ('ERI_8447', 8447, 'passenger', true, 'duna', 'cruise_ship'),
    ('ERI_8448', 8448, 'passenger', true, 'duna', 'passenger_ship'),
    ('ERI_8450', 8450, 'service', true, 'duna', 'service_ship'),
    ('ERI_8451', 8451, 'service', true, 'duna', 'service_ship'),
    ('ERI_8452', 8452, 'service', true, 'duna', 'service_ship'),
    ('ERI_8453', 8453, 'service', true, 'duna', 'service_ship'),
    ('ERI_8454', 8454, 'service', true, 'duna', 'service_ship'),
    ('ERI_8460', 8460, 'service', true, 'duna', 'service_ship'),
    ('ERI_8470', 8470, NULL, false, 'duna', 'floating_object'),
    ('ERI_8480', 8480, NULL, true, 'duna', 'fishing_ship'),
    ('ERI_8490', 8490, 'liquid', true, 'duna', 'tanker'),
    ('ERI_8500', 8500, 'liquid', false, 'duna', 'barge'),
    ('ERI_8510', 8510, NULL, false, 'duna', 'floating_object'),
    ('SOLAS_30', 30, 'fishing', true, 'duna', 'fishing_ship'),
    ('SOLAS_33', 33, 'service', true, 'duna', 'service_ship'),
    ('SOLAS_31', 31, 'towing', true, 'duna', 'tug'),
    ('SOLAS_35', 35, 'military', true, 'duna', 'service_ship'),
    ('SOLAS_36', 36, 'passenger', true, 'duna', 'pleasure_craft'),
    ('SOLAS_37', 37, 'passenger', true, 'duna', 'pleasure_craft'),
    ('SOLAS_40', 40, 'general', true, 'duna', 'passenger_ship'),
    ('SOLAS_41', 41, 'container', true, 'duna', 'cargo_ship'),
    ('SOLAS_42', 42, 'liquid', true, 'duna', 'tanker'),
    ('SOLAS_43', 43, 'container', true, 'duna', 'cargo_ship'),
    ('SOLAS_44', 44, 'container', true, 'duna', 'cargo_ship'),
    ('SOLAS_45', 45, 'general', true, 'duna', 'cargo_ship'),
    ('SOLAS_50', 50, 'service', true, 'duna', 'service_ship'),
    ('SOLAS_51', 51, 'service', true, 'duna', 'service_ship'),
    ('SOLAS_52', 52, 'general', true, 'duna', 'tug'),
    ('SOLAS_53', 53, 'passenger', true, 'duna', 'service_ship'),
    ('SOLAS_55', 55, 'service', true, 'duna', 'service_ship'),
    ('SOLAS_58', 58, 'passenger', true, 'duna', 'service_ship'),
    ('SOLAS_60', 60, 'passenger', true, 'duna', 'passenger_ship'),
    ('SOLAS_70', 70, 'general', true, 'duna', 'cargo_ship'),
    ('SOLAS_79', 79, 'general', true, 'duna', 'cargo_ship'),
    ('SOLAS_80', 80, 'liquid', true, 'duna', 'tanker'),
    ('SOLAS_89', 89, 'liquid', true, 'duna', 'tanker'),
    ('SOLAS_90', 90, NULL, true, 'duna', 'unknown'),
    ('SOLAS_99', 99, NULL, true, 'duna', 'unknown');

-- A hajotipus-nevek harom nyelven (a `vessel_type_i18n`)
--
-- **A seed a migraciok vegallapotat tartalmazza** (a `0031` az angol, a
-- `0038` a magyar nevek javitasa, a `0043` a nemet nevek + a magyar
-- SOLAS-javitasok, a `0046` a forditas-javitasok) -> **a forrasbol dolgozo
-- eszkozok (`load_state.py`, `load_measurement.py`, a
-- `make_type_case.py`) ugyanazt a keszletet latjak, mint egy migralt DB.**
-- Az angol nevek forrasa a CESNI angol hajtotipus-lista (a belvizi
-- ERI-kodok) es az UN-IMO hajtotipus-megfeleltetes (a SOLAS-kodok).
INSERT INTO vessel_type_i18n (vessel_type_code, lang, name, description)
VALUES
    ('UNKNOWN', 'hu', 'ismeretlen típus', NULL),
    ('ERI_8000', 'hu', 'a hajó típusa ismeretlen (belvízi)', NULL),
    ('ERI_8010', 'hu', 'motoros teherhajó', NULL),
    ('ERI_8020', 'hu', 'motoros tanker', NULL),
    ('ERI_8021', 'hu', 'motoros tanker, folyadék, N-típus', NULL),
    ('ERI_8022', 'hu', 'motoros tanker, folyadék, C-típus', NULL),
    ('ERI_8023', 'hu', 'motoros tanker, száraz teher, folyadékként', NULL),
    ('ERI_8030', 'hu', 'konténerhajó', NULL),
    ('ERI_8040', 'hu', 'gáztanker', NULL),
    ('ERI_8050', 'hu', 'motoros teherhajó, vontató', NULL),
    ('ERI_8060', 'hu', 'motoros tanker, vontató', NULL),
    ('ERI_8070', 'hu', 'motoros teherhajó, egy vagy több mellette', NULL),
    ('ERI_8080', 'hu', 'motoros teherhajó tankhajóval', NULL),
    ('ERI_8090', 'hu', 'motoros teherhajó, egy vagy több teherhajót tol', NULL),
    ('ERI_8100', 'hu', 'motoros teherhajó, legalább egy tankhajót tol', NULL),
    ('ERI_8110', 'hu', 'vontató teherhajó', NULL),
    ('ERI_8120', 'hu', 'vontató tanker', NULL),
    ('ERI_8130', 'hu', 'vontató teherhajó, csatolt', NULL),
    ('ERI_8140', 'hu', 'vontató teherhajó/tanker, csatolt', NULL),
    ('ERI_8150', 'hu', 'teherbárka', NULL),
    ('ERI_8160', 'hu', 'tankbárka', NULL),
    ('ERI_8161', 'hu', 'tankbárka, folyadék, N-típus', NULL),
    ('ERI_8162', 'hu', 'tankbárka, folyadék, C-típus', NULL),
    ('ERI_8163', 'hu', 'tankbárka, száraz teher, folyadékként', NULL),
    ('ERI_8170', 'hu', 'teherbárka konténerekkel', NULL),
    ('ERI_8180', 'hu', 'gáztankbárka', NULL),
    ('ERI_8210', 'hu', 'tolóhajó, egy teherbárka', NULL),
    ('ERI_8220', 'hu', 'tolóhajó, két teherbárka', NULL),
    ('ERI_8230', 'hu', 'tolóhajó, három teherbárka', NULL),
    ('ERI_8240', 'hu', 'tolóhajó, négy teherbárka', NULL),
    ('ERI_8250', 'hu', 'tolóhajó, öt teherbárka', NULL),
    ('ERI_8260', 'hu', 'tolóhajó, hat teherbárka', NULL),
    ('ERI_8270', 'hu', 'tolóhajó, hét teherbárka', NULL),
    ('ERI_8280', 'hu', 'tolóhajó, nyolc teherbárka', NULL),
    ('ERI_8290', 'hu', 'tolóhajó, kilenc vagy több bárka', NULL),
    ('ERI_8310', 'hu', 'tolóhajó, egy tank-/gázbárka', NULL),
    ('ERI_8320', 'hu', 'tolóhajó, legalább két tank-/gázbárka', NULL),
    ('ERI_8330', 'hu', 'tolóhajó, legalább három tank-/gázbárka', NULL),
    ('ERI_8340', 'hu', 'tolóhajó, legalább négy tank-/gázbárka', NULL),
    ('ERI_8350', 'hu', 'tolóhajó, legalább öt tank-/gázbárka', NULL),
    ('ERI_8360', 'hu', 'tolóhajó, legalább hat tank-/gázbárka', NULL),
    ('ERI_8370', 'hu', 'tolóhajó, legalább hét tank-/gázbárka', NULL),
    ('ERI_8380', 'hu', 'tolóhajó, legalább nyolc tank-/gázbárka', NULL),
    ('ERI_8390', 'hu', 'tolóhajó, legalább kilenc tank-/gázbárka', NULL),
    ('ERI_8400', 'hu', 'vontató, egy', NULL),
    ('ERI_8410', 'hu', 'vontató, egy vagy több vontatás', NULL),
    ('ERI_8420', 'hu', 'vontató, segéd', NULL),
    ('ERI_8430', 'hu', 'tolóhajó, egy', NULL),
    ('ERI_8440', 'hu', 'személyhajó, komp, vöröskeresztes hajó', NULL),
    ('ERI_8441', 'hu', 'komp', NULL),
    ('ERI_8442', 'hu', 'vöröskeresztes hajó', NULL),
    ('ERI_8443', 'hu', 'szállodahajó', NULL),
    ('ERI_8444', 'hu', 'személyhajó szállás nélkül', NULL),
    ('ERI_8445', 'hu', 'egynapos gyorsjáratú hajó', NULL),
    ('ERI_8446', 'hu', 'egynapos hidrofoil', NULL),
    ('ERI_8447', 'hu', 'vitorlázó szállodahajó', NULL),
    ('ERI_8448', 'hu', 'vitorlázó személyhajó szállás nélkül', NULL),
    ('ERI_8450', 'hu', 'kisegítő hajó, rendőrségi, kikötői szolgálat', NULL),
    ('ERI_8451', 'hu', 'kisegítő hajó', NULL),
    ('ERI_8452', 'hu', 'rendőrségi járőrhajó', NULL),
    ('ERI_8453', 'hu', 'kikötői szolgálati hajó', NULL),
    ('ERI_8454', 'hu', 'navigációs felügyeleti hajó', NULL),
    ('ERI_8460', 'hu', 'munkahajó, karbantartó, úszó daru, kábelhajó, bójahajó, zsombor', NULL),
    ('ERI_8470', 'hu', 'vontatott tárgy, egyéb', NULL),
    ('ERI_8480', 'hu', 'halászhajó', NULL),
    ('ERI_8490', 'hu', 'bunkerhajó', NULL),
    ('ERI_8500', 'hu', 'bárka, tanker, vegyi', NULL),
    ('ERI_8510', 'hu', 'tárgy, egyéb', NULL),
    ('SOLAS_30', 'hu', 'halászhajó', NULL),
    ('SOLAS_31', 'hu', 'vontatás', NULL),
    ('SOLAS_33', 'hu', 'kotrási vagy víz alatti tevékenység', NULL),
    ('SOLAS_35', 'hu', 'katonai hajó', NULL),
    ('SOLAS_36', 'hu', 'vitorlázás', NULL),
    ('SOLAS_37', 'hu', 'kedvtelési hajó', NULL),
    ('SOLAS_40', 'hu', 'gyorsjáratú hajó', NULL),
    ('SOLAS_41', 'hu', 'konténerhajó', NULL),
    ('SOLAS_42', 'hu', 'tanker', NULL),
    ('SOLAS_43', 'hu', 'konténer/ro-ro', NULL),
    ('SOLAS_44', 'hu', 'ro-ro (konténer)', NULL),
    ('SOLAS_45', 'hu', 'ro-ro', NULL),
    ('SOLAS_50', 'hu', 'pilótahajó', NULL),
    ('SOLAS_51', 'hu', 'tengeri mentő', NULL),
    ('SOLAS_52', 'hu', 'vontató', NULL),
    ('SOLAS_53', 'hu', 'kikötői kiszolgálóhajó', NULL),
    ('SOLAS_55', 'hu', 'rendészeti hajó', NULL),
    ('SOLAS_58', 'hu', 'egészségügyi szállítóhajó', NULL),
    ('SOLAS_60', 'hu', 'utasszállító hajó', NULL),
    ('SOLAS_70', 'hu', 'teherhajó', NULL),
    ('SOLAS_79', 'hu', 'teherhajó (további információ nélkül)', NULL),
    ('SOLAS_80', 'hu', 'tankhajó', NULL),
    ('SOLAS_89', 'hu', 'tanker (további információ nélkül)', NULL),
    ('SOLAS_90', 'hu', 'egyéb hajó', NULL),
    ('SOLAS_99', 'hu', 'egyéb hajó (további információ nélkül)', NULL);

-- Az angol hajotipus-nevek (a `0031` migracio + a `0046` javitasok:
-- a `pusher pushing ...`, a `river cruise ship`, a `law enforcement vessel`).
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
    ('ERI_8210', 'en', 'pusher pushing one cargo barge', NULL),
    ('ERI_8220', 'en', 'pusher pushing two cargo barges', NULL),
    ('ERI_8230', 'en', 'pusher pushing three cargo barges', NULL),
    ('ERI_8240', 'en', 'pusher pushing four cargo barges', NULL),
    ('ERI_8250', 'en', 'pusher pushing five cargo barges', NULL),
    ('ERI_8260', 'en', 'pusher pushing six cargo barges', NULL),
    ('ERI_8270', 'en', 'pusher pushing seven cargo barges', NULL),
    ('ERI_8280', 'en', 'pusher pushing eight cargo barges', NULL),
    ('ERI_8290', 'en', 'pusher pushing nine or more barges', NULL),
    ('ERI_8310', 'en', 'pusher pushing one tank/gas barge', NULL),
    ('ERI_8320', 'en', 'pusher pushing at least two tank/gas barges', NULL),
    ('ERI_8330', 'en', 'pusher pushing at least three tank/gas barges', NULL),
    ('ERI_8340', 'en', 'pusher pushing at least four tank/gas barges', NULL),
    ('ERI_8350', 'en', 'pusher pushing at least five tank/gas barges', NULL),
    ('ERI_8360', 'en', 'pusher pushing at least six tank/gas barges', NULL),
    ('ERI_8370', 'en', 'pusher pushing at least seven tank/gas barges', NULL),
    ('ERI_8380', 'en', 'pusher pushing at least eight tank/gas barges', NULL),
    ('ERI_8390', 'en', 'pusher pushing at least nine tank/gas barges', NULL),
    ('ERI_8400', 'en', 'tug towing one barge', NULL),
    ('ERI_8410', 'en', 'tug towing one or more barges', NULL),
    ('ERI_8420', 'en', 'auxiliary tug', NULL),
    ('ERI_8430', 'en', 'pusher pushing one barge', NULL),
    ('ERI_8440', 'en', 'passenger ship, ferry, Red Cross ship', NULL),
    ('ERI_8441', 'en', 'ferry', NULL),
    ('ERI_8442', 'en', 'Red Cross ship', NULL),
    ('ERI_8443', 'en', 'river cruise ship', NULL),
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
    ('SOLAS_55', 'en', 'law enforcement vessel', NULL),
    ('SOLAS_58', 'en', 'medical transport', NULL),
    ('SOLAS_60', 'en', 'passenger ship', NULL),
    ('SOLAS_70', 'en', 'cargo ship', NULL),
    ('SOLAS_79', 'en', 'cargo ship (no additional information)', NULL),
    ('SOLAS_80', 'en', 'tanker', NULL),
    ('SOLAS_89', 'en', 'tanker (no additional information)', NULL),
    ('SOLAS_90', 'en', 'other type', NULL),
    ('SOLAS_99', 'en', 'other type (no additional information)', NULL);

-- A nemet hajotipus-nevek (a `0043` migracio + a `0046` javitasok:
-- a `schnelles Tagesausflugsschiff`, a `Strafverfolgungsboot`).
INSERT INTO vessel_type_i18n (vessel_type_code, lang, name, description)
VALUES
    ('UNKNOWN', 'de', 'unbekannter Typ', NULL),
    ('ERI_8000', 'de', 'Schiffstyp unbekannt (Binnenschiff)', NULL),
    ('ERI_8010', 'de', 'Motorfrachtschiff', NULL),
    ('ERI_8020', 'de', 'Motortankschiff', NULL),
    ('ERI_8021', 'de', 'Motortankschiff, flüssig, Typ N', NULL),
    ('ERI_8022', 'de', 'Motortankschiff, flüssig, Typ C', NULL),
    ('ERI_8023', 'de', 'Motortankschiff, Trockenfracht, als Flüssigkeit befördert', NULL),
    ('ERI_8030', 'de', 'Containerschiff', NULL),
    ('ERI_8040', 'de', 'Gastankschiff', NULL),
    ('ERI_8050', 'de', 'Motorfrachtschiff, schleppend', NULL),
    ('ERI_8060', 'de', 'Motortankschiff, schleppend', NULL),
    ('ERI_8070', 'de', 'Motorfrachtschiff, ein oder mehrere Leichter längsseits', NULL),
    ('ERI_8080', 'de', 'Motorfrachtschiff mit Tankschiff', NULL),
    ('ERI_8090', 'de', 'Motorfrachtschiff, ein oder mehrere Frachtschiffe schiebend', NULL),
    ('ERI_8100', 'de', 'Motorfrachtschiff, mindestens ein Tankschiff schiebend', NULL),
    ('ERI_8110', 'de', 'Schlepper, Frachtschiff schleppend', NULL),
    ('ERI_8120', 'de', 'Schlepper, Tankschiff schleppend', NULL),
    ('ERI_8130', 'de', 'Schlepper, Frachtschiff schleppend, gekuppelt', NULL),
    ('ERI_8140', 'de', 'Schlepper, Frachtschiff/Tankschiff schleppend, gekuppelt', NULL),
    ('ERI_8150', 'de', 'Frachtkahn', NULL),
    ('ERI_8160', 'de', 'Tankkahn', NULL),
    ('ERI_8161', 'de', 'Tankkahn, flüssig, Typ N', NULL),
    ('ERI_8162', 'de', 'Tankkahn, flüssig, Typ C', NULL),
    ('ERI_8163', 'de', 'Tankkahn, Trockenfracht, als Flüssigkeit befördert', NULL),
    ('ERI_8170', 'de', 'Frachtkahn mit Containern', NULL),
    ('ERI_8180', 'de', 'Gastankkahn', NULL),
    ('ERI_8210', 'de', 'Schubschiff, einen Frachtkahn schiebend', NULL),
    ('ERI_8220', 'de', 'Schubschiff, zwei Frachtkähne schiebend', NULL),
    ('ERI_8230', 'de', 'Schubschiff, drei Frachtkähne schiebend', NULL),
    ('ERI_8240', 'de', 'Schubschiff, vier Frachtkähne schiebend', NULL),
    ('ERI_8250', 'de', 'Schubschiff, fünf Frachtkähne schiebend', NULL),
    ('ERI_8260', 'de', 'Schubschiff, sechs Frachtkähne schiebend', NULL),
    ('ERI_8270', 'de', 'Schubschiff, sieben Frachtkähne schiebend', NULL),
    ('ERI_8280', 'de', 'Schubschiff, acht Frachtkähne schiebend', NULL),
    ('ERI_8290', 'de', 'Schubschiff, neun oder mehr Kähne schiebend', NULL),
    ('ERI_8310', 'de', 'Schubschiff, einen Tank-/Gaskahn schiebend', NULL),
    ('ERI_8320', 'de', 'Schubschiff, mindestens zwei Tank-/Gaskähne schiebend', NULL),
    ('ERI_8330', 'de', 'Schubschiff, mindestens drei Tank-/Gaskähne schiebend', NULL),
    ('ERI_8340', 'de', 'Schubschiff, mindestens vier Tank-/Gaskähne schiebend', NULL),
    ('ERI_8350', 'de', 'Schubschiff, mindestens fünf Tank-/Gaskähne schiebend', NULL),
    ('ERI_8360', 'de', 'Schubschiff, mindestens sechs Tank-/Gaskähne schiebend', NULL),
    ('ERI_8370', 'de', 'Schubschiff, mindestens sieben Tank-/Gaskähne schiebend', NULL),
    ('ERI_8380', 'de', 'Schubschiff, mindestens acht Tank-/Gaskähne schiebend', NULL),
    ('ERI_8390', 'de', 'Schubschiff, mindestens neun Tank-/Gaskähne schiebend', NULL),
    ('ERI_8400', 'de', 'Schlepper, einen Kahn schleppend', NULL),
    ('ERI_8410', 'de', 'Schlepper, einen oder mehrere Kähne schleppend', NULL),
    ('ERI_8420', 'de', 'Hilfsschlepper', NULL),
    ('ERI_8430', 'de', 'Schubschiff, einen Kahn schiebend', NULL),
    ('ERI_8440', 'de', 'Fahrgastschiff, Fähre, Rotes-Kreuz-Schiff', NULL),
    ('ERI_8441', 'de', 'Fähre', NULL),
    ('ERI_8442', 'de', 'Rotes-Kreuz-Schiff', NULL),
    ('ERI_8443', 'de', 'Flusskreuzfahrtschiff', NULL),
    ('ERI_8444', 'de', 'Fahrgastschiff ohne Übernachtung', NULL),
    ('ERI_8445', 'de', 'schnelles Tagesausflugsschiff', NULL),
    ('ERI_8446', 'de', 'Tragflügelboot (Tagesausflug)', NULL),
    ('ERI_8447', 'de', 'segelndes Flusskreuzfahrtschiff', NULL),
    ('ERI_8448', 'de', 'segelndes Fahrgastschiff ohne Übernachtung', NULL),
    ('ERI_8450', 'de', 'Hilfsschiff, Polizei, Hafendienst', NULL),
    ('ERI_8451', 'de', 'Hilfsschiff', NULL),
    ('ERI_8452', 'de', 'Polizeistreifenboot', NULL),
    ('ERI_8453', 'de', 'Hafendienstschiff', NULL),
    ('ERI_8454', 'de', 'Schifffahrtsaufsichtsboot', NULL),
    ('ERI_8460', 'de', 'Arbeitsschiff, Instandhaltung, Schwimmkran, Kabelschiff, Tonnenleger, Schüttgutprahm', NULL),
    ('ERI_8470', 'de', 'geschlepptes Objekt, sonstiges', NULL),
    ('ERI_8480', 'de', 'Fischereifahrzeug', NULL),
    ('ERI_8490', 'de', 'Bunkerschiff', NULL),
    ('ERI_8500', 'de', 'Kahn, Tankschiff, Chemikalien', NULL),
    ('ERI_8510', 'de', 'Objekt, sonstiges', NULL),
    ('SOLAS_30', 'de', 'Fischereifahrzeug', NULL),
    ('SOLAS_31', 'de', 'Schleppen', NULL),
    ('SOLAS_33', 'de', 'Bagger- oder Unterwasserarbeiten', NULL),
    ('SOLAS_35', 'de', 'militärische Einsätze', NULL),
    ('SOLAS_36', 'de', 'Segeln', NULL),
    ('SOLAS_37', 'de', 'Freizeitfahrzeug', NULL),
    ('SOLAS_40', 'de', 'Schnellfahrzeug', NULL),
    ('SOLAS_41', 'de', 'Containerschiff', NULL),
    ('SOLAS_42', 'de', 'Tankschiff', NULL),
    ('SOLAS_43', 'de', 'Container-/Ro-Ro-Schiff', NULL),
    ('SOLAS_44', 'de', 'Ro-Ro-Schiff (Container)', NULL),
    ('SOLAS_45', 'de', 'Ro-Ro-Schiff', NULL),
    ('SOLAS_50', 'de', 'Lotsenboot', NULL),
    ('SOLAS_51', 'de', 'Such- und Rettungsfahrzeug', NULL),
    ('SOLAS_52', 'de', 'Schlepper', NULL),
    ('SOLAS_53', 'de', 'Hafendienstboot', NULL),
    ('SOLAS_55', 'de', 'Strafverfolgungsboot', NULL),
    ('SOLAS_58', 'de', 'Krankentransportschiff', NULL),
    ('SOLAS_60', 'de', 'Fahrgastschiff', NULL),
    ('SOLAS_70', 'de', 'Frachtschiff', NULL),
    ('SOLAS_79', 'de', 'Frachtschiff (ohne weitere Angaben)', NULL),
    ('SOLAS_80', 'de', 'Tankschiff', NULL),
    ('SOLAS_89', 'de', 'Tankschiff (ohne weitere Angaben)', NULL),
    ('SOLAS_90', 'de', 'sonstiger Typ', NULL),
    ('SOLAS_99', 'de', 'sonstiger Typ (ohne weitere Angaben)', NULL);
```

```sql
BEGIN;
DO $check$
DECLARE r text;
BEGIN
    IF NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
        RAISE EXCEPTION 'feedback review migration requires a superuser';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_namespace WHERE nspname = 'vt_feedback_private') THEN
        RAISE EXCEPTION 'vt_feedback_private schema already exists';
    END IF;
    FOREACH r IN ARRAY ARRAY['vt_feedback_review_owner', 'vt_feedback_review_caller']
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE pg_catalog.format('CREATE ROLE %I NOLOGIN NOINHERIT', r);
        END IF;
        IF EXISTS (
            SELECT 1 FROM pg_catalog.pg_roles p
            WHERE p.rolname = r AND (
                p.rolcanlogin OR p.rolsuper OR p.rolcreatedb OR p.rolcreaterole
                OR p.rolreplication OR p.rolbypassrls OR p.rolinherit
                OR EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members m
                           WHERE m.member = p.oid OR m.roleid = p.oid)
                OR EXISTS (SELECT 1 FROM pg_catalog.pg_shdepend d
                           WHERE d.refclassid = 'pg_catalog.pg_authid'::regclass
                             AND d.refobjid = p.oid AND d.deptype = 'o')
                OR EXISTS (SELECT 1 FROM pg_catalog.pg_db_role_setting s
                           WHERE s.setrole = p.oid)
            )
        ) OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_namespace n,
                LATERAL pg_catalog.aclexplode(n.nspacl) a
            WHERE a.grantee = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = r)
        ) OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_namespace n
            WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema'
              AND pg_catalog.has_schema_privilege(r, n.oid, 'CREATE')
        ) OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema'
              AND (
                (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                    pg_catalog.has_table_privilege(r, c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                    OR pg_catalog.has_any_column_privilege(r, c.oid,
                        'SELECT, INSERT, UPDATE, REFERENCES')))
                OR (c.relkind = 'S' AND pg_catalog.has_sequence_privilege(
                    r, c.oid, 'USAGE, SELECT, UPDATE'))
              )
        ) OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_default_acl d,
                LATERAL pg_catalog.aclexplode(d.defaclacl) a
            WHERE a.grantee IN (0, (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = r))
              AND (d.defaclobjtype IN ('r', 'S')
                   OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
        ) OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_proc p
            JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
            WHERE p.prosecdef AND n.nspname NOT LIKE 'pg_%'
              AND n.nspname <> 'information_schema'
              AND pg_catalog.has_schema_privilege(r, n.oid, 'USAGE')
              AND pg_catalog.has_function_privilege(r, p.oid, 'EXECUTE')
        ) THEN
            RAISE EXCEPTION 'feedback review roles must be restricted and unprivileged';
        END IF;
    END LOOP;
END
$check$
;
CREATE SCHEMA vt_feedback_private
;
REVOKE ALL ON SCHEMA vt_feedback_private FROM PUBLIC
;
DO $check$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_namespace n,
            LATERAL pg_catalog.aclexplode(n.nspacl) a
        WHERE n.nspname = 'vt_feedback_private' AND a.grantee <> n.nspowner
    ) THEN
        RAISE EXCEPTION 'unexpected default schema privileges';
    END IF;
END
$check$
;
GRANT USAGE ON SCHEMA vt_feedback_private TO vt_feedback_review_caller
;
GRANT USAGE ON SCHEMA public TO vt_feedback_review_owner
;
GRANT SELECT (id, session_token_hash, session_expires_at, status, role,
              password_change_required), UPDATE (session_expires_at)
ON public.app_user TO vt_feedback_review_owner
;
GRANT SELECT (id, status), UPDATE (status, handled_by, handled_at)
ON public.feedback TO vt_feedback_review_owner
;
GRANT INSERT (actor_id, action, entity_type, entity_id, before, after)
ON public.audit_log TO vt_feedback_review_owner
;
CREATE FUNCTION vt_feedback_private.review_feedback(
    p_session_hash text, p_feedback_id bigint, p_decision text
) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER PARALLEL UNSAFE
SET search_path = pg_catalog, pg_temp
AS $function$
DECLARE
    v_actor_id bigint;
    v_status text;
    v_authorized boolean;
    v_changed bigint;
BEGIN
    IF p_session_hash IS NULL OR pg_catalog.octet_length(p_session_hash) <> 64
       OR p_session_hash !~ '^[0-9a-f]{64}$'
       OR p_feedback_id IS NULL OR p_feedback_id < 1
       OR p_decision IS NULL OR p_decision NOT IN ('accepted', 'rejected') THEN
        RAISE EXCEPTION 'Invalid feedback review arguments' USING ERRCODE = '22023';
    END IF;

    SELECT u.id INTO v_actor_id FROM public.app_user AS u
    WHERE u.session_token_hash = p_session_hash
      AND u.session_expires_at > pg_catalog.clock_timestamp()
      AND u.status = 'active' AND u.role IN ('editor', 'admin')
      AND NOT u.password_change_required
    FOR UPDATE;
    IF v_actor_id IS NULL THEN
        RETURN 'unauthorized';
    END IF;

    SELECT f.status INTO v_status FROM public.feedback AS f
    WHERE f.id = p_feedback_id FOR UPDATE;
    SELECT EXISTS (
        SELECT 1 FROM public.app_user AS u
        WHERE u.id = v_actor_id AND u.session_token_hash = p_session_hash
          AND u.session_expires_at > pg_catalog.clock_timestamp()
          AND u.status = 'active' AND u.role IN ('editor', 'admin')
          AND NOT u.password_change_required
    ) INTO v_authorized;
    IF NOT v_authorized THEN
        RETURN 'unauthorized';
    END IF;
    IF v_status IS NULL THEN
        RETURN 'not_found';
    END IF;
    IF v_status <> 'new' THEN
        RETURN 'already_handled';
    END IF;

    UPDATE public.feedback AS f
    SET status = p_decision, handled_by = v_actor_id,
        handled_at = pg_catalog.clock_timestamp()
    WHERE f.id = p_feedback_id AND f.status = 'new'
      AND EXISTS (
          SELECT 1 FROM public.app_user AS u
          WHERE u.id = v_actor_id AND u.session_token_hash = p_session_hash
            AND u.session_expires_at > pg_catalog.clock_timestamp()
            AND u.status = 'active' AND u.role IN ('editor', 'admin')
            AND NOT u.password_change_required
      )
    RETURNING f.id INTO v_changed;
    IF v_changed IS NULL THEN
        RETURN 'unauthorized';
    END IF;
    INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, before, after)
    VALUES (v_actor_id, 'UPDATE', 'feedback', p_feedback_id,
            pg_catalog.jsonb_build_object('status', 'new'),
            pg_catalog.jsonb_build_object('status', p_decision));
    RETURN 'handled';
END
$function$
;
REVOKE ALL ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text) FROM PUBLIC
;
DO $check$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_proc p,
            LATERAL pg_catalog.aclexplode(p.proacl) a
        WHERE p.oid = 'vt_feedback_private.review_feedback(text,bigint,text)'::regprocedure
          AND a.grantee <> p.proowner
    ) THEN
        RAISE EXCEPTION 'unexpected default function privileges';
    END IF;
END
$check$
;
ALTER FUNCTION vt_feedback_private.review_feedback(text, bigint, text)
OWNER TO vt_feedback_review_owner
;
GRANT EXECUTE ON FUNCTION vt_feedback_private.review_feedback(text, bigint, text)
TO vt_feedback_review_caller;
COMMIT;
```

```sql
BEGIN;
SELECT pg_catalog.set_config('vt_translation.original_search_path',
                             pg_catalog.current_setting('search_path'), true);
SET LOCAL search_path = pg_catalog, pg_temp;
DO $check$
DECLARE r text;
BEGIN
    IF NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
        RAISE EXCEPTION 'translation gap migration requires a superuser';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_roles
        WHERE rolname IN ('vt_translation_gap_owner', 'vt_translation_gap_reader')
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_namespace WHERE nspname = 'vt_translation_private'
    ) THEN
        RAISE EXCEPTION 'translation gap roles and schema must not exist';
    END IF;
    CREATE ROLE vt_translation_gap_owner NOLOGIN NOINHERIT;
    CREATE ROLE vt_translation_gap_reader NOLOGIN NOINHERIT;
    FOREACH r IN ARRAY ARRAY['vt_translation_gap_owner', 'vt_translation_gap_reader']
    LOOP
        IF EXISTS (
            SELECT 1 FROM pg_catalog.pg_namespace n
            WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
              AND pg_catalog.has_schema_privilege(r, n.oid, 'CREATE')
        ) OR pg_catalog.has_database_privilege(r, current_database(), 'CREATE')
        OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
              AND (
                (c.relkind IN ('r', 'p', 'v', 'm', 'f') AND (
                    pg_catalog.has_table_privilege(r, c.oid,
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                    OR pg_catalog.has_any_column_privilege(r, c.oid,
                        'SELECT, INSERT, UPDATE, REFERENCES')))
                OR (c.relkind = 'S' AND pg_catalog.has_sequence_privilege(
                    r, c.oid, 'USAGE, SELECT, UPDATE'))
              )
        ) OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_default_acl d,
                LATERAL pg_catalog.aclexplode(d.defaclacl) a
            WHERE a.grantee = 0 AND
                (d.defaclobjtype IN ('r', 'S')
                 OR (d.defaclobjtype = 'n' AND a.privilege_type = 'CREATE'))
        ) OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_proc p
            JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
            WHERE p.prosecdef AND left(n.nspname, 3) <> 'pg_'
              AND n.nspname <> 'information_schema'
              AND pg_catalog.has_schema_privilege(r, n.oid, 'USAGE')
              AND pg_catalog.has_function_privilege(r, p.oid, 'EXECUTE')
        ) THEN
            RAISE EXCEPTION 'translation gap roles have excessive public privileges';
        END IF;
    END LOOP;
END
$check$;
CREATE SCHEMA vt_translation_private;
REVOKE ALL ON SCHEMA vt_translation_private FROM PUBLIC;
DO $check$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_namespace n,
            LATERAL pg_catalog.aclexplode(n.nspacl) a
        WHERE n.nspname = 'vt_translation_private' AND a.grantee <> n.nspowner
    ) THEN
        RAISE EXCEPTION 'unexpected translation schema privileges';
    END IF;
END
$check$;
GRANT USAGE ON SCHEMA public TO vt_translation_gap_owner;
GRANT SELECT (key, domain, source_lang, is_placeholder) ON public.content_key TO vt_translation_gap_owner;
GRANT SELECT (content_key, lang, text, status, reviewed_by, updated_at) ON public.content_text TO vt_translation_gap_owner;
GRANT SELECT (code) ON public.language TO vt_translation_gap_owner;
CREATE VIEW vt_translation_private.gaps WITH (security_barrier = true) AS
SELECT k.key, k.domain, k.source_lang, k.is_placeholder, l.code AS lang,
       COALESCE(t.status, 'missing') AS status,
       (t.reviewed_by IS NOT NULL) AS has_reviewer,
       CASE WHEN t.content_key IS NULL THEN NULL
            ELSE pg_catalog.btrim(t.text,
                U&' \0009\000A\000D\000B\000C\001C\001D\001E\001F\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000') = ''
       END AS is_empty,
       CASE WHEN l.code = k.source_lang OR t.content_key IS NULL
                      OR source.content_key IS NULL THEN NULL
            ELSE source.updated_at > t.updated_at END AS source_newer
FROM public.content_key AS k
CROSS JOIN public.language AS l
LEFT JOIN public.content_text AS t ON t.content_key = k.key AND t.lang = l.code
LEFT JOIN public.content_text AS source
    ON source.content_key = k.key AND source.lang = k.source_lang
WHERE k.is_placeholder
   OR t.status IS DISTINCT FROM 'published'
   OR t.reviewed_by IS NULL
   OR pg_catalog.btrim(t.text,
        U&' \0009\000A\000D\000B\000C\001C\001D\001E\001F\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000') = ''
   OR (l.code <> k.source_lang AND source.updated_at > t.updated_at);
REVOKE ALL ON vt_translation_private.gaps FROM PUBLIC;
DO $check$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_class c,
            LATERAL pg_catalog.aclexplode(c.relacl) a
        WHERE c.oid = 'vt_translation_private.gaps'::pg_catalog.regclass
          AND a.grantee <> c.relowner
    ) THEN
        RAISE EXCEPTION 'unexpected translation view privileges';
    END IF;
END
$check$;
ALTER VIEW vt_translation_private.gaps OWNER TO vt_translation_gap_owner;
GRANT USAGE ON SCHEMA vt_translation_private TO vt_translation_gap_reader;
GRANT SELECT ON vt_translation_private.gaps TO vt_translation_gap_reader;
SELECT pg_catalog.set_config('search_path',
                            pg_catalog.current_setting('vt_translation.original_search_path'), true);
COMMIT;
```
