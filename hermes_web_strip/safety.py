"""SSRF / private-network guards for Web Strip.

This module always blocks loopback, private, link-local, CGNAT, multicast,
reserved and cloud-metadata targets, and re-checks every redirect hop
*before* connecting. Hermes also re-gates a provider's reported final URL
after extract, but that check happens after a provider has already fetched.
Web Strip refuses to dial an unsafe hop in the first place, and never uses
blind automatic redirects.
"""
from __future__ import annotations

import ipaddress
import logging
import socket
from typing import Callable, Iterable
from urllib.parse import urljoin, urlparse

logger = logging.getLogger("plugins.web_strip")

MAX_REDIRECTS = 5
_HTTP_SCHEMES = {"http", "https"}

# Sentinel hostnames that must never be contacted (cloud metadata, k8s).
_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata",
    "metadata.google.internal",
    "metadata.google.com",
    "metadata.goog",
    "instance-data",
    "kubernetes",
    "kubernetes.default",
    "kubernetes.default.svc",
    "kubernetes.default.svc.cluster.local",
}

_ALWAYS_BLOCKED_NETWORKS = (
    ipaddress.ip_network("169.254.169.254/32"),  # AWS/GCP/Azure metadata
    ipaddress.ip_network("fd00:ec2::254/128"),
)

_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network((int("c0a80000", 16), 16)),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::ffff:0:0/96"),  # classified via embedded IPv4 below
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
    ipaddress.ip_network("2001:db8::/32"),
)


def _embedded(ip: ipaddress._BaseAddress) -> ipaddress._BaseAddress:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    # IPv4-translated ::ffff:0:0/96
    if isinstance(ip, ipaddress.IPv6Address):
        packed = ip.packed
        if packed[:10] == b"\x00" * 10 and packed[10:12] == b"\xff\xff":
            return ipaddress.IPv4Address(packed[12:])
        if packed[:12] == b"\x00" * 10 + b"\xff\xff":
            return ipaddress.IPv4Address(packed[12:])
    return ip


def _is_blocked_ip(ip: ipaddress._BaseAddress) -> str | None:
    ip = _embedded(ip)
    for net in _ALWAYS_BLOCKED_NETWORKS:
        try:
            if ip in net:
                return "cloud metadata address"
        except TypeError:
            continue
    for net in _BLOCKED_NETWORKS:
        try:
            if ip in net:
                if str(net).startswith("169.254.169.254") or str(net).startswith("fd00:ec2"):
                    return "cloud metadata address"
                return "private/internal address"
        except TypeError:
            continue
    # ipaddress helpers as a backstop (covers unique-local etc. we listed).
    if any((
        getattr(ip, "is_private", False),
        getattr(ip, "is_loopback", False),
        getattr(ip, "is_link_local", False),
        getattr(ip, "is_reserved", False),
        getattr(ip, "is_multicast", False),
        getattr(ip, "is_unspecified", False),
    )):
        return "private/internal address"
    return None


def _hostname(url: str) -> str:
    try:
        parsed = urlparse(url)
    except Exception:
        return ""
    host = (parsed.hostname or "").strip().lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host


def _has_userinfo(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return True
    return bool(parsed.username or parsed.password)


def resolve_ips(hostname: str, resolver: Callable = socket.getaddrinfo) -> list[ipaddress._BaseAddress]:
    # Literal IP: no DNS.
    try:
        return [ipaddress.ip_address(hostname)]
    except ValueError:
        pass
    try:
        info = resolver(hostname, None)
    except OSError as exc:
        raise UnsafeURL(f"Blocked: DNS resolution failed for {hostname}: {exc}") from exc
    ips: list[ipaddress._BaseAddress] = []
    for entry in info:
        sockaddr = entry[4]
        addr = sockaddr[0]
        # Some stacks return %iface suffixes on IPv6.
        addr = addr.split("%", 1)[0]
        try:
            ips.append(ipaddress.ip_address(addr))
        except ValueError as exc:
            raise UnsafeURL(f"Blocked: unparseable IP address {addr!r} for {hostname}") from exc
    if not ips:
        raise UnsafeURL(f"Blocked: DNS resolution returned no addresses for {hostname}")
    return ips


class UnsafeURL(ValueError):
    """The URL must not be fetched."""


def check_url(
    url: str,
    *,
    resolver: Callable = socket.getaddrinfo,
    use_hermes: bool = True,
) -> str:
    """Return the URL if it is safe to dial, else raise UnsafeURL."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeURL("Blocked: empty URL")
    url = url.strip()
    try:
        parsed = urlparse(url)
    except Exception as exc:
        raise UnsafeURL(f"Blocked: unparseable URL: {exc}") from exc
    scheme = (parsed.scheme or "").strip().lower()
    if scheme not in _HTTP_SCHEMES:
        raise UnsafeURL(f"Blocked: unsupported URL scheme: {scheme or '<empty>'}")
    if _has_userinfo(url):
        raise UnsafeURL("Blocked: ambiguous URL authority (userinfo)")
    host = _hostname(url)
    if not host:
        raise UnsafeURL("Blocked: URL has no hostname")
    if host in _BLOCKED_HOSTNAMES:
        raise UnsafeURL(f"Blocked: internal hostname: {host}")

    for ip in resolve_ips(host, resolver=resolver):
        reason = _is_blocked_ip(ip)
        if reason is not None:
            raise UnsafeURL(f"Blocked: {reason}: {host} -> {ip}")

    # use_hermes is accepted for call-site compatibility. This gate is self-contained
    # so the plugin does not import private Hermes surfaces.
    _ = use_hermes
    return url


def next_redirect(current: str, location: str | None) -> str:
    if not location or not str(location).strip():
        raise UnsafeURL("Blocked: redirect with no Location header")
    return urljoin(current, str(location).strip())


def iter_hops(
    start_url: str,
    *,
    resolver: Callable = socket.getaddrinfo,
    use_hermes: bool = True,
    max_redirects: int = MAX_REDIRECTS,
) -> Iterable[str]:
    """Yield each URL that is safe to request, starting with *start_url*."""
    check_url(start_url, resolver=resolver, use_hermes=use_hermes)
    yield start_url


def guarded_get(
    url: str,
    *,
    client,
    timeout: float,
    headers: dict,
    resolver: Callable = socket.getaddrinfo,
    use_hermes: bool = True,
    max_redirects: int = MAX_REDIRECTS,
):
    """GET *url* with manual redirects, re-checking every hop before dialing.

    *client* is an httpx.Client-like object with ``follow_redirects`` already
    disabled. Returns the first non-redirect response. Raises UnsafeURL on a
    blocked hop, or ValueError on too many redirects.
    """
    current = url
    for hop in range(max_redirects + 1):
        check_url(current, resolver=resolver, use_hermes=use_hermes)
        resp = client.get(current, timeout=timeout, headers=headers)
        status = getattr(resp, "status_code", 0)
        if status in (301, 302, 303, 307, 308) or bool(getattr(resp, "is_redirect", False)):
            headers_map = getattr(resp, "headers", {}) or {}
            location = None
            for key, val in (headers_map.items() if hasattr(headers_map, "items") else []):
                if str(key).lower() == "location":
                    location = val
                    break
            if location is None:
                location = headers_map.get("Location") if hasattr(headers_map, "get") else None
            # Resolve against the response URL when the client exposes one.
            base = str(getattr(resp, "url", current) or current)
            current = next_redirect(base, location)
            continue
        return resp
    raise UnsafeURL(f"Blocked: too many redirects (>{max_redirects})")
