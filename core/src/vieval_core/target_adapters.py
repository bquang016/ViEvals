"""Reusable Python Core Target Adapters for REST and Langflow (P2.4, P2-AC10, P2-AC11)."""

from __future__ import annotations

import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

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
    """Shared validation schema for REST target (No-code form + JSON editor — P2.3, P2.4)."""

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


class LangflowTargetConfig(BaseModel):
    """Shared validation schema for Langflow target (No-code form + JSON editor — P2.3, P2.4)."""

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
        client = self._external_client or build_safe_async_client(eff_timeout)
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
        try:
            if self._config.http_method == "GET":
                resp = await client.get(self._validated_url, headers=headers)
            else:
                resp = await client.post(self._validated_url, json=rendered_body, headers=headers)
            latency_ms = (time.perf_counter() - start) * 1000.0

            if 300 <= resp.status_code < 400:
                return TargetInvocationResult(
                    status_code=resp.status_code,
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
                latency_ms=latency_ms,
                session_id=session_id,
                normalized_trace=(extracted_trace if isinstance(extracted_trace, dict) else None),
                missing_evidence_flags=missing_flags,
            )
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
        outputs = body.get("outputs")
        if isinstance(outputs, list) and outputs:
            first = outputs[0]
            inner = first.get("outputs") if isinstance(first, dict) else None
            if isinstance(inner, list) and inner:
                entry = inner[0]
                if isinstance(entry, dict):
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
                    return text, logs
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
        input_val = payload.get("input", payload.get("message", ""))
        lf_body: dict[str, Any] = {
            "input_value": str(input_val),
            "input_type": self._config.input_type,
            "output_type": self._config.output_type,
            "session_id": session_id,
            "tweaks": self._config.tweaks,
        }

        owns_client = self._external_client is None
        client = self._external_client or build_safe_async_client(eff_timeout)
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
        try:
            resp = await client.post(self._validated_url, json=lf_body, headers=headers)
            latency_ms = (time.perf_counter() - start) * 1000.0

            if 300 <= resp.status_code < 400:
                return TargetInvocationResult(
                    status_code=resp.status_code,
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
                response_text=text if text is not None else resp.text,
                response_json=body_json,
                latency_ms=latency_ms,
                session_id=returned_session,
                normalized_trace=trace_logs,
                missing_evidence_flags=missing_flags,
            )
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
    "validate_target_config",
]
