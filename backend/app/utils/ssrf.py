"""SSRF protection for outbound URL fetches."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
}


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_private_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
        or addr in ipaddress.ip_network("169.254.0.0/16")
        or addr in ipaddress.ip_network("100.64.0.0/10")
    )


def validate_public_http_url(url: str) -> str:
    """Validate URL scheme/host. Raises ValueError if unsafe."""
    raw = (url or "").strip()
    if not raw:
        raise ValueError("URL is empty")
    if len(raw) > 2000:
        raise ValueError("URL is too long")

    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only http and https URLs are allowed")
    if not parsed.hostname:
        raise ValueError("URL host is missing")
    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTNAMES or host.endswith(".localhost"):
        raise ValueError("Localhost and metadata hosts are blocked")
    if host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("Internal hostnames are blocked")

    if _is_ip_literal(host) and _is_private_ip(host):
        raise ValueError("Private or reserved IP addresses are blocked")

    if parsed.username or parsed.password:
        raise ValueError("URLs with credentials are blocked")

    return raw


def resolve_and_check_host(hostname: str) -> None:
    """DNS resolve and ensure no private addresses (best effort)."""
    host = hostname.lower().rstrip(".")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve host: {host}") from exc
    if not infos:
        raise ValueError(f"Could not resolve host: {host}")
    for info in infos:
        ip = info[4][0]
        try:
            if _is_private_ip(ip):
                raise ValueError(f"Host resolves to a blocked address ({ip})")
        except ValueError as exc:
            if "blocked" in str(exc).lower():
                raise
