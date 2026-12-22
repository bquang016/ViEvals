"""Mock HTTPX async TargetAdapter and deterministic evaluator for Phase 1 verification."""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from vieval_core.capabilities import AdapterCapabilities
from vieval_core.interfaces import (
    BaseEvaluator,
    CriterionResult,
    EvaluationContext,
    TargetAdapter,
    TargetInvocationResult,
)

RetryAction = Literal["retry", "uncertain", "error"]

PRE_EXECUTION_ERROR_CODES: frozenset[str] = frozenset({"CONNECT_TIMEOUT", "CONNECT_ERROR"})
AMBIGUOUS_OUTCOME_ERROR_CODES: frozenset[str] = frozenset(
    {"TIMEOUT_UNKNOWN", "TRANSPORT_UNKNOWN", "HTTP_502", "HTTP_504"}
)
TRANSIENT_HTTP_ERROR_CODES: frozenset[str] = frozenset({"HTTP_429", "HTTP_503"})
RETRYABLE_TRANSIENT_CODES: frozenset[str] = (
    PRE_EXECUTION_ERROR_CODES | AMBIGUOUS_OUTCOME_ERROR_CODES | TRANSIENT_HTTP_ERROR_CODES
)


class MockEndpointNotAllowedError(ValueError):
    """Raised when a mock job attempts to invoke an unconfigured or disallowed endpoint."""


def validate_mock_endpoint_url(
    endpoint_url: str,
    *,
    allowed_endpoints: Sequence[str] = (),
    allow_mock_transport: bool = False,
) -> str:
    """Fail-closed validation for Phase 1 mock target endpoints (F01, FA02)."""
    normalized = endpoint_url.strip()
    if not normalized:
        raise MockEndpointNotAllowedError("Mock endpoint URL must not be empty.")
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise MockEndpointNotAllowedError("Mock endpoint URL must be a valid HTTP(S) URL.")

    allowed_set = {u.strip() for u in allowed_endpoints if u.strip()}
    if normalized in allowed_set:
        return normalized
    if allow_mock_transport and parsed.hostname == "mock.local":
        return normalized

    raise MockEndpointNotAllowedError(
        "Mock endpoint URL is not in the configured allowlist (fail closed)."
    )


def decide_mock_retry_action(
    *,
    error_code: str,
    capabilities: AdapterCapabilities,
    attempt: int,
    max_app_retries: int,
) -> RetryAction:
    """App-owned side-effect-safe retry policy (F06, FA05, R03, DR-02).

    Only retries when:
    1. Error happened strictly before target execution (CONNECT_TIMEOUT / CONNECT_ERROR), OR
    2. Target has no business side effects and error is transient, OR
    3. Target explicitly guarantees idempotency_key support and error is transient.
    Never blindly replays ambiguous outcomes on non-idempotent side-effect targets.
    """
    can_retry_more = attempt <= max_app_retries

    if error_code in PRE_EXECUTION_ERROR_CODES:
        return "retry" if can_retry_more else "error"

    if capabilities.has_business_side_effects and not capabilities.supports_idempotency_key:
        if error_code in AMBIGUOUS_OUTCOME_ERROR_CODES:
            return "uncertain"
        return "error"

    if error_code in RETRYABLE_TRANSIENT_CODES and can_retry_more:
        return "retry"

    return "error"


class MockHttpTargetAdapter(TargetAdapter):
    """Async HTTPX TargetAdapter used in Phase 1 mock server integration tests (AR14, P1.5)."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        capabilities: AdapterCapabilities | None = None,
        client: httpx.AsyncClient | None = None,
        allowed_endpoints: Sequence[str] = (),
    ) -> None:
        is_mock_transport = client is not None and isinstance(
            getattr(client, "_transport", None), httpx.MockTransport
        )
        self._endpoint_url = validate_mock_endpoint_url(
            endpoint_url,
            allowed_endpoints=allowed_endpoints,
            allow_mock_transport=is_mock_transport,
        )
        self._capabilities = capabilities or AdapterCapabilities(
            supports_multi_turn=True,
            supports_idempotency_key=False,
            has_business_side_effects=False,
        )
        self._external_client = client

    @property
    def capabilities(self) -> AdapterCapabilities:
        return self._capabilities

    async def invoke(
        self,
        *,
        payload: dict[str, Any],
        session_id: str,
        idempotency_key: str | None = None,
        timeout_sec: float = 10.0,
    ) -> TargetInvocationResult:
        headers: dict[str, str] = {"X-Session-ID": session_id}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        start = time.perf_counter()
        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(
            follow_redirects=False,
            timeout=httpx.Timeout(timeout_sec),
        )
        try:
            resp = await client.post(self._endpoint_url, json=payload, headers=headers)
            latency_ms = (time.perf_counter() - start) * 1000.0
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

            return TargetInvocationResult(
                status_code=resp.status_code,
                response_text=body_json.get("answer") if body_json else resp.text,
                response_json=body_json,
                latency_ms=latency_ms,
                session_id=session_id,
            )
        except httpx.ConnectTimeout as exc:
            latency_ms = (time.perf_counter() - start) * 1000.0
            return TargetInvocationResult(
                latency_ms=latency_ms,
                session_id=session_id,
                error_code="CONNECT_TIMEOUT",
                error_message=str(exc),
            )
        except httpx.ConnectError as exc:
            latency_ms = (time.perf_counter() - start) * 1000.0
            return TargetInvocationResult(
                latency_ms=latency_ms,
                session_id=session_id,
                error_code="CONNECT_ERROR",
                error_message=str(exc),
            )
        except httpx.TimeoutException as exc:
            latency_ms = (time.perf_counter() - start) * 1000.0
            return TargetInvocationResult(
                latency_ms=latency_ms,
                session_id=session_id,
                error_code="TIMEOUT_UNKNOWN",
                error_message=str(exc),
            )
        except httpx.RequestError as exc:
            latency_ms = (time.perf_counter() - start) * 1000.0
            return TargetInvocationResult(
                latency_ms=latency_ms,
                session_id=session_id,
                error_code="TRANSPORT_UNKNOWN",
                error_message=str(exc),
            )
        finally:
            if owns_client:
                await client.aclose()


class ContainsKeywordEvaluator(BaseEvaluator):
    """Minimal deterministic evaluator verifying BaseEvaluator plugin contract."""

    evaluator_id = "deterministic.contains_keyword"
    version = "0.1.0"
    kind = "deterministic"

    def evaluate(self, context: EvaluationContext) -> CriterionResult:
        if context.expected_output is None:
            return CriterionResult(
                criterion_code="contains_keyword",
                evaluator_kind="deterministic",
                verdict="NOT_EVALUATED",
                reason="Missing required expected_output evidence",
                reason_code="MISSING_REQUIRED_EVIDENCE",
            )
        response_str = str(context.bot_response or "")
        expected_str = str(context.expected_output)
        passed = expected_str.lower() in response_str.lower()
        return CriterionResult(
            criterion_code="contains_keyword",
            evaluator_kind="deterministic",
            verdict="PASS" if passed else "FAIL",
            reason="Expected keyword matched" if passed else "Expected keyword not found",
        )
