"""Mock HTTPX async TargetAdapter and deterministic evaluator for Phase 1 verification."""

from __future__ import annotations

import time
from typing import Any

import httpx

from vieval_core.capabilities import AdapterCapabilities
from vieval_core.interfaces import (
    BaseEvaluator,
    CriterionResult,
    EvaluationContext,
    TargetAdapter,
    TargetInvocationResult,
)


class MockHttpTargetAdapter(TargetAdapter):
    """Async HTTPX TargetAdapter used in Phase 1 mock server integration tests (AR14, P1.5)."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        capabilities: AdapterCapabilities | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._endpoint_url = endpoint_url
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
                error_code="TRANSPORT_ERROR",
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
