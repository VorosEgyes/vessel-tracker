"""Resolve the login client address from an explicitly trusted proxy chain."""

from __future__ import annotations

import ipaddress
from collections.abc import Sequence


def _address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if "%" in value:
        raise ValueError("Scoped IP addresses are not supported")
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def login_client_ip(peer: str, forwarded_for: Sequence[str], trusted_proxies: Sequence[str]) -> str:
    """Resolve X-Forwarded-For from the socket peer, rejecting ambiguous proxy input."""
    networks = [ipaddress.ip_network(network, strict=True) for network in trusted_proxies]
    client = _address(peer)

    def trusted(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
        return any(
            address.version == network.version and address in network for network in networks
        )

    if not trusted(client):
        return str(client)
    if len(forwarded_for) != 1:
        raise ValueError("A trusted proxy must supply exactly one X-Forwarded-For header")
    if len(forwarded_for[0]) > 4096:
        raise ValueError("X-Forwarded-For header is too long")
    parts = forwarded_for[0].split(",")
    if not 1 <= len(parts) <= 32:
        raise ValueError("Invalid X-Forwarded-For chain length")
    chain = [_address(part.strip()) for part in parts]
    for address in reversed(chain):
        if not trusted(client):
            break
        client = address
    if trusted(client):
        raise ValueError("X-Forwarded-For does not identify an untrusted client")
    return str(client)
