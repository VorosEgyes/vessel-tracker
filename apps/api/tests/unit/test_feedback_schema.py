"""A nyilvános visszajelzés `claimed_values` kulcsainak ellenőrzése."""

import pytest
from pydantic import ValidationError

from duna.schemas.vessel import FeedbackCreate


def test_known_claimed_fields_are_accepted():
    payload = FeedbackCreate(
        vessel_id=1,
        body="A hossz helytelen.",
        claimed_values={"length_m": "120.50", "passenger_capacity": 120},
    )
    assert payload.claimed_values == {"length_m": "120.50", "passenger_capacity": 120}


def test_an_unknown_claimed_field_is_rejected():
    with pytest.raises(ValidationError):
        FeedbackCreate(
            vessel_id=1,
            body="A hossz helytelen.",
            claimed_values={"not_a_field": "x"},
        )
