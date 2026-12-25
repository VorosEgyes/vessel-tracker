"""Az audit-trigger a szuk szerepek alatt is mukodjon (a PostGIS metaadaton).

**A hiba (a 2026-12-25-i 503):** a hajo atnevezese a `vessel.sort_name`
UPDATE-et ír -> **a `vessel` minden `last_geom IS NOT NULL` sorának az
UPDATE-je elhasal** -> "permission denied for table spatial_ref_sys" ->
a keszulekesztoi felulet 503-at ad.

**A gyoker ok:** a PostGIS 3.7-ben van a `geometry -> jsonb` cast ->
**a `to_jsonb(NEW)` a `spatial_ref_sys`-t olvassa** (a GeoJSON `crs`
blokkja miatt) -> **a `20-restrict-public.sql` revoke-allja a
PUBLIC-ot a PostGIS-metaadatra** -> **a szuk szerep (a
`vt_vessel_editor`, az `etl`) nem latja a tablat** -> **a trigger a
`to_jsonb(NEW)`-nel elhal** -> **a hiba nem atnevezes-specifikus** ->
**minden geometriat tartalmazo sor minden irasa elbukik**.

**A javitas:** a `audit_row_change()` triggerfugveny `SECURITY DEFINER`
(a tulajdonos a `postgres`) -> **a `spatial_ref_sys` olvasas a trigger
tulajdonosának a jogaval tortenik** ->
**a szuk szerepeknek NEM kell table-szintu SELECT a PostGIS
metaadatra** (a `20-restrict-public.sql` hardeningje megmarad) ->
**a `PUBLIC` EXECUTE jog visszavonva** -> **a kesz szerepek nem
erhetik el a `SECURITY DEFINER` fuggvenyt** (a bejelentkezesi
ellenorzes a `prosecdef` fuggvenyek elerhetoseget ellenorizi -> **a
bejelentkezes nem bukhat el**).

**A triggerfugveny a `public` semaban marad** (a triggerek
`EXECUTE FUNCTION audit_row_change()`-nel hivjak -> **a
`CREATE TRIGGER` a `postgres` (a migracio) felol tortenik** ->
**a futasidobeli EXECUTE-jog nem kell**).

**A `search_path = pg_catalog, pg_temp` a `SECURITY DEFINER`
hardening** -> **a törzs minden objektumot minositett neven
hiv** (`public.app_user`, `public.audit_log`, `pg_catalog.to_jsonb`)
-> **a hivas utani `search_path` nem hijackolhato**.

**A `0001` migracio FAGYASZTOTT** -> **minden valtozas uj migracio**.
"""

from alembic import op

revision = "20261225_0045"
down_revision = "20261224_0044"
branch_labels = None
depends_on = None


_AUDIT_FUNCTION = """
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
    -- aktor** a megoldas: az `app_user` tablaban van egy dedikalt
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
            '^\\d+$'
        ))[1]::bigint
    );

    -- A biztonsagi hal: ha a session nem allitotta be, a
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

    -- Az entity_id a **PK oszlopokbol** jon, nem egy fix 'id'
    -- mezobol (H-9): a `vessel_i18n`/`port_i18n` nincs `id` oszlopuk
    -- (a PK: (vessel_id, lang) / (port_id, lang)) → a korabbi
    -- megoldas NULL entity_id-t irt minden forditas-modositásra.
    v_entity := COALESCE(
        (pg_catalog.to_jsonb(NEW)->>'vessel_id')::bigint,
        (pg_catalog.to_jsonb(OLD)->>'vessel_id')::bigint,
        (pg_catalog.to_jsonb(NEW)->>'port_id')::bigint,
        (pg_catalog.to_jsonb(OLD)->>'port_id')::bigint,
        (pg_catalog.to_jsonb(NEW)->>'id')::bigint,
        (pg_catalog.to_jsonb(OLD)->>'id')::bigint
    );

    INSERT INTO public.audit_log (actor_id, action, entity_type, entity_id, before, after)
    VALUES (v_actor, TG_OP, TG_TABLE_NAME, v_entity, v_old, v_new);

    RETURN COALESCE(NEW, OLD);
END;
$$;
"""

# **A fagyasztott `0001` triggerfugvenye** -> **a downgrade ezt allitja
# vissza** (a `SECURITY DEFINER` es a `search_path` nelkul).
_ORIGINAL_AUDIT_FUNCTION = """
CREATE OR REPLACE FUNCTION public.audit_row_change() RETURNS trigger
LANGUAGE plpgsql AS $$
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
    -- aktor** a megoldas: az `app_user` tablaban van egy dedikalt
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
        SELECT (regexp_match(
            current_setting('app.user_id', true),
            '^\\d+$'
        ))[1]::bigint
    );

    -- A biztonsagi hal: ha a session nem allitotta be, a
    -- dedikalt 'system' aktorhoz esunk (nem NULL).
    IF v_actor IS NULL THEN
        SELECT id INTO v_actor FROM app_user WHERE email = 'system@vessel-tracker.local';
    END IF;

    IF TG_OP = 'INSERT' THEN
        v_old := NULL;
        v_new := to_jsonb(NEW);
    ELSIF TG_OP = 'UPDATE' THEN
        v_old := to_jsonb(OLD);
        v_new := to_jsonb(NEW);
        -- csak akkor logolunk, ha valtozott
        IF v_old = v_new THEN
            RETURN NEW;
        END IF;
    ELSE
        v_old := to_jsonb(OLD);
        v_new := NULL;
    END IF;

    -- Az entity_id a **PK oszlopokbol** jon, nem egy fix 'id'
    -- mezobol (H-9): a `vessel_i18n`/`port_i18n` nincs `id` oszlopuk
    -- (a PK: (vessel_id, lang) / (port_id, lang)) → a korabbi
    -- megoldas NULL entity_id-t irt minden forditas-modositásra.
    v_entity := COALESCE(
        (to_jsonb(NEW)->>'vessel_id')::bigint,
        (to_jsonb(OLD)->>'vessel_id')::bigint,
        (to_jsonb(NEW)->>'port_id')::bigint,
        (to_jsonb(OLD)->>'port_id')::bigint,
        (to_jsonb(NEW)->>'id')::bigint,
        (to_jsonb(OLD)->>'id')::bigint
    );

    INSERT INTO audit_log (actor_id, action, entity_type, entity_id, before, after)
    VALUES (v_actor, TG_OP, TG_TABLE_NAME, v_entity, v_old, v_new);

    RETURN COALESCE(NEW, OLD);
END;
$$;
"""


def upgrade() -> None:
    op.execute(_AUDIT_FUNCTION)
    # **A `PUBLIC` EXECUTE visszavonasa** -> **a kesz szerepek nem
    # erhetik el a `SECURITY DEFINER` fuggvenyt** -> **a bejelentkezesi
    # ellenorzes (a `prosecdef` fuggvenyek elerhetosegere vonatkozo
    # resze) nem bukik el**.
    op.execute("REVOKE ALL ON FUNCTION public.audit_row_change() FROM PUBLIC")
    op.execute("""
        DO $check$
        DECLARE
            v_conf text;
            r      text;
        BEGIN
            IF NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
                RAISE EXCEPTION 'audit trigger migration requires a superuser';
            END IF;
            SELECT array_to_string(p.proconfig, ',') INTO v_conf
            FROM pg_catalog.pg_proc AS p
            WHERE p.oid = 'public.audit_row_change()'::regprocedure;
            IF v_conf IS NULL
               OR v_conf NOT LIKE '%search_path=pg_catalog, pg_temp%' THEN
                RAISE EXCEPTION 'the audit trigger must keep the hardened search_path';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_catalog.pg_proc AS p,
                    LATERAL pg_catalog.aclexplode(p.proacl) AS a
                WHERE p.oid = 'public.audit_row_change()'::regprocedure
                  AND a.grantee <> p.proowner
            ) THEN
                RAISE EXCEPTION 'the audit trigger must not be executable by other roles';
            END IF;
            -- **A PostGIS-metaadat TILTOTT A SZUK SZEREPEKNEK** ->
            -- **a javitas a triggerfugveny jogosultsagaval oldja meg a
            -- problemat, nem a metaadat megnyitasaval**.
            IF pg_catalog.to_regclass('public.spatial_ref_sys') IS NOT NULL THEN
                FOREACH r IN ARRAY ARRAY['vt_vessel_editor', 'vt_vessel_import',
                                        'vt_translation_editor', 'etl']
                LOOP
                    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r)
                       AND pg_catalog.has_table_privilege(
                           r, 'public.spatial_ref_sys', 'SELECT') THEN
                        RAISE EXCEPTION 'the restricted role % must not read spatial_ref_sys', r;
                    END IF;
                END LOOP;
            END IF;
        END
        $check$
    """)


def downgrade() -> None:
    op.execute(_ORIGINAL_AUDIT_FUNCTION)
    # **A `CREATE OR REPLACE` megtartja az ACL-t** -> **a `PUBLIC`
    # EXECUTE-jogot explicit vissza kell adni** (a fagyasztott `0001`
    # allapot).
    op.execute("GRANT EXECUTE ON FUNCTION public.audit_row_change() TO PUBLIC")
