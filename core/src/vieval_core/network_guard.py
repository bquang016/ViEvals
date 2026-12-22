"""SSRF, destination binding, and local-first network policy guard (SEC06, P2.7, M02/R04)."""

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
        "metadata",
        "fd00:ec2::254",
    }
)

DnsResolver = Callable[[str, int], Sequence[str]]


class NetworkPolicyError(Exception):
    """Raised when an outbound URL violates SSRF, DNS binding, or local-first network policy."""


class ValidatedDestination(BaseModel):
    """Canonical validated destination with resolved IP pinned for connection binding (M02/R04)."""

    url: str
    scheme: str
    host: str
    port: int
    origin: str
    pinned_ip: str | None = None
    resolved_ips: list[str] = Field(default_factory=list)


def _canonical_origin(scheme: str, host: str, port: int) -> str:
    scheme_l = scheme.lower()
    host_l = host.lower()
    if ":" in host_l and not host_l.startswith("["):
        host_fmt = f"[{host_l}]"
    else:
        host_fmt = host_l
    is_default = (scheme_l == "http" and port == 80) or (scheme_l == "https" and port == 443)
    return f"{scheme_l}://{host_fmt}" if is_default else f"{scheme_l}://{host_fmt}:{port}"


class NetworkPolicy(BaseModel):
    """Outbound destination policy for target & provider adapters (P2.6, P2.7, DR04-B/C)."""

    allow_external_cloud: bool = False
    allowed_origins: list[str] = Field(default_factory=list)
    follow_redirects: bool = False

    def normalized_allowed_origins(self) -> set[str]:
        origins: set[str] = set()
        for raw in self.allowed_origins:
            parsed = urlparse(raw.strip())
            if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
                port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
                origins.add(_canonical_origin(parsed.scheme, parsed.hostname, port))
        return origins


def _default_dns_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ip_val = str(sockaddr[0])
            if ip_val not in ips:
                ips.append(ip_val)
    return ips


def _is_forbidden_ip(ip_str: str) -> bool:
    """Reject metadata, link-local, multicast, unspecified, and IPv4-mapped forbidden IPs."""
    raw = ip_str.split("%", 1)[0].strip()
    try:
        ip_obj = ipaddress.ip_address(raw)
    except ValueError:
        return True

    # Unwrap IPv4-mapped IPv6 addresses (e.g. ::ffff:169.254.169.254)
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped

    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        return True
    if str(ip_obj) in _CLOUD_METADATA_HOSTS:
        return True
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in ipaddress.ip_network("0.0.0.0/8"):
        return True
    return False


def validate_destination(
    url: str,
    *,
    policy: NetworkPolicy,
    is_mock_transport: bool = False,
    resolver: DnsResolver | None = None,
) -> ValidatedDestination:
    """Validate URL against SSRF, metadata, DNS rebinding, credentials-in-URL, and local policy."""
    cleaned = url.strip()
    if not cleaned:
        raise NetworkPolicyError("Destination URL must not be empty.")

    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        raise NetworkPolicyError("Destination URL must use http or https with a valid host.")

    if parsed.username is not None or parsed.password is not None:
        raise NetworkPolicyError("Credentials embedded in destination URL are forbidden.")

    host = parsed.hostname.lower().rstrip(".")
    if not host:
        raise NetworkPolicyError("Destination URL must contain a valid hostname.")

    if host in _CLOUD_METADATA_HOSTS:
        raise NetworkPolicyError("Cloud metadata endpoints are strictly forbidden.")

    port = parsed.port or (443 if scheme == "https" else 80)
    origin = _canonical_origin(scheme, host, port)

    # Check literal IP host for metadata/link-local/mapped-IPv4 even on mock transport (FH04/IA08)
    literal_ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        literal_ip_obj = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        literal_ip_obj = None

    literal_ip_str: str | None = None
    if literal_ip_obj is not None:
        if _is_forbidden_ip(str(literal_ip_obj)):
            raise NetworkPolicyError(f"Destination IP {host!r} is forbidden by SSRF guard.")
        literal_ip_str = str(literal_ip_obj)

    if is_mock_transport:
        resolved_mock_ips: list[str] = [literal_ip_str] if literal_ip_str else []
        if resolver is not None and literal_ip_str is None:
            try:
                resolved_mock_ips = list(resolver(host, port))
            except OSError as exc:
                raise NetworkPolicyError(f"Failed to resolve destination host {host!r}.") from exc
            if not resolved_mock_ips:
                raise NetworkPolicyError(f"No IP addresses resolved for destination host {host!r}.")
            for ip_str in resolved_mock_ips:
                if _is_forbidden_ip(ip_str):
                    raise NetworkPolicyError(
                        f"Resolved destination IP {ip_str!r} is forbidden by SSRF guard."
                    )
        return ValidatedDestination(
            url=cleaned,
            scheme=scheme,
            host=host,
            port=port,
            origin=origin,
            pinned_ip=resolved_mock_ips[0] if resolved_mock_ips else None,
            resolved_ips=resolved_mock_ips,
        )

    # Resolve DNS right before connection to bind destination IP and block DNS rebinding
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

    allowed_origins = policy.normalized_allowed_origins()
    if origin not in allowed_origins and not policy.allow_external_cloud:
        raise NetworkPolicyError(
            "Outbound destination is not in the authorized local/internal allowlist "
            "and external cloud calls are disabled by policy ($0 local-first guard)."
        )

    return ValidatedDestination(
        url=cleaned,
        scheme=scheme,
        host=host,
        port=port,
        origin=origin,
        pinned_ip=resolved_ips[0],
        resolved_ips=resolved_ips,
    )


def validate_destination_url(
    url: str,
    *,
    policy: NetworkPolicy,
    is_mock_transport: bool = False,
    resolver: DnsResolver | None = None,
) -> str:
    """Validate destination URL and return canonical URL string."""
    return validate_destination(
        url,
        policy=policy,
        is_mock_transport=is_mock_transport,
        resolver=resolver,
    ).url


def _format_ip_for_url(ip_str: str) -> str:
    return f"[{ip_str}]" if ":" in ip_str and not ip_str.startswith("[") else ip_str


class PinnedNetworkTransport(httpx.AsyncBaseTransport):
    """HTTPX transport that re-validates every request and binds connect target to pinned IP.

    Prevents TOCTOU DNS rebinding, blocks untrusted proxy env vars (`trust_env=False`),
    and enforces `NetworkPolicy` consistently across all adapters (M02/R04).
    """

    def __init__(
        self,
        *,
        policy: NetworkPolicy,
        resolver: DnsResolver | None = None,
        inner_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._policy = policy
        self._resolver = resolver
        self._inner = inner_transport or httpx.AsyncHTTPTransport(retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        dest = validate_destination(
            str(request.url),
            policy=self._policy,
            is_mock_transport=False,
            resolver=self._resolver,
        )
        pinned_request = request
        if dest.pinned_ip and dest.pinned_ip != dest.host:
            # Bind socket connection directly to validated IP while preserving Host & TLS SNI
            pinned_host = _format_ip_for_url(dest.pinned_ip)
            pinned_url = request.url.copy_with(host=pinned_host, port=dest.port)
            headers = httpx.Headers(request.headers)
            default_port = 443 if dest.scheme == "https" else 80
            host_header = dest.host if dest.port == default_port else f"{dest.host}:{dest.port}"
            headers["host"] = host_header
            extensions = dict(request.extensions)
            if dest.scheme == "https":
                extensions["sni_hostname"] = dest.host
            pinned_request = httpx.Request(
                method=request.method,
                url=pinned_url,
                headers=headers,
                stream=request.stream,
                extensions=extensions,
            )
        return await self._inner.handle_async_request(pinned_request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def is_mock_async_client(client: httpx.AsyncClient | None) -> bool:
    return client is not None and isinstance(
        getattr(client, "_transport", None), httpx.MockTransport
    )


def build_safe_async_client(
    timeout_sec: float = 15.0,
    *,
    policy: NetworkPolicy | None = None,
    resolver: DnsResolver | None = None,
    inner_transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Create a hardened HTTPX AsyncClient: no redirects, trust_env=False, IP-pinned transport."""
    transport: httpx.AsyncBaseTransport | None = None
    if policy is not None or inner_transport is not None:
        transport = PinnedNetworkTransport(
            policy=policy or NetworkPolicy(),
            resolver=resolver,
            inner_transport=inner_transport,
        )
    return httpx.AsyncClient(
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(timeout_sec),
        transport=transport,
    )
