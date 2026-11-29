import pytest

from duna.services.client_ip import login_client_ip


def test_untrusted_peer_cannot_spoof_forwarded_for() -> None:
    assert login_client_ip("192.0.2.1", ["203.0.113.1"], ["10.0.0.0/8"]) == "192.0.2.1"
    assert login_client_ip("::ffff:192.0.2.1", ["invalid"], []) == "192.0.2.1"


def test_trusted_proxy_chain_stops_at_first_untrusted_hop() -> None:
    assert (
        login_client_ip(
            "10.0.0.2",
            ["198.51.100.10, 203.0.113.9, 10.0.0.1"],
            ["10.0.0.0/8"],
        )
        == "203.0.113.9"
    )
    assert login_client_ip("10.0.0.2", ["::ffff:192.0.2.1"], ["10.0.0.0/8"]) == "192.0.2.1"


@pytest.mark.parametrize(
    ("peer", "headers", "networks"),
    [
        ("bad", [], []),
        ("192.0.2.1", [], ["bad"]),
        ("192.0.2.1", [], ["10.1.1.1/8"]),
        ("10.0.0.2", [], ["10.0.0.0/8"]),
        ("10.0.0.2", ["192.0.2.1", "192.0.2.2"], ["10.0.0.0/8"]),
        ("10.0.0.2", ["192.0.2.1, invalid"], ["10.0.0.0/8"]),
        ("10.0.0.2", ["fe80::1%en0"], ["10.0.0.0/8"]),
        ("10.0.0.2", ["10.0.0.1"], ["10.0.0.0/8"]),
        ("10.0.0.2", [",".join(["192.0.2.1"] * 33)], ["10.0.0.0/8"]),
        ("10.0.0.2", ["1" * 4097], ["10.0.0.0/8"]),
    ],
)
def test_trusted_proxy_resolution_fails_closed(peer, headers, networks) -> None:
    with pytest.raises(ValueError):
        login_client_ip(peer, headers, networks)
