"""Pure Python Core Execution Engine contracts, synthetic mock targets & offline importer (P4.1).

Zero FastAPI or SQLAlchemy imports (AR01, Core isolation invariant).
Implements P41-D01..D10 defaults, R01..R26 pure domain logic, dual synthetic targets
(FoodGo-style & IT Helpdesk #NEW_TICKET_SESSION), retry/side-effect safety, budget
classification, raw payload redaction/preservation, and offline response parsing.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import uuid
from decimal import Decimal
from typing import Any, Literal

from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vieval_core.capabilities import AdapterCapabilities
from vieval_core.interfaces import TargetInvocationResult

# --- Approved Phase 4.1 Defaults (P41-D01..P41-D10) ---
DEFAULT_CONCURRENCY: int = 5
MIN_CONCURRENCY: int = 1
MAX_CONCURRENCY: int = 20

DEFAULT_REQUEST_TIMEOUT_SEC: float = 30.0
MIN_REQUEST_TIMEOUT_SEC: float = 1.0
MAX_REQUEST_TIMEOUT_SEC: float = 120.0

DEFAULT_MAX_SAFE_RETRIES: int = 2
MAX_SAFE_RETRIES_LIMIT: int = 5

DEFAULT_LEASE_DURATION_SEC: int = 90
DEFAULT_LEASE_HEARTBEAT_SEC: int = 10

DEFAULT_REPEATS: int = 1
MAX_EXPANDED_CASE_INSTANCES_PER_RUN: int = 1000

DEFAULT_SSE_HEARTBEAT_SEC: int = 15
DEFAULT_POLL_FALLBACK_SEC: int = 2

LIVE_EXECUTION_LOCKED_P41: bool = True

RunMode = Literal["mock", "offline", "live"]
RunStatus = Literal[
    "draft",
    "queued",
    "running",
    "paused",
    "completed",
    "completed_with_errors",
    "failed",
    "cancelled",
]
CaseExecutionStatus = Literal[
    "pending",
    "running",
    "completed",
    "error",
    "blocked",
    "uncertain",
    "cancelled",
]
TurnExecutionStatus = Literal[
    "pending",
    "queued",
    "leased",
    "running",
    "retry_wait",
    "completed",
    "error",
    "blocked",
    "uncertain",
    "cancelled",
]
AttemptOutcome = Literal[
    "completed",
    "transient_error",
    "fatal_error",
    "timeout_unknown",
    "lease_lost",
    "blocked",
    "cancelled",
]
CostClassification = Literal["synthetic_zero", "known", "estimated", "unknown"]
FixtureStatus = Literal[
    "not_required",
    "setup_pending",
    "setup_ok",
    "setup_failed",
    "setup_skipped",
    "manual_required",
    "manual_acknowledged",
    "teardown_ok",
    "teardown_failed",
    "teardown_skipped",
    "fixture_uncertain",
]
EvidenceProvenance = Literal[
    "raw_wire",
    "normalized_reconstructed",
    "synthetic",
    "offline_imported",
    "unavailable",
]
ParseStatus = Literal["ok", "malformed_json", "empty", "unavailable", "not_applicable"]
RerunScope = Literal["errors", "blocked", "uncertain", "selected", "all", "failed"]

TERMINAL_RUN_STATUSES: frozenset[str] = frozenset(
    {"completed", "completed_with_errors", "failed", "cancelled"}
)
TERMINAL_TURN_STATUSES: frozenset[str] = frozenset(
    {"completed", "error", "blocked", "uncertain", "cancelled"}
)
TERMINAL_CASE_STATUSES: frozenset[str] = frozenset(
    {"completed", "error", "blocked", "uncertain", "cancelled"}
)

_SENSITIVE_PREVIEW_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(sk-[A-Za-z0-9_\-]{6,})"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(AIza[0-9A-Za-z\-_]{12,})"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(ghp_[0-9A-Za-z]{12,})"), "[REDACTED_TOKEN]"),
    (
        re.compile(
            r"(?i)\b([A-Za-z0-9._%+-]{2})[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b"
        ),
        r"\1***@\2",
    ),
    (re.compile(r"\b(\+?84|0)(3|5|7|8|9)\d{7,8}\b"), "[REDACTED_PHONE]"),
)


def canonical_json_hash(data: Any) -> str:
    """Return deterministic SHA-256 hex digest of a JSON-serializable object."""
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def redact_preview_text(raw_text: str | None, *, max_chars: int = 500) -> str:
    """Return a masked, bounded preview for UI & logs (never mutates raw artifact)."""
    if not raw_text:
        return ""
    masked = raw_text
    for pattern, replacement in _SENSITIVE_PREVIEW_PATTERNS:
        masked = pattern.sub(replacement, masked)
    if len(masked) > max_chars:
        return masked[:max_chars] + "...[truncated]"
    return masked


def parse_raw_response_payload(raw_bytes: bytes) -> tuple[dict[str, Any] | None, ParseStatus]:
    """Parse raw response bytes while preserving malformed JSON explicitly (R20, P41-AC26)."""
    if not raw_bytes or not raw_bytes.strip():
        return None, "empty"
    try:
        decoded = raw_bytes.decode("utf-8", errors="replace")
        parsed = json.loads(decoded)
    except (json.JSONDecodeError, ValueError):
        return None, "malformed_json"
    if isinstance(parsed, dict):
        return parsed, "ok"
    return {"value": parsed}, "ok"


class ExecutionPolicyConfig(BaseModel):
    """Validated Phase 4.1 execution policy honoring P41-D01..P41-D10."""

    model_config = ConfigDict(extra="forbid")

    concurrency_limit: int = Field(
        default=DEFAULT_CONCURRENCY, ge=MIN_CONCURRENCY, le=MAX_CONCURRENCY
    )
    request_timeout_sec: float = Field(
        default=DEFAULT_REQUEST_TIMEOUT_SEC,
        ge=MIN_REQUEST_TIMEOUT_SEC,
        le=MAX_REQUEST_TIMEOUT_SEC,
    )
    max_safe_retries: int = Field(default=DEFAULT_MAX_SAFE_RETRIES, ge=0, le=MAX_SAFE_RETRIES_LIMIT)
    repeats: int = Field(default=DEFAULT_REPEATS, ge=1, le=50)
    lease_duration_sec: int = Field(default=DEFAULT_LEASE_DURATION_SEC, ge=2, le=600)
    lease_heartbeat_sec: int = Field(default=DEFAULT_LEASE_HEARTBEAT_SEC, ge=1, le=120)
    execution_budget_cap_usd: Decimal | None = Field(default=None, ge=Decimal("0"))
    evaluation_budget_cap_usd: Decimal | None = Field(default=None, ge=Decimal("0"))
    total_budget_cap_usd: Decimal | None = Field(default=None, ge=Decimal("0"))
    max_requests: int | None = Field(default=None, ge=1, le=100_000)
    unknown_cost_opt_in: bool = False
    manual_fixture_acknowledged: bool = False
    judge_enabled: bool = False
    evaluator_profile_refs: list[str] = Field(default_factory=list)
    auto_evaluate: bool = False

    @field_validator("judge_enabled")
    @classmethod
    def _judge_off_in_p41(cls, v: bool) -> bool:
        if v:
            raise ValueError(
                "LLM Judge is disabled in Phase 4.1 (P5 scope); judge_enabled must be false."
            )
        return v


class RetryDecision(BaseModel):
    """Application-owned retry & side-effect safety decision (R13, P41-AC21)."""

    action: Literal["retry", "fail", "uncertain"]
    backoff_sec: float = 0.0
    reason_code: str
    reason_message: str


_NON_RETRYABLE_ERROR_CODES: frozenset[str] = frozenset(
    {
        "VALIDATION_ERROR",
        "AUTH_ERROR",
        "HTTP_400",
        "HTTP_401",
        "HTTP_403",
        "HTTP_404",
        "HTTP_422",
        "NETWORK_POLICY_BLOCKED",
        "MOCK_ENDPOINT_NOT_ALLOWED",
        "LIVE_EXECUTION_LOCKED",
        "TARGET_SECRET_REF_UNAUTHORIZED_OR_REVOKED",
        "TARGET_SECRET_RESOLUTION_FAILED",
        "PAYLOAD_MAPPING_ERROR",
    }
)

_AMBIGUOUS_IN_FLIGHT_ERROR_CODES: frozenset[str] = frozenset(
    {
        "TIMEOUT",
        "READ_TIMEOUT",
        "NETWORK_DROP_AFTER_SEND",
        "WORKER_CRASH_IN_FLIGHT",
        "HTTP_502",
        "HTTP_503",
        "HTTP_504",
    }
)


def compute_retry_backoff_sec(attempt_no: int) -> float:
    """Deterministic bounded exponential backoff for durable retry deadlines (M01, IA412-02)."""
    retries_used = max(0, int(attempt_no) - 1)
    return float(min(10.0, 0.25 * (2**retries_used)))


def decide_execution_retry(
    *,
    error_code: str,
    http_status: int | None,
    capabilities: AdapterCapabilities,
    attempt_no: int,
    max_safe_retries: int = DEFAULT_MAX_SAFE_RETRIES,
    proven_not_sent: bool = False,
) -> RetryDecision:
    """Decide whether to retry, fail, or mark UNCERTAIN without blind side-effect replay."""
    if error_code in _NON_RETRYABLE_ERROR_CODES or (
        http_status is not None and 400 <= http_status < 500 and http_status != 429
    ):
        return RetryDecision(
            action="fail",
            reason_code=error_code,
            reason_message="Non-retryable validation, authentication, or client error.",
        )

    is_ambiguous = error_code in _AMBIGUOUS_IN_FLIGHT_ERROR_CODES or (
        http_status is not None and http_status in {502, 503, 504}
    )

    # Side-effect safety check (R13, P41-AC21, P41-D07): never blind-replay uncertain side effects
    if (
        is_ambiguous
        and not proven_not_sent
        and capabilities.has_business_side_effects
        and not capabilities.supports_idempotency_key
    ):
        return RetryDecision(
            action="uncertain",
            reason_code="SIDE_EFFECT_OUTCOME_UNCERTAIN",
            reason_message=(
                "Ambiguous in-flight failure on a target with business side effects and no "
                "idempotency key support; auto-replay is blocked."
            ),
        )

    retries_used = max(0, attempt_no - 1)
    if retries_used < max_safe_retries:
        backoff = compute_retry_backoff_sec(attempt_no)
        return RetryDecision(
            action="retry",
            backoff_sec=backoff,
            reason_code="SAFE_TRANSIENT_RETRY",
            reason_message=f"Scheduling bounded safe retry {retries_used + 1}/{max_safe_retries}.",
        )

    if (
        is_ambiguous
        and capabilities.has_business_side_effects
        and not capabilities.supports_idempotency_key
    ):
        return RetryDecision(
            action="uncertain",
            reason_code="SIDE_EFFECT_OUTCOME_UNCERTAIN",
            reason_message="Retry budget exhausted with uncertain external side-effect state.",
        )

    return RetryDecision(
        action="fail",
        reason_code=error_code,
        reason_message=f"Bounded safe retries ({max_safe_retries}) exhausted.",
    )


def validate_run_lifecycle_transition(
    current_status: str,
    command: Literal["start", "pause", "resume", "cancel"],
) -> tuple[str, bool]:
    """Return (next_status, changed) for idempotent lifecycle commands, or raise ValueError."""
    if command == "start":
        if current_status in {"draft", "queued"}:
            return "running", True
        if current_status == "running":
            return "running", False
        raise ValueError(f"Cannot start run in status '{current_status}'.")

    if command == "pause":
        if current_status in {"queued", "running"}:
            return "paused", True
        if current_status == "paused":
            return "paused", False
        raise ValueError(f"Cannot pause run in status '{current_status}'.")

    if command == "resume":
        if current_status == "paused":
            return "running", True
        if current_status == "running":
            return "running", False
        raise ValueError(f"Cannot resume run in status '{current_status}'.")

    if command == "cancel":
        if current_status in {"draft", "queued", "running", "paused"}:
            return "cancelled", True
        if current_status == "cancelled":
            return "cancelled", False
        raise ValueError(f"Cannot cancel run in terminal status '{current_status}'.")

    raise ValueError(f"Unknown lifecycle command '{command}'.")


def classify_target_cost(
    *,
    run_mode: RunMode,
    adapter_config: dict[str, Any] | None,
) -> tuple[CostClassification, Decimal | None]:
    """Determine cost classification and per-request USD estimate (Unknown is NEVER $0 — R18)."""
    if run_mode in {"mock", "offline"}:
        # Allow synthetic mock targets to explicitly simulate unknown or known cost for testing R18
        cfg = adapter_config or {}
        tpl_raw = cfg.get("input_template")
        tpl: dict[str, Any] = tpl_raw if isinstance(tpl_raw, dict) else {}
        sim_cost_mode = cfg.get("simulated_cost_mode") or tpl.get("_simulated_cost_mode")
        if sim_cost_mode == "unknown":
            return "unknown", None
        if sim_cost_mode == "known":
            raw_unit = cfg.get("simulated_unit_cost_usd") or tpl.get(
                "_simulated_unit_cost_usd", "0.002000"
            )
            return "known", Decimal(str(raw_unit))
        if sim_cost_mode == "estimated":
            raw_unit = cfg.get("simulated_unit_cost_usd") or tpl.get(
                "_simulated_unit_cost_usd", "0.001500"
            )
            return "estimated", Decimal(str(raw_unit))
        return "synthetic_zero", Decimal("0")

    unit_cost = (adapter_config or {}).get("unit_cost_usd")
    if unit_cost is not None:
        return "estimated", Decimal(str(unit_cost))
    return "unknown", None


def make_isolated_session_id(*, run_id: str, case_exec_id: str, repeat_index: int) -> str:
    """Create a unique session ID per (run, case_exec, repeat) — never keyed by user_id."""
    return f"sess_{run_id[:8]}_{case_exec_id[:8]}_r{repeat_index}_{uuid.uuid4().hex[:8]}"


class SyntheticTargetExecutor:
    """Deterministic zero-network synthetic executor for FoodGo & IT Helpdesk JSON targets (R08).

    Maintains per-session state strictly keyed by `session_id` (proving session isolation even
    when two conversations share the same `user_id`), and supports deterministic fault injection
    via `input_payload` or `adapter_config` for stress & recovery testing (ST01..ST17).
    """

    def __init__(self) -> None:
        self._sessions: dict[str, list[dict[str, Any]]] = {}

    def reset_session(self, session_id: str) -> None:
        self._sessions[session_id] = []

    def run_fixture_hook(
        self,
        *,
        phase: Literal["setup", "teardown"],
        session_id: str,
        spec: dict[str, Any] | None,
    ) -> tuple[bool, str | None]:
        """Execute a deterministic synthetic fixture setup/teardown hook (R05, IA410-05)."""
        cfg = spec or {}
        if phase == "setup":
            if cfg.get("simulate_setup_error"):
                return False, "FIXTURE_SETUP_FAILED"
            self._sessions.setdefault(session_id, [])
            return True, None
        if cfg.get("simulate_teardown_error"):
            return False, "FIXTURE_TEARDOWN_FAILED"
        self._sessions.pop(session_id, None)
        return True, None

    def invoke(
        self,
        *,
        target_kind: str,
        adapter_type: str,
        payload: dict[str, Any],
        session_id: str,
        turn_index: int,
        attempt_no: int = 1,
        idempotency_key: str | None = None,
        simulated_latency_ms: float = 0.0,
        fault_config: dict[str, Any] | None = None,
    ) -> tuple[TargetInvocationResult, bytes]:
        """Execute a single synthetic turn and return (normalized_result, raw_response_bytes)."""
        t0 = time.perf_counter()
        if simulated_latency_ms > 0:
            time.sleep(min(simulated_latency_ms, 5000.0) / 1000.0)

        history = self._sessions.setdefault(session_id, [])
        fault = fault_config or {}
        if isinstance(payload, dict) and isinstance(payload.get("_mock_fault"), dict):
            fault = {**fault, **payload["_mock_fault"]}

        # Fault injection modes for automated testing (ST07..ST17, P41-AC21..26)
        fault_mode = fault.get("mode")
        fail_until_attempt = int(fault.get("fail_until_attempt", 0))
        if fault_mode and (fail_until_attempt == 0 or attempt_no <= fail_until_attempt):
            elapsed = (time.perf_counter() - t0) * 1000.0
            if fault_mode == "timeout":
                return (
                    TargetInvocationResult(
                        status_code=None,
                        latency_ms=elapsed,
                        session_id=session_id,
                        error_code="TIMEOUT",
                        error_message="Simulated target request timeout.",
                    ),
                    b"",
                )
            if fault_mode == "http_503":
                raw = json.dumps({"error": "service_unavailable", "attempt": attempt_no}).encode()
                return (
                    TargetInvocationResult(
                        status_code=503,
                        response_text=raw.decode(),
                        latency_ms=elapsed,
                        session_id=session_id,
                        error_code="HTTP_503",
                        error_message="Simulated HTTP 503 transient failure.",
                    ),
                    raw,
                )
            if fault_mode == "http_400":
                raw = json.dumps({"error": "bad_request"}).encode()
                return (
                    TargetInvocationResult(
                        status_code=400,
                        response_text=raw.decode(),
                        latency_ms=elapsed,
                        session_id=session_id,
                        error_code="HTTP_400",
                        error_message="Simulated HTTP 400 validation error.",
                    ),
                    raw,
                )
            if fault_mode == "malformed_json":
                # Mimics mentor output containing unescaped control chars in card_render_object
                raw = b'{"actual_chatbot_response":"Mon an goi y","card_render_object":"{\x07broken'
                return (
                    TargetInvocationResult(
                        status_code=200,
                        response_text=raw.decode("utf-8", errors="replace"),
                        response_json=None,
                        latency_ms=elapsed,
                        session_id=session_id,
                        missing_evidence_flags=["malformed_json_response"],
                    ),
                    raw,
                )

        # Extract user text & metadata generically (no hardcoded business assumptions)
        user_text = ""
        if isinstance(payload, dict):
            user_text = str(
                payload.get("input_value")
                or payload.get("query")
                or payload.get("message")
                or payload.get("text")
                or json.dumps(payload, sort_keys=True)
            )

        prev_turn_count = len(history)
        history.append({"turn_index": turn_index, "input": user_text})

        # Independent synthetic target: IT Helpdesk JSON (#NEW_TICKET_SESSION, explicit kind only)
        if target_kind == "it_helpdesk_json":
            ticket_ctx = payload.get("ticket_context") if isinstance(payload, dict) else {}
            dept = (
                ticket_ctx.get("department", "general")
                if isinstance(ticket_ctx, dict)
                else "general"
            )
            body: dict[str, Any] = {
                "resolution_summary": (
                    f"[IT-Helpdesk:{dept}] Turn {turn_index} handled in session {session_id} "
                    f"(prior_turns={prev_turn_count}): {user_text[:120]}"
                ),
                "suggested_kb_articles": [f"KB-{dept.upper()}-001"],
                "escalation_required": "urgent" in user_text.lower()
                or "outage" in user_text.lower(),
                "session_id": session_id,
                "session_turn_count": len(history),
                "idempotency_key_echo": idempotency_key,
            }
            if fault.get("emit_trace_ref"):
                body["trace_id"] = f"tr_syn_{session_id[:12]}_t{turn_index}"
            raw_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
            elapsed = (time.perf_counter() - t0) * 1000.0
            return (
                TargetInvocationResult(
                    status_code=200,
                    response_text=body["resolution_summary"],
                    response_json=body,
                    latency_ms=elapsed,
                    session_id=session_id,
                    usage_metadata={
                        "prompt_chars": len(user_text),
                        "response_chars": len(raw_bytes),
                    },
                ),
                raw_bytes,
            )

        # Independent synthetic target: FoodGo-style REST/Langflow (explicit kind only)
        if target_kind == "foodgo_synthetic":
            meta = payload.get("metadata") if isinstance(payload, dict) else {}
            ext_user = (
                meta.get("external_user_id")
                if isinstance(meta, dict)
                else payload.get("external_user_id")
                if isinstance(payload, dict)
                else None
            )
            body = {
                "actual_chatbot_response": (
                    f"[FoodGo-Synthetic-{adapter_type}] Session {session_id} turn {turn_index} "
                    f"(prior_turns={prev_turn_count}, user={ext_user or 'anon'}): {user_text[:120]}"
                ),
                "card_render_object": {"items": [], "session_id": session_id},
                "custom_actual_chatbot_suggestion": ["Xem them", "Doi dia chi"],
                "session_id": session_id,
                "session_turn_count": len(history),
                "idempotency_key_echo": idempotency_key,
            }
            if fault.get("emit_trace_ref"):
                body["trace_id"] = f"tr_fg_{session_id[:12]}_t{turn_index}"
            raw_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
            elapsed = (time.perf_counter() - t0) * 1000.0
            return (
                TargetInvocationResult(
                    status_code=200,
                    response_text=body["actual_chatbot_response"],
                    response_json=body,
                    latency_ms=elapsed,
                    session_id=session_id,
                    usage_metadata={
                        "prompt_chars": len(user_text),
                        "response_chars": len(raw_bytes),
                    },
                ),
                raw_bytes,
            )

        # Default: Generic synthetic target contract (no hardcoded business domain)
        body = {
            "response": (
                f"[Generic-Synthetic-{adapter_type}] Session {session_id} turn {turn_index} "
                f"(prior_turns={prev_turn_count}): {user_text[:120]}"
            ),
            "session_id": session_id,
            "session_turn_count": len(history),
            "idempotency_key_echo": idempotency_key,
        }
        if fault.get("emit_trace_ref"):
            body["trace_id"] = f"tr_gen_{session_id[:12]}_t{turn_index}"
        raw_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elapsed = (time.perf_counter() - t0) * 1000.0
        return (
            TargetInvocationResult(
                status_code=200,
                response_text=body["response"],
                response_json=body,
                latency_ms=elapsed,
                session_id=session_id,
                usage_metadata={"prompt_chars": len(user_text), "response_chars": len(raw_bytes)},
            ),
            raw_bytes,
        )


# --- Offline Response Import (R22, P41-AC28) ---


class OfflineImportMapping(BaseModel):
    """No-code field mapping for offline response import."""

    case_key_column: str = "external_case_key"
    turn_index_column: str = "turn_index"
    response_column: str = "actual_response"
    raw_payload_column: str | None = None
    trace_ref_column: str | None = "trace_id"
    external_verdict_column: str | None = "eval_final_status"
    http_status_column: str | None = "http_status"


class OfflineParsedRow(BaseModel):
    row_number: int
    external_case_key: str
    turn_index: int
    response_text: str
    raw_payload: str
    parse_status: ParseStatus
    trace_ref_id: str | None = None
    external_verdict_raw: str | None = None
    http_status: int | None = None


class OfflineImportIssue(BaseModel):
    row_number: int
    code: str
    message: str
    severity: Literal["blocking", "warning"] = "blocking"


class OfflineImportParseResult(BaseModel):
    rows: list[OfflineParsedRow] = Field(default_factory=list)
    issues: list[OfflineImportIssue] = Field(default_factory=list)
    detected_columns: list[str] = Field(default_factory=list)
    source_sha256: str


def parse_offline_responses(
    *,
    file_bytes: bytes,
    file_format: Literal["json", "jsonl", "csv", "xlsx"],
    mapping: OfflineImportMapping,
    valid_case_turn_keys: set[tuple[str, int]],
) -> OfflineImportParseResult:
    """Parse offline responses without fabricating latency, session, or evaluation verdicts."""
    source_sha256 = hashlib.sha256(file_bytes).hexdigest()
    raw_records: list[tuple[int, dict[str, Any]]] = []
    detected_columns: list[str] = []
    issues: list[OfflineImportIssue] = []

    try:
        if file_format == "json":
            loaded = json.loads(file_bytes.decode("utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("items"), list):
                loaded = loaded["items"]
            if not isinstance(loaded, list):
                issues.append(
                    OfflineImportIssue(
                        row_number=1,
                        code="OFFLINE_INVALID_JSON_ROOT",
                        message=(
                            "Offline JSON must be an array of response objects or {items: [...]}."
                        ),
                    )
                )
            else:
                for idx, item in enumerate(loaded, start=1):
                    if isinstance(item, dict):
                        raw_records.append((idx, item))
                    else:
                        issues.append(
                            OfflineImportIssue(
                                row_number=idx,
                                code="OFFLINE_ROW_NOT_OBJECT",
                                message="Each offline response row must be a JSON object.",
                            )
                        )
        elif file_format == "jsonl":
            for idx, line in enumerate(file_bytes.decode("utf-8").splitlines(), start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                item = json.loads(stripped)
                if isinstance(item, dict):
                    raw_records.append((idx, item))
                else:
                    issues.append(
                        OfflineImportIssue(
                            row_number=idx,
                            code="OFFLINE_ROW_NOT_OBJECT",
                            message="Each JSONL line must be a JSON object.",
                        )
                    )
        elif file_format == "csv":
            reader = csv.DictReader(io.StringIO(file_bytes.decode("utf-8-sig")))
            detected_columns = [c for c in (reader.fieldnames or []) if c]
            for idx, row in enumerate(reader, start=2):
                raw_records.append((idx, dict(row)))
        elif file_format == "xlsx":
            wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
            ws = wb.worksheets[0]
            rows_iter = ws.iter_rows(values_only=True)
            header_row = next(rows_iter, None)
            if not header_row:
                issues.append(
                    OfflineImportIssue(
                        row_number=1,
                        code="OFFLINE_EMPTY_SHEET",
                        message="Offline XLSX sheet is empty.",
                    )
                )
            else:
                headers = [str(c).strip() if c is not None else "" for c in header_row]
                detected_columns = [h for h in headers if h]
                for idx, vals in enumerate(rows_iter, start=2):
                    if not any(v is not None and str(v).strip() != "" for v in vals):
                        continue
                    rec = {
                        headers[col_i]: vals[col_i]
                        for col_i in range(min(len(headers), len(vals)))
                        if headers[col_i]
                    }
                    raw_records.append((idx, rec))
            wb.close()
    except Exception as exc:
        issues.append(
            OfflineImportIssue(
                row_number=1,
                code="OFFLINE_PARSE_ERROR",
                message=f"Failed to parse offline {file_format} file: {type(exc).__name__}",
            )
        )
        return OfflineImportParseResult(
            rows=[], issues=issues, detected_columns=detected_columns, source_sha256=source_sha256
        )

    if not detected_columns and raw_records:
        seen_cols: list[str] = []
        for _, rec in raw_records[:25]:
            for k in rec:
                if k not in seen_cols:
                    seen_cols.append(k)
        detected_columns = seen_cols

    parsed_rows: list[OfflineParsedRow] = []
    seen_targets: set[tuple[str, int]] = set()

    for row_num, rec in raw_records:
        case_key_raw = rec.get(mapping.case_key_column)
        case_key = str(case_key_raw).strip() if case_key_raw is not None else ""
        if not case_key:
            issues.append(
                OfflineImportIssue(
                    row_number=row_num,
                    code="OFFLINE_MISSING_CASE_KEY",
                    message=f"Missing required case key column '{mapping.case_key_column}'.",
                )
            )
            continue

        turn_raw = rec.get(mapping.turn_index_column, 1)
        try:
            turn_idx = int(turn_raw)
            if turn_idx < 1:
                raise ValueError("turn_index must be >= 1")
        except (TypeError, ValueError):
            issues.append(
                OfflineImportIssue(
                    row_number=row_num,
                    code="OFFLINE_INVALID_TURN_INDEX",
                    message=f"Invalid turn_index '{turn_raw}' for case '{case_key}'.",
                )
            )
            continue

        pair = (case_key, turn_idx)
        if pair not in valid_case_turn_keys:
            issues.append(
                OfflineImportIssue(
                    row_number=row_num,
                    code="OFFLINE_UNMATCHED_CASE_TURN",
                    message=(
                        f"Case '{case_key}' turn {turn_idx} does not exist in the selected "
                        "published dataset version."
                    ),
                )
            )
            continue

        if pair in seen_targets:
            issues.append(
                OfflineImportIssue(
                    row_number=row_num,
                    code="OFFLINE_AMBIGUOUS_DUPLICATE_ROW",
                    message=(
                        f"Duplicate offline response for case '{case_key}' turn {turn_idx}; "
                        "ambiguous matches are blocked."
                    ),
                )
            )
            continue
        seen_targets.add(pair)

        resp_val = rec.get(mapping.response_column)
        resp_text = (
            ""
            if resp_val is None
            else (
                json.dumps(resp_val, ensure_ascii=False)
                if isinstance(resp_val, (dict, list))
                else str(resp_val)
            )
        )

        if mapping.raw_payload_column and mapping.raw_payload_column in rec:
            raw_val = rec[mapping.raw_payload_column]
            raw_payload = (
                ""
                if raw_val is None
                else (
                    json.dumps(raw_val, ensure_ascii=False)
                    if isinstance(raw_val, (dict, list))
                    else str(raw_val)
                )
            )
        else:
            raw_payload = json.dumps(rec, ensure_ascii=False, default=str)

        _, parse_status = parse_raw_response_payload(raw_payload.encode("utf-8"))

        trace_ref: str | None = None
        if mapping.trace_ref_column and rec.get(mapping.trace_ref_column) is not None:
            t_str = str(rec[mapping.trace_ref_column]).strip()
            trace_ref = t_str or None

        ext_verdict: str | None = None
        if mapping.external_verdict_column and rec.get(mapping.external_verdict_column) is not None:
            v_str = str(rec[mapping.external_verdict_column]).strip()
            ext_verdict = v_str or None

        http_status: int | None = None
        if mapping.http_status_column and rec.get(mapping.http_status_column) is not None:
            try:
                http_status = int(rec[mapping.http_status_column])
            except (TypeError, ValueError):
                http_status = None

        parsed_rows.append(
            OfflineParsedRow(
                row_number=row_num,
                external_case_key=case_key,
                turn_index=turn_idx,
                response_text=resp_text,
                raw_payload=raw_payload,
                parse_status=parse_status,
                trace_ref_id=trace_ref,
                external_verdict_raw=ext_verdict,
                http_status=http_status,
            )
        )

    return OfflineImportParseResult(
        rows=parsed_rows,
        issues=issues,
        detected_columns=detected_columns,
        source_sha256=source_sha256,
    )
