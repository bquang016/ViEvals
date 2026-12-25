"""Reusable Python Core Target Adapters for REST and Langflow (P2.4, P2-AC10, P2-AC11)."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Literal
from urllib.parse import parse_qsl, urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vieval_core.capabilities import AdapterCapabilities
from vieval_core.interfaces import HealthCheckResult, TargetAdapter, TargetInvocationResult
from vieval_core.mock_adapters import decide_mock_retry_action
from vieval_core.network_guard import (
    DnsResolver,
    NetworkPolicy,
    NetworkPolicyError,
    build_safe_async_client,
    is_mock_async_client,
    validate_destination_url,
)

_FORBIDDEN_AUTH_HEADERS: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "x-api-key",
        "api-key",
        "x-goog-api-key",
        "x-auth-token",
        "cookie",
        "set-cookie",
    }
)

_FORBIDDEN_CREDENTIAL_KEYS: frozenset[str] = frozenset(
    {
        "api_key",
        "apikey",
        "x_api_key",
        "x-api-key",
        "password",
        "passwd",
        "plaintext",
        "secret",
        "secret_key",
        "secret_value",
        "bearer_token",
        "access_token",
        "auth_token",
        "token",
        "authorization",
        "private_key",
        "credential",
        "credentials",
    }
)

_FORBIDDEN_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "api_key",
        "apikey",
        "key",
        "token",
        "access_token",
        "auth",
        "secret",
        "password",
        "passwd",
    }
)

_FORBIDDEN_AUTH_HEADER_TOKENS: frozenset[str] = frozenset(
    {
        "auth",
        "authorization",
        "token",
        "secret",
        "key",
        "apikey",
        "password",
        "passwd",
        "pwd",
        "credential",
        "credentials",
        "cred",
        "cookie",
        "session",
        "bearer",
        "signature",
        "sig",
        "jwt",
        "oauth",
        "private",
    }
)

_FORBIDDEN_AUTH_HEADER_NAMES: frozenset[str] = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "upgrade",
        "te",
        "trailer",
        "keep-alive",
        "proxy-connection",
        "origin",
        "referer",
        "cookie",
        "set-cookie",
    }
)

_SAFE_SCHEMA_KEYS: frozenset[str] = frozenset(
    {
        "secret_ref_id",
        "auth_type",
        "auth_header_name",
        "max_tokens",
        "max_output_tokens",
        "token_limit",
        "idempotency_key",
        "session_id",
        "response_text_path",
        "trace_path",
        "input_template",
        "static_headers",
        "key_version",
    }
)

_FORBIDDEN_CREDENTIAL_KEY_TOKENS: frozenset[str] = frozenset(
    {
        "secret",
        "password",
        "passwd",
        "pwd",
        "apikey",
        "credential",
        "credentials",
        "authorization",
        "bearer",
        "cookie",
        "oauth",
        "jwt",
        "plaintext",
    }
)

_FORBIDDEN_CREDENTIAL_TOKEN_PAIRS: frozenset[tuple[str, str]] = frozenset(
    {
        ("api", "key"),
        ("access", "key"),
        ("private", "key"),
        ("secret", "key"),
        ("auth", "key"),
        ("auth", "token"),
        ("access", "token"),
        ("refresh", "token"),
        ("bearer", "token"),
        ("session", "token"),
        ("id", "token"),
        ("auth", "header"),
        ("custom", "auth"),
        ("x", "auth"),
        ("x", "token"),
        ("x", "key"),
        ("x", "secret"),
        ("client", "secret"),
    }
)

_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_]{0,63}$")
_EMBEDDED_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)

_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)(?:^|\s)(?:bearer\s+\S+|basic\s+\S+|sk-[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z\-_]{16,}|ghp_[0-9A-Za-z]{20,}|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"
)


def _split_key_tokens(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name.strip())
    return [tok for tok in re.split(r"[^a-z0-9]+", spaced.lower()) if tok]


def _is_forbidden_credential_key(key_str: str) -> bool:
    key_lower = key_str.strip().lower()
    key_norm = key_lower.replace("-", "_")
    if key_norm in _SAFE_SCHEMA_KEYS:
        return False
    if key_norm in _FORBIDDEN_CREDENTIAL_KEYS or key_lower in _FORBIDDEN_CREDENTIAL_KEYS:
        return True
    tokens = _split_key_tokens(key_str)
    token_set = set(tokens)
    if token_set & _FORBIDDEN_CREDENTIAL_KEY_TOKENS:
        return True
    for a, b in _FORBIDDEN_CREDENTIAL_TOKEN_PAIRS:
        if a in token_set and b in token_set:
            return True
    if "token" in token_set and not (token_set & {"max", "limit", "count", "budget", "usage"}):
        return True
    return False


def _assert_safe_url(url: str, field_name: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"{field_name} must be a valid http or https URL.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{field_name} must not contain embedded credentials.")
    for k, v in parse_qsl(parsed.query, keep_blank_values=True):
        if (
            k.lower() in _FORBIDDEN_QUERY_PARAMS
            or _is_forbidden_credential_key(k)
            or _CREDENTIAL_VALUE_RE.search(v)
        ):
            raise ValueError(
                f"{field_name} must not contain credential query parameters; use secret_ref_id."
            )
    return cleaned


def assert_safe_url(url: str, field_name: str = "url") -> str:
    """Public validator ensuring URL is http/https with no embedded credentials or query secrets."""
    return _assert_safe_url(url, field_name)


def sanitize_url_for_display(url: str) -> str:
    """Defensively strip userinfo or credential query params from historical URLs."""
    cleaned = url.strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return "[invalid-url-redacted]"
    has_userinfo = parsed.username is not None or parsed.password is not None
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    has_bad_query = any(
        k.lower() in _FORBIDDEN_QUERY_PARAMS
        or _is_forbidden_credential_key(k)
        or _CREDENTIAL_VALUE_RE.search(v)
        for k, v in query_pairs
    )
    if not has_userinfo and not has_bad_query:
        return cleaned
    host = parsed.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    return f"{parsed.scheme.lower()}://{netloc}{parsed.path}"


def _assert_safe_headers(headers: dict[str, str]) -> dict[str, str]:
    for k, v in headers.items():
        name = k.strip()
        if not _HEADER_NAME_RE.match(name):
            raise ValueError(f"Invalid HTTP header name {k!r} in static_headers.")
        if "\r" in v or "\n" in v:
            raise ValueError(f"Header {k!r} contains forbidden newline characters.")
        name_lower = name.lower()
        name_tokens = set(_split_key_tokens(name))
        if name_lower in _FORBIDDEN_AUTH_HEADERS or (name_tokens & _FORBIDDEN_AUTH_HEADER_TOKENS):
            raise ValueError(
                f"Credential header {k!r} is forbidden in static_headers; use secret_ref_id."
            )
        if _CREDENTIAL_VALUE_RE.search(v):
            raise ValueError(
                f"Header {k!r} appears to contain a plaintext credential; use secret_ref_id."
            )
        for embedded_url in _EMBEDDED_URL_RE.findall(v):
            _assert_safe_url(embedded_url, f"static_headers.{name}")
    return headers


def assert_no_embedded_credentials(obj: Any, path: str) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            key_str = str(k)
            if _is_forbidden_credential_key(key_str):
                raise ValueError(
                    f"Plaintext credential field at {path}.{key_str} is forbidden; "
                    "use secret_ref_id."
                )
            assert_no_embedded_credentials(v, f"{path}.{key_str}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            assert_no_embedded_credentials(item, f"{path}[{idx}]")
    elif isinstance(obj, str):
        if _CREDENTIAL_VALUE_RE.search(obj):
            raise ValueError(
                f"Plaintext credential value at {path} is forbidden; use secret_ref_id."
            )
        for embedded_url in _EMBEDDED_URL_RE.findall(obj):
            _assert_safe_url(embedded_url, path)


def _extract_dot_path(data: Any, path: str | None) -> Any:
    if not path or data is None:
        return None
    cur: Any = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return None
        else:
            return None
    return cur


def _render_template(obj: Any, variables: dict[str, Any]) -> Any:
    if isinstance(obj, str):
        rendered = obj
        for k, v in variables.items():
            token = "{{" + k + "}}"
            if rendered == token:
                return v
            rendered = rendered.replace(token, str(v))
        return rendered
    if isinstance(obj, dict):
        return {k: _render_template(v, variables) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_render_template(item, variables) for item in obj]
    return obj


class RestTargetConfig(BaseModel):
    """Shared validation schema for REST target (No-code form + JSON editor — P2.3, P2.4, M04)."""

    model_config = ConfigDict(extra="forbid")

    endpoint_url: str = Field(min_length=1, max_length=1000)
    http_method: Literal["POST", "GET"] = "POST"
    auth_type: Literal["none", "bearer", "api_key_header"] = "none"
    auth_header_name: str = "X-API-Key"
    secret_ref_id: str | None = None
    static_headers: dict[str, str] = Field(default_factory=dict)
    input_template: dict[str, Any] = Field(
        default_factory=lambda: {"message": "{{input}}", "session_id": "{{session_id}}"}
    )
    response_text_path: str = "answer"
    trace_path: str | None = None
    timeout_sec: float = Field(default=15.0, ge=1.0, le=120.0)
    max_retries: int = Field(default=1, ge=0, le=3)
    capabilities: AdapterCapabilities = Field(default_factory=AdapterCapabilities)

    @field_validator("endpoint_url")
    @classmethod
    def _validate_endpoint_url(cls, value: str) -> str:
        return _assert_safe_url(value, "endpoint_url")

    @field_validator("auth_header_name")
    @classmethod
    def _validate_auth_header_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not _HEADER_NAME_RE.match(cleaned) or cleaned.lower() in _FORBIDDEN_AUTH_HEADER_NAMES:
            raise ValueError("auth_header_name must be a safe HTTP header token.")
        return cleaned

    @field_validator("static_headers")
    @classmethod
    def _validate_static_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _assert_safe_headers(value)

    @field_validator("input_template")
    @classmethod
    def _validate_input_template(cls, value: dict[str, Any]) -> dict[str, Any]:
        assert_no_embedded_credentials(value, "input_template")
        return value


class LangflowTargetConfig(BaseModel):
    """Shared strict validation schema for Langflow target (P2.3, P2.4, M04)."""

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(min_length=1, max_length=1000)
    flow_id: str = Field(min_length=1, max_length=200)
    auth_type: Literal["none", "x_api_key", "bearer"] = "none"
    secret_ref_id: str | None = None
    input_type: Literal["chat", "text"] = "chat"
    output_type: Literal["chat", "text"] = "chat"
    tweaks: dict[str, Any] = Field(default_factory=dict)
    timeout_sec: float = Field(default=20.0, ge=1.0, le=120.0)
    max_retries: int = Field(default=1, ge=0, le=3)
    capabilities: AdapterCapabilities = Field(
        default_factory=lambda: AdapterCapabilities(
            supports_multi_turn=True,
            supports_session_reset=True,
            exposes_tool_trace=False,
        )
    )

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        return _assert_safe_url(value, "base_url")

    @field_validator("tweaks")
    @classmethod
    def _validate_tweaks(cls, value: dict[str, Any]) -> dict[str, Any]:
        assert_no_embedded_credentials(value, "tweaks")
        return value

    @property
    def run_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/api/v1/run/{self.flow_id}"


class RestTargetAdapter(TargetAdapter):
    """HTTPX async REST TargetAdapter with SSRF guard and app-owned side-effect-safe retry."""

    def __init__(
        self,
        *,
        config: RestTargetConfig,
        policy: NetworkPolicy | None = None,
        secret_value: str | None = None,
        client: httpx.AsyncClient | None = None,
        resolver: DnsResolver | None = None,
    ) -> None:
        self._config = config
        self._policy = policy or NetworkPolicy()
        self._secret_value = secret_value
        self._external_client = client
        self._resolver = resolver
        self._validated_url = validate_destination_url(
            config.endpoint_url,
            policy=self._policy,
            is_mock_transport=is_mock_async_client(client),
            resolver=resolver,
        )

    @property
    def capabilities(self) -> AdapterCapabilities:
        return self._config.capabilities

    def _build_headers(self, *, session_id: str, idempotency_key: str | None) -> dict[str, str]:
        headers = dict(self._config.static_headers)
        headers["X-Session-ID"] = session_id
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if self._config.auth_type == "bearer" and self._secret_value:
            headers["Authorization"] = f"Bearer {self._secret_value}"
        elif self._config.auth_type == "api_key_header" and self._secret_value:
            headers[self._config.auth_header_name] = self._secret_value
        return headers

    async def invoke(
        self,
        *,
        payload: dict[str, Any],
        session_id: str,
        idempotency_key: str | None = None,
        timeout_sec: float | None = None,
    ) -> TargetInvocationResult:
        eff_timeout = timeout_sec or self._config.timeout_sec
        headers = self._build_headers(session_id=session_id, idempotency_key=idempotency_key)
        variables = {
            "input": payload.get("input", payload.get("message", "")),
            "session_id": session_id,
            **payload,
        }
        rendered_body = _render_template(self._config.input_template, variables)

        owns_client = self._external_client is None
        client = self._external_client or build_safe_async_client(
            eff_timeout,
            policy=self._policy,
            resolver=self._resolver,
        )
        attempts = 0
        try:
            while True:
                attempts += 1
                res = await self._single_call(
                    client=client,
                    headers=headers,
                    rendered_body=rendered_body,
                    session_id=session_id,
                )
                if res.error_code is None:
                    return res
                action = decide_mock_retry_action(
                    error_code=res.error_code,
                    capabilities=self._config.capabilities,
                    attempt=attempts,
                    max_app_retries=self._config.max_retries,
                )
                if action == "retry":
                    continue
                if action == "uncertain":
                    res.error_code = "SIDE_EFFECT_OUTCOME_UNCERTAIN"
                return res
        finally:
            if owns_client:
                await client.aclose()

    async def _single_call(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        rendered_body: Any,
        session_id: str,
    ) -> TargetInvocationResult:
        start = time.perf_counter()
        wire_req_bytes = (
            b""
            if self._config.http_method == "GET"
            else json.dumps(rendered_body, ensure_ascii=False).encode("utf-8")
        )
        try:
            if self._config.http_method == "GET":
                resp = await client.get(self._validated_url, headers=headers)
            else:
                resp = await client.post(
                    self._validated_url,
                    content=wire_req_bytes,
                    headers={"Content-Type": "application/json", **headers},
                )
            latency_ms = (time.perf_counter() - start) * 1000.0
            wire_resp_bytes = bytes(resp.content)

            if 300 <= resp.status_code < 400:
                return TargetInvocationResult(
                    status_code=resp.status_code,
                    raw_request_bytes=wire_req_bytes,
                    raw_response_bytes=wire_resp_bytes,
                    latency_ms=latency_ms,
                    session_id=session_id,
                    error_code="REDIRECT_BLOCKED",
                    error_message="Redirects are disabled by target SSRF policy.",
                )

            body_json: dict[str, Any] | None = None
            try:
                parsed = resp.json()
                if isinstance(parsed, dict):
                    body_json = parsed
            except Exception:
                body_json = None

            if resp.status_code >= 400:
                return TargetInvocationResult(
                    status_code=resp.status_code,
                    response_text=resp.text,
                    response_json=body_json,
                    raw_request_bytes=wire_req_bytes,
                    raw_response_bytes=wire_resp_bytes,
                    latency_ms=latency_ms,
                    session_id=session_id,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=f"Target returned HTTP {resp.status_code}",
                )

            extracted_text = (
                _extract_dot_path(body_json, self._config.response_text_path)
                if body_json is not None
                else resp.text
            )
            extracted_trace = (
                _extract_dot_path(body_json, self._config.trace_path)
                if body_json is not None and self._config.trace_path
                else None
            )
            missing_flags: list[str] = []
            if extracted_trace is None:
                missing_flags.append("trace_missing")

            return TargetInvocationResult(
                status_code=resp.status_code,
                response_text=str(extracted_text) if extracted_text is not None else resp.text,
                response_json=body_json,
                raw_request_bytes=wire_req_bytes,
                raw_response_bytes=wire_resp_bytes,
                latency_ms=latency_ms,
                session_id=session_id,
                normalized_trace=(extracted_trace if isinstance(extracted_trace, dict) else None),
                missing_evidence_flags=missing_flags,
            )
        except NetworkPolicyError:
            raise
        except httpx.ConnectTimeout as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="CONNECT_TIMEOUT",
                error_message=str(exc),
            )
        except httpx.ConnectError as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="CONNECT_ERROR",
                error_message=str(exc),
            )
        except httpx.TimeoutException as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="TIMEOUT_UNKNOWN",
                error_message=str(exc),
            )
        except httpx.RequestError as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="TRANSPORT_UNKNOWN",
                error_message=str(exc),
            )

    async def test_connection(self) -> HealthCheckResult:
        res = await self.invoke(
            payload={"input": "vieval-synthetic-health-ping"},
            session_id="vieval-health-check",
        )
        if res.error_code is None:
            return HealthCheckResult(status="healthy", latency_ms=res.latency_ms)
        if res.error_code in {"HTTP_401", "HTTP_403"}:
            return HealthCheckResult(
                status="auth_failed",
                latency_ms=res.latency_ms,
                error_message=res.error_message,
            )
        return HealthCheckResult(
            status="unreachable",
            latency_ms=res.latency_ms,
            error_message=res.error_message or res.error_code,
        )


class LangflowTargetAdapter(TargetAdapter):
    """HTTPX async Langflow TargetAdapter (/api/v1/run/{flow_id}) with SSRF & retry safety."""

    def __init__(
        self,
        *,
        config: LangflowTargetConfig,
        policy: NetworkPolicy | None = None,
        secret_value: str | None = None,
        client: httpx.AsyncClient | None = None,
        resolver: DnsResolver | None = None,
    ) -> None:
        self._config = config
        self._policy = policy or NetworkPolicy()
        self._secret_value = secret_value
        self._external_client = client
        self._resolver = resolver
        self._validated_url = validate_destination_url(
            config.run_url,
            policy=self._policy,
            is_mock_transport=is_mock_async_client(client),
            resolver=resolver,
        )

    @property
    def capabilities(self) -> AdapterCapabilities:
        return self._config.capabilities

    def _build_headers(self, *, idempotency_key: str | None) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if self._config.auth_type == "x_api_key" and self._secret_value:
            headers["x-api-key"] = self._secret_value
        elif self._config.auth_type == "bearer" and self._secret_value:
            headers["Authorization"] = f"Bearer {self._secret_value}"
        return headers

    @staticmethod
    def _extract_langflow_text(body: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
        candidates: list[tuple[str, dict[str, Any] | None]] = []
        outputs = body.get("outputs")
        if isinstance(outputs, list):
            for group in outputs:
                inner = group.get("outputs") if isinstance(group, dict) else None
                if not isinstance(inner, list):
                    continue
                for entry in inner:
                    if not isinstance(entry, dict):
                        continue
                    results = entry.get("results") or {}
                    msg = results.get("message") if isinstance(results, dict) else None
                    text: str | None = None
                    if isinstance(msg, dict) and isinstance(msg.get("text"), str):
                        text = msg["text"]
                    elif isinstance(entry.get("artifacts"), dict):
                        art_msg = entry["artifacts"].get("message")
                        if isinstance(art_msg, str):
                            text = art_msg
                    logs = entry.get("logs") if isinstance(entry.get("logs"), dict) else None
                    if text is not None:
                        candidates.append((text, logs))
        if len(candidates) == 1:
            return candidates[0]
        return None, None

    async def invoke(
        self,
        *,
        payload: dict[str, Any],
        session_id: str,
        idempotency_key: str | None = None,
        timeout_sec: float | None = None,
    ) -> TargetInvocationResult:
        eff_timeout = timeout_sec or self._config.timeout_sec
        headers = self._build_headers(idempotency_key=idempotency_key)
        input_val = next(
            (payload[key] for key in ("input_value", "text", "input", "message") if key in payload),
            None,
        )
        if not isinstance(input_val, str) or not input_val.strip():
            return TargetInvocationResult(
                session_id=session_id,
                error_code="LANGFLOW_INPUT_MISSING",
                error_message="Langflow requires a non-empty text input.",
            )
        lf_body: dict[str, Any] = {
            "input_value": input_val,
            "input_type": self._config.input_type,
            "output_type": self._config.output_type,
            "session_id": session_id,
            "tweaks": self._config.tweaks,
        }

        owns_client = self._external_client is None
        client = self._external_client or build_safe_async_client(
            eff_timeout,
            policy=self._policy,
            resolver=self._resolver,
        )
        attempts = 0
        try:
            while True:
                attempts += 1
                res = await self._single_call(
                    client=client,
                    headers=headers,
                    lf_body=lf_body,
                    session_id=session_id,
                )
                if res.error_code is None:
                    return res
                action = decide_mock_retry_action(
                    error_code=res.error_code,
                    capabilities=self._config.capabilities,
                    attempt=attempts,
                    max_app_retries=self._config.max_retries,
                )
                if action == "retry":
                    continue
                if action == "uncertain":
                    res.error_code = "SIDE_EFFECT_OUTCOME_UNCERTAIN"
                return res
        finally:
            if owns_client:
                await client.aclose()

    async def _single_call(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        lf_body: dict[str, Any],
        session_id: str,
    ) -> TargetInvocationResult:
        start = time.perf_counter()
        wire_req_bytes = json.dumps(lf_body, ensure_ascii=False).encode("utf-8")
        try:
            resp = await client.post(
                self._validated_url,
                content=wire_req_bytes,
                headers={"Content-Type": "application/json", **headers},
            )
            latency_ms = (time.perf_counter() - start) * 1000.0
            wire_resp_bytes = bytes(resp.content)

            if 300 <= resp.status_code < 400:
                return TargetInvocationResult(
                    status_code=resp.status_code,
                    raw_request_bytes=wire_req_bytes,
                    raw_response_bytes=wire_resp_bytes,
                    latency_ms=latency_ms,
                    session_id=session_id,
                    error_code="REDIRECT_BLOCKED",
                    error_message="Redirects are disabled by target SSRF policy.",
                )

            body_json: dict[str, Any] | None = None
            try:
                parsed = resp.json()
                if isinstance(parsed, dict):
                    body_json = parsed
            except Exception:
                body_json = None

            if resp.status_code >= 400:
                return TargetInvocationResult(
                    status_code=resp.status_code,
                    response_text=resp.text,
                    response_json=body_json,
                    raw_request_bytes=wire_req_bytes,
                    raw_response_bytes=wire_resp_bytes,
                    latency_ms=latency_ms,
                    session_id=session_id,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=f"Langflow returned HTTP {resp.status_code}",
                )

            text: str | None = None
            trace_logs: dict[str, Any] | None = None
            returned_session = session_id
            if body_json is not None:
                text, trace_logs = self._extract_langflow_text(body_json)
                if isinstance(body_json.get("session_id"), str):
                    returned_session = body_json["session_id"]

            missing_flags: list[str] = []
            if not trace_logs:
                missing_flags.append("trace_missing")

            return TargetInvocationResult(
                status_code=resp.status_code,
                response_text=text,
                response_json=body_json,
                raw_request_bytes=wire_req_bytes,
                raw_response_bytes=wire_resp_bytes,
                latency_ms=latency_ms,
                session_id=returned_session,
                normalized_trace=trace_logs,
                missing_evidence_flags=missing_flags,
                error_code="LANGFLOW_OUTPUT_MISSING" if text is None else None,
                error_message="Langflow returned no chat output." if text is None else None,
            )
        except NetworkPolicyError:
            raise
        except httpx.ConnectTimeout as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="CONNECT_TIMEOUT",
                error_message=str(exc),
            )
        except httpx.ConnectError as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="CONNECT_ERROR",
                error_message=str(exc),
            )
        except httpx.TimeoutException as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="TIMEOUT_UNKNOWN",
                error_message=str(exc),
            )
        except httpx.RequestError as exc:
            return TargetInvocationResult(
                latency_ms=(time.perf_counter() - start) * 1000.0,
                session_id=session_id,
                error_code="TRANSPORT_UNKNOWN",
                error_message=str(exc),
            )

    async def test_connection(self) -> HealthCheckResult:
        res = await self.invoke(
            payload={"input": "vieval-synthetic-health-ping"},
            session_id="vieval-health-check",
        )
        if res.error_code is None:
            return HealthCheckResult(status="healthy", latency_ms=res.latency_ms)
        if res.error_code in {"HTTP_401", "HTTP_403"}:
            return HealthCheckResult(
                status="auth_failed",
                latency_ms=res.latency_ms,
                error_message=res.error_message,
            )
        return HealthCheckResult(
            status="unreachable",
            latency_ms=res.latency_ms,
            error_message=res.error_message or res.error_code,
        )


def validate_target_config(
    adapter_type: Literal["rest", "langflow"],
    raw_config: dict[str, Any],
) -> RestTargetConfig | LangflowTargetConfig:
    """Shared strict validation for both No-code form and Advanced JSON editor (P2.3)."""
    if adapter_type == "rest":
        return RestTargetConfig.model_validate(raw_config)
    return LangflowTargetConfig.model_validate(raw_config)


__all__ = [
    "LangflowTargetAdapter",
    "LangflowTargetConfig",
    "NetworkPolicyError",
    "RestTargetAdapter",
    "RestTargetConfig",
    "assert_no_embedded_credentials",
    "assert_safe_url",
    "sanitize_url_for_display",
    "validate_target_config",
]
