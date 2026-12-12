"""A hajótípus magyar neve: a „Cruzehajó" helyett „szállodahajó".

**A `ERI_8443`** (a CESNI/ES-RIS lista: „Cruise vessel") magyar neve a
magyar közlekedési nyelvben félrevezető volt: **a „cruzehajó" a
napi járatú turisztikai hajókat jelenti**, a magyar folyami
közlekedésben viszont **a szállással közlekedő utashajó a
„szállodahajó"** (a szomszédos `ERI_8440` a seedben már így
nevezi: „személyhajó, komp, vöröskeresztes hajó").

**A döntés (2026-12-12, a felhasználó): a „Cruzehajó" helyett
„szállodahajó"** -> **az `ERI_8447` („vitorlázó Cruzehajó") a
„vitorlázó szállodahajó"** lett -> **a lista egységes** (a magyar
érték nem a forráslista szó szerinti fordítása, hanem a magyar
hajóközönség terminológiája).

**A `0001` migráció FAGYASZTOTT** -> **a névváltozás új migráció**
-> **a `downgrade` a régi neveket állítja vissza**.

**Az angol (`0031`) fordítás NEM változik** -> **a nemzetközi szakszó
(`cruise ship`) a helyes az angol felületen**.
"""

from alembic import op

revision = "20261212_0038"
down_revision = "20261207_0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # **a magyar hajótípus-nevek** (a `vessel_type_i18n`).
    op.execute("""
        UPDATE vessel_type_i18n SET name = 'szállodahajó'
         WHERE vessel_type_code = 'ERI_8443' AND lang = 'hu'
    """)
    op.execute("""
        UPDATE vessel_type_i18n SET name = 'vitorlázó szállodahajó'
         WHERE vessel_type_code = 'ERI_8447' AND lang = 'hu'
    """)


def downgrade() -> None:
    # **a `0038` előtti nevek** -> **a „Cruzehajó" és a „vitorlázó
    # Cruzehajó"**.
    op.execute("""
        UPDATE vessel_type_i18n SET name = 'Cruzehajó'
         WHERE vessel_type_code = 'ERI_8443' AND lang = 'hu'
    """)
    op.execute("""
        UPDATE vessel_type_i18n SET name = 'vitorlázó Cruzehajó'
         WHERE vessel_type_code = 'ERI_8447' AND lang = 'hu'
    """)
