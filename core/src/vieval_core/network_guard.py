"""SSRF, destination allowlist, and local-first network policy guard (SEC06, P2.7, P2-AC18)."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Sequence
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

_CLOUD_METADATA_HOSTS: frozenset[str] = frozenset(
    {
        "169.254.169.254",
        "169.254.170.2",
        "metadata.google.internal",
        "metadata.goog",
        "fd00:ec2::254",
    }
)

DnsResolver = Callable[[str, int], Sequence[str]]


class NetworkPolicyError(ValueError):
    """Raised when an outbound URL violates SSRF or local-first network policy."""


class NetworkPolicy(BaseModel):
    """Outbound destination policy for target & provider adapters (P2.6, P2.7, DR04-B/C)."""

    allow_external_cloud: bool = False
    allowed_origins: list[str] = Field(default_factory=list)
    follow_redirects: bool = False

    def normalized_allowed_origins(self) -> set[str]:
        origins: set[str] = set()
        for raw in self.allowed_origins:
            parsed = urlparse(raw.strip())
            if parsed.scheme in {"http", "https"} and parsed.netloc:
                origins.add(f"{parsed.scheme.lower()}://{parsed.netloc.lower()}")
        return origins


def _default_dns_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ips.append(str(sockaddr[0]))
    return ips


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        return True
    if str(ip_obj) in _CLOUD_METADATA_HOSTS:
        return True
    return False


def validate_destination_url(
    url: str,
    *,
    policy: NetworkPolicy,
    is_mock_transport: bool = False,
    resolver: DnsResolver | None = None,
) -> str:
    """Validate destination URL against SSRF, metadata, DNS rebinding, and local-first policy."""
    cleaned = url.strip()
    if not cleaned:
        raise NetworkPolicyError("Destination URL must not be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise NetworkPolicyError("Destination URL must use http or https with a valid host.")

    host = parsed.hostname.lower()
    if host in _CLOUD_METADATA_HOSTS:
        raise NetworkPolicyError("Cloud metadata endpoints are strictly forbidden.")

    # Check literal IP host for metadata/link-local even on mock transport
    try:
        literal_ip = ipaddress.ip_address(host)
        if _is_forbidden_ip(str(literal_ip)):
            raise NetworkPolicyError(f"Destination IP {host!r} is forbidden by SSRF guard.")
    except ValueError:
        pass

    if is_mock_transport:
        return cleaned

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    allowed_origins = policy.normalized_allowed_origins()

    # Resolve DNS to guard against DNS rebinding to metadata/link-local ranges
    resolve_fn = resolver or _default_dns_resolver
    try:
        resolved_ips = list(resolve_fn(host, port))
    except OSError as exc:
        raise NetworkPolicyError(f"Failed to resolve destination host {host!r}.") from exc

    if not resolved_ips:
        raise NetworkPolicyError(f"No IP addresses resolved for destination host {host!r}.")

    for ip_str in resolved_ips:
        if _is_forbidden_ip(ip_str):
            raise NetworkPolicyError(
                f"Resolved destination IP {ip_str!r} is forbidden by SSRF guard."
            )

    if origin in allowed_origins:
        return cleaned

    if not policy.allow_external_cloud:
        raise NetworkPolicyError(
            "Outbound destination is not in the authorized local/internal allowlist "
            "and external cloud calls are disabled by policy ($0 local-first guard)."
        )

    return cleaned


def is_mock_async_client(client: httpx.AsyncClient | None) -> bool:
    return client is not None and isinstance(
        getattr(client, "_transport", None), httpx.MockTransport
    )


def build_safe_async_client(timeout_sec: float = 15.0) -> httpx.AsyncClient:
    """Create an HTTPX AsyncClient with redirects disabled to prevent cross-origin auth leaks."""
    return httpx.AsyncClient(
        follow_redirects=False,
        timeout=httpx.Timeout(timeout_sec),
    )
