"""A nyilvanos AIS vevo-oldal eltolt koordinataja es a publikus olvasas.

**A cel:** az `/{lang}/ais-vevo/` oldal mutatja az utolso betoltes idejet es
a vevo GPS-koordinatajat, de kb. 500 m-es veletlenszeru eltoltassal, hogy a
vevo pontos helye ne legyen konnyen megtalalhato. A pontos `geom` a
publikus repoban nem szerepel, es a `public_api` szerep sem olvashatja.

**A megoldas:**
- a `ais_receiver_site` uj `public_lat` es `public_lon` oszlopokat kap
  (a publikus API ezt olvassa -> nem kell PostGIS-fuggveny a lekerdezeshez);
- a `trg_ais_receiver_site_public_position` trigger a `geom` beallitasakor
  (INSERT/UPDATE) egyszer kiszamol egy 250-500 m-es, veletlenszeru iranyu
  eltolasu koordinatat -> az ismetelt lekerdezesek nem atlagolhatok ki;
- ahol nincs PostGIS (a fejlesztoi `pgserver`), a `geom` szoveg (`POINT(lon lat)`),
  es a trigger a WKT-t olvassa ki -> a migracio minden kornyezetben fut;
- a `public_api` csak a `code, name, status, last_seen_at, public_lat,
  public_lon` oszlopokat olvashatja;
- a `bud01` vevo helye megkapja a megadott kornyeket (Budapest 1031, Pres
  utca kornyeke, kb. 47.5751, 19.0468), ha meg nincs beallitva.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261231_0062"
down_revision = "20261231_0061"
branch_labels = None
depends_on = None

_ROLE = "public_api"


def _has_postgis(conn) -> bool:
    """A `postgis` extension elerheto-e (a `0001` es a `0036` mintaja)."""
    return (
        conn.execute(sa.text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'")).scalar()
        is not None
    )


def _trigger_function(postgis: bool) -> str:
    if postgis:
        extract = """v_lat := ST_Y(NEW.geom);
            v_lon := ST_X(NEW.geom);"""
    else:
        extract = """v_match := regexp_match(
                upper(NEW.geom),
                'POINT\\s*\\(\\s*([-+0-9.EE]+)\\s+([-+0-9.EE]+)\\s*\\)'
            );
            IF v_match IS NULL THEN
                NEW.public_lat := NULL;
                NEW.public_lon := NULL;
                RETURN NEW;
            END IF;
            v_lon := v_match[1]::double precision;
            v_lat := v_match[2]::double precision;"""
    return f"""
        CREATE OR REPLACE FUNCTION public.set_ais_receiver_public_position()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_distance double precision;
            v_bearing double precision;
            v_lat double precision;
            v_lon double precision;
            v_dlat double precision;
            v_dlon double precision;
            v_lon_new double precision;
            v_match text[];
        BEGIN
            IF NEW.geom IS NULL THEN
                NEW.public_lat := NULL;
                NEW.public_lon := NULL;
                RETURN NEW;
            END IF;
            IF TG_OP = 'UPDATE'
               AND NEW.geom IS NOT DISTINCT FROM OLD.geom
               AND OLD.public_lat IS NOT NULL
               AND OLD.public_lon IS NOT NULL THEN
                NEW.public_lat := OLD.public_lat;
                NEW.public_lon := OLD.public_lon;
                RETURN NEW;
            END IF;
            {extract}
            IF v_lat IS NULL OR v_lon IS NULL THEN
                NEW.public_lat := NULL;
                NEW.public_lon := NULL;
                RETURN NEW;
            END IF;
            -- kb. 500 m-es eltolas: 250-500 m, veletlenszeru iranyban
            v_distance := 250.0 + random() * 250.0;
            v_bearing := random() * 2.0 * pi();
            v_dlat := v_distance * cos(v_bearing) / 111320.0;
            v_dlon := v_distance * sin(v_bearing)
                      / (111320.0 * GREATEST(cos(radians(v_lat)), 0.000001));
            v_lon_new := v_lon + v_dlon;
            IF v_lon_new > 180.0 THEN
                v_lon_new := v_lon_new - 360.0;
            ELSIF v_lon_new < -180.0 THEN
                v_lon_new := v_lon_new + 360.0;
            END IF;
            NEW.public_lat := v_lat + v_dlat;
            NEW.public_lon := v_lon_new;
            RETURN NEW;
        END;
        $$
    """


def upgrade() -> None:
    postgis = _has_postgis(op.get_bind())
    op.execute("ALTER TABLE public.ais_receiver_site ADD COLUMN public_lat double precision")
    op.execute("ALTER TABLE public.ais_receiver_site ADD COLUMN public_lon double precision")
    op.execute(_trigger_function(postgis))
    op.execute("""
        CREATE TRIGGER trg_ais_receiver_site_public_position
            BEFORE INSERT OR UPDATE OF geom ON public.ais_receiver_site
            FOR EACH ROW EXECUTE FUNCTION public.set_ais_receiver_public_position()
    """)
    # A korabbi sorok (ha van geomjuk) es a bud01 alaphelye is eltolt
    # publikus koordinatat kap.
    if postgis:
        op.execute("""
            UPDATE public.ais_receiver_site
            SET geom = COALESCE(geom, ST_SetSRID(ST_MakePoint(19.0468, 47.5751), 4326))
            WHERE geom IS NOT NULL OR code = 'bud01'
        """)
    else:
        op.execute("""
            UPDATE public.ais_receiver_site
            SET geom = COALESCE(geom, 'POINT(19.0468 47.5751)')
            WHERE geom IS NOT NULL OR code = 'bud01'
        """)
    op.execute(f"""
        GRANT SELECT (code, name, status, last_seen_at, public_lat, public_lon)
        ON public.ais_receiver_site TO {_ROLE}
    """)


def downgrade() -> None:
    op.execute(f"""
        REVOKE SELECT (code, name, status, last_seen_at, public_lat, public_lon)
        ON public.ais_receiver_site FROM {_ROLE}
    """)
    op.execute(
        "DROP TRIGGER IF EXISTS trg_ais_receiver_site_public_position ON public.ais_receiver_site"
    )
    op.execute("DROP FUNCTION IF EXISTS public.set_ais_receiver_public_position()")
    op.execute("ALTER TABLE public.ais_receiver_site DROP COLUMN public_lon")
    op.execute("ALTER TABLE public.ais_receiver_site DROP COLUMN public_lat")
