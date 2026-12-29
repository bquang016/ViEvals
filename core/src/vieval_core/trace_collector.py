"""Phase 4.2 Core Trace Collector, Correlation, No-Code/JSONPath Extraction & Offline Import.

Strictly independent of FastAPI/Starlette (P1-AC03).
Enforces $0 / zero live cloud calls (LIVE_TRACE_LOCKED_P42 = True) and strict
Expected vs Observed vs Evaluation separation (R01-R10, TC01-TC14).
"""

from __future__ import annotations

import abc
import hashlib
import json
import re
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vieval_core.network_guard import NetworkPolicy, NetworkPolicyError, validate_destination_url

LIVE_TRACE_LOCKED_P42 = True

TraceConnectorType = Literal[
    "langflow_monitor",
    "langfuse_live",
    "generic_json_http",
    "langfuse_mock",
    "generic_json_mock",
    "none",
]
LIVE_TRACE_CONNECTOR_TYPES: frozenset[str] = frozenset(
    {"langflow_monitor", "langfuse_live", "generic_json_http"}
)
TraceCorrelationStrategy = Literal[
    "trace_id_then_session_turn",
    "session_turn_strict",
    "explicit_trace_id",
]
TraceFieldCategory = Literal[
    "response",
    "cards",
    "suggestions",
    "flow",
    "tools",
    "turn_facts",
    "metrics",
    "custom",
]
TraceFieldSourceMode = Literal["preset", "path", "jsonpath"]
TraceFieldValueType = Literal[
    "string",
    "number",
    "integer",
    "boolean",
    "array",
    "object",
    "any",
]
TraceEvidenceStatus = Literal[
    "not_configured",
    "pending",
    "polling",
    "collected",
    "partial",
    "missing",
    "error",
    "imported_offline",
]

DEFAULT_REDACT_KEYS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "authorization",
    "password",
    "passwd",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "private_key",
    "cookie",
    "set-cookie",
    "x-api-key",
    "langfuse_secret_key",
)

_SENSITIVE_URL_QUERY_KEYS = ("key", "token", "secret", "password", "auth", "api_key", "apikey")
_FORBIDDEN_AUTH_HEADERS = {
    "authorization",
    "proxy-authorization",
    "cookie",
    "x-api-key",
    "api-key",
    "x-auth-token",
}

_PRESET_PATHS: dict[str, str] = {
    "response_text": "$.output.response_text",
    "card_items": "$.output.card_items",
    "suggestions": "$.output.suggestions",
    "observed_trace_flow": "$.metadata.flow",
    "last_turn_tools": "$.metadata.last_turn_tools",
    "turn_facts": "$.output.turn_facts",
    "prompt_chars": "$.observations[?(@.type=='GENERATION')].metadata.prompt_chars",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_hash(obj: Any) -> str:
    encoded = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return sha256_bytes(encoded)


# --- Configuration Contracts ---


class TraceConnectorConfig(BaseModel):
    """Configurable Trace Connector contract decoupled from TargetAdapter (R01-R02)."""

    model_config = ConfigDict(extra="forbid")

    connector_type: TraceConnectorType = "langfuse_mock"
    base_url: str | None = Field(default=None, max_length=500)
    project_key: str | None = Field(default=None, max_length=128)
    correlation_strategy: TraceCorrelationStrategy = "trace_id_then_session_turn"
    max_poll_attempts: int = Field(default=3, ge=1, le=10)
    poll_backoff_sec: float = Field(default=0.25, ge=0.05, le=30.0)
    timeout_sec: float = Field(default=10.0, ge=1.0, le=60.0)
    allow_live_calls: bool = False
    use_http_mock: bool = False
    static_headers: dict[str, str] = Field(default_factory=dict)
    mock_behavior: dict[str, Any] = Field(default_factory=dict)

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        parsed = urlparse(v)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("base_url must be a valid http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("base_url must not contain embedded credentials")
        query_lower = (parsed.query or "").lower()
        for k in _SENSITIVE_URL_QUERY_KEYS:
            if f"{k}=" in query_lower:
                raise ValueError("base_url query must not contain embedded credentials")
        return v

    @field_validator("static_headers")
    @classmethod
    def _validate_headers(cls, v: dict[str, str]) -> dict[str, str]:
        for hk in v:
            if hk.strip().lower() in _FORBIDDEN_AUTH_HEADERS:
                raise ValueError(
                    f"Header '{hk}' is not allowed in non-secret config; use secret_ref_id"
                )
        return v


class TraceExtractionFieldSpec(BaseModel):
    """Single no-code or JSONPath trace field extraction rule (R04-R06)."""

    model_config = ConfigDict(extra="forbid")

    field_key: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z_][a-zA-Z0-9_.-]*$")
    label: str = Field(min_length=1, max_length=120)
    category: TraceFieldCategory = "custom"
    source_mode: TraceFieldSourceMode = "preset"
    source_path: str = Field(default="", max_length=300)
    value_type: TraceFieldValueType = "any"
    required: bool = False
    redact: bool = False
    enabled: bool = True
    description: str = Field(default="", max_length=300)
    extra_config: dict[str, Any] = Field(default_factory=dict)


class TraceExtractionProfileConfig(BaseModel):
    """Versioned extraction profile supporting lossless No-code <-> JSON parity (R04-R05)."""

    model_config = ConfigDict(extra="forbid")

    fields: list[TraceExtractionFieldSpec] = Field(default_factory=list)
    preserve_raw_trace: bool = True
    redact_keys: list[str] = Field(default_factory=lambda: list(DEFAULT_REDACT_KEYS))
    redact_pii_patterns: bool = False
    extra_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("fields")
    @classmethod
    def _validate_unique_keys(
        cls, v: list[TraceExtractionFieldSpec]
    ) -> list[TraceExtractionFieldSpec]:
        seen: set[str] = set()
        for item in v:
            if item.field_key in seen:
                raise ValueError(f"Duplicate field_key in extraction profile: '{item.field_key}'")
            seen.add(item.field_key)
        return v


def compute_extraction_profile_hash(config: TraceExtractionProfileConfig) -> str:
    return canonical_json_hash(config.model_dump(mode="json"))


def build_default_langfuse_extraction_profile() -> TraceExtractionProfileConfig:
    """Default no-code preset covering mentor & P4.0 contract fields (not hardcoded to FoodGo)."""
    return TraceExtractionProfileConfig(
        fields=[
            TraceExtractionFieldSpec(
                field_key="response_text",
                label="Phản hồi quan sát (Observed Response)",
                category="response",
                source_mode="preset",
                source_path="$.output.response_text",
                value_type="string",
                required=True,
                description="Nội dung phản hồi thực tế ghi nhận trong trace.",
            ),
            TraceExtractionFieldSpec(
                field_key="card_items",
                label="Danh sách thẻ gợi ý (Card Items)",
                category="cards",
                source_mode="preset",
                source_path="$.output.card_items",
                value_type="array",
                required=False,
                description="Các thẻ sản phẩm/mục hiển thị trong phản hồi.",
            ),
            TraceExtractionFieldSpec(
                field_key="suggestions",
                label="Gợi ý tiếp theo (Suggestions)",
                category="suggestions",
                source_mode="preset",
                source_path="$.output.suggestions",
                value_type="array",
                required=False,
                description="Danh sách câu gợi ý trả về cho người dùng.",
            ),
            TraceExtractionFieldSpec(
                field_key="observed_trace_flow",
                label="Luồng thực thi quan sát (Observed Flow)",
                category="flow",
                source_mode="preset",
                source_path="$.metadata.flow",
                value_type="string",
                required=False,
                description="Luồng quan sát từ trace (tách biệt hoàn toàn với Expected Flow).",
            ),
            TraceExtractionFieldSpec(
                field_key="last_turn_tools",
                label="Công cụ đã gọi (Last Turn Tools)",
                category="tools",
                source_mode="preset",
                source_path="$.metadata.last_turn_tools",
                value_type="array",
                required=False,
                description="Danh sách tool/function calls trong lượt hiện tại.",
            ),
            TraceExtractionFieldSpec(
                field_key="turn_facts",
                label="Dữ kiện lượt hội thoại (Turn Facts)",
                category="turn_facts",
                source_mode="preset",
                source_path="$.output.turn_facts",
                value_type="object",
                required=False,
                description="Tóm tắt intent, info_user_gave, bot_offered, bot_asked, status.",
            ),
            TraceExtractionFieldSpec(
                field_key="prompt_chars",
                label="Số ký tự prompt (Prompt Chars)",
                category="metrics",
                source_mode="jsonpath",
                source_path="$.observations[?(@.type=='GENERATION')].metadata.prompt_chars",
                value_type="integer",
                required=False,
                description="Độ dài prompt theo ký tự (không phải tokens).",
            ),
        ],
        preserve_raw_trace=True,
        redact_keys=list(DEFAULT_REDACT_KEYS),
    )


def build_it_helpdesk_extraction_profile() -> TraceExtractionProfileConfig:
    """Independent JSON AI target extraction preset (DR-06 synthetic default, non-Langfuse)."""
    return TraceExtractionProfileConfig(
        fields=[
            TraceExtractionFieldSpec(
                field_key="response_text",
                label="Tóm tắt xử lý (Resolution Summary)",
                category="response",
                source_mode="path",
                source_path="$.output.resolution_summary",
                value_type="string",
                required=True,
            ),
            TraceExtractionFieldSpec(
                field_key="suggestions",
                label="Bài viết KB đề xuất (KB Articles)",
                category="suggestions",
                source_mode="path",
                source_path="$.output.suggested_kb_articles",
                value_type="array",
                required=False,
            ),
            TraceExtractionFieldSpec(
                field_key="observed_trace_flow",
                label="Tuyến xử lý (Routing Queue)",
                category="flow",
                source_mode="path",
                source_path="$.metadata.routing_queue",
                value_type="string",
                required=False,
            ),
            TraceExtractionFieldSpec(
                field_key="escalation_required",
                label="Cần chuyển cấp (Escalation Required)",
                category="custom",
                source_mode="path",
                source_path="$.output.escalation_required",
                value_type="boolean",
                required=False,
            ),
        ],
        preserve_raw_trace=True,
        redact_keys=list(DEFAULT_REDACT_KEYS),
    )


# --- Safe Deterministic JSONPath / Dot-path Evaluator (Zero eval/exec) ---

_FILTER_RE = re.compile(
    r"^\?\(@\.([a-zA-Z0-9_.-]+)\s*(==|!=)\s*(?:'([^']*)'|\"([^\"]*)\"|(-?\d+(?:\.\d+)?)|(true|false|null))\)$"
)
_SEGMENT_TOKEN_RE = re.compile(
    r"""
    (\.\.[a-zA-Z0-9_-]+)          # recursive descent ..key
    |(\.[a-zA-Z0-9_-]+)           # dot property .key
    |(\['[^']+'\])                # bracket single-quoted key ['key']
    |(\["[^"]+"\])                # bracket double-quoted key ["key"]
    |(\[\*\])                     # wildcard [*]
    |(\[-?\d+\])                  # integer index [0] or [-1]
    |(\[\?\([^\]]+\)\])           # filter [?(@.k=='v')]
    """,
    re.VERBOSE,
)


def _get_nested_attr(obj: Any, dotted: str) -> tuple[bool, Any]:
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _recursive_find_key(obj: Any, key: str, out: list[Any]) -> None:
    if isinstance(obj, dict):
        if key in obj:
            out.append(obj[key])
        for v in obj.values():
            _recursive_find_key(v, key, out)
    elif isinstance(obj, list):
        for item in obj:
            _recursive_find_key(item, key, out)


def evaluate_jsonpath(data: Any, expr: str) -> tuple[bool, Any]:
    """Safely evaluate dot-path or JSONPath against nested JSON without eval/exec.

    Returns (found: bool, value: Any). Preserves 0, False, "", None, nested dicts/lists losslessly.
    """
    cleaned = expr.strip()
    if not cleaned:
        return False, None
    if cleaned == "$":
        return True, data

    # Normalize bare dot-path like "output.card_items" -> "$.output.card_items"
    if not cleaned.startswith("$"):
        cleaned = "$." + cleaned.lstrip(".")

    rest = cleaned[1:]
    tokens: list[str] = []
    pos = 0
    while pos < len(rest):
        m = _SEGMENT_TOKEN_RE.match(rest, pos)
        if m is None:
            return False, None
        tokens.append(m.group(0))
        pos = m.end()

    if not tokens:
        return True, data

    current_nodes: list[Any] = [data]
    is_multi = False

    for tok in tokens:
        next_nodes: list[Any] = []
        if tok.startswith(".."):
            key = tok[2:]
            is_multi = True
            for node in current_nodes:
                _recursive_find_key(node, key, next_nodes)
        elif tok.startswith("."):
            key = tok[1:]
            for node in current_nodes:
                if isinstance(node, dict) and key in node:
                    next_nodes.append(node[key])
        elif tok.startswith("['") or tok.startswith('["'):
            key = tok[2:-2]
            for node in current_nodes:
                if isinstance(node, dict) and key in node:
                    next_nodes.append(node[key])
        elif tok == "[*]":
            is_multi = True
            for node in current_nodes:
                if isinstance(node, list):
                    next_nodes.extend(node)
                elif isinstance(node, dict):
                    next_nodes.extend(node.values())
        elif tok.startswith("[?(") and tok.endswith(")]"):
            inner = tok[1:-1]
            fm = _FILTER_RE.match(inner)
            if fm is None:
                return False, None
            prop_path = fm.group(1)
            op = fm.group(2)
            if fm.group(3) is not None:
                expected: Any = fm.group(3)
            elif fm.group(4) is not None:
                expected = fm.group(4)
            elif fm.group(5) is not None:
                num_raw = fm.group(5)
                expected = float(num_raw) if "." in num_raw else int(num_raw)
            else:
                lit = fm.group(6)
                expected = True if lit == "true" else False if lit == "false" else None

            is_multi = True
            for node in current_nodes:
                if not isinstance(node, list):
                    continue
                for elem in node:
                    ok_attr, actual = _get_nested_attr(elem, prop_path)
                    if not ok_attr:
                        continue
                    matched = (actual == expected) if op == "==" else (actual != expected)
                    if matched:
                        next_nodes.append(elem)
        else:
            # Integer index [N]
            try:
                idx = int(tok[1:-1])
            except ValueError:
                return False, None
            for node in current_nodes:
                if isinstance(node, list) and -len(node) <= idx < len(node):
                    next_nodes.append(node[idx])

        current_nodes = next_nodes
        if not current_nodes:
            return False, None

    if not is_multi:
        return True, current_nodes[0]
    if len(current_nodes) == 1:
        return True, current_nodes[0]
    return True, current_nodes


# --- Secret & PII Redaction (R12, SEC05) ---

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\d[\s.-]?){9,11}(?!\d)")
_SECRET_VALUE_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._~+/=-]{8,}|(?:sk|pk)(?:-lf)?-[A-Za-z0-9_-]{8,})"
)


def _is_mandatory_secret_key(key_name: str, extra_keys: set[str]) -> bool:
    k_lower = key_name.strip().lower()
    if k_lower in extra_keys:
        return True
    return any(
        marker in k_lower
        for marker in (
            "secret",
            "password",
            "passwd",
            "api_key",
            "apikey",
            "token",
            "authorization",
        )
    )


def redact_trace_payload(
    payload: Any,
    *,
    redact_keys: list[str] | tuple[str, ...] = DEFAULT_REDACT_KEYS,
    redact_pii_patterns: bool = False,
) -> tuple[Any, dict[str, Any]]:
    """Deep-redact mandatory secrets and optional PII without mutating input (F03, IA420-03)."""
    # Mandatory DEFAULT_REDACT_KEYS can NEVER be disabled by passing empty redact_keys
    key_set = {k.strip().lower() for k in DEFAULT_REDACT_KEYS} | {
        k.strip().lower() for k in redact_keys if k.strip()
    }
    redacted_paths: list[str] = []

    def _walk(node: Any, path: str) -> Any:
        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for k, v in node.items():
                k_str = str(k)
                child_path = f"{path}.{k_str}" if path else k_str
                if _is_mandatory_secret_key(k_str, key_set):
                    out[k_str] = "[REDACTED]"
                    redacted_paths.append(child_path)
                else:
                    out[k_str] = _walk(v, child_path)
            return out
        if isinstance(node, list):
            return [_walk(item, f"{path}[{idx}]") for idx, item in enumerate(node)]
        if isinstance(node, str):
            replaced = _SECRET_VALUE_RE.sub("[REDACTED]", node)
            if redact_pii_patterns:
                replaced = _EMAIL_RE.sub("[REDACTED_EMAIL]", replaced)
                replaced = _PHONE_RE.sub("[REDACTED_PHONE]", replaced)
            if replaced != node:
                redacted_paths.append(path or "$")
            return replaced
        return node

    sanitized = _walk(payload, "$")
    return sanitized, {
        "redacted_count": len(redacted_paths),
        "redacted_paths": redacted_paths[:50],
        "mandatory_secret_redaction": True,
    }


# --- Strict Trace Correlation (R03, AC01, AC02, $RESET isolation) ---


class TraceCorrelationQuery(BaseModel):
    """Strict correlation keys for a single turn execution (NEVER inferred from user_id)."""

    run_id: str
    case_execution_id: str
    turn_execution_id: str
    turn_index: int
    attempt_no: int = 1
    session_id: str
    request_correlation_id: str | None = None
    trace_ref_id: str | None = None
    external_case_key: str = ""
    conversation_key: str = ""
    user_id_for_audit_only: str | None = None


class TraceCorrelationResult(BaseModel):
    status: Literal["matched", "missing", "ambiguous"]
    matched_trace: dict[str, Any] | None = None
    matched_trace_id: str | None = None
    correlation_proof: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None


def _extract_candidate_meta(candidate: dict[str, Any]) -> dict[str, Any]:
    meta = candidate.get("metadata")
    return meta if isinstance(meta, dict) else {}


_STRICT_INT_RE = re.compile(r"^-?\d+$")


def _parse_optional_strict_int(val: Any) -> tuple[bool, int | None]:
    """Parse optional integer without raising uncaught ValueError/TypeError (IA420-01)."""
    if val is None:
        return True, None
    if isinstance(val, bool):
        return False, None
    if isinstance(val, int):
        return True, val
    if isinstance(val, str):
        stripped = val.strip()
        if _STRICT_INT_RE.fullmatch(stripped):
            return True, int(stripped)
        return False, None
    return False, None


def _resolve_unique_alias_str(
    values: list[Any],
) -> tuple[Literal["ok", "conflict", "invalid"], str | None]:
    """Resolve string identity across aliases/nested keys; reject conflicts or non-scalars (F01)."""
    seen: list[str] = []
    for val in values:
        if val is None:
            continue
        if isinstance(val, (bool, dict, list)):
            return "invalid", None
        text = str(val).strip()
        if not text:
            continue
        seen.append(text)
    if len(set(seen)) > 1:
        return "conflict", None
    return ("ok", seen[0]) if seen else ("ok", None)


def _resolve_unique_alias_int(
    values: list[Any],
) -> tuple[Literal["ok", "conflict", "invalid"], int | None]:
    """Resolve int identity across top-level/nested keys; reject conflicts or bad ints (F01)."""
    seen: list[int] = []
    for val in values:
        if val is None:
            continue
        ok, parsed = _parse_optional_strict_int(val)
        if not ok:
            return "invalid", None
        if parsed is not None:
            seen.append(parsed)
    if len(set(seen)) > 1:
        return "conflict", None
    return ("ok", seen[0]) if seen else ("ok", None)


def _extract_strict_identity_fields(
    obj: dict[str, Any],
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Extract and validate all identity aliases across top-level & metadata before precedence."""
    meta = _extract_candidate_meta(obj)
    invalid_fields: list[str] = []
    conflicting_fields: list[str] = []
    resolved: dict[str, Any] = {}

    str_specs: list[tuple[str, list[Any]]] = [
        ("trace_id", [obj.get("id"), obj.get("trace_id"), meta.get("trace_id")]),
        (
            "session_id",
            [
                obj.get("sessionId"),
                obj.get("session_id"),
                meta.get("sessionId"),
                meta.get("session_id"),
            ],
        ),
        ("run_id", [obj.get("run_id"), meta.get("run_id")]),
        ("case_execution_id", [obj.get("case_execution_id"), meta.get("case_execution_id")]),
        ("turn_execution_id", [obj.get("turn_execution_id"), meta.get("turn_execution_id")]),
        ("external_case_key", [obj.get("external_case_key"), meta.get("external_case_key")]),
        (
            "request_correlation_id",
            [
                obj.get("request_correlation_id"),
                obj.get("correlation_id"),
                meta.get("request_correlation_id"),
                meta.get("correlation_id"),
            ],
        ),
    ]
    for field_name, candidates_vals in str_specs:
        status, val = _resolve_unique_alias_str(candidates_vals)
        if status == "conflict":
            conflicting_fields.append(field_name)
        elif status == "invalid":
            invalid_fields.append(field_name)
        resolved[field_name] = val

    int_specs: list[tuple[str, list[Any]]] = [
        ("turn_index", [obj.get("turn_index"), meta.get("turn_index")]),
        ("attempt_no", [obj.get("attempt_no"), meta.get("attempt_no")]),
    ]
    for field_name, candidates_vals in int_specs:
        int_status, int_val = _resolve_unique_alias_int(candidates_vals)
        if int_status == "conflict":
            conflicting_fields.append(field_name)
        elif int_status == "invalid":
            invalid_fields.append(field_name)
        resolved[field_name] = int_val

    return resolved, invalid_fields, conflicting_fields


def correlate_trace_candidates(
    query: TraceCorrelationQuery,
    candidates: list[dict[str, Any]],
    *,
    strategy: TraceCorrelationStrategy = "trace_id_then_session_turn",
) -> TraceCorrelationResult:
    """Strictly correlate a single trace to a turn (R03, AC01, AC02, IA420-01, F01).

    Rules:
    - NEVER infer correlation from user_id alone (same user across $RESET sessions must isolate).
    - Reject ANY candidate with conflicting aliases/top-level vs nested identity values or
      malformed scalar/integer fields BEFORE choosing precedence (F01).
    - Reject ANY candidate with contradictory supplied identifiers across ALL tiers
      (run_id, case_execution_id, turn_execution_id, session_id, turn_index, attempt_no,
      trace_id, request_correlation_id).
    - Prefer trace_id -> request_correlation_id -> (session_id, turn_index, attempt_no).
    - Ambiguous multi-match returns explicit 'ambiguous' error instead of guessing.
    """
    rejected_count = 0
    rejected_reasons: list[str] = []

    exact_trace_matches: list[dict[str, Any]] = []
    exact_corr_id_matches: list[dict[str, Any]] = []
    exact_session_turn_matches: list[dict[str, Any]] = []

    for cand in candidates:
        if not isinstance(cand, dict):
            rejected_count += 1
            rejected_reasons.append("non_object_candidate")
            continue

        ident, invalid_fields, conflicting_fields = _extract_strict_identity_fields(cand)
        if conflicting_fields:
            rejected_count += 1
            rejected_reasons.append(f"conflicting_{conflicting_fields[0]}_aliases")
            continue
        if invalid_fields:
            rejected_count += 1
            rejected_reasons.append(f"invalid_{invalid_fields[0]}")
            continue

        cand_trace_id: str | None = ident["trace_id"]
        cand_session_id: str | None = ident["session_id"]
        cand_case_exec_id: str | None = ident["case_execution_id"]
        cand_turn_exec_id: str | None = ident["turn_execution_id"]
        cand_run_id: str | None = ident["run_id"]
        cand_corr_id: str | None = ident["request_correlation_id"]
        cand_turn_index: int | None = ident["turn_index"]
        cand_attempt_no: int | None = ident["attempt_no"]

        # Cross-tier contradiction guards: reject ANY conflicting supplied identifier (IA420-01)
        if cand_session_id is not None and str(cand_session_id) != query.session_id:
            rejected_count += 1
            rejected_reasons.append("session_id_mismatch")
            continue
        if cand_run_id is not None and str(cand_run_id) != query.run_id:
            rejected_count += 1
            rejected_reasons.append("run_id_mismatch")
            continue
        if cand_case_exec_id is not None and str(cand_case_exec_id) != query.case_execution_id:
            rejected_count += 1
            rejected_reasons.append("case_execution_id_mismatch")
            continue
        if cand_turn_exec_id is not None and str(cand_turn_exec_id) != query.turn_execution_id:
            rejected_count += 1
            rejected_reasons.append("turn_execution_id_mismatch")
            continue
        if cand_turn_index is not None and cand_turn_index != query.turn_index:
            rejected_count += 1
            rejected_reasons.append("turn_index_mismatch")
            continue
        if cand_attempt_no is not None and cand_attempt_no != query.attempt_no:
            rejected_count += 1
            rejected_reasons.append("attempt_no_mismatch")
            continue
        if (
            query.trace_ref_id
            and cand_trace_id is not None
            and str(cand_trace_id) != query.trace_ref_id
        ):
            rejected_count += 1
            rejected_reasons.append("trace_id_mismatch")
            continue
        if (
            query.request_correlation_id
            and cand_corr_id is not None
            and str(cand_corr_id) != query.request_correlation_id
        ):
            rejected_count += 1
            rejected_reasons.append("request_correlation_id_mismatch")
            continue

        # Tier 1: Explicit trace_id match (other supplied IDs already checked)
        if query.trace_ref_id and cand_trace_id and str(cand_trace_id) == query.trace_ref_id:
            exact_trace_matches.append(cand)
            continue

        if strategy == "explicit_trace_id":
            rejected_count += 1
            rejected_reasons.append("trace_id_not_matched")
            continue

        # Tier 2: Exact request_correlation_id match
        if (
            query.request_correlation_id
            and cand_corr_id
            and str(cand_corr_id) == query.request_correlation_id
        ):
            exact_corr_id_matches.append(cand)
            continue

        # Tier 3: Exact (session_id, turn_index[, attempt_no]) match — NEVER user_id alone!
        if (
            cand_session_id is not None
            and str(cand_session_id) == query.session_id
            and cand_turn_index is not None
            and cand_turn_index == query.turn_index
        ):
            exact_session_turn_matches.append(cand)
            continue

        rejected_count += 1
        rejected_reasons.append("insufficient_correlation_keys")

    def _pick(matches: list[dict[str, Any]], matched_by: str) -> TraceCorrelationResult | None:
        if not matches:
            return None
        unique_ids = {str(m.get("id") or m.get("trace_id") or "") for m in matches}
        unique_hashes = {canonical_json_hash(m) for m in matches}
        if len(matches) > 1 and (len(unique_ids) > 1 or len(unique_hashes) > 1):
            return TraceCorrelationResult(
                status="ambiguous",
                correlation_proof={
                    "matched_by": matched_by,
                    "candidate_count": len(candidates),
                    "matching_candidates_count": len(matches),
                    "matching_trace_ids": sorted(u for u in unique_ids if u),
                    "rejected_candidates_count": rejected_count,
                    "rejected_reasons": sorted(set(rejected_reasons)),
                },
                error_code="AMBIGUOUS_TRACE_CORRELATION",
                error_message=(
                    f"Multiple trace candidates ({len(matches)}) matched via {matched_by}."
                ),
            )
        chosen = matches[0]
        chosen_ident, _, _ = _extract_strict_identity_fields(chosen)
        tid = chosen_ident["trace_id"]
        return TraceCorrelationResult(
            status="matched",
            matched_trace=chosen,
            matched_trace_id=tid,
            correlation_proof={
                "matched_by": matched_by,
                "matched_trace_id": tid,
                "matched_session_id": chosen_ident["session_id"],
                "matched_turn_index": chosen_ident["turn_index"],
                "matched_attempt_no": chosen_ident["attempt_no"],
                "matched_request_correlation_id": chosen_ident["request_correlation_id"],
                "user_id_inference_used": False,
                "candidate_count": len(candidates),
                "rejected_candidates_count": rejected_count,
                "rejected_reasons": sorted(set(rejected_reasons)),
            },
        )

    for bucket, label in (
        (exact_trace_matches, "trace_id"),
        (exact_corr_id_matches, "request_correlation_id"),
        (exact_session_turn_matches, "session_id_and_turn_index"),
    ):
        picked = _pick(bucket, label)
        if picked is not None:
            return picked

    return TraceCorrelationResult(
        status="missing",
        correlation_proof={
            "matched_by": None,
            "user_id_inference_used": False,
            "candidate_count": len(candidates),
            "rejected_candidates_count": rejected_count,
            "rejected_reasons": sorted(set(rejected_reasons)),
        },
        error_code="TRACE_NOT_FOUND",
        error_message="No trace candidate matched strict session/turn/correlation keys.",
    )


# --- Trace Extraction & Normalization (R06-R07, AC03-AC04) ---


class NormalizedTraceResult(BaseModel):
    parse_status: Literal["ok", "malformed_json", "empty", "unavailable"]
    raw_sha256: str | None = None
    normalized_sha256: str | None = None
    normalized_evidence: dict[str, Any] = Field(default_factory=dict)
    missing_evidence_flags: list[str] = Field(default_factory=list)
    redaction_summary: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None


def _check_value_type(value: Any, expected_type: TraceFieldValueType) -> bool:
    if expected_type == "any":
        return True
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def extract_and_normalize_trace(
    raw_bytes: bytes | None,
    profile: TraceExtractionProfileConfig,
) -> NormalizedTraceResult:
    """Extract selected fields and normalize raw trace bytes without losing raw fidelity.

    - Preserves malformed JSON verbatim (parse_status="malformed_json"), never coerces to null.
    - Strictly separates observed_trace_flow & observed_trace_metadata from expected/input fields.
    - Applies secret/PII redaction and records missing_evidence_flags for Phase 5 L01 readiness.
    """
    if raw_bytes is None:
        missing = [f.field_key for f in profile.fields if f.enabled and f.required]
        return NormalizedTraceResult(
            parse_status="unavailable",
            missing_evidence_flags=missing,
            error_code="RAW_TRACE_UNAVAILABLE",
            error_message="No raw trace payload bytes available.",
        )

    raw_hash = sha256_bytes(raw_bytes)
    if len(raw_bytes.strip()) == 0:
        missing = [f.field_key for f in profile.fields if f.enabled and f.required]
        return NormalizedTraceResult(
            parse_status="empty",
            raw_sha256=raw_hash,
            missing_evidence_flags=missing,
            error_code="RAW_TRACE_EMPTY",
            error_message="Raw trace payload is empty.",
        )

    try:
        parsed_raw = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        missing = [f.field_key for f in profile.fields if f.enabled and f.required]
        missing.append("malformed_raw_trace_json")
        return NormalizedTraceResult(
            parse_status="malformed_json",
            raw_sha256=raw_hash,
            normalized_evidence={
                "parse_error": str(exc)[:300],
                "selected_fields": {},
                "custom_fields": {},
                "observed_trace_metadata": {},
            },
            missing_evidence_flags=missing,
            error_code="MALFORMED_TRACE_JSON",
            error_message=f"Raw trace payload is not valid JSON (preserved losslessly): {exc}",
        )

    sanitized, redaction_summary = redact_trace_payload(
        parsed_raw,
        redact_keys=profile.redact_keys,
        redact_pii_patterns=profile.redact_pii_patterns,
    )

    selected_fields: dict[str, dict[str, Any]] = {}
    custom_fields: dict[str, Any] = {}
    missing_flags: list[str] = []

    observed_response: Any = None
    card_items: Any = None
    suggestions: Any = None
    observed_trace_flow: Any = None
    last_turn_tools: Any = None
    turn_facts: Any = None
    prompt_chars: Any = None

    for spec in profile.fields:
        if not spec.enabled:
            continue
        expr = spec.source_path.strip()
        if spec.source_mode == "preset" and not expr:
            expr = _PRESET_PATHS.get(spec.field_key, f"$.{spec.field_key}")

        found, val = evaluate_jsonpath(sanitized, expr)
        if not found:
            selected_fields[spec.field_key] = {
                "label": spec.label,
                "category": spec.category,
                "source_path": expr,
                "status": "missing",
                "value": None,
                "required": spec.required,
            }
            if spec.required:
                missing_flags.append(spec.field_key)
            continue

        mandatory_keys = {k.lower() for k in DEFAULT_REDACT_KEYS} | {
            k.lower() for k in profile.redact_keys if k.strip()
        }
        leaf_key = expr.split(".")[-1].strip("[]'\" ")
        force_redact = (
            spec.redact
            or _is_mandatory_secret_key(spec.field_key, mandatory_keys)
            or _is_mandatory_secret_key(leaf_key, mandatory_keys)
        )
        if force_redact and val is not None:
            if val != "[REDACTED]":
                redaction_summary["redacted_count"] = (
                    int(redaction_summary.get("redacted_count", 0)) + 1
                )
                paths = list(redaction_summary.get("redacted_paths") or [])
                if len(paths) < 50:
                    paths.append(f"selected_fields.{spec.field_key}")
                redaction_summary["redacted_paths"] = paths
            val = "[REDACTED]"

        type_ok = True if val is None else _check_value_type(val, spec.value_type)
        field_status = (
            "redacted"
            if (force_redact or val == "[REDACTED]")
            else ("extracted" if type_ok else "type_mismatch")
        )
        if not type_ok and spec.required:
            missing_flags.append(f"{spec.field_key}:type_mismatch")

        selected_fields[spec.field_key] = {
            "label": spec.label,
            "category": spec.category,
            "source_path": expr,
            "status": field_status,
            "value": val,
            "required": spec.required,
        }

        if spec.field_key == "response_text" or (
            spec.category == "response" and observed_response is None
        ):
            observed_response = val
        elif spec.field_key == "card_items" or (spec.category == "cards" and card_items is None):
            card_items = val
        elif spec.field_key == "suggestions" or (
            spec.category == "suggestions" and suggestions is None
        ):
            suggestions = val
        elif spec.field_key == "observed_trace_flow" or (
            spec.category == "flow" and observed_trace_flow is None
        ):
            observed_trace_flow = val
        elif spec.field_key == "last_turn_tools" or (
            spec.category == "tools" and last_turn_tools is None
        ):
            last_turn_tools = val
        elif spec.field_key == "turn_facts" or (
            spec.category == "turn_facts" and turn_facts is None
        ):
            turn_facts = val
        elif spec.field_key == "prompt_chars":
            prompt_chars = val
        else:
            custom_fields[spec.field_key] = val

    observed_trace_metadata: dict[str, Any] = {}
    if isinstance(sanitized, dict) and isinstance(sanitized.get("metadata"), dict):
        observed_trace_metadata = dict(sanitized["metadata"])

    normalized = {
        "observed_response": observed_response,
        "card_items": card_items,
        "suggestions": suggestions,
        "observed_trace_flow": observed_trace_flow,
        "last_turn_tools": last_turn_tools,
        "turn_facts": turn_facts,
        "prompt_chars": prompt_chars,
        "custom_fields": custom_fields,
        "selected_fields": selected_fields,
        "observed_trace_metadata": observed_trace_metadata,
        "full_trace": sanitized,
        "evaluation_separated": True,
    }
    return NormalizedTraceResult(
        parse_status="ok",
        raw_sha256=raw_hash,
        normalized_sha256=canonical_json_hash(normalized),
        normalized_evidence=normalized,
        missing_evidence_flags=missing_flags,
        redaction_summary=redaction_summary,
    )


# --- Independent Trace Connector Interface & Mock Langfuse Connector (R01-R02, TC01-TC02) ---


class TraceFetchResult(BaseModel):
    outcome: Literal["found", "pending_retry", "missing", "ambiguous", "error", "not_configured"]
    provenance: str = "none"
    matched_trace_id: str | None = None
    raw_trace_bytes: bytes | None = None
    correlation_proof: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None


class TraceConnector(abc.ABC):
    """Abstract Trace Connector completely decoupled from TargetAdapter (R01, TC01)."""

    connector_type: TraceConnectorType

    @abc.abstractmethod
    def fetch_trace(
        self,
        query: TraceCorrelationQuery,
        *,
        poll_attempt: int = 1,
        turn_context: dict[str, Any] | None = None,
    ) -> TraceFetchResult:
        """Fetch and strictly correlate raw trace payload for a single turn."""

    @abc.abstractmethod
    def health_check(self) -> dict[str, Any]:
        """Verify connector configuration without making live external cloud calls."""


class NoTraceConnector(TraceConnector):
    connector_type: TraceConnectorType = "none"

    def fetch_trace(
        self,
        query: TraceCorrelationQuery,
        *,
        poll_attempt: int = 1,
        turn_context: dict[str, Any] | None = None,
    ) -> TraceFetchResult:
        return TraceFetchResult(
            outcome="not_configured",
            provenance="none",
            correlation_proof={"matched_by": None, "user_id_inference_used": False},
        )

    def health_check(self) -> dict[str, Any]:
        return {"ok": True, "connector_type": "none", "mode": "disabled", "live_calls": 0}


class MockLangfuseTraceConnector(TraceConnector):
    """Mock-first configurable Langfuse / Generic JSON Trace Connector ($0, 0 live calls).

    Supports:
    - Deterministic synthetic trace generation keyed by strict session/turn/correlation IDs.
    - Fault/delay simulation (delayed trace, missing trace, malformed JSON, ambiguous match,
      cross-session same-user decoy, connector error).
    - Optional local-only mock HTTP endpoint guarded by NetworkPolicy(allow_external_cloud=False).
    """

    def __init__(
        self,
        config: TraceConnectorConfig,
        *,
        policy: NetworkPolicy | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.config = config
        self.connector_type = config.connector_type
        self.policy = policy or NetworkPolicy(allow_external_cloud=False)
        self.http_client = http_client

    def health_check(self) -> dict[str, Any]:
        if self.config.allow_live_calls and LIVE_TRACE_LOCKED_P42:
            return {
                "ok": False,
                "connector_type": self.config.connector_type,
                "error_code": "LIVE_TRACE_LOCKED_P42",
                "error_message": (
                    "Live Langfuse/cloud trace calls are locked in Phase 4.2 ($0 policy)."
                ),
                "live_calls": 0,
            }
        if self.config.base_url and self.config.use_http_mock:
            try:
                validate_destination_url(self.config.base_url, policy=self.policy)
            except NetworkPolicyError as exc:
                return {
                    "ok": False,
                    "connector_type": self.config.connector_type,
                    "error_code": "NETWORK_POLICY_BLOCKED",
                    "error_message": str(exc),
                    "live_calls": 0,
                }
        return {
            "ok": True,
            "connector_type": self.config.connector_type,
            "correlation_strategy": self.config.correlation_strategy,
            "max_poll_attempts": self.config.max_poll_attempts,
            "mode": "mock_http" if self.config.use_http_mock else "synthetic_mock",
            "live_calls": 0,
        }

    def _build_synthetic_trace_obj(
        self,
        query: TraceCorrelationQuery,
        turn_context: dict[str, Any],
    ) -> dict[str, Any]:
        raw_key = f"{query.session_id}:{query.turn_index}:{query.attempt_no}".encode()
        trace_id = query.trace_ref_id or f"lf-trace-{hashlib.sha256(raw_key).hexdigest()[:16]}"
        response_preview = str(turn_context.get("response_preview") or "")
        user_input_text = str(turn_context.get("user_input_text") or "")
        prompt_text = f"system: assistant\nuser: {user_input_text}"
        target_kind = str(turn_context.get("synthetic_target_kind") or "generic_synthetic")
        behavior = self.config.mock_behavior

        if self.config.connector_type == "generic_json_mock" or target_kind == "it_helpdesk_json":
            return {
                "id": trace_id,
                "sessionId": query.session_id,
                "userId": query.user_id_for_audit_only or "syn-user-01",
                "metadata": {
                    "run_id": query.run_id,
                    "case_execution_id": query.case_execution_id,
                    "turn_execution_id": query.turn_execution_id,
                    "turn_index": query.turn_index,
                    "attempt_no": query.attempt_no,
                    "request_correlation_id": query.request_correlation_id,
                    "routing_queue": "it_l1_helpdesk",
                    "flow": "it_helpdesk_triage",
                    "last_turn_tools": ["kb_search", "ticket_classifier"],
                    "trace_source": "generic_json_mock",
                },
                "input": {"query": user_input_text},
                "output": {
                    "resolution_summary": response_preview
                    or f"Resolved synthetic IT query for turn {query.turn_index}",
                    "response_text": response_preview
                    or f"Resolved synthetic IT query for turn {query.turn_index}",
                    "suggested_kb_articles": ["KB-101-VPN-Reset", "KB-204-SSO-Unlock"],
                    "suggestions": ["KB-101-VPN-Reset", "KB-204-SSO-Unlock"],
                    "escalation_required": False,
                    "turn_facts": {
                        "intent": "it_support",
                        "info_user_gave": user_input_text[:120],
                        "bot_offered": "KB-101-VPN-Reset",
                        "bot_asked": "Did this resolve your issue?",
                        "status": "answered",
                    },
                },
                "observations": [
                    {
                        "id": f"obs-{trace_id[:8]}-gen",
                        "type": "GENERATION",
                        "name": "helpdesk-llm-mock",
                        "metadata": {"prompt_chars": len(prompt_text)},
                    }
                ],
            }

        extra_secret = behavior.get("inject_secret_field")
        trace_meta: dict[str, Any] = {
            "run_id": query.run_id,
            "case_execution_id": query.case_execution_id,
            "turn_execution_id": query.turn_execution_id,
            "turn_index": query.turn_index,
            "attempt_no": query.attempt_no,
            "request_correlation_id": query.request_correlation_id,
            "flow": str(behavior.get("mock_flow") or f"flow_turn_{query.turn_index}"),
            "last_turn_tools": list(
                behavior.get("mock_tools") or ["catalog_search", "policy_lookup"]
            ),
            "trace_source": "langfuse_mock",
        }
        if extra_secret:
            trace_meta["api_key"] = str(extra_secret)
            trace_meta["nested_auth"] = {"authorization": f"Bearer {extra_secret}"}

        return {
            "id": trace_id,
            "name": "chatbot-turn-trace",
            "sessionId": query.session_id,
            "userId": query.user_id_for_audit_only or "syn-shared-user",
            "metadata": trace_meta,
            "input": {"message": user_input_text, "turn_index": query.turn_index},
            "output": {
                "response_text": response_preview
                or (
                    f"Synthetic trace response for {query.external_case_key} "
                    f"turn {query.turn_index}"
                ),
                "card_items": [
                    {
                        "id": f"item-{query.turn_index}-1",
                        "title": f"Option A (Turn {query.turn_index})",
                        "nested": {"price": 45000, "available": True, "discount": 0},
                    }
                ],
                "suggestions": ["Xem thêm lựa chọn", "Xác nhận chi tiết"],
                "turn_facts": {
                    "intent": "search_recommendation",
                    "info_user_gave": user_input_text[:120],
                    "bot_offered": f"Option A (Turn {query.turn_index})",
                    "bot_asked": "Bạn muốn xác nhận mục nào?",
                    "status": "completed",
                },
            },
            "observations": [
                {
                    "id": f"obs-{trace_id[:8]}-span",
                    "type": "SPAN",
                    "name": "tool-dispatch",
                    "metadata": {"tool_count": 2},
                },
                {
                    "id": f"obs-{trace_id[:8]}-gen",
                    "type": "GENERATION",
                    "name": "response-generator",
                    "metadata": {"prompt_chars": len(prompt_text)},
                },
            ],
        }

    def fetch_trace(
        self,
        query: TraceCorrelationQuery,
        *,
        poll_attempt: int = 1,
        turn_context: dict[str, Any] | None = None,
    ) -> TraceFetchResult:
        if self.config.allow_live_calls and LIVE_TRACE_LOCKED_P42:
            return TraceFetchResult(
                outcome="error",
                provenance="mock_langfuse_connector",
                error_code="LIVE_TRACE_LOCKED_P42",
                error_message=(
                    "Live Langfuse/cloud trace calls are locked in Phase 4.2 ($0 policy)."
                ),
            )

        ctx = turn_context or {}
        behavior = self.config.mock_behavior or {}

        # Optional local-only mock HTTP transport (never live cloud)
        if self.config.use_http_mock and self.config.base_url:
            try:
                validate_destination_url(self.config.base_url, policy=self.policy)
            except NetworkPolicyError as exc:
                return TraceFetchResult(
                    outcome="error",
                    provenance="mock_http_connector",
                    error_code="NETWORK_POLICY_BLOCKED",
                    error_message=str(exc),
                )
            params: dict[str, Any] = {
                "sessionId": query.session_id,
                "turnIndex": query.turn_index,
                "attemptNo": query.attempt_no,
            }
            if query.trace_ref_id:
                params["traceId"] = query.trace_ref_id
            if query.request_correlation_id:
                params["correlationId"] = query.request_correlation_id
            url = self.config.base_url.rstrip("/") + "/api/public/traces"
            try:
                if self.http_client is not None:
                    resp = self.http_client.get(
                        url,
                        params=params,
                        headers=self.config.static_headers,
                        timeout=self.config.timeout_sec,
                    )
                else:
                    with httpx.Client(trust_env=False, follow_redirects=False) as client:
                        resp = client.get(
                            url,
                            params=params,
                            headers=self.config.static_headers,
                            timeout=self.config.timeout_sec,
                        )
            except httpx.TimeoutException:
                return TraceFetchResult(
                    outcome="error",
                    provenance="mock_http_connector",
                    error_code="TRACE_CONNECTOR_TIMEOUT",
                    error_message="Mock trace HTTP endpoint timed out.",
                )
            except httpx.HTTPError as exc:
                return TraceFetchResult(
                    outcome="error",
                    provenance="mock_http_connector",
                    error_code="TRACE_CONNECTOR_HTTP_ERROR",
                    error_message=f"Mock trace HTTP request failed: {type(exc).__name__}",
                )

            if resp.status_code == 202 or resp.status_code == 404:
                return TraceFetchResult(
                    outcome="pending_retry",
                    provenance="mock_http_connector",
                    error_code="TRACE_NOT_READY_YET",
                    error_message=f"Trace not yet indexed (HTTP {resp.status_code}).",
                )
            if resp.status_code >= 400:
                return TraceFetchResult(
                    outcome="error",
                    provenance="mock_http_connector",
                    error_code=f"TRACE_HTTP_{resp.status_code}",
                    error_message=f"Trace connector returned HTTP {resp.status_code}.",
                )
            raw_http = resp.content
            try:
                decoded = json.loads(raw_http.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return TraceFetchResult(
                    outcome="found",
                    provenance="mock_http_connector",
                    matched_trace_id=query.trace_ref_id,
                    raw_trace_bytes=raw_http,
                    correlation_proof={
                        "matched_by": "raw_http_malformed_fallback",
                        "user_id_inference_used": False,
                    },
                )
            candidates = (
                decoded.get("data", [])
                if isinstance(decoded, dict) and isinstance(decoded.get("data"), list)
                else decoded
                if isinstance(decoded, list)
                else [decoded]
                if isinstance(decoded, dict)
                else []
            )
            corr = correlate_trace_candidates(
                query, candidates, strategy=self.config.correlation_strategy
            )
            if corr.status == "matched" and corr.matched_trace is not None:
                return TraceFetchResult(
                    outcome="found",
                    provenance="mock_http_connector",
                    matched_trace_id=corr.matched_trace_id,
                    raw_trace_bytes=json.dumps(corr.matched_trace, ensure_ascii=False).encode(
                        "utf-8"
                    ),
                    correlation_proof=corr.correlation_proof,
                )
            if corr.status == "ambiguous":
                return TraceFetchResult(
                    outcome="ambiguous",
                    provenance="mock_http_connector",
                    correlation_proof=corr.correlation_proof,
                    error_code=corr.error_code,
                    error_message=corr.error_message,
                )
            return TraceFetchResult(
                outcome="pending_retry",
                provenance="mock_http_connector",
                correlation_proof=corr.correlation_proof,
                error_code=corr.error_code,
                error_message=corr.error_message,
            )

        # Deterministic synthetic mock behavior
        forced_error = behavior.get("force_error_code")
        if forced_error:
            return TraceFetchResult(
                outcome="error",
                provenance="mock_langfuse_connector",
                error_code=str(forced_error),
                error_message=str(
                    behavior.get("force_error_message") or "Simulated connector error"
                ),
            )

        # Missing cases simulation
        missing_keys = set(behavior.get("missing_case_keys") or [])
        missing_every_n = int(behavior.get("missing_every_n") or 0)
        case_seq_num = int(ctx.get("case_ordinal") or 0)
        is_forced_missing = query.external_case_key in missing_keys or (
            missing_every_n > 0 and case_seq_num > 0 and case_seq_num % missing_every_n == 0
        )
        if is_forced_missing:
            # Even if a decoy exists with same user_id but different session_id, prove rejection!
            decoy = {
                "id": f"lf-decoy-{query.turn_index}",
                "sessionId": f"other-session-{query.session_id}",
                "userId": query.user_id_for_audit_only or "syn-shared-user",
                "metadata": {"turn_index": query.turn_index, "attempt_no": query.attempt_no},
            }
            corr = correlate_trace_candidates(
                query, [decoy], strategy=self.config.correlation_strategy
            )
            return TraceFetchResult(
                outcome="pending_retry",
                provenance="mock_langfuse_connector",
                correlation_proof=corr.correlation_proof,
                error_code="TRACE_NOT_FOUND",
                error_message=(
                    "Trace not available for this session/turn (cross-session decoy rejected)."
                ),
            )

        # Delayed trace simulation (returns pending_retry until poll_attempt >= delay_until_attempt)
        delay_until = int(behavior.get("delay_until_attempt") or 1)
        if poll_attempt < delay_until:
            return TraceFetchResult(
                outcome="pending_retry",
                provenance="mock_langfuse_connector",
                correlation_proof={
                    "matched_by": None,
                    "poll_attempt": poll_attempt,
                    "delay_until_attempt": delay_until,
                    "user_id_inference_used": False,
                },
                error_code="TRACE_DELAYED_NOT_READY",
                error_message=(
                    f"Trace delayed in mock Langfuse (poll {poll_attempt}/{delay_until})."
                ),
            )

        # Malformed raw JSON preservation simulation
        malformed_keys = set(behavior.get("malformed_case_keys") or [])
        if behavior.get("force_malformed_json") or query.external_case_key in malformed_keys:
            # Control character inside JSON string (mirrors mentor output issue from P4.0 contract)
            malformed_raw = (
                f'{{"id": "lf-malformed-{query.turn_index}", "sessionId": "{query.session_id}", '
                f'"output": {{"card_render_object": "bad\x07control_char", "broken": '
            ).encode()
            return TraceFetchResult(
                outcome="found",
                provenance="mock_langfuse_connector",
                matched_trace_id=f"lf-malformed-{query.turn_index}",
                raw_trace_bytes=malformed_raw,
                correlation_proof={
                    "matched_by": "session_id_and_turn_index",
                    "matched_session_id": query.session_id,
                    "matched_turn_index": query.turn_index,
                    "user_id_inference_used": False,
                    "malformed_raw_preserved": True,
                },
            )

        # Build valid correlated candidate + optional cross-session decoy with same user_id
        primary = self._build_synthetic_trace_obj(query, ctx)
        syn_candidates: list[dict[str, Any]] = [primary]

        if behavior.get("inject_cross_session_decoy", True):
            syn_candidates.append(
                {
                    "id": f"lf-decoy-same-user-{query.turn_index}",
                    "sessionId": f"decoy-other-session-{query.session_id}",
                    "userId": primary.get("userId"),
                    "metadata": {
                        "run_id": query.run_id,
                        "turn_index": query.turn_index,
                        "attempt_no": query.attempt_no,
                    },
                    "output": {"response_text": "WRONG_CROSS_SESSION_DECOY"},
                }
            )

        ambiguous_keys = set(behavior.get("ambiguous_case_keys") or [])
        if behavior.get("force_ambiguous") or query.external_case_key in ambiguous_keys:
            dup = json.loads(json.dumps(primary))
            dup["id"] = f"{primary['id']}-dup2"
            syn_candidates.append(dup)

        corr = correlate_trace_candidates(
            query, syn_candidates, strategy=self.config.correlation_strategy
        )
        if corr.status == "ambiguous":
            return TraceFetchResult(
                outcome="ambiguous",
                provenance="mock_langfuse_connector",
                correlation_proof=corr.correlation_proof,
                error_code=corr.error_code,
                error_message=corr.error_message,
            )
        if corr.status != "matched" or corr.matched_trace is None:
            return TraceFetchResult(
                outcome="pending_retry",
                provenance="mock_langfuse_connector",
                correlation_proof=corr.correlation_proof,
                error_code=corr.error_code,
                error_message=corr.error_message,
            )

        raw_bytes = json.dumps(corr.matched_trace, ensure_ascii=False).encode("utf-8")
        return TraceFetchResult(
            outcome="found",
            provenance="mock_langfuse_connector",
            matched_trace_id=corr.matched_trace_id,
            raw_trace_bytes=raw_bytes,
            correlation_proof=corr.correlation_proof,
        )


class LiveTraceConnector(TraceConnector):
    """Real live Trace Connector supporting Langflow Monitor, Langfuse REST API, & Generic HTTP."""

    def __init__(
        self,
        config: TraceConnectorConfig,
        *,
        policy: NetworkPolicy | None = None,
        http_client: httpx.Client | None = None,
        secret_plaintext: str | None = None,
    ) -> None:
        self.config = config
        self.connector_type = config.connector_type
        self.policy = policy or NetworkPolicy(allow_external_cloud=True)
        self.http_client = http_client
        self.secret_plaintext = (secret_plaintext or "").strip() or None

    def _build_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", **self.config.static_headers}
        if self.secret_plaintext:
            if self.config.connector_type == "langfuse_live":
                import base64

                token = base64.b64encode(self.secret_plaintext.encode("utf-8")).decode("ascii")
                headers["Authorization"] = f"Basic {token}"
            elif self.config.connector_type == "langflow_monitor":
                headers["x-api-key"] = self.secret_plaintext
            else:
                headers["Authorization"] = (
                    self.secret_plaintext
                    if self.secret_plaintext.lower().startswith("bearer ")
                    else f"Bearer {self.secret_plaintext}"
                )
        return headers

    def _http_get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
        validate_destination_url(url, policy=self.policy)
        headers = self._build_headers()
        if self.http_client is not None:
            return self.http_client.get(
                url,
                params=params,
                headers=headers,
                timeout=self.config.timeout_sec,
                follow_redirects=False,
            )
        with httpx.Client(
            timeout=self.config.timeout_sec,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            return client.get(url, params=params, headers=headers)

    def health_check(self) -> dict[str, Any]:
        if not self.config.base_url:
            return {
                "ok": False,
                "connector_type": self.config.connector_type,
                "error_code": "TRACE_BASE_URL_REQUIRED",
                "error_message": "base_url is required for live trace connectors.",
                "live_calls": 0,
            }
        base = self.config.base_url.rstrip("/")
        try:
            if self.config.connector_type == "langflow_monitor":
                params: dict[str, Any] = {"size": 1}
                if self.config.project_key:
                    params["flow_id"] = self.config.project_key
                resp = self._http_get(f"{base}/api/v1/monitor/transactions", params=params)
            elif self.config.connector_type == "langfuse_live":
                resp = self._http_get(f"{base}/api/public/traces", params={"limit": 1})
            else:
                resp = self._http_get(base)
        except NetworkPolicyError as exc:
            return {
                "ok": False,
                "connector_type": self.config.connector_type,
                "error_code": "NETWORK_POLICY_BLOCKED",
                "error_message": str(exc),
                "live_calls": 0,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "connector_type": self.config.connector_type,
                "error_code": "TRACE_CONNECTOR_UNREACHABLE",
                "error_message": str(exc)[:300],
                "live_calls": 1,
            }

        ok = 200 <= resp.status_code < 300
        return {
            "ok": ok,
            "connector_type": self.config.connector_type,
            "http_status": resp.status_code,
            "mode": f"live_{self.config.connector_type}",
            "live_calls": 1,
            **(
                {}
                if ok
                else {
                    "error_code": f"TRACE_HTTP_{resp.status_code}",
                    "error_message": f"Trace endpoint returned HTTP {resp.status_code}.",
                }
            ),
        }

    def _normalize_langflow_transaction(
        self, tx: dict[str, Any], query: TraceCorrelationQuery
    ) -> dict[str, Any]:
        outputs = tx.get("outputs") if isinstance(tx.get("outputs"), dict) else {}
        raw_ag = outputs.get("agent_result")
        agent_res = raw_ag if isinstance(raw_ag, dict) else {}
        msg = agent_res.get("message") if isinstance(agent_res.get("message"), dict) else {}
        trace_obj = msg.get("trace") if isinstance(msg.get("trace"), dict) else {}
        raw_tools = trace_obj.get("tools_called")
        tools_called = raw_tools if isinstance(raw_tools, list) else []
        tool_names: list[str] = []
        observations: list[dict[str, Any]] = []
        for idx, t in enumerate(tools_called):
            if isinstance(t, dict):
                t_name = str(t.get("tool") or t.get("name") or f"tool_{idx + 1}")
                tool_names.append(t_name)
                observations.append(
                    {
                        "id": str(t.get("mock_trace_id") or f"tool-{idx + 1}"),
                        "type": "SPAN",
                        "name": t_name,
                        "status": "ok" if t.get("ok", True) else "error",
                        "metadata": {
                            "path": t.get("path"),
                            "http_status": t.get("status"),
                            "duration_ms": t.get("duration_ms"),
                            "request_args": t.get("request_args"),
                        },
                    }
                )
            elif isinstance(t, str) and t.strip():
                tool_names.append(t.strip())
                observations.append({"id": f"tool-{idx + 1}", "type": "SPAN", "name": t.strip()})

        reply_text = msg.get("reply")
        if not isinstance(reply_text, str):
            chat_msg = outputs.get("message") if isinstance(outputs.get("message"), dict) else {}
            reply_text = str(chat_msg.get("message") or "")

        observations.append(
            {
                "id": f"gen-{tx.get('id', 'tx')}",
                "type": "GENERATION",
                "name": str(trace_obj.get("model") or tx.get("vertex_id") or "langflow-agent"),
                "metadata": {
                    "model": trace_obj.get("model"),
                    "duration_ms": trace_obj.get("duration_ms"),
                    "llm_skipped": trace_obj.get("llm_skipped"),
                },
            }
        )

        return {
            "id": str(tx.get("id") or f"lf-tx-{query.session_id}-{query.turn_index}"),
            "sessionId": query.session_id,
            "timestamp": tx.get("timestamp"),
            "output": {"response_text": reply_text},
            "metadata": {
                "run_id": query.run_id,
                "case_execution_id": query.case_execution_id,
                "turn_execution_id": query.turn_execution_id,
                "turn_index": query.turn_index,
                "flow": str(tx.get("vertex_id") or "langflow"),
                "model": trace_obj.get("model"),
                "duration_ms": trace_obj.get("duration_ms"),
                "guardrail_in": trace_obj.get("guardrail_in"),
                "guardrail_out": trace_obj.get("guardrail_out"),
                "last_turn_tools": tool_names,
                "tools_called": tools_called,
                "trace_source": "langflow_monitor",
            },
            "observations": observations,
            "raw_langflow_transaction": tx,
        }

    def _normalize_langflow_full_trace(
        self, trace_detail: dict[str, Any], query: TraceCorrelationQuery
    ) -> dict[str, Any]:
        spans = trace_detail.get("spans") if isinstance(trace_detail.get("spans"), list) else []
        tool_names: list[str] = []
        tools_called: list[Any] = []
        model_name: str | None = None
        guardrail_in: Any = None
        guardrail_out: Any = None
        observations: list[dict[str, Any]] = []

        for sp in spans:
            if not isinstance(sp, dict):
                continue
            sp_name = str(sp.get("name") or sp.get("id") or "span")
            sp_outs = sp.get("outputs") if isinstance(sp.get("outputs"), dict) else {}
            observations.append(
                {
                    "id": str(sp.get("id") or sp_name),
                    "type": str(sp.get("type") or "SPAN").upper(),
                    "name": sp_name,
                    "status": sp.get("status"),
                    "latency_ms": sp.get("latencyMs"),
                }
            )
            raw_ag = sp_outs.get("agent_result")
            ag = raw_ag if isinstance(raw_ag, dict) else {}
            ag_msg = ag.get("message") if isinstance(ag.get("message"), dict) else {}
            ag_trace = ag_msg.get("trace") if isinstance(ag_msg.get("trace"), dict) else {}
            if ag_trace:
                if ag_trace.get("model"):
                    model_name = str(ag_trace.get("model"))
                if ag_trace.get("guardrail_in") is not None:
                    guardrail_in = ag_trace.get("guardrail_in")
                if ag_trace.get("guardrail_out") is not None:
                    guardrail_out = ag_trace.get("guardrail_out")
                raw_tools = ag_trace.get("tools_called")
                if isinstance(raw_tools, list):
                    for t in raw_tools:
                        tools_called.append(t)
                        if isinstance(t, dict):
                            tn = str(t.get("tool") or t.get("name") or "").strip()
                            if tn:
                                tool_names.append(tn)
                        elif isinstance(t, str) and t.strip():
                            tool_names.append(t.strip())

        out_obj = trace_detail.get("output") if isinstance(trace_detail.get("output"), dict) else {}
        out_msg = out_obj.get("message") if isinstance(out_obj.get("message"), dict) else {}
        out_data = out_msg.get("data") if isinstance(out_msg.get("data"), dict) else {}
        reply_text = out_data.get("text") or out_msg.get("text") or ""

        return {
            "id": str(trace_detail.get("id") or f"lf-trace-{query.session_id}-{query.turn_index}"),
            "name": trace_detail.get("name"),
            "status": trace_detail.get("status"),
            "sessionId": query.session_id,
            "startTime": trace_detail.get("startTime"),
            "endTime": trace_detail.get("endTime"),
            "totalLatencyMs": trace_detail.get("totalLatencyMs"),
            "totalTokens": trace_detail.get("totalTokens"),
            "input": trace_detail.get("input"),
            "output": {
                **(out_obj if isinstance(out_obj, dict) else {}),
                "response_text": str(reply_text),
            },
            "spans": spans,
            "metadata": {
                "run_id": query.run_id,
                "case_execution_id": query.case_execution_id,
                "turn_execution_id": query.turn_execution_id,
                "turn_index": query.turn_index,
                "flow": str(trace_detail.get("name") or "langflow"),
                "model": model_name,
                "duration_ms": trace_detail.get("totalLatencyMs"),
                "guardrail_in": guardrail_in,
                "guardrail_out": guardrail_out,
                "last_turn_tools": tool_names,
                "tools_called": tools_called,
                "trace_source": "langflow_monitor_traces",
            },
            "observations": observations,
        }

    def fetch_trace(
        self,
        query: TraceCorrelationQuery,
        *,
        poll_attempt: int = 1,
        turn_context: dict[str, Any] | None = None,
    ) -> TraceFetchResult:
        _ = turn_context
        if not self.config.base_url:
            return TraceFetchResult(
                outcome="error",
                provenance=f"live_{self.config.connector_type}",
                error_code="TRACE_BASE_URL_REQUIRED",
                error_message="base_url is required for live trace collection.",
            )
        base = self.config.base_url.rstrip("/")
        try:
            if self.config.connector_type == "langflow_monitor":
                # 1) Prefer full Langflow Trace Tree API (/api/v1/monitor/traces + /{id})
                matched_traces: list[dict[str, Any]] = []
                traces_api_ok = False
                for page_no in range(1, 11):
                    t_params: dict[str, Any] = {"size": 100, "page": page_no}
                    if self.config.project_key:
                        t_params["flow_id"] = self.config.project_key
                    t_resp = self._http_get(f"{base}/api/v1/monitor/traces", params=t_params)
                    if t_resp.status_code != 200:
                        break
                    traces_api_ok = True
                    t_body = t_resp.json()
                    t_list = (
                        t_body.get("traces")
                        if isinstance(t_body, dict) and isinstance(t_body.get("traces"), list)
                        else (t_body.get("items") if isinstance(t_body, dict) else [])
                    )
                    total_pages = int(t_body.get("pages") or 1) if isinstance(t_body, dict) else 1
                    for tr in t_list or []:
                        if isinstance(tr, dict) and tr.get("sessionId") == query.session_id:
                            matched_traces.append(tr)
                    if matched_traces or page_no >= total_pages or not t_list:
                        break

                if traces_api_ok and matched_traces:
                    matched_traces.sort(key=lambda x: str(x.get("startTime") or ""))
                    t_idx = min(max(0, query.turn_index - 1), len(matched_traces) - 1)
                    chosen_tr = matched_traces[t_idx]
                    tr_id = str(chosen_tr.get("id") or "")
                    detail_obj = chosen_tr
                    if tr_id:
                        det_resp = self._http_get(f"{base}/api/v1/monitor/traces/{tr_id}")
                        if det_resp.status_code == 200:
                            det_json = det_resp.json()
                            if isinstance(det_json, dict):
                                detail_obj = det_json
                    normalized_raw = self._normalize_langflow_full_trace(detail_obj, query)
                    raw_bytes = json.dumps(normalized_raw, ensure_ascii=False).encode("utf-8")
                    return TraceFetchResult(
                        outcome="found",
                        provenance="langflow_monitor_live",
                        matched_trace_id=str(normalized_raw["id"]),
                        raw_trace_bytes=raw_bytes,
                        correlation_proof={
                            "matched_by": "langflow_traces_session_id_and_turn_index",
                            "session_id": query.session_id,
                            "turn_index": query.turn_index,
                            "span_count": len(normalized_raw.get("spans") or []),
                            "user_id_inference_used": False,
                        },
                    )

                # 2) Fallback to /api/v1/monitor/transactions
                matched_agent: list[dict[str, Any]] = []
                matched_any: list[dict[str, Any]] = []
                total_scanned = 0
                for page_no in range(1, 11):
                    params: dict[str, Any] = {"size": 100, "page": page_no}
                    if self.config.project_key:
                        params["flow_id"] = self.config.project_key
                    resp = self._http_get(f"{base}/api/v1/monitor/transactions", params=params)
                    if resp.status_code >= 400:
                        return TraceFetchResult(
                            outcome="error",
                            provenance="langflow_monitor_live",
                            error_code=f"LANGFLOW_MONITOR_HTTP_{resp.status_code}",
                            error_message=f"Langflow monitor returned HTTP {resp.status_code}.",
                        )
                    body = resp.json()
                    if isinstance(body, dict):
                        items = body.get("items") or []
                        total_pages = int(body.get("pages") or 1)
                    elif isinstance(body, list):
                        items = body
                        total_pages = 1
                    else:
                        items = []
                        total_pages = 1
                    total_scanned += len(items)
                    for it in items:
                        if not isinstance(it, dict):
                            continue
                        raw_in = it.get("inputs")
                        in_sid = raw_in.get("session_id") if isinstance(raw_in, dict) else None
                        outs = it.get("outputs") if isinstance(it.get("outputs"), dict) else {}
                        raw_ag = outs.get("agent_result")
                        ag = raw_ag if isinstance(raw_ag, dict) else {}
                        ag_msg = ag.get("message") if isinstance(ag.get("message"), dict) else {}
                        ag_trace = (
                            ag_msg.get("trace") if isinstance(ag_msg.get("trace"), dict) else {}
                        )
                        ag_sid = ag_msg.get("session_id") or ag_trace.get("session_id")
                        if ag_sid == query.session_id:
                            matched_agent.append(it)
                        elif in_sid == query.session_id:
                            matched_any.append(it)
                    if matched_agent or page_no >= total_pages or not items:
                        break

                candidates = matched_agent or matched_any
                if not candidates:
                    return TraceFetchResult(
                        outcome="pending_retry"
                        if poll_attempt < self.config.max_poll_attempts
                        else "missing",
                        provenance="langflow_monitor_live",
                        correlation_proof={
                            "matched_by": None,
                            "session_id": query.session_id,
                            "candidates_scanned": total_scanned,
                        },
                    )
                candidates.sort(key=lambda x: str(x.get("timestamp") or ""))
                idx = min(max(0, query.turn_index - 1), len(candidates) - 1)
                chosen = candidates[idx]
                normalized_raw = self._normalize_langflow_transaction(chosen, query)
                raw_bytes = json.dumps(normalized_raw, ensure_ascii=False).encode("utf-8")
                return TraceFetchResult(
                    outcome="found",
                    provenance="langflow_monitor_live",
                    matched_trace_id=str(normalized_raw["id"]),
                    raw_trace_bytes=raw_bytes,
                    correlation_proof={
                        "matched_by": "langflow_session_id_and_turn_index",
                        "session_id": query.session_id,
                        "turn_index": query.turn_index,
                        "matched_transactions_in_session": len(candidates),
                        "user_id_inference_used": False,
                    },
                )

            if self.config.connector_type == "langfuse_live":
                if query.trace_ref_id:
                    resp = self._http_get(f"{base}/api/public/traces/{query.trace_ref_id}")
                    if resp.status_code == 200:
                        obj = resp.json()
                        raw_bytes = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                        return TraceFetchResult(
                            outcome="found",
                            provenance="langfuse_live",
                            matched_trace_id=str(obj.get("id") or query.trace_ref_id),
                            raw_trace_bytes=raw_bytes,
                            correlation_proof={
                                "matched_by": "explicit_trace_id",
                                "user_id_inference_used": False,
                            },
                        )
                resp = self._http_get(
                    f"{base}/api/public/traces",
                    params={"sessionId": query.session_id, "limit": 20},
                )
                if resp.status_code >= 400:
                    return TraceFetchResult(
                        outcome="error",
                        provenance="langfuse_live",
                        error_code=f"LANGFUSE_HTTP_{resp.status_code}",
                        error_message=f"Langfuse returned HTTP {resp.status_code}.",
                    )
                body = resp.json()
                data_list = body.get("data") if isinstance(body, dict) else []
                if not isinstance(data_list, list) or not data_list:
                    return TraceFetchResult(
                        outcome="pending_retry"
                        if poll_attempt < self.config.max_poll_attempts
                        else "missing",
                        provenance="langfuse_live",
                        correlation_proof={"matched_by": None, "session_id": query.session_id},
                    )
                data_list.sort(key=lambda x: str(x.get("timestamp") or ""))
                idx = min(max(0, query.turn_index - 1), len(data_list) - 1)
                chosen = data_list[idx]
                raw_bytes = json.dumps(chosen, ensure_ascii=False).encode("utf-8")
                fallback_id = f"lf-{query.session_id}-{query.turn_index}"
                return TraceFetchResult(
                    outcome="found",
                    provenance="langfuse_live",
                    matched_trace_id=str(chosen.get("id") or fallback_id),
                    raw_trace_bytes=raw_bytes,
                    correlation_proof={
                        "matched_by": "langfuse_session_id_and_turn_index",
                        "session_id": query.session_id,
                        "user_id_inference_used": False,
                    },
                )

            # generic_json_http
            resp = self._http_get(
                base,
                params={
                    "session_id": query.session_id,
                    "turn_index": query.turn_index,
                    **({"trace_id": query.trace_ref_id} if query.trace_ref_id else {}),
                },
            )
            if resp.status_code == 404:
                return TraceFetchResult(
                    outcome="pending_retry"
                    if poll_attempt < self.config.max_poll_attempts
                    else "missing",
                    provenance="generic_json_http_live",
                )
            if resp.status_code >= 400:
                return TraceFetchResult(
                    outcome="error",
                    provenance="generic_json_http_live",
                    error_code=f"TRACE_HTTP_{resp.status_code}",
                    error_message=f"Generic trace endpoint returned HTTP {resp.status_code}.",
                )
            obj = resp.json()
            raw_bytes = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            default_tid = query.trace_ref_id or f"tr-{query.turn_index}"
            tid = (
                str(obj.get("id") or obj.get("trace_id") or default_tid)
                if isinstance(obj, dict)
                else default_tid
            )
            return TraceFetchResult(
                outcome="found",
                provenance="generic_json_http_live",
                matched_trace_id=tid,
                raw_trace_bytes=raw_bytes,
                correlation_proof={
                    "matched_by": "generic_http_query",
                    "session_id": query.session_id,
                    "user_id_inference_used": False,
                },
            )
        except NetworkPolicyError as exc:
            return TraceFetchResult(
                outcome="error",
                provenance=f"live_{self.config.connector_type}",
                error_code="NETWORK_POLICY_BLOCKED",
                error_message=str(exc),
            )
        except Exception as exc:  # noqa: BLE001
            return TraceFetchResult(
                outcome="error",
                provenance=f"live_{self.config.connector_type}",
                error_code="TRACE_FETCH_ERROR",
                error_message=str(exc)[:300],
            )


def build_trace_connector(
    config: TraceConnectorConfig | None,
    *,
    policy: NetworkPolicy | None = None,
    http_client: httpx.Client | None = None,
    secret_plaintext: str | None = None,
) -> TraceConnector:
    if config is None or config.connector_type == "none":
        return NoTraceConnector()
    if config.connector_type in LIVE_TRACE_CONNECTOR_TYPES:
        return LiveTraceConnector(
            config,
            policy=policy,
            http_client=http_client,
            secret_plaintext=secret_plaintext,
        )
    return MockLangfuseTraceConnector(config, policy=policy, http_client=http_client)


# --- Offline JSON / JSONL Trace Import Parser (R10) ---


class OfflineTraceImportRecord(BaseModel):
    record_index: int
    raw_bytes: bytes
    raw_byte_provenance: Literal[
        "exact_original_bundle",
        "exact_source_slice",
        "exact_source_line",
        "normalized_reconstructed",
    ] = "exact_source_slice"
    parse_status: Literal["ok", "malformed_json"]
    trace_id: str | None = None
    run_id: str | None = None
    case_execution_id: str | None = None
    turn_execution_id: str | None = None
    session_id: str | None = None
    external_case_key: str | None = None
    turn_index: int | None = None
    attempt_no: int | None = None
    request_correlation_id: str | None = None
    invalid_identity_fields: list[str] = Field(default_factory=list)
    conflicting_identity_fields: list[str] = Field(default_factory=list)
    parsed_obj: dict[str, Any] | None = None
    error_message: str | None = None


class OfflineTraceImportParseResult(BaseModel):
    file_sha256: str
    format_detected: Literal["json", "jsonl"]
    records: list[OfflineTraceImportRecord]
    malformed_count: int


def _extract_json_array_element_slices(
    text: str, list_start_idx: int
) -> list[tuple[Any, bytes]] | None:
    """Extract exact verbatim UTF-8 byte slices of each JSON array element (F03, IA420-03)."""
    decoder = json.JSONDecoder()
    n = len(text)
    idx = list_start_idx
    while idx < n and text[idx] in " \t\r\n":
        idx += 1
    if idx >= n or text[idx] != "[":
        return None
    idx += 1
    elements: list[tuple[Any, bytes]] = []
    while idx < n:
        while idx < n and text[idx] in " \t\r\n":
            idx += 1
        if idx < n and text[idx] == "]":
            return elements
        elem_start = idx
        try:
            obj, elem_end = decoder.raw_decode(text, elem_start)
        except json.JSONDecodeError:
            return None
        elements.append((obj, text[elem_start:elem_end].encode("utf-8")))
        idx = elem_end
        while idx < n and text[idx] in " \t\r\n":
            idx += 1
        if idx < n and text[idx] == ",":
            idx += 1
            continue
        if idx < n and text[idx] == "]":
            return elements
        return None
    return None


def _find_top_level_key_array_start(text: str, target_keys: tuple[str, ...]) -> int | None:
    """Locate the '[' index for a top-level object property like 'traces' or 'data'."""
    decoder = json.JSONDecoder()
    n = len(text)
    idx = 0
    while idx < n and text[idx] in " \t\r\n":
        idx += 1
    if idx >= n or text[idx] != "{":
        return None
    idx += 1
    while idx < n:
        while idx < n and text[idx] in " \t\r\n":
            idx += 1
        if idx >= n or text[idx] == "}":
            return None
        try:
            key, after_key = decoder.raw_decode(text, idx)
        except json.JSONDecodeError:
            return None
        idx = after_key
        while idx < n and text[idx] in " \t\r\n":
            idx += 1
        if idx >= n or text[idx] != ":":
            return None
        idx += 1
        while idx < n and text[idx] in " \t\r\n":
            idx += 1
        if isinstance(key, str) and key in target_keys and idx < n and text[idx] == "[":
            return idx
        try:
            _, after_val = decoder.raw_decode(text, idx)
        except json.JSONDecodeError:
            return None
        idx = after_val
        while idx < n and text[idx] in " \t\r\n":
            idx += 1
        if idx < n and text[idx] == ",":
            idx += 1
            continue
        return None
    return None


def parse_offline_trace_import(raw_bytes: bytes) -> OfflineTraceImportParseResult:
    """Parse offline JSON or JSONL trace bundle, preserving exact original raw bytes (F03)."""
    file_hash = sha256_bytes(raw_bytes)
    if len(raw_bytes.strip()) == 0:
        return OfflineTraceImportParseResult(
            file_sha256=file_hash,
            format_detected="json",
            records=[],
            malformed_count=0,
        )

    records: list[OfflineTraceImportRecord] = []
    malformed_count = 0

    def _to_record(
        idx: int,
        obj: Any,
        rec_bytes: bytes,
        provenance: Literal[
            "exact_original_bundle",
            "exact_source_slice",
            "exact_source_line",
            "normalized_reconstructed",
        ],
    ) -> OfflineTraceImportRecord:
        nonlocal malformed_count
        if not isinstance(obj, dict):
            malformed_count += 1
            return OfflineTraceImportRecord(
                record_index=idx,
                raw_bytes=rec_bytes,
                raw_byte_provenance=provenance,
                parse_status="malformed_json",
                error_message="Trace record must be a JSON object.",
            )
        ident, invalid_fields, conflicting_fields = _extract_strict_identity_fields(obj)
        err_msg: str | None = None
        if conflicting_fields:
            err_msg = f"Conflicting identity aliases: {', '.join(conflicting_fields)}"
        elif invalid_fields:
            err_msg = f"Invalid identity fields: {', '.join(invalid_fields)}"

        return OfflineTraceImportRecord(
            record_index=idx,
            raw_bytes=rec_bytes,
            raw_byte_provenance=provenance,
            parse_status="ok",
            trace_id=ident["trace_id"],
            run_id=ident["run_id"],
            case_execution_id=ident["case_execution_id"],
            turn_execution_id=ident["turn_execution_id"],
            session_id=ident["session_id"],
            external_case_key=ident["external_case_key"],
            turn_index=ident["turn_index"],
            attempt_no=ident["attempt_no"],
            request_correlation_id=ident["request_correlation_id"],
            invalid_identity_fields=invalid_fields,
            conflicting_identity_fields=conflicting_fields,
            parsed_obj=obj,
            error_message=err_msg,
        )

    # Try strict UTF-8 JSON first (array, {traces: [...]}, {data: [...]}, or single object)
    try:
        utf8_text = raw_bytes.decode("utf-8")
        top = json.loads(utf8_text)
        if isinstance(top, list):
            sliced = _extract_json_array_element_slices(utf8_text, 0)
            if sliced is not None and len(sliced) == len(top):
                for idx, (item, exact_slice) in enumerate(sliced):
                    records.append(_to_record(idx, item, exact_slice, "exact_source_slice"))
            else:
                for idx, item in enumerate(top):
                    rb = json.dumps(item, ensure_ascii=False).encode("utf-8")
                    records.append(_to_record(idx, item, rb, "normalized_reconstructed"))
            return OfflineTraceImportParseResult(
                file_sha256=file_hash,
                format_detected="json",
                records=records,
                malformed_count=malformed_count,
            )
        if isinstance(top, dict):
            nested_list = (
                top.get("traces") if isinstance(top.get("traces"), list) else top.get("data")
            )
            if isinstance(nested_list, list):
                arr_idx = _find_top_level_key_array_start(utf8_text, ("traces", "data"))
                sliced = (
                    _extract_json_array_element_slices(utf8_text, arr_idx)
                    if arr_idx is not None
                    else None
                )
                if sliced is not None and len(sliced) == len(nested_list):
                    for idx, (item, exact_slice) in enumerate(sliced):
                        records.append(_to_record(idx, item, exact_slice, "exact_source_slice"))
                else:
                    for idx, item in enumerate(nested_list):
                        rb = json.dumps(item, ensure_ascii=False).encode("utf-8")
                        records.append(_to_record(idx, item, rb, "normalized_reconstructed"))
            else:
                records.append(_to_record(0, top, raw_bytes, "exact_original_bundle"))
            return OfflineTraceImportParseResult(
                file_sha256=file_hash,
                format_detected="json",
                records=records,
                malformed_count=malformed_count,
            )
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass

    # Fallback: JSONL line-by-line on exact raw bytes (preserves whitespace, malformed & non-UTF8)
    raw_lines = [ln for ln in raw_bytes.splitlines() if ln.strip()]
    for idx, line_bytes in enumerate(raw_lines):
        try:
            item = json.loads(line_bytes.decode("utf-8"))
            records.append(_to_record(idx, item, line_bytes, "exact_source_line"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            malformed_count += 1
            records.append(
                OfflineTraceImportRecord(
                    record_index=idx,
                    raw_bytes=line_bytes,
                    raw_byte_provenance="exact_source_line",
                    parse_status="malformed_json",
                    error_message=f"Malformed JSONL line {idx + 1}: {exc}",
                )
            )

    return OfflineTraceImportParseResult(
        file_sha256=file_hash,
        format_detected="jsonl",
        records=records,
        malformed_count=malformed_count,
    )
