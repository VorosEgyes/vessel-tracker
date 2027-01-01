"""Az uj uzemelteto letrehozasahoz szukseges jogok a `vt_operator_editor` szerepnek.

**A cel:** a szerkesztoi felulet "Uzemeltetok karbantartasa" oldalan a
"Uj uzemelteto" gomb utan az `operator` sor (es a megadott nyelvi
sorok) letrejon. A szerep eddig csak SELECT/UPDATE joggal birt az
`operator` tablan (a `20261231_0057` migracio), ezert az INSERT-et es
az identitas-oszlop szekvenciajanak hasznalatat most kapja meg.

**A jogosultsagok:**
- `operator`: INSERT a szerkesztheto oszlopokra (az `id` identity
  oszlop, ezert a szekvencia generalja);
- `operator_id_seq`: USAGE es SELECT (a `nextval` hivasahoz es a
  beszurt azonosito visszakapasahoz).
"""

from alembic import op

revision = "20270101_0063"
down_revision = "20261231_0062"
branch_labels = None
depends_on = None

_ROLE = "vt_operator_editor"


def upgrade() -> None:
    op.execute(
        f"GRANT INSERT (legal_name, country_code, website, founded) ON public.operator TO {_ROLE}"
    )
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE public.operator_id_seq TO {_ROLE}")


def downgrade() -> None:
    op.execute(f"REVOKE USAGE, SELECT ON SEQUENCE public.operator_id_seq FROM {_ROLE}")
    op.execute(
        f"REVOKE INSERT (legal_name, country_code, website, founded) "
        f"ON public.operator FROM {_ROLE}"
    )
