"""Az AIS-ból származó hajónevek szűrése (a sérült vevőadatok ellen)."""

import pytest

from duna.domain.text import is_valid_ais_name


@pytest.mark.parametrize(
    "name",
    [
        "CSANAD",
        "L'EUROPE",
        "URIAH HEEP +SL QUEEN",
        "S. S. MARIA THERESA",
        "SZENTENDRE 2.",
        "LEMBERG & CO",
        "RUBIKON 35",
    ],
)
def test_a_valodi_hajonevek_atmennek(name: str) -> None:
    assert is_valid_ais_name(name)


@pytest.mark.parametrize(
    "name",
    [
        'PALN;.AA',
        "MER!KN",
        "I +O#SBKSSPK:HLGWP:",
        "L +#[CG[KLAG4X6'8",
        "\\ /OAZGS#G\\I,L$G7P^",
        "L +O#[CGOSXK:HLGWP:",
        'VALADOJAKARATTYA"',
        "B(",
        "CSANAA   *",
        'CSANAD"',
        "SZENQ #RHGTNFDA)(P",
        ".]0A,1DI9%O!QE>=F( I",
        "",
        "A",
    ],
)
def test_a_serult_ais_nevek_kiszuronek(name: str) -> None:
    assert not is_valid_ais_name(name)
