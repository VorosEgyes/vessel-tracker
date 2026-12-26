"""Az audit-trigger `entity_id`-ja a valódi elsődleges kulcsot kapja (a 25. pont).

**A hiba:** a megosztott `audit_row_change()` függvény az `entity_id`-t a
`vessel_id` → `port_id` → `id` sorrendben vette, és egyik trigger sem adott át
`TG_ARGV`-ot. Így a 25 auditált táblából hat rossz `entity_id`-t kapott
(`vessel_cert`, `vessel_service_period`, `event`, `marina`, `berth`, `terminal`
— ahol az FK oszlop van előbb, mint a PK), hét pedig `NULL`-t
(`notice_i18n`, `event_i18n`, `article_i18n`, `route_i18n`, `content_text`,
`vessel_type`, `cargo_type`).

**A javítás:** minden `trg_*_audit` trigger a `TG_ARGV[0]`-ban megkapja a tábla
elsődleges kulcsának oszlopnevét (`id`, `vessel_id`, `port_id`, `notice_id`,
`event_id`, `article_id`, `route_id`, `content_key`, `code`), és a függvény
elsőként azt olvassa. Csak a numerikus azonosító kerülhet a `bigint`
`entity_id`-ba; a szöveges PK-jú tábláknál (`content_text`, `vessel_type`,
`cargo_type`) továbbra is `NULL` marad. A `TG_ARGV` nélküli (korábbi) triggerek
a régi `COALESCE` sorrenddel működnek tovább.

A függvény megtartja a `0045`-ös `SECURITY DEFINER` + `search_path` hardeningjét
és a `PUBLIC` EXECUTE visszavonását.
"""

from alembic import op

revision = "20261228_0050"
down_revision = "20261227_0049"
branch_labels = None
depends_on = None

# **A 25 auditált tábla és a PK-oszlop neve** (a trigger `TG_ARGV[0]`-ja).
AUDITED_TABLES = (
    ("vessel", "id"),
    ("vessel_i18n", "vessel_id"),
    ("port", "id"),
    ("port_i18n", "port_id"),
    ("vessel_cert", "id"),
    ("vessel_service_period", "id"),
    ("notice", "id"),
    ("notice_i18n", "notice_id"),
    ("event", "id"),
    ("event_i18n", "event_id"),
    ("article", "id"),
    ("article_i18n", "article_id"),
    ("content_text", "content_key"),
    ("route", "id"),
    ("route_i18n", "route_id"),
    ("basin", "id"),
    ("waterway", "id"),
    ("operator", "id"),
    ("vessel_type", "code"),
    ("cargo_type", "code"),
    ("marina", "id"),
    ("berth", "id"),
    ("terminal", "id"),
    ("gauge", "id"),
    ("river_section", "id"),
)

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

    -- **Az entity_id a trigger TG_ARGV[0]-jaban megadott PK-oszlop**
    -- (a 25. pont). Csak a numerikus ertek kerul a bigint mezobe; a
    -- szoveges PK-jú tablaknal (`content_key`, `code`) NULL marad.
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
$$;
"""

# **A `0045` fugvenye** -> **a downgrade ezt allitja vissza** (a
# `TG_ARGV` logika nelkul).
_PREVIOUS_AUDIT_FUNCTION = """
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
    v_actor := (
        SELECT (pg_catalog.regexp_match(
            pg_catalog.current_setting('app.user_id', true),
            '^\\d+$'
        ))[1]::bigint
    );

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
        IF v_old = v_new THEN
            RETURN NEW;
        END IF;
    ELSE
        v_old := pg_catalog.to_jsonb(OLD);
        v_new := NULL;
    END IF;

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


def _trigger_name(table: str) -> str:
    return f"trg_{table}_audit"


def _recreate_triggers(with_pk_argument: bool) -> None:
    for table, pk_column in AUDITED_TABLES:
        name = _trigger_name(table)
        op.execute(f"DROP TRIGGER IF EXISTS {name} ON {table}")
        call = (
            f"audit_row_change('{pk_column}')"
            if with_pk_argument
            else "audit_row_change()"
        )
        op.execute(
            f"""
            CREATE TRIGGER {name}
                AFTER INSERT OR UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION {call}
            """
        )


def upgrade() -> None:
    op.execute(_AUDIT_FUNCTION)
    _recreate_triggers(with_pk_argument=True)


def downgrade() -> None:
    op.execute(_PREVIOUS_AUDIT_FUNCTION)
    _recreate_triggers(with_pk_argument=False)
