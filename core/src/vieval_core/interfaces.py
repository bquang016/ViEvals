"""Core protocol/ABC interfaces for ViEvals (P1.3, EV02, AR18, AR20, SEC03)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from vieval_core.capabilities import AdapterCapabilities


class TargetInvocationResult(BaseModel):
    """Normalized result returned by a TargetAdapter invocation."""

    status_code: int | None = None
    response_text: str | None = None
    response_json: dict[str, Any] | None = None
    raw_request_bytes: bytes | None = Field(default=None, exclude=True)
    raw_response_bytes: bytes | None = Field(default=None, exclude=True)
    latency_ms: float = 0.0
    session_id: str | None = None
    normalized_trace: dict[str, Any] | None = None
    usage_metadata: dict[str, Any] | None = None
    missing_evidence_flags: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class HealthCheckResult(BaseModel):
    """Normalized provider health check result."""

    status: Literal["healthy", "auth_failed", "model_unavailable", "unreachable"]
    latency_ms: float = 0.0
    error_message: str | None = None


class EvaluationContext(BaseModel):
    """Input passed to a BaseEvaluator."""

    case_id: str
    turn_index: int | None = None
    user_input: Any
    bot_response: Any = None
    expected_behavior: str | None = None
    expected_output: Any = None
    case_expected: dict[str, Any] | None = None
    rule_texts: list[str] = Field(default_factory=list)
    retrieved_contexts: list[str] | None = None
    normalized_trace: dict[str, Any] | None = None
    capabilities: AdapterCapabilities = Field(default_factory=AdapterCapabilities)
    response_evidence_status: Literal["complete", "truncated", "artifact_unavailable"] = "complete"
    response_evidence_error: str | None = None


class CriterionResult(BaseModel):
    """Verdict emitted by a BaseEvaluator (R01 compliant)."""

    criterion_code: str
    evaluator_kind: Literal["deterministic", "llm_judge"]
    requirement_level: Literal["critical", "required", "optional"] = "required"
    verdict: Literal["PASS", "FAIL", "N/A", "NOT_EVALUATED", "EVALUATION_ERROR"]
    numeric_score: float | None = None
    categorical_label: str | None = None
    reason: str
    reason_code: str | None = None
    rule_refs: list[str] = Field(default_factory=list)
    evidence: list[dict[str, str]] = Field(default_factory=list)


class TargetAdapter(ABC):
    """Interface for calling AI targets (REST, Langflow, Mock, etc.)."""

    @property
    @abstractmethod
    def capabilities(self) -> AdapterCapabilities:
        """Declare supported capabilities and side-effect properties."""

    @abstractmethod
    async def invoke(
        self,
        *,
        payload: dict[str, Any],
        session_id: str,
        idempotency_key: str | None = None,
        timeout_sec: float = 30.0,
    ) -> TargetInvocationResult:
        """Invoke the target for a single turn."""


class ProviderAdapter(ABC):
    """Interface for LLM Judge providers (AR18)."""

    @abstractmethod
    async def health_check(self, *, mode: str = "connect_only") -> HealthCheckResult:
        """Check connectivity/auth/model availability without sending dataset data."""

    @abstractmethod
    async def complete_structured(
        self,
        *,
        system_prompt: str,
        untrusted_payload: str,
        json_schema: dict[str, Any],
        timeout_sec: float = 30.0,
    ) -> dict[str, Any]:
        """Request structured JSON output from the provider."""

    @abstractmethod
    def estimate_cost(self, *, model: str, input_tokens: int, output_tokens: int) -> Decimal | None:
        """Return estimated USD cost or None when unknown (never 0 when unknown)."""


class BaseEvaluator(ABC):
    """Plugin interface for deterministic and LLM evaluators (EV02, SEC07)."""

    evaluator_id: str
    version: str
    kind: Literal["deterministic", "llm_judge"]

    @abstractmethod
    def evaluate(self, context: EvaluationContext) -> CriterionResult:
        """Evaluate a single criterion and return a structured CriterionResult."""


class SecretStore(ABC):
    """Interface for encrypting, resolving, rotating, and masking secrets (SEC03, L06)."""

    @abstractmethod
    def encrypt_secret(self, plaintext: str, *, aad: str) -> Any:
        """Encrypt plaintext secret using authenticated encryption with AAD."""

    @abstractmethod
    def decrypt_secret(self, record: Any, *, aad: str) -> str:
        """Decrypt secret record; must fail closed if key/AAD/tag invalid."""

    @abstractmethod
    def resolve_env_ref(self, env_var_name: str) -> str:
        """Resolve a secret referenced by environment variable name."""

    @abstractmethod
    def rotate_record(self, record: Any, *, aad: str) -> Any:
        """Re-encrypt an existing record under the active master key version."""


class ArtifactStore(ABC):
    """Interface for storing and reading large artifacts safely (AR20, DR-03C)."""

    @abstractmethod
    def write_bytes(
        self,
        *,
        project_id: str,
        run_id: str,
        artifact_id: str,
        data: bytes,
        content_type: str = "application/json",
    ) -> Any:
        """Persist bytes and return metadata including SHA-256 and byte size."""

    @abstractmethod
    def read_bytes(self, *, relative_uri: str, expected_sha256: str | None = None) -> bytes:
        """Read bytes with strict canonical path containment and optional checksum verification."""
