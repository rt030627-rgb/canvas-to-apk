from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

ALLOWED_HOSTS = frozenset(
    {
        "cdnjs.cloudflare.com",
        "cdn.jsdelivr.net",
        "esm.sh",
        "unpkg.com",
        "ajax.googleapis.com",
        "cdn.tailwindcss.com",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
    }
)
MODULE_HOSTS = frozenset({"cdn.jsdelivr.net", "esm.sh", "unpkg.com"})


class NetworkPolicyError(Exception):
    """A URL or socket destination violates the fail-closed policy."""


class SecurityPolicyError(NetworkPolicyError):
    """A network destination or integrity check must never be downgraded to fallback."""


def _header(headers: dict[str, str], key: str) -> str | None:
    wanted = key.lower()
    return next((value for name, value in headers.items() if name.lower() == wanted), None)


def _public_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError as exc:
        raise SecurityPolicyError(f"invalid peer IP: {value}") from exc
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if (
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    ):
        raise SecurityPolicyError(f"non-public destination IP blocked: {address}")
    return address


def validate_url(url: str) -> tuple[str, int, str]:
    """Validate a single HTTPS hop and return host, port, request target."""
    try:
        parts = urlsplit(url)
        raw_host = parts.hostname or ""
        if raw_host.endswith("."):
            raise SecurityPolicyError("trailing-dot hostnames are not allowed")
        host = raw_host.lower()
        port = parts.port if parts.port is not None else 443
    except ValueError as exc:
        raise SecurityPolicyError("malformed URL or port") from exc
    if parts.scheme.lower() != "https":
        raise SecurityPolicyError("HTTPS is required")
    if parts.username is not None or parts.password is not None:
        raise SecurityPolicyError("URL user-info is not allowed")
    if host not in ALLOWED_HOSTS:
        if host.endswith(".googleapis.com"):
            raise SecurityPolicyError("Google Fonts and non-approved Google hosts are out of scope")
        raise SecurityPolicyError(f"host is not allowlisted: {host or '(empty)'}")
    if port != 443:
        raise SecurityPolicyError("non-default HTTPS ports are not allowed")
    path = parts.path or "/"
    if host == "fonts.googleapis.com" and path not in {"/css", "/css2"}:
        raise SecurityPolicyError("only the Google Fonts CSS API paths /css and /css2 are supported")
    if host == "fonts.gstatic.com" and not path.lower().endswith(".woff2"):
        raise SecurityPolicyError("only .woff2 files from fonts.gstatic.com are supported")
    target = path
    if parts.query:
        target += "?" + parts.query
    return host, port, target


def resolve_public_ips(host: str, port: int) -> list[str]:
    """Resolve once, reject any unsafe answer, then pin the selected address."""
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SecurityPolicyError(f"DNS resolution failed for {host}: {exc}") from exc
    addresses: list[str] = []
    for answer in answers:
        raw_address = answer[4][0]
        address = str(_public_ip(raw_address))
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise SecurityPolicyError(f"DNS returned no addresses for {host}")
    return addresses
