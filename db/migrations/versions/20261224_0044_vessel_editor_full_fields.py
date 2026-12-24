"""A szerkesztoi adatlap minden mezoje: statusz, hajotipus, terulet, zaszlo, azonositok.

**A szerkesztoi adatlap-szerkeszto (minden mezo szerkesztheto):**

- **a `vessel` uj oszlopjogai** -> a `status`, a `vessel_type_code`,
  az `operating_area` es a `flag_country_code` olvashato es irhato ->
  **a `vt_vessel_editor` szuk szerep eddig nem ferhetett hozzajuk** ->
  **a szerkesztoi PATCH 503-at adott volna**;
- **a `vessel_identifier` irasa** -> **az azonositok (MMSI/ENI/IMO/
  hivojel) a kanonikus tablaban elnek** (a `vessel` lapos oszlopait a
  triggerek irjak) -> **a szerkeszto a regi aktiv sort `valid_to`-val
  lezarja es uj sort szur be** -> **INSERT es UPDATE (`valid_to`) jog**;
- **az `origin` CHECK bovitese** -> **a szerkesztoi azonositot
  `'editorial'` eredetu sor jeloli** (mint a `vessel_data_origin`);
- **a `vessel_type` es a `country` SELECT joga** -> **a szerkeszto a
  tipust es a zaszloorszagot a tranzakcioban ellenorzi** -> **a hibas
  ertek 422, nem adatbazis-hiba**.

**A `0001` migracio FAGYASZTOTT** -> **minden valtozas uj migracio**.
"""

from alembic import op

revision = "20261224_0044"
down_revision = "20261220_0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE public.vessel_identifier DROP CONSTRAINT vessel_identifier_origin_check"
    )
    op.execute("""
        ALTER TABLE public.vessel_identifier
        ADD CONSTRAINT vessel_identifier_origin_check
        CHECK (origin IN ('ais','official','operator_claimed','editorial'))
    """)
    op.execute("""
        GRANT SELECT (callsign, vessel_type_code, operating_area, flag_country_code),
              UPDATE (status, vessel_type_code, operating_area, flag_country_code)
        ON public.vessel TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (origin, valid_from),
              INSERT (vessel_id, identifier_type, value, is_primary,
                      origin, valid_from, valid_to),
              UPDATE (valid_to)
        ON public.vessel_identifier TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (code, category_code, is_self_propelled, operating_area)
        ON public.vessel_type TO vt_vessel_editor
    """)
    op.execute("""
        GRANT SELECT (code, name_local)
        ON public.country TO vt_vessel_editor
    """)


def downgrade() -> None:
    op.execute("REVOKE SELECT (code, name_local) ON public.country FROM vt_vessel_editor")
    op.execute(
        "REVOKE SELECT (code, category_code, is_self_propelled, operating_area) "
        "ON public.vessel_type FROM vt_vessel_editor"
    )
    op.execute(
        "REVOKE SELECT (origin, valid_from), "
        "INSERT (vessel_id, identifier_type, value, is_primary, origin, valid_from, valid_to), "
        "UPDATE (valid_to) ON public.vessel_identifier FROM vt_vessel_editor"
    )
    op.execute(
        "REVOKE SELECT (callsign, vessel_type_code, operating_area, flag_country_code), "
        "UPDATE (status, vessel_type_code, operating_area, flag_country_code) "
        "ON public.vessel FROM vt_vessel_editor"
    )
    # **A regi CHECK nem engedi az 'editorial' erteket** -> **a
    # visszaallitas elott az ilyen sorok 'official'-ra valtoznak** ->
    # **a szerkesztoi azonosito hivatalos javitasnak szamit**.
    op.execute("UPDATE public.vessel_identifier SET origin = 'official' WHERE origin = 'editorial'")
    op.execute(
        "ALTER TABLE public.vessel_identifier DROP CONSTRAINT vessel_identifier_origin_check"
    )
    op.execute("""
        ALTER TABLE public.vessel_identifier
        ADD CONSTRAINT vessel_identifier_origin_check
        CHECK (origin IN ('ais','official','operator_claimed'))
    """)
