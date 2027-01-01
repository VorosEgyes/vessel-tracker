"""A nyilvános visszajelzés `claimed_values` és `vessel_id` ellenőrzése."""

import math

import pytest
from pydantic import ValidationError

from duna.schemas.vessel import MAX_CLAIMED_VALUE_LENGTH, FeedbackCreate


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


@pytest.mark.parametrize(
    "value",
    [math.nan, math.inf, -math.inf, 10**18, -(10**18)],
)
def test_non_finite_or_out_of_range_claimed_numbers_are_rejected(value):
    with pytest.raises(ValidationError):
        FeedbackCreate(
            vessel_id=1,
            body="A hossz helytelen.",
            claimed_values={"length_m": value},
        )


def test_a_too_long_claimed_string_is_rejected():
    accepted = "x" * MAX_CLAIMED_VALUE_LENGTH
    payload = FeedbackCreate(
        vessel_id=1,
        body="A hossz helytelen.",
        claimed_values={"length_m": accepted},
    )
    assert payload.claimed_values == {"length_m": accepted}
    with pytest.raises(ValidationError):
        FeedbackCreate(
            vessel_id=1,
            body="A hossz helytelen.",
            claimed_values={"length_m": accepted + "x"},
        )


def test_the_vessel_id_must_fit_a_postgresql_bigint():
    payload = FeedbackCreate(vessel_id=9_223_372_036_854_775_807, body="A hossz helytelen.")
    assert payload.vessel_id == 9_223_372_036_854_775_807
    with pytest.raises(ValidationError):
        FeedbackCreate(vessel_id=9_223_372_036_854_775_808, body="A hossz helytelen.")


def test_a_photo_allows_an_empty_body_and_requires_a_vessel_and_consent():
    photo = {"content": "aGVsbG8=", "source": " Készítő ", "consent": True}
    payload = FeedbackCreate(vessel_id=1, body="", photo=photo)
    assert payload.body == ""
    assert payload.photo is not None
    assert payload.photo.source == "Készítő"
    with pytest.raises(ValidationError):
        FeedbackCreate(vessel_id=None, body="", photo=photo)
    with pytest.raises(ValidationError):
        FeedbackCreate(vessel_id=1, body="", photo={**photo, "consent": False})
    with pytest.raises(ValidationError):
        FeedbackCreate(vessel_id=1, body="", photo={**photo, "source": "   "})
    with pytest.raises(ValidationError):
        FeedbackCreate(vessel_id=1, body="", photo={**photo, "extra": "x"})


def test_a_blank_body_without_a_photo_is_still_rejected():
    with pytest.raises(ValidationError):
        FeedbackCreate(vessel_id=1, body="   ")
