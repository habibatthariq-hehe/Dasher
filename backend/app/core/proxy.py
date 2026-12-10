"""Trusted-proxy handling for forwarded headers.

Forwarded headers (`X-Forwarded-For`, `X-Forwarded-Proto`) are honored only
when the direct peer is inside the configured trusted-proxies networks.
With the default empty configuration they are ignored entirely, which fails
closed for direct deployments.
"""

import ipaddress


def parse_trusted_proxies(value: str | None) -> tuple:
    if not value:
        return ()
    networks = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            networks.append(ipaddress.ip_network(part, strict=True))
        except ValueError as exc:
            raise ValueError(f"invalid trusted proxy entry: {part!r}") from exc
    return tuple(networks)


def _parse_ip(value: str | None):
    if not value:
        return None
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def is_trusted_proxy(peer: str | None, nets) -> bool:
    ip = _parse_ip(peer)
    if ip is None:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip.version == net.version and ip in net for net in nets)


def effective_client_ip(headers, peer: str | None, nets) -> str:
    if not is_trusted_proxy(peer, nets):
        return peer or "unknown"
    forwarded_for = ""
    if headers is not None:
        try:
            forwarded_for = headers.get("x-forwarded-for", "") or ""
        except AttributeError:
            forwarded_for = ""
    parts = [part.strip() for part in forwarded_for.split(",") if part.strip()]
    chain = [part for part in parts if _parse_ip(part) is not None]
    if not chain:
        return peer or "unknown"
    for candidate in reversed(chain):
        if not is_trusted_proxy(candidate, nets):
            return candidate
    return chain[0]


def effective_scheme(headers, peer: str | None, nets, url_scheme: str) -> str:
    if is_trusted_proxy(peer, nets) and headers is not None:
        try:
            forwarded = (headers.get("x-forwarded-proto", "") or "").lower()
        except AttributeError:
            forwarded = ""
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return url_scheme
