"""Unit tests for the ITU MID -> ISO 3166-1 alpha-2 mapping."""

import pytest

from duna.domain.mmsi import MID_COUNTRY_CODES, mmsi_country_code


@pytest.mark.parametrize(
    ("mmsi", "expected"),
    [
        (243123456, "HU"),  # Hungary
        (269123456, "CH"),  # Switzerland
        (211123456, "DE"),  # Germany
        (203123456, "AT"),  # Austria
        (267123456, "SK"),  # Slovakia
        (271123456, "TR"),  # Türkiye
        (201123456, "AL"),  # Albania
        (232123456, "GB"),  # United Kingdom
        (308123456, "BS"),  # Bahamas
        (511123456, "PW"),  # Palau
        (775123456, "VE"),  # Venezuela
        (231123456, "FO"),  # Faroe Islands
        (236123456, "GI"),  # Gibraltar
        (982431234, "HU"),  # auxiliary craft of a Hungarian parent ship
        (992431234, "HU"),  # Hungarian aid to navigation
        (111243123, "HU"),  # SAR aircraft
        # Invalid, unallocated or truncated MMSIs have no country.
        (None, None),
        (444200817, None),  # 444 is not an ITU MID
        (924304238, None),  # 924 is not an ITU MID
        (2430003, None),  # truncated/short value
        (2431234567, None),  # too long
        (0, None),
    ],
)
def test_mmsi_country_code(mmsi: int | None, expected: str | None) -> None:
    assert mmsi_country_code(mmsi) == expected


def test_mid_country_codes_are_iso_alpha2_and_include_the_danube_flags() -> None:
    assert all(
        len(code) == 2 and code.isupper() and code.isalpha() for code in MID_COUNTRY_CODES.values()
    )
    for mid in (243, 203, 211, 238, 264, 267, 269, 270, 271, 272, 279):
        assert mid in MID_COUNTRY_CODES
    assert len(MID_COUNTRY_CODES) == len(set(MID_COUNTRY_CODES))
