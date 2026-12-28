"""First-class Provider Adapters & Dynamic Model Discovery (P2.5, P2.6, P2.10, P2.11, P2.12)."""

from __future__ import annotations

import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from vieval_core.network_guard import (
    DnsResolver,
    NetworkPolicy,
    NetworkPolicyError,
    build_safe_async_client,
    is_mock_async_client,
    validate_destination_url,
)

ProviderType = Literal["openai", "anthropic", "gemini", "deepseek", "openai_compatible"]

DEFAULT_PROVIDER_BASE_URLS: dict[ProviderType, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "deepseek": "https://api.deepseek.com",
    "openai_compatible": "",
}

_NON_JUDGE_MODEL_TOKENS: tuple[str, ...] = (
    "embedding",
    "embed",
    "whisper",
    "tts-",
    "dall-e",
    "moderation",
    "rerank",
    "transcribe",
    "speech",
    "imagen",
)


class DiscoveredModel(BaseModel):
    """Normalized model entry returned by dynamic provider discovery (no hardcoded lists)."""

    model_id: str
    display_name: str
    provider_type: ProviderType
    owned_by: str | None = None
    created_at: str | None = None
    supports_generation: bool | None = None
    judge_eligible: bool = True
    lifecycle_status: str = "unknown"
    raw_capabilities: list[str] = Field(default_factory=list)


class ModelDiscoveryResult(BaseModel):
    """Result of dynamic provider model discovery."""

    status: Literal[
        "ok",
        "auth_failed",
        "unreachable",
        "rate_limited",
        "timeout",
        "unsupported",
        "empty",
        "malformed_response",
        "policy_blocked",
    ]
    models: list[DiscoveredModel] = Field(default_factory=list)
    pages_fetched: int = 0
    latency_ms: float = 0.0
    error_code: str | None = None
    error_message: str | None = None
    provenance: Literal["mock_transport", "local_authorized"] = "mock_transport"


class ProviderHealthCheckOutcome(BaseModel):
    """Health check result distinguishing Discovered vs Inference Verified (P2.6, P2.12)."""

    mode: Literal["connect_only", "model_list", "minimal_probe"]
    status: Literal[
        "healthy",
        "auth_failed",
        "model_unavailable",
        "unreachable",
        "rate_limited",
        "timeout",
        "unsupported",
        "policy_blocked",
        "fee_confirmation_required",
    ]
    verification_level: Literal["not_checked", "discovered", "inference_verified"]
    latency_ms: float = 0.0
    discovered_count: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    provenance: Literal["mock_transport", "local_authorized"] = "mock_transport"


class JudgeCompletionResult(BaseModel):
    """Structured completion outcome from an authorized Live LLM-as-Judge call (P5.1 R02-R03)."""

    ok: bool
    raw_text: str | None = None
    parsed_json: dict[str, Any] | None = None
    http_status: int | None = None
    latency_ms: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cost_usd: float | None = None
    cost_classification: Literal["actual", "unknown"] = "unknown"
    error_code: str | None = None
    error_message: str | None = None
    provenance: Literal["mock_transport", "live_authorized"] = "live_authorized"


def _is_judge_eligible_by_id(model_id: str) -> bool:
    lower = model_id.lower()
    return not any(tok in lower for tok in _NON_JUDGE_MODEL_TOKENS)


def _join_models_url(provider_type: ProviderType, base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if not base:
        base = DEFAULT_PROVIDER_BASE_URLS[provider_type].rstrip("/")
    if not base:
        raise ValueError("base_url is required for openai_compatible provider.")

    if provider_type == "openai":
        return f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"
    if provider_type == "anthropic":
        return f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"
    if provider_type == "gemini":
        return f"{base}/models" if base.endswith("/v1beta") else f"{base}/v1beta/models"
    if provider_type == "deepseek":
        return f"{base}/models"
    # openai_compatible: avoid duplicate /v1
    return f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"


def _join_inference_url(provider_type: ProviderType, base_url: str, model_id: str) -> str:
    base = base_url.strip().rstrip("/")
    if not base:
        base = DEFAULT_PROVIDER_BASE_URLS[provider_type].rstrip("/")
    if not base:
        raise ValueError("base_url is required for openai_compatible provider.")

    if provider_type == "anthropic":
        return f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
    if provider_type == "gemini":
        clean_id = model_id.removeprefix("models/")
        prefix = base if base.endswith("/v1beta") else f"{base}/v1beta"
        return f"{prefix}/models/{clean_id}:generateContent"
    if provider_type == "deepseek":
        return f"{base}/chat/completions"
    # openai & openai_compatible
    return f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"


def _build_minimal_probe_payload(provider_type: ProviderType, model_id: str) -> dict[str, Any]:
    if provider_type == "anthropic":
        return {
            "model": model_id,
            "max_tokens": 1,
            "messages": [{"role": "user", "content": "ping"}],
        }
    if provider_type == "gemini":
        return {
            "contents": [{"parts": [{"text": "ping"}]}],
            "generationConfig": {"maxOutputTokens": 1},
        }
    return {
        "model": model_id,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
    }


def _models_match(expected_model_id: str | None, returned_model: Any) -> bool:
    if returned_model is None:
        return True
    if not isinstance(returned_model, str) or not returned_model.strip():
        return False
    if not expected_model_id or not expected_model_id.strip():
        return True
    exp = expected_model_id.strip().removeprefix("models/").lower()
    ret = returned_model.strip().removeprefix("models/").lower()
    return (
        ret == exp
        or ret.startswith(f"{exp}-")
        or ret.startswith(f"{exp}:")
        or ret.startswith(f"{exp}@")
    )


def _validate_minimal_probe_response(
    provider_type: ProviderType,
    payload: Any,
    *,
    expected_model_id: str | None = None,
) -> bool:
    """Strictly validate provider-specific inference probe payloads (FH01/IA05)."""
    if not isinstance(payload, dict):
        return False
    if payload.get("error") is not None:
        return False

    if provider_type == "anthropic":
        if "type" in payload and payload.get("type") != "message":
            return False
        if "role" in payload and payload.get("role") != "assistant":
            return False
        if not _models_match(expected_model_id, payload.get("model")):
            return False
        content = payload.get("content")
        if not isinstance(content, list) or len(content) == 0:
            return False
        has_meaningful = False
        for block in content:
            if not isinstance(block, dict):
                return False
            btype = block.get("type")
            if not isinstance(btype, str) or not btype.strip():
                return False
            if btype == "text" and isinstance(block.get("text"), str) and block["text"].strip():
                has_meaningful = True
            elif (
                btype == "thinking"
                and isinstance(block.get("thinking"), str)
                and block["thinking"].strip()
            ):
                has_meaningful = True
            elif (
                btype == "tool_use" and isinstance(block.get("name"), str) and block["name"].strip()
            ):
                has_meaningful = True
        return has_meaningful

    if provider_type == "gemini":
        if not _models_match(expected_model_id, payload.get("modelVersion")):
            return False
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or len(candidates) == 0:
            return False
        has_meaningful = False
        for cand in candidates:
            if not isinstance(cand, dict):
                return False
            cand_content = cand.get("content")
            if not isinstance(cand_content, dict):
                return False
            parts = cand_content.get("parts")
            if not isinstance(parts, list) or len(parts) == 0:
                return False
            for part in parts:
                if not isinstance(part, dict):
                    return False
                text_val = part.get("text")
                if isinstance(text_val, str) and text_val.strip():
                    has_meaningful = True
                fn_call = part.get("functionCall")
                if (
                    isinstance(fn_call, dict)
                    and isinstance(fn_call.get("name"), str)
                    and fn_call["name"].strip()
                ):
                    has_meaningful = True
        return has_meaningful

    # openai, deepseek, openai_compatible
    if not _models_match(expected_model_id, payload.get("model")):
        return False
    choices = payload.get("choices")
    if not isinstance(choices, list) or len(choices) == 0:
        return False
    has_meaningful = False
    for choice in choices:
        if not isinstance(choice, dict):
            return False
        message = choice.get("message")
        if not isinstance(message, dict):
            return False
        if "role" in message and message.get("role") != "assistant":
            return False
        msg_content = message.get("content")
        if isinstance(msg_content, str) and msg_content.strip():
            has_meaningful = True
        elif isinstance(msg_content, list) and len(msg_content) > 0:
            if not all(isinstance(part, dict) for part in msg_content):
                return False
            if any(
                isinstance(part.get("text"), str) and part["text"].strip() for part in msg_content
            ):
                has_meaningful = True
        reasoning = message.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning.strip():
            has_meaningful = True
        tool_calls = message.get("tool_calls")
        if isinstance(tool_calls, list) and len(tool_calls) > 0:
            if not all(isinstance(tc, dict) for tc in tool_calls):
                return False
            if any(
                isinstance(tc.get("function"), dict)
                and isinstance(tc["function"].get("name"), str)
                and tc["function"]["name"].strip()
                for tc in tool_calls
            ):
                has_meaningful = True
    return has_meaningful


class DynamicProviderClient:
    """Unified provider discovery & health-check client for all 5 first-class providers."""

    def __init__(
        self,
        *,
        provider_type: ProviderType,
        base_url: str = "",
        api_key: str | None = None,
        policy: NetworkPolicy | None = None,
        client: httpx.AsyncClient | None = None,
        resolver: DnsResolver | None = None,
        anthropic_version: str = "2023-06-01",
    ) -> None:
        self._provider_type: ProviderType = provider_type
        self._base_url = base_url.strip() or DEFAULT_PROVIDER_BASE_URLS[provider_type]
        self._api_key = api_key
        self._policy = policy or NetworkPolicy()
        self._external_client = client
        self._resolver = resolver
        self._anthropic_version = anthropic_version

    @property
    def provenance(self) -> Literal["mock_transport", "local_authorized"]:
        return (
            "mock_transport" if is_mock_async_client(self._external_client) else "local_authorized"
        )

    def _auth_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if self._provider_type == "anthropic":
            headers["anthropic-version"] = self._anthropic_version
            if self._api_key:
                headers["x-api-key"] = self._api_key
        elif self._provider_type == "gemini":
            if self._api_key:
                headers["x-goog-api-key"] = self._api_key
        else:
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _parse_page(self, payload: Any) -> tuple[list[DiscoveredModel], str | None]:
        """Parse provider-specific model list JSON; returns (models, next_cursor)."""
        if not isinstance(payload, dict):
            raise ValueError("Provider models response is not a JSON object.")

        if self._provider_type == "gemini":
            raw_models = payload.get("models")
            if not isinstance(raw_models, list):
                raise ValueError("Gemini models response missing 'models' array.")
            items: list[DiscoveredModel] = []
            for entry in raw_models:
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                    continue
                raw_name = entry["name"].strip()
                model_id = raw_name.removeprefix("models/")
                if not model_id:
                    continue
                methods = entry.get("supportedGenerationMethods")
                cap_list = [str(m) for m in methods] if isinstance(methods, list) else []
                supports_gen: bool | None = (
                    ("generateContent" in cap_list) if isinstance(methods, list) else None
                )
                eligible = supports_gen is not False and _is_judge_eligible_by_id(model_id)
                items.append(
                    DiscoveredModel(
                        model_id=model_id,
                        display_name=str(entry.get("displayName") or model_id),
                        provider_type="gemini",
                        supports_generation=supports_gen,
                        judge_eligible=eligible,
                        lifecycle_status="active",
                        raw_capabilities=cap_list,
                    )
                )
            next_tok = payload.get("nextPageToken")
            return items, str(next_tok) if isinstance(next_tok, str) and next_tok else None

        # OpenAI, Anthropic, DeepSeek, OpenAI-compatible all use {"data": [...]}
        raw_data = payload.get("data")
        if not isinstance(raw_data, list):
            raise ValueError(f"{self._provider_type} models response missing 'data' array.")

        items = []
        for entry in raw_data:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                continue
            mid = entry["id"].strip()
            if not mid:
                continue
            display = str(entry.get("display_name") or mid)
            created = entry.get("created_at") or entry.get("created")
            items.append(
                DiscoveredModel(
                    model_id=mid,
                    display_name=display,
                    provider_type=self._provider_type,
                    owned_by=str(entry["owned_by"]) if entry.get("owned_by") else None,
                    created_at=str(created) if created is not None else None,
                    supports_generation=None,
                    judge_eligible=_is_judge_eligible_by_id(mid),
                    lifecycle_status="unknown",
                )
            )

        next_cursor: str | None = None
        if self._provider_type == "anthropic":
            if payload.get("has_more") is True and isinstance(payload.get("last_id"), str):
                next_cursor = payload["last_id"]
        return items, next_cursor

    async def list_models(
        self, *, max_pages: int = 10, timeout_sec: float = 15.0
    ) -> ModelDiscoveryResult:
        """Dynamically discover models from provider API (never hardcoded, fail closed)."""
        start = time.perf_counter()
        is_mock = is_mock_async_client(self._external_client)
        try:
            models_url = _join_models_url(self._provider_type, self._base_url)
            validate_destination_url(
                models_url,
                policy=self._policy,
                is_mock_transport=is_mock,
                resolver=self._resolver,
            )
        except (NetworkPolicyError, ValueError) as exc:
            return ModelDiscoveryResult(
                status="policy_blocked",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error_code="PROVIDER_POLICY_BLOCKED",
                error_message=str(exc),
                provenance=self.provenance,
            )

        headers = self._auth_headers()
        owns_client = self._external_client is None
        client = self._external_client or build_safe_async_client(
            timeout_sec,
            policy=self._policy,
            resolver=self._resolver,
        )

        seen_ids: set[str] = set()
        collected: list[DiscoveredModel] = []
        cursor: str | None = None
        pages = 0

        try:
            while pages < max_pages:
                pages += 1
                params: dict[str, str] = {}
                if cursor:
                    if self._provider_type == "anthropic":
                        params["after_id"] = cursor
                    elif self._provider_type == "gemini":
                        params["pageToken"] = cursor

                resp = await client.get(models_url, headers=headers, params=params or None)
                latency_ms = (time.perf_counter() - start) * 1000.0

                if 300 <= resp.status_code < 400:
                    return ModelDiscoveryResult(
                        status="policy_blocked",
                        pages_fetched=pages,
                        latency_ms=latency_ms,
                        error_code="REDIRECT_BLOCKED",
                        error_message="Provider redirect blocked by SSRF policy.",
                        provenance=self.provenance,
                    )
                if resp.status_code in {401, 403}:
                    return ModelDiscoveryResult(
                        status="auth_failed",
                        pages_fetched=pages,
                        latency_ms=latency_ms,
                        error_code=f"HTTP_{resp.status_code}",
                        error_message="Provider authentication failed.",
                        provenance=self.provenance,
                    )
                if resp.status_code == 429:
                    return ModelDiscoveryResult(
                        status="rate_limited",
                        pages_fetched=pages,
                        latency_ms=latency_ms,
                        error_code="HTTP_429",
                        error_message="Provider rate limit exceeded during model discovery.",
                        provenance=self.provenance,
                    )
                if resp.status_code in {404, 405, 501}:
                    return ModelDiscoveryResult(
                        status="unsupported",
                        pages_fetched=pages,
                        latency_ms=latency_ms,
                        error_code=f"HTTP_{resp.status_code}",
                        error_message="Provider endpoint does not support dynamic model discovery.",
                        provenance=self.provenance,
                    )
                if resp.status_code >= 400:
                    return ModelDiscoveryResult(
                        status="unreachable",
                        pages_fetched=pages,
                        latency_ms=latency_ms,
                        error_code=f"HTTP_{resp.status_code}",
                        error_message=f"Provider returned HTTP {resp.status_code}.",
                        provenance=self.provenance,
                    )

                try:
                    parsed_json = resp.json()
                    page_models, next_cursor = self._parse_page(parsed_json)
                except Exception as exc:
                    return ModelDiscoveryResult(
                        status="malformed_response",
                        pages_fetched=pages,
                        latency_ms=latency_ms,
                        error_code="MALFORMED_DISCOVERY_PAYLOAD",
                        error_message=str(exc),
                        provenance=self.provenance,
                    )

                for m in page_models:
                    if m.model_id not in seen_ids:
                        seen_ids.add(m.model_id)
                        collected.append(m)

                if not next_cursor or next_cursor == cursor:
                    break
                cursor = next_cursor

            latency_ms = (time.perf_counter() - start) * 1000.0
            if not collected:
                return ModelDiscoveryResult(
                    status="empty",
                    models=[],
                    pages_fetched=pages,
                    latency_ms=latency_ms,
                    error_code="EMPTY_MODEL_LIST",
                    error_message="Provider returned zero models.",
                    provenance=self.provenance,
                )
            return ModelDiscoveryResult(
                status="ok",
                models=collected,
                pages_fetched=pages,
                latency_ms=latency_ms,
                provenance=self.provenance,
            )
        except NetworkPolicyError as exc:
            return ModelDiscoveryResult(
                status="policy_blocked",
                pages_fetched=pages,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error_code="PROVIDER_POLICY_BLOCKED",
                error_message=str(exc),
                provenance=self.provenance,
            )
        except httpx.TimeoutException:
            return ModelDiscoveryResult(
                status="timeout",
                pages_fetched=pages,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error_code="DISCOVERY_TIMEOUT",
                error_message="Model discovery request timed out.",
                provenance=self.provenance,
            )
        except httpx.RequestError:
            return ModelDiscoveryResult(
                status="unreachable",
                pages_fetched=pages,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error_code="PROVIDER_UNREACHABLE",
                error_message="Unable to reach provider endpoint.",
                provenance=self.provenance,
            )
        finally:
            if owns_client:
                await client.aclose()

    async def _run_minimal_inference_probe(
        self,
        *,
        selected_model_id: str,
        discovered_count: int,
        timeout_sec: float = 15.0,
    ) -> ProviderHealthCheckOutcome:
        """Execute an actual minimal synthetic inference request to verify inference (M01/A01)."""
        start = time.perf_counter()
        is_mock = is_mock_async_client(self._external_client)
        try:
            probe_url = _join_inference_url(self._provider_type, self._base_url, selected_model_id)
            validate_destination_url(
                probe_url,
                policy=self._policy,
                is_mock_transport=is_mock,
                resolver=self._resolver,
            )
        except (NetworkPolicyError, ValueError) as exc:
            return ProviderHealthCheckOutcome(
                mode="minimal_probe",
                status="policy_blocked",
                verification_level="discovered",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                discovered_count=discovered_count,
                error_code="PROVIDER_POLICY_BLOCKED",
                error_message=str(exc),
                provenance=self.provenance,
            )

        headers = self._auth_headers()
        headers["Content-Type"] = "application/json"
        body = _build_minimal_probe_payload(self._provider_type, selected_model_id)
        owns_client = self._external_client is None
        client = self._external_client or build_safe_async_client(
            timeout_sec,
            policy=self._policy,
            resolver=self._resolver,
        )
        try:
            resp = await client.post(probe_url, json=body, headers=headers)
            latency_ms = (time.perf_counter() - start) * 1000.0

            if 300 <= resp.status_code < 400:
                return ProviderHealthCheckOutcome(
                    mode="minimal_probe",
                    status="policy_blocked",
                    verification_level="discovered",
                    latency_ms=latency_ms,
                    discovered_count=discovered_count,
                    error_code="REDIRECT_BLOCKED",
                    error_message="Provider redirect blocked by SSRF policy.",
                    provenance=self.provenance,
                )
            if resp.status_code in {401, 403}:
                return ProviderHealthCheckOutcome(
                    mode="minimal_probe",
                    status="auth_failed",
                    verification_level="discovered",
                    latency_ms=latency_ms,
                    discovered_count=discovered_count,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message="Provider authentication failed during inference probe.",
                    provenance=self.provenance,
                )
            if resp.status_code == 404:
                return ProviderHealthCheckOutcome(
                    mode="minimal_probe",
                    status="model_unavailable",
                    verification_level="discovered",
                    latency_ms=latency_ms,
                    discovered_count=discovered_count,
                    error_code="HTTP_404",
                    error_message="Selected model or inference endpoint was not found.",
                    provenance=self.provenance,
                )
            if resp.status_code == 429:
                return ProviderHealthCheckOutcome(
                    mode="minimal_probe",
                    status="rate_limited",
                    verification_level="discovered",
                    latency_ms=latency_ms,
                    discovered_count=discovered_count,
                    error_code="HTTP_429",
                    error_message="Provider rate limit exceeded during inference probe.",
                    provenance=self.provenance,
                )
            if resp.status_code in {405, 501}:
                return ProviderHealthCheckOutcome(
                    mode="minimal_probe",
                    status="unsupported",
                    verification_level="discovered",
                    latency_ms=latency_ms,
                    discovered_count=discovered_count,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message="Provider endpoint does not support minimal inference probe.",
                    provenance=self.provenance,
                )
            if resp.status_code >= 400:
                return ProviderHealthCheckOutcome(
                    mode="minimal_probe",
                    status="unreachable",
                    verification_level="discovered",
                    latency_ms=latency_ms,
                    discovered_count=discovered_count,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=f"Inference probe returned HTTP {resp.status_code}.",
                    provenance=self.provenance,
                )

            try:
                parsed = resp.json()
            except Exception:
                parsed = None
            if not _validate_minimal_probe_response(
                self._provider_type,
                parsed,
                expected_model_id=selected_model_id,
            ):
                return ProviderHealthCheckOutcome(
                    mode="minimal_probe",
                    status="unsupported",
                    verification_level="discovered",
                    latency_ms=latency_ms,
                    discovered_count=discovered_count,
                    error_code="MALFORMED_INFERENCE_RESPONSE",
                    error_message="Inference probe response did not match expected schema.",
                    provenance=self.provenance,
                )

            return ProviderHealthCheckOutcome(
                mode="minimal_probe",
                status="healthy",
                verification_level="inference_verified",
                latency_ms=latency_ms,
                discovered_count=discovered_count,
                provenance=self.provenance,
            )
        except NetworkPolicyError as exc:
            return ProviderHealthCheckOutcome(
                mode="minimal_probe",
                status="policy_blocked",
                verification_level="discovered",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                discovered_count=discovered_count,
                error_code="PROVIDER_POLICY_BLOCKED",
                error_message=str(exc),
                provenance=self.provenance,
            )
        except httpx.TimeoutException:
            return ProviderHealthCheckOutcome(
                mode="minimal_probe",
                status="timeout",
                verification_level="discovered",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                discovered_count=discovered_count,
                error_code="INFERENCE_PROBE_TIMEOUT",
                error_message="Minimal inference probe timed out.",
                provenance=self.provenance,
            )
        except httpx.RequestError:
            return ProviderHealthCheckOutcome(
                mode="minimal_probe",
                status="unreachable",
                verification_level="discovered",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                discovered_count=discovered_count,
                error_code="PROVIDER_UNREACHABLE",
                error_message="Unable to reach provider inference endpoint.",
                provenance=self.provenance,
            )
        finally:
            if owns_client:
                await client.aclose()

    async def health_check(
        self,
        *,
        mode: Literal["connect_only", "model_list", "minimal_probe"] = "model_list",
        selected_model_id: str | None = None,
        fee_warning_acknowledged: bool = False,
        timeout_sec: float = 15.0,
    ) -> tuple[ProviderHealthCheckOutcome, ModelDiscoveryResult | None]:
        """Run sanitized provider health check (never sends dataset/doc data — RES05, P2.6, M01)."""
        if mode == "minimal_probe":
            if not fee_warning_acknowledged:
                return (
                    ProviderHealthCheckOutcome(
                        mode=mode,
                        status="fee_confirmation_required",
                        verification_level="not_checked",
                        error_code="FEE_WARNING_ACK_REQUIRED",
                        error_message=(
                            "Minimal inference probe may incur provider fees; "
                            "explicit fee_warning_acknowledged=true is required."
                        ),
                        provenance=self.provenance,
                    ),
                    None,
                )
            if not selected_model_id or not selected_model_id.strip():
                return (
                    ProviderHealthCheckOutcome(
                        mode=mode,
                        status="model_unavailable",
                        verification_level="not_checked",
                        error_code="SELECTED_MODEL_REQUIRED",
                        error_message=(
                            "A discovered model must be selected before running "
                            "a minimal inference probe."
                        ),
                        provenance=self.provenance,
                    ),
                    None,
                )
            if (
                not is_mock_async_client(self._external_client)
                and not self._policy.allow_external_cloud
            ):
                return (
                    ProviderHealthCheckOutcome(
                        mode=mode,
                        status="policy_blocked",
                        verification_level="not_checked",
                        error_code="LIVE_CLOUD_PROBE_BLOCKED",
                        error_message=(
                            "External paid/cloud probe blocked under $0 local-first policy."
                        ),
                        provenance=self.provenance,
                    ),
                    None,
                )

        discovery = await self.list_models(timeout_sec=timeout_sec)
        if discovery.status == "ok":
            if selected_model_id:
                found_ids = {m.model_id for m in discovery.models}
                if selected_model_id not in found_ids:
                    return (
                        ProviderHealthCheckOutcome(
                            mode=mode,
                            status="model_unavailable",
                            verification_level="discovered",
                            latency_ms=discovery.latency_ms,
                            discovered_count=len(discovery.models),
                            error_code="SELECTED_MODEL_UNAVAILABLE",
                            error_message=(
                                f"Selected model {selected_model_id!r} was not found "
                                "in discovered catalog."
                            ),
                            provenance=discovery.provenance,
                        ),
                        discovery,
                    )

            if mode == "minimal_probe" and selected_model_id:
                probe_outcome = await self._run_minimal_inference_probe(
                    selected_model_id=selected_model_id,
                    discovered_count=len(discovery.models),
                    timeout_sec=timeout_sec,
                )
                return probe_outcome, discovery

            return (
                ProviderHealthCheckOutcome(
                    mode=mode,
                    status="healthy",
                    verification_level="discovered",
                    latency_ms=discovery.latency_ms,
                    discovered_count=len(discovery.models),
                    provenance=discovery.provenance,
                ),
                discovery,
            )

        status_map: dict[
            str,
            Literal[
                "auth_failed",
                "unreachable",
                "rate_limited",
                "timeout",
                "unsupported",
                "policy_blocked",
            ],
        ] = {
            "auth_failed": "auth_failed",
            "rate_limited": "rate_limited",
            "timeout": "timeout",
            "unsupported": "unsupported",
            "policy_blocked": "policy_blocked",
        }
        mapped_status = status_map.get(discovery.status, "unreachable")
        return (
            ProviderHealthCheckOutcome(
                mode=mode,
                status=mapped_status,
                verification_level="not_checked",
                latency_ms=discovery.latency_ms,
                discovered_count=0,
                error_code=discovery.error_code,
                error_message=discovery.error_message,
                provenance=discovery.provenance,
            ),
            discovery,
        )

    async def complete_structured_judge(
        self,
        *,
        model_id: str,
        system_prompt: str,
        untrusted_payload: str,
        max_output_tokens: int = 512,
        timeout_sec: float = 25.0,
    ) -> JudgeCompletionResult:
        """Execute one bounded structured Judge completion over an authorized provider (P5.1)."""
        import json as _json
        import re as _re

        start = time.perf_counter()
        prov_label: Literal["mock_transport", "live_authorized"] = (
            "mock_transport" if is_mock_async_client(self._external_client) else "live_authorized"
        )
        if (
            not is_mock_async_client(self._external_client)
            and not self._policy.allow_external_cloud
        ):
            return JudgeCompletionResult(
                ok=False,
                error_code="LIVE_JUDGE_POLICY_BLOCKED",
                error_message="External live judge call blocked by NetworkPolicy.",
                provenance=prov_label,
            )

        url = _join_inference_url(self._provider_type, self._base_url, model_id)
        try:
            validate_destination_url(url, policy=self._policy, resolver=self._resolver)
        except NetworkPolicyError as exc:
            return JudgeCompletionResult(
                ok=False,
                error_code="LIVE_JUDGE_POLICY_BLOCKED",
                error_message=str(exc),
                provenance=prov_label,
            )

        capped_tokens = max(64, min(2048, int(max_output_tokens)))
        if self._provider_type == "anthropic":
            body: dict[str, Any] = {
                "model": model_id,
                "max_tokens": capped_tokens,
                "temperature": 0,
                "system": system_prompt,
                "messages": [{"role": "user", "content": untrusted_payload}],
            }
        elif self._provider_type == "gemini":
            body = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": untrusted_payload}]}],
                "generationConfig": {
                    "temperature": 0,
                    "maxOutputTokens": capped_tokens,
                    "responseMimeType": "application/json",
                },
            }
        else:
            body = {
                "model": model_id,
                "temperature": 0,
                "max_tokens": capped_tokens,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": untrusted_payload},
                ],
            }

        headers = {**self._auth_headers(), "Content-Type": "application/json"}
        owns_client = self._external_client is None
        client = (
            self._external_client
            if self._external_client is not None
            else build_safe_async_client(
                timeout_sec=timeout_sec,
                policy=self._policy,
                resolver=self._resolver,
            )
        )
        try:
            resp = await client.post(url, headers=headers, json=body, timeout=timeout_sec)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            if resp.status_code in {401, 403}:
                return JudgeCompletionResult(
                    ok=False,
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    error_code="LIVE_JUDGE_AUTH_FAILED",
                    error_message=f"Provider rejected credentials (HTTP {resp.status_code}).",
                    provenance=prov_label,
                )
            if resp.status_code == 429:
                return JudgeCompletionResult(
                    ok=False,
                    http_status=429,
                    latency_ms=latency_ms,
                    error_code="LIVE_JUDGE_RATE_LIMITED",
                    error_message="Provider rate limit reached (HTTP 429).",
                    provenance=prov_label,
                )
            if resp.status_code < 200 or resp.status_code >= 300:
                return JudgeCompletionResult(
                    ok=False,
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    error_code="LIVE_JUDGE_HTTP_ERROR",
                    error_message=f"Provider returned HTTP {resp.status_code}.",
                    provenance=prov_label,
                )

            payload = resp.json()
            raw_text: str | None = None
            in_tok: int | None = None
            out_tok: int | None = None
            tot_tok: int | None = None

            if isinstance(payload, dict):
                if self._provider_type == "anthropic":
                    blocks = payload.get("content") or []
                    if isinstance(blocks, list):
                        parts = [
                            b.get("text", "")
                            for b in blocks
                            if isinstance(b, dict) and b.get("type") == "text"
                        ]
                        raw_text = "\n".join(p for p in parts if p).strip() or None
                    usage = payload.get("usage")
                    if isinstance(usage, dict):
                        in_tok = usage.get("input_tokens")
                        out_tok = usage.get("output_tokens")
                elif self._provider_type == "gemini":
                    cands = payload.get("candidates") or []
                    if isinstance(cands, list) and cands and isinstance(cands[0], dict):
                        parts = (cands[0].get("content") or {}).get("parts") or []
                        if isinstance(parts, list):
                            raw_text = (
                                "\n".join(
                                    str(p.get("text", ""))
                                    for p in parts
                                    if isinstance(p, dict) and p.get("text")
                                ).strip()
                                or None
                            )
                    um = payload.get("usageMetadata")
                    if isinstance(um, dict):
                        in_tok = um.get("promptTokenCount")
                        out_tok = um.get("candidatesTokenCount")
                        tot_tok = um.get("totalTokenCount")
                else:
                    choices = payload.get("choices") or []
                    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                        msg = choices[0].get("message") or {}
                        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                            raw_text = msg["content"].strip() or None
                    usage = payload.get("usage")
                    if isinstance(usage, dict):
                        in_tok = usage.get("prompt_tokens")
                        out_tok = usage.get("completion_tokens")
                        tot_tok = usage.get("total_tokens")

            if tot_tok is None and isinstance(in_tok, int) and isinstance(out_tok, int):
                tot_tok = in_tok + out_tok

            if not raw_text:
                return JudgeCompletionResult(
                    ok=False,
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    input_tokens=in_tok if isinstance(in_tok, int) else None,
                    output_tokens=out_tok if isinstance(out_tok, int) else None,
                    total_tokens=tot_tok if isinstance(tot_tok, int) else None,
                    error_code="LIVE_JUDGE_EMPTY_RESPONSE",
                    error_message="Provider returned empty completion text.",
                    provenance=prov_label,
                )

            cleaned = raw_text.strip()
            fence_match = _re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=_re.DOTALL)
            if fence_match:
                cleaned = fence_match.group(1)
            else:
                first_brace = cleaned.find("{")
                last_brace = cleaned.rfind("}")
                if first_brace != -1 and last_brace > first_brace:
                    cleaned = cleaned[first_brace : last_brace + 1]

            try:
                parsed_obj = _json.loads(cleaned)
                if not isinstance(parsed_obj, dict):
                    raise ValueError("Judge JSON root must be an object.")
            except Exception as exc:
                return JudgeCompletionResult(
                    ok=False,
                    raw_text=raw_text[:2000],
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    input_tokens=in_tok if isinstance(in_tok, int) else None,
                    output_tokens=out_tok if isinstance(out_tok, int) else None,
                    total_tokens=tot_tok if isinstance(tot_tok, int) else None,
                    error_code="LIVE_JUDGE_MALFORMED_JSON",
                    error_message=f"Judge output is not valid JSON object: {exc}",
                    provenance=prov_label,
                )

            return JudgeCompletionResult(
                ok=True,
                raw_text=raw_text[:2000],
                parsed_json=parsed_obj,
                http_status=resp.status_code,
                latency_ms=latency_ms,
                input_tokens=in_tok if isinstance(in_tok, int) else None,
                output_tokens=out_tok if isinstance(out_tok, int) else None,
                total_tokens=tot_tok if isinstance(tot_tok, int) else None,
                cost_usd=None,
                cost_classification="unknown",
                provenance=prov_label,
            )
        except httpx.TimeoutException:
            return JudgeCompletionResult(
                ok=False,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_code="LIVE_JUDGE_TIMEOUT",
                error_message="Live judge request timed out.",
                provenance=prov_label,
            )
        except httpx.RequestError as exc:
            return JudgeCompletionResult(
                ok=False,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_code="LIVE_JUDGE_UNREACHABLE",
                error_message=f"Live judge transport error: {type(exc).__name__}",
                provenance=prov_label,
            )
        finally:
            if owns_client:
                await client.aclose()
