"""Phase 7 Pure Python Reporting Dashboard, Dynamic Field Discovery & Custom Excel Export Engine.

Strictly independent of FastAPI/Starlette (P1-AC03).
Zero outbound target/Judge calls during reporting, discovery, preview, or export.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vieval_core.logging import redact_sensitive_data

ReportGrain = Literal["turn", "case"]
ReportContext = Literal["ordinary", "independent"]
TemplateReportContext = Literal["ordinary", "independent", "any"]
VerdictSource = Literal[
    "hybrid_ai",
    "rule_only",
    "llm_judge",
    "qc_final_strict",
    "qc_override_or_ai",
]
TemplateBuilderMode = Literal[
    "default_15",
    "expanded_15_plus",
    "default_14",
    "expanded_14_plus",
    "default_13",
    "expanded_13_plus",
    "custom",
]

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
BUILTIN_DEFAULT_15_TEMPLATE_ID = "builtin:default_15_columns"
BUILTIN_DEFAULT_14_TEMPLATE_ID = "builtin:default_14_columns"
BUILTIN_DEFAULT_TEMPLATE_ID = BUILTIN_DEFAULT_15_TEMPLATE_ID
BUILTIN_DEFAULT_TEMPLATE_NAME = "Mặc định"
BUILTIN_MENTOR_TEMPLATE_ID = "builtin:mentor_13_columns"
BUILTIN_MENTOR_TEMPLATE_NAME = "Mặc định"
BUILTIN_TEMPLATE_IDS: frozenset[str] = frozenset(
    {
        BUILTIN_DEFAULT_15_TEMPLATE_ID,
        BUILTIN_DEFAULT_14_TEMPLATE_ID,
        BUILTIN_MENTOR_TEMPLATE_ID,
    }
)

ALL_REPORT_STATUSES: tuple[str, ...] = (
    "PASS",
    "FAIL",
    "ERROR",
    "BLOCKED",
    "UNCERTAIN",
    "CANCELLED",
    "PENDING",
    "NOT_EVALUATED",
    "N/A",
)

VALID_TRACE_STATUSES: frozenset[str] = frozenset({"collected", "imported_offline", "partial"})

DEFAULT_15_HEADERS: tuple[str, ...] = (
    "case_key",
    "user_id",
    "section_name",
    "custom_precond",
    "custom_nlp_sample",
    "custom_nlp_expected_dialog",
    "sheet_name",
    "actual_chatbot_response",
    "card_render_object",
    "custom_actual_chatbot_suggestion",
    "actual_tool_calls",
    "trace_id",
    "eval_final_status",
    "eval_pic",
    "eval_final_reason",
)

DEFAULT_14_HEADERS: tuple[str, ...] = (
    "user_id",
    "section_name",
    "custom_precond",
    "custom_nlp_sample",
    "custom_nlp_expected_dialog",
    "sheet_name",
    "actual_chatbot_response",
    "card_render_object",
    "custom_actual_chatbot_suggestion",
    "actual_tool_calls",
    "trace_id",
    "eval_final_status",
    "eval_pic",
    "eval_final_reason",
)

MENTOR_13_HEADERS: tuple[str, ...] = (
    "user_id",
    "section_name",
    "custom_precond",
    "custom_nlp_sample",
    "custom_nlp_expected_dialog",
    "sheet_name",
    "actual_chatbot_response",
    "card_render_object",
    "custom_actual_chatbot_suggestion",
    "trace_id",
    "eval_final_status",
    "eval_pic",
    "eval_final_reason",
)

AI_VERDICT_SOURCE_PREFIXES: tuple[str, ...] = (
    "eval.",
    "evaluation.",
    "judge.",
    "rule.",
    "score.",
)

MAX_EXCEL_CELL_CHARS = 32_767
OVERFLOW_CHUNK_SIZE = 30_000
OVERFLOW_SHEET_NAME = "_Payload_Overflow"
_FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")
_ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _sanitize_xml_control_chars(text: str) -> str:
    """Replace Excel/XML 1.0-illegal control characters with visible \\u00XX escapes."""
    if not text or not _ILLEGAL_XML_RE.search(text):
        return text
    return _ILLEGAL_XML_RE.sub(lambda m: f"\\u{ord(m.group(0)):04x}", text)


def _assign_literal_string(cell: Any, text: str) -> None:
    """Assign a string as strictly literal text (never formula 'f' or error 'e')."""
    clean = _sanitize_xml_control_chars(text)
    cell._value = clean
    cell.data_type = "s"
    cell.number_format = "@"
_SECRET_KEY_TOKENS: tuple[str, ...] = (
    "secret",
    "password",
    "passwd",
    "apikey",
    "api_key",
    "auth_header",
    "authorization",
    "credential",
    "private_key",
    "bearer",
    "token",
    "cookie",
    "session_secret",
)
_BLIND_RESTRICTED_PREFIXES: tuple[str, ...] = (
    "eval.",
    "evaluation.",
    "verdict.",
)
_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9_.\-\[\]\* ]+$")


class ReportColumnSpec(BaseModel):
    """Single configurable column in a Custom Report Template."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=100)
    header: str = Field(min_length=1, max_length=160)
    field_path: str = Field(min_length=1, max_length=240)
    enabled: bool = True
    formatter: Literal["auto", "text", "json", "number", "status", "datetime"] = "auto"
    fallback: str = ""
    width_hint: int | None = Field(default=None, ge=6, le=120)

    @field_validator("field_path")
    @classmethod
    def _validate_path(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned or len(cleaned) > 240:
            raise ValueError("field_path must be 1..240 characters.")
        return cleaned


class ReportFilterSpec(BaseModel):
    """Declarative row filters applied after blind masking."""

    model_config = ConfigDict(extra="forbid")

    statuses: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    search: str = ""
    has_trace: bool | None = None


class ReportTemplateConfig(BaseModel):
    """Declarative, project-reusable custom report template contract."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    name: str = ""
    description: str = ""
    report_context: TemplateReportContext = "any"
    builder_mode: TemplateBuilderMode = "custom"
    row_granularity: ReportGrain = "turn"
    verdict_source: VerdictSource = "qc_override_or_ai"
    columns: list[ReportColumnSpec] = Field(min_length=1, max_length=120)
    filters: ReportFilterSpec = Field(default_factory=ReportFilterSpec)
    freeze_header: bool = True
    auto_filter: bool = True
    wrap_text: bool = True


def compute_template_hash(config: ReportTemplateConfig) -> str:
    payload = json.dumps(config.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_default_15_columns_preset() -> ReportTemplateConfig:
    """Built-in Default 15-column preset (case_key first, then user_id .. eval_final_reason)."""
    columns = [
        ReportColumnSpec(
            key="case_key",
            header="case_key",
            field_path="case.case_key",
            formatter="text",
            width_hint=18,
        ),
        ReportColumnSpec(
            key="user_id",
            header="user_id",
            field_path="case.user_id",
            formatter="text",
            width_hint=18,
        ),
        ReportColumnSpec(
            key="section_name",
            header="section_name",
            field_path="case.section_name",
            formatter="text",
            width_hint=22,
        ),
        ReportColumnSpec(
            key="custom_precond",
            header="custom_precond",
            field_path="case.precond",
            formatter="text",
            width_hint=24,
        ),
        ReportColumnSpec(
            key="custom_nlp_sample",
            header="custom_nlp_sample",
            field_path="turn.input_text",
            formatter="text",
            width_hint=32,
        ),
        ReportColumnSpec(
            key="custom_nlp_expected_dialog",
            header="custom_nlp_expected_dialog",
            field_path="turn.expected_behavior",
            formatter="text",
            width_hint=32,
        ),
        ReportColumnSpec(
            key="sheet_name",
            header="sheet_name",
            field_path="case.sheet_name",
            formatter="text",
            width_hint=18,
        ),
        ReportColumnSpec(
            key="actual_chatbot_response",
            header="actual_chatbot_response",
            field_path="response.full_text",
            formatter="text",
            width_hint=40,
        ),
        ReportColumnSpec(
            key="card_render_object",
            header="card_render_object",
            field_path="response.card_render_object",
            formatter="json",
            width_hint=28,
        ),
        ReportColumnSpec(
            key="custom_actual_chatbot_suggestion",
            header="custom_actual_chatbot_suggestion",
            field_path="response.suggestion",
            formatter="json",
            width_hint=28,
        ),
        ReportColumnSpec(
            key="actual_tool_calls",
            header="actual_tool_calls",
            field_path="trace.actual_tool_calls",
            formatter="json",
            width_hint=28,
        ),
        ReportColumnSpec(
            key="trace_id",
            header="trace_id",
            field_path="trace.trace_id",
            formatter="text",
            width_hint=26,
        ),
        ReportColumnSpec(
            key="eval_final_status",
            header="eval_final_status",
            field_path="verdict.status",
            formatter="status",
            width_hint=16,
        ),
        ReportColumnSpec(
            key="eval_pic",
            header="eval_pic",
            field_path="verdict.pic",
            formatter="text",
            width_hint=22,
        ),
        ReportColumnSpec(
            key="eval_final_reason",
            header="eval_final_reason",
            field_path="verdict.reason",
            formatter="text",
            width_hint=36,
        ),
    ]
    return ReportTemplateConfig(
        name=BUILTIN_DEFAULT_TEMPLATE_NAME,
        description="15 cột mặc định (case_key .. eval_final_reason).",
        builder_mode="default_15",
        row_granularity="turn",
        verdict_source="qc_override_or_ai",
        columns=columns,
        filters=ReportFilterSpec(),
    )


def build_default_14_columns_preset() -> ReportTemplateConfig:
    """Legacy 14-column preset kept for backward compatibility with saved references."""
    base = build_default_15_columns_preset()
    cols_14 = [c for c in base.columns if c.key != "case_key"]
    return ReportTemplateConfig(
        name=BUILTIN_DEFAULT_TEMPLATE_NAME,
        description="14 cột (tương thích ngược).",
        builder_mode="default_14",
        row_granularity="turn",
        verdict_source="qc_override_or_ai",
        columns=cols_14,
        filters=ReportFilterSpec(),
    )


def build_mentor_13_columns_preset() -> ReportTemplateConfig:
    """Legacy 13-column preset kept for backward compatibility with saved references."""
    base = build_default_14_columns_preset()
    cols_13 = [c for c in base.columns if c.key != "actual_tool_calls"]
    return ReportTemplateConfig(
        name=BUILTIN_MENTOR_TEMPLATE_NAME,
        description="13 cột (tương thích ngược).",
        builder_mode="default_13",
        row_granularity="turn",
        verdict_source="qc_override_or_ai",
        columns=cols_13,
        filters=ReportFilterSpec(),
    )


def _extract_langflow_assistant_text(parsed: dict[str, Any]) -> str | None:
    """Extract final assistant message text from a Langflow run JSON envelope.

    Traverses all outputs[*] -> outputs[*], ignores User/Tool/System senders and
    arbitrary artifacts, prefers explicit Chat Output components, and preserves
    exact original text (whitespace/newlines intact).
    """
    outer_outputs = parsed.get("outputs")
    if not isinstance(outer_outputs, list):
        return None

    _EXCLUDED_SENDERS = {"user", "tool", "system"}
    tier1_chat_output: list[str] = []
    tier1_other: list[str] = []
    tier2_outputs_msg: list[str] = []
    tier3_results_text: list[str] = []
    tier4_messages: list[str] = []

    def _extract_msg_text(msg: Any) -> str | None:
        if isinstance(msg, str):
            return msg if msg.strip() else None
        if not isinstance(msg, dict):
            return None
        data = msg.get("data") if isinstance(msg.get("data"), dict) else {}
        sender = str(msg.get("sender") or data.get("sender") or "").strip().lower()
        category = str(msg.get("category") or data.get("category") or "").strip().lower()
        if sender in _EXCLUDED_SENDERS or category == "tool":
            return None
        for key in ("text", "message", "content", "reply"):
            val = msg.get(key)
            if isinstance(val, str) and val.strip():
                return val
        for key in ("text", "reply", "message", "content"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val
        return None

    for outer in outer_outputs:
        if not isinstance(outer, dict):
            continue
        inner_list = outer.get("outputs")
        if not isinstance(inner_list, list):
            continue
        for inner in inner_list:
            if not isinstance(inner, dict):
                continue
            comp_label = str(
                inner.get("component_display_name")
                or inner.get("component_id")
                or ""
            ).lower()
            is_chat_output = "chatoutput" in comp_label or "chat output" in comp_label

            # Tier 1: results.message (authoritative final assistant chat output)
            results = inner.get("results")
            if isinstance(results, dict):
                if "message" in results:
                    txt = _extract_msg_text(results.get("message"))
                    if txt is not None:
                        if is_chat_output:
                            tier1_chat_output.append(txt)
                        else:
                            tier1_other.append(txt)
                        continue
                if "text" in results:
                    txt = _extract_msg_text(results.get("text"))
                    if txt is not None:
                        tier3_results_text.append(txt)

            # Tier 2: outputs.message.message
            sub_out = inner.get("outputs")
            if isinstance(sub_out, dict) and isinstance(sub_out.get("message"), dict):
                txt = _extract_msg_text(sub_out.get("message"))
                if txt is not None:
                    tier2_outputs_msg.append(txt)

            # Tier 4: messages list (assistant messages only; ignore arbitrary artifacts)
            msgs = inner.get("messages")
            if isinstance(msgs, list):
                for m in msgs:
                    txt = _extract_msg_text(m)
                    if txt is not None:
                        tier4_messages.append(txt)

    for bucket in (
        tier1_chat_output,
        tier1_other,
        tier2_outputs_msg,
        tier3_results_text,
        tier4_messages,
    ):
        if bucket:
            return bucket[-1]
    return None


def _looks_like_json_envelope(text: str) -> bool:
    stripped = text.strip()
    if not stripped or not (stripped.startswith("{") or stripped.startswith("[")):
        return False
    try:
        parsed = json.loads(stripped)
        return isinstance(parsed, (dict, list))
    except Exception:
        return False


def extract_canonical_response_text(
    raw_text: str | None,
    parsed_json: Any,
    *,
    fallback_preview: str | None = None,
) -> tuple[str, str]:
    """Extract clean human-readable assistant text from Langflow, REST JSON, or plain text.

    Preserves exact original whitespace/newlines. Never dumps a raw JSON wrapper into
    actual_chatbot_response, and never substitutes a truncated preview as full text when
    a raw artifact exists but is unextractable.
    Returns (clean_text, extraction_status).
    """
    if isinstance(parsed_json, dict):
        # 1. Langflow multi-output envelope
        if isinstance(parsed_json.get("outputs"), list):
            lf_text = _extract_langflow_assistant_text(parsed_json)
            if lf_text is not None:
                return lf_text, "extracted_langflow"

        # 2. Standard REST JSON envelope
        for key in (
            "actual_chatbot_response",
            "response_text",
            "answer",
            "reply",
            "message",
            "text",
            "content",
            "output",
        ):
            val = parsed_json.get(key)
            if isinstance(val, str) and val.strip():
                return val, "extracted_rest_json"
            if isinstance(val, dict):
                for sub_k in ("text", "content", "message", "reply"):
                    sub_v = val.get(sub_k)
                    if isinstance(sub_v, str) and sub_v.strip():
                        return sub_v, "extracted_rest_json"
        data = parsed_json.get("data")
        if isinstance(data, dict):
            for key in ("text", "answer", "reply", "message", "content", "response"):
                val = data.get(key)
                if isinstance(val, str) and val.strip():
                    return val, "extracted_rest_json"

        # Raw JSON artifact exists but has no extractable assistant text: do NOT mask with preview
        if raw_text is not None:
            return "", "unextractable_envelope"
        if (
            fallback_preview
            and fallback_preview.strip()
            and not _looks_like_json_envelope(fallback_preview)
        ):
            return fallback_preview, "fallback_preview"
        return "", "unextractable_envelope"

    if raw_text is not None and raw_text.strip():
        if not _looks_like_json_envelope(raw_text):
            return raw_text, "extracted_plain_text"
        return "", "unextractable_envelope"

    if (
        fallback_preview
        and fallback_preview.strip()
        and not _looks_like_json_envelope(fallback_preview)
    ):
        return fallback_preview, "fallback_preview"

    return "", "empty"


def _normalize_tool_name_list(raw_list: Any) -> list[str] | None:
    """Normalize a verified tool-call list into ordered tool names (preserving repetition).

    Returns None if raw_list is not a list or contains malformed entries (so malformed
    non-empty lists never collapse into a false confirmed empty []).
    """
    if not isinstance(raw_list, list):
        return None
    if len(raw_list) == 0:
        return []
    names: list[str] = []
    for item in raw_list:
        extracted: str | None = None
        if isinstance(item, str) and item.strip():
            extracted = item.strip()
        elif isinstance(item, dict):
            for key in ("tool", "tool_name", "name", "function", "action"):
                v = item.get(key)
                if isinstance(v, str) and v.strip():
                    extracted = v.strip()
                    break
                if isinstance(v, dict) and isinstance(v.get("name"), str) and v["name"].strip():
                    extracted = v["name"].strip()
                    break
        if extracted is None:
            return None
        names.append(extracted)
    return names


def extract_verified_tool_calls(
    trace_extracted: dict[str, Any] | None,
    *,
    trace_status: str | None = None,
    parsed_response: Any = None,
) -> tuple[list[str] | None, str]:
    """Extract ordered actual tool calls strictly from persisted verified trace/tool evidence.

    - Requires verified trace status (collected / imported_offline / partial) for trace sources.
    - Uses single authoritative source precedence (never merges summary list + TOOL spans,
      and never duplicates repeated summaries across spans).
    - Preserves exact order and true repetition (dedups spans only by invocation/span id).
    - Malformed or conflicting non-empty tool evidence returns None (never false []).
    - Returns [] ONLY when explicit valid tool evidence confirms 0 calls.
    """
    te = trace_extracted if isinstance(trace_extracted, dict) else {}
    is_verified_trace = str(trace_status or "").lower() in VALID_TRACE_STATUSES

    if is_verified_trace:
        # 1. Explicit direct normalized tool-call lists
        for key in ("actual_tool_calls", "tool_calls", "tools_called"):
            if key in te and isinstance(te[key], list):
                norm = _normalize_tool_name_list(te[key])
                if norm is None:
                    return None, "invalid_tool_evidence"
                return norm, "verified_trace"

        # Non-empty last_turn_tools is authoritative
        if isinstance(te.get("last_turn_tools"), list) and len(te["last_turn_tools"]) > 0:
            norm = _normalize_tool_name_list(te["last_turn_tools"])
            if norm is None:
                return None, "invalid_tool_evidence"
            return norm, "verified_trace"

        # 2. Langflow / Langfuse full_trace: single authoritative tools_called summary
        full_trace = te.get("full_trace")
        if isinstance(full_trace, dict):
            spans = full_trace.get("spans")
            if isinstance(spans, list):
                candidate_lists: list[list[str]] = []
                for sp in spans:
                    if not isinstance(sp, dict):
                        continue
                    outputs = sp.get("outputs")
                    if not isinstance(outputs, dict):
                        continue
                    for out_val in outputs.values():
                        if not isinstance(out_val, dict):
                            continue
                        raw_data = out_val.get("data")
                        data_obj = raw_data if isinstance(raw_data, dict) else out_val
                        if not isinstance(data_obj, dict):
                            continue
                        tr_obj = data_obj.get("trace")
                        raw_candidate: Any = None
                        if isinstance(tr_obj, dict) and isinstance(
                            tr_obj.get("tools_called"), list
                        ):
                            raw_candidate = tr_obj["tools_called"]
                        elif isinstance(data_obj.get("tools_called"), list):
                            raw_candidate = data_obj["tools_called"]
                        elif isinstance(data_obj.get("tool_calls"), list):
                            raw_candidate = data_obj["tool_calls"]
                        if raw_candidate is not None:
                            norm = _normalize_tool_name_list(raw_candidate)
                            if norm is None:
                                return None, "invalid_tool_evidence"
                            candidate_lists.append(norm)
                if candidate_lists:
                    first = candidate_lists[0]
                    if all(c == first for c in candidate_lists[1:]):
                        return first, "verified_trace"
                    return None, "conflicting_tool_evidence"

                # Fallback within spans: explicit TOOL-typed spans (dedup by span id, NOT name)
                span_tools: list[str] = []
                seen_span_ids: set[str] = set()
                for sp in spans:
                    if not isinstance(sp, dict):
                        continue
                    sp_type = str(sp.get("type") or sp.get("kind") or "").strip().lower()
                    if sp_type == "tool" and isinstance(sp.get("name"), str) and sp["name"].strip():
                        sp_id = str(sp.get("id") or "").strip()
                        if sp_id and sp_id in seen_span_ids:
                            continue
                        if sp_id:
                            seen_span_ids.add(sp_id)
                        span_tools.append(sp["name"].strip())
                if span_tools:
                    return span_tools, "verified_trace"

            # Fallback: explicit TOOL-typed observations (dedup by observation id, NOT name)
            observations = full_trace.get("observations")
            if isinstance(observations, list):
                obs_tools: list[str] = []
                seen_obs_ids: set[str] = set()
                for obs in observations:
                    if not isinstance(obs, dict):
                        continue
                    obs_type = str(obs.get("type") or "").strip().lower()
                    if (
                        obs_type == "tool"
                        and isinstance(obs.get("name"), str)
                        and obs["name"].strip()
                    ):
                        obs_id = str(obs.get("id") or "").strip()
                        if obs_id and obs_id in seen_obs_ids:
                            continue
                        if obs_id:
                            seen_obs_ids.add(obs_id)
                        obs_tools.append(obs["name"].strip())
                if obs_tools:
                    return obs_tools, "verified_trace"

        # 3. Explicit turn_facts tool list
        turn_facts = te.get("turn_facts")
        if isinstance(turn_facts, dict):
            for key in ("tools_called", "tool_calls", "actual_tool_calls"):
                if isinstance(turn_facts.get(key), list):
                    norm = _normalize_tool_name_list(turn_facts[key])
                    if norm is None:
                        return None, "invalid_tool_evidence"
                    return norm, "verified_trace"

    # 4. Explicit structured tool_calls in parsed response JSON (not prose)
    if isinstance(parsed_response, dict):
        for key in ("actual_tool_calls", "tool_calls", "tools_called"):
            if isinstance(parsed_response.get(key), list):
                norm = _normalize_tool_name_list(parsed_response[key])
                if norm is None:
                    return None, "invalid_tool_evidence"
                return norm, "verified_response"

    if is_verified_trace:
        return None, "unknown_no_tool_evidence"
    return None, "unknown_missing_trace"


def format_multiturn_text(
    entries: list[tuple[int, str | None]],
    *,
    empty_marker: str = "—",
) -> str:
    """Format ordered per-turn text for Case grain (preserves exact non-empty text)."""
    if not entries:
        return ""
    if len(entries) == 1:
        val = entries[0][1]
        return val if (val is not None and val.strip() != "") else ""
    if all(val is None or val.strip() == "" for _, val in entries):
        return ""
    return "\n".join(
        f"[Turn {t_idx}] {val if (val is not None and val.strip() != '') else empty_marker}"
        for t_idx, val in entries
    )


def format_multiturn_structured(
    entries: list[tuple[int, Any]],
    *,
    preserve_empty_lists: bool = False,
) -> Any:
    """Format ordered per-turn structured values for Case grain as valid JSON array."""
    if not entries:
        return None
    if len(entries) == 1:
        return entries[0][1]
    if preserve_empty_lists:
        if all(val is None for _, val in entries):
            return None
    else:
        if all(val in (None, "", [], {}) for _, val in entries):
            return None
    return [{"turn_index": t_idx, "value": val} for t_idx, val in entries]


def _is_secret_key(key_name: str) -> bool:
    low = key_name.strip().lower()
    if low in {"tokens_total", "total_tokens", "prompt_tokens", "completion_tokens"}:
        return False
    return any(tok in low for tok in _SECRET_KEY_TOKENS)


def is_path_secret_restricted(path: str) -> bool:
    parts = [p.strip("[]'\" ") for p in path.lstrip("$.").split(".") if p]
    return any(_is_secret_key(part) for part in parts)


def is_path_blind_restricted(path: str) -> bool:
    cleaned = path.lstrip("$.").strip().lower()
    return any(cleaned.startswith(pref) for pref in _BLIND_RESTRICTED_PREFIXES)


def normalize_report_status(raw_status: str | None) -> str:
    """Map any persisted status or verdict into the 9 mutually exclusive reporting statuses."""
    if not raw_status:
        return "NOT_EVALUATED"
    s = raw_status.strip().upper()
    if s in {"PASS", "PASSED"}:
        return "PASS"
    if s in {"FAIL", "FAILED"}:
        return "FAIL"
    if s in {"ERROR", "EVALUATION_ERROR", "COMPLETED_WITH_ERRORS"}:
        return "ERROR"
    if s in {"BLOCKED"}:
        return "BLOCKED"
    if s in {"UNCERTAIN", "UNKNOWN"}:
        return "UNCERTAIN"
    if s in {"CANCELLED", "CANCELED"}:
        return "CANCELLED"
    if s in {"PENDING", "QUEUED", "RUNNING", "LEASED", "IN_PROGRESS", "RETRY_WAIT"}:
        return "PENDING"
    if s in {"N/A", "NA", "NOT_APPLICABLE", "EXCLUDED", "SKIPPED"}:
        return "N/A"
    if s in {"NOT_EVALUATED", "COMPLETED", "DRAFT"}:
        return "NOT_EVALUATED"
    return "NOT_EVALUATED"


def resolve_verdict_bundle(
    *,
    verdict_source: str,
    row_granularity: str,
    execution_status: str | None,
    hybrid_verdict: str | None,
    hybrid_reason: str | None,
    hybrid_score: float | None,
    rule_verdict: str | None,
    rule_reason: str | None,
    judge_verdict: str | None,
    judge_reason: str | None,
    judge_score: float | None,
    qc_verdict: str | None,
    qc_reviewer: str | None,
    qc_reason: str | None,
    is_blind_pending: bool = False,
) -> dict[str, Any]:
    """Resolve status, PIC, reason, and provenance from a single winning source."""
    exec_norm = normalize_report_status(execution_status)
    is_exec_problem = exec_norm in {"ERROR", "BLOCKED", "UNCERTAIN", "CANCELLED", "PENDING"}

    def _qc_bundle() -> dict[str, Any]:
        st = normalize_report_status(qc_verdict)
        reviewer = (qc_reviewer or "QC").strip()
        is_turn_case_qc = row_granularity == "turn"
        pic = f"{reviewer} (QC cấp Case)" if is_turn_case_qc else reviewer
        reason_text = (qc_reason or "").strip()
        if is_turn_case_qc and reason_text:
            reason_text = f"[QC cấp Case] {reason_text}"
        return {
            "status": st,
            "pic": pic,
            "reason": reason_text,
            "score": None,
            "source": "qc_final",
            "verdict_grain": "case_level_qc" if is_turn_case_qc else "case",
            "is_blind_masked": False,
        }

    def _blind_bundle() -> dict[str, Any]:
        return {
            "status": "PENDING",
            "pic": "Đang chờ duyệt mù (Blind)",
            "reason": "",
            "score": None,
            "source": "blind_masked",
            "verdict_grain": row_granularity,
            "is_blind_masked": True,
        }

    def _ai_bundle(
        v: str | None,
        reason: str | None,
        score: float | None,
        pic_label: str,
        src_key: str,
    ) -> dict[str, Any]:
        if is_blind_pending:
            return _blind_bundle()
        if v:
            return {
                "status": normalize_report_status(v),
                "pic": pic_label,
                "reason": (reason or "").strip(),
                "score": score,
                "source": src_key,
                "verdict_grain": row_granularity,
                "is_blind_masked": False,
            }
        return {
            "status": exec_norm if is_exec_problem else "NOT_EVALUATED",
            "pic": "",
            "reason": "",
            "score": None,
            "source": "execution_only" if is_exec_problem else "none",
            "verdict_grain": row_granularity,
            "is_blind_masked": False,
        }

    if verdict_source == "qc_final_strict":
        if qc_verdict:
            return _qc_bundle()
        return {
            "status": exec_norm if is_exec_problem else "NOT_EVALUATED",
            "pic": "",
            "reason": "",
            "score": None,
            "source": "none",
            "verdict_grain": row_granularity,
            "is_blind_masked": False,
        }

    if verdict_source == "qc_override_or_ai":
        if qc_verdict:
            return _qc_bundle()
        return _ai_bundle(hybrid_verdict, hybrid_reason, hybrid_score, "Hybrid AI", "hybrid_ai")

    if verdict_source == "rule_only":
        return _ai_bundle(rule_verdict, rule_reason, None, "Rule deterministic", "rule_only")

    if verdict_source == "llm_judge":
        return _ai_bundle(judge_verdict, judge_reason, judge_score, "LLM Judge", "llm_judge")

    return _ai_bundle(hybrid_verdict, hybrid_reason, hybrid_score, "Hybrid AI", "hybrid_ai")


def nearest_rank_percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile over numeric latencies."""
    clean = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    n = len(clean)
    if n == 0:
        return None
    rank = max(1, min(n, math.ceil((pct / 100.0) * n)))
    return round(clean[rank - 1], 2)


def compute_run_report_metrics(
    row_docs: list[dict[str, Any]],
    *,
    is_blind_active: bool = False,
) -> dict[str, Any]:
    """Compute Reporting Dashboard KPIs with exact denominators and honest Unknown cost."""
    status_counts: dict[str, int] = {s: 0 for s in ALL_REPORT_STATUSES}
    cat_map: dict[str, dict[str, int]] = {}
    latencies: list[float] = []

    error_count = 0
    blocked_count = 0
    uncertain_count = 0
    cancelled_count = 0
    retried_turns = 0
    parse_fail_count = 0

    known_cost_turns = 0
    unknown_cost_turns = 0
    total_cost_usd = 0.0

    known_token_turns = 0
    total_tokens = 0

    trace_counts: dict[str, int] = {
        "collected": 0,
        "imported_offline": 0,
        "partial": 0,
        "missing": 0,
        "error": 0,
        "not_configured": 0,
    }

    for doc in row_docs:
        verdict = doc.get("verdict") or {}
        st = normalize_report_status(verdict.get("status"))
        status_counts[st] = status_counts.get(st, 0) + 1

        cat = str((doc.get("case") or {}).get("category") or "general")
        c_entry = cat_map.setdefault(
            cat, {"total": 0, "evaluated": 0, "pass_count": 0, "fail_count": 0}
        )
        c_entry["total"] += 1
        if st in {"PASS", "FAIL", "ERROR"}:
            c_entry["evaluated"] += 1
        if st == "PASS":
            c_entry["pass_count"] += 1
        elif st == "FAIL":
            c_entry["fail_count"] += 1

        turn = doc.get("turn") or {}
        lat = turn.get("latency_ms")
        if lat is not None and isinstance(lat, (int, float)) and math.isfinite(float(lat)):
            latencies.append(float(lat))

        t_status = normalize_report_status(turn.get("status"))
        if t_status == "ERROR" or st == "ERROR":
            error_count += 1
        if t_status == "BLOCKED" or st == "BLOCKED":
            blocked_count += 1
        if t_status == "UNCERTAIN" or st == "UNCERTAIN":
            uncertain_count += 1
        if t_status == "CANCELLED" or st == "CANCELLED":
            cancelled_count += 1
        if int(turn.get("attempt_count") or 0) > 1:
            retried_turns += 1
        if str(turn.get("parse_status") or "").lower() in {"failed", "error", "invalid"}:
            parse_fail_count += 1

        cost_cls = str(turn.get("cost_classification") or "synthetic_zero").lower()
        cost_val = turn.get("cost_usd")
        if cost_cls == "unknown" or (cost_cls != "synthetic_zero" and cost_val is None):
            unknown_cost_turns += 1
        else:
            known_cost_turns += 1
            total_cost_usd += float(cost_val or 0.0)

        tok = turn.get("tokens_total")
        if tok is not None and isinstance(tok, (int, float)):
            known_token_turns += 1
            total_tokens += int(tok)

        tr_st = str((doc.get("trace") or {}).get("status") or "not_configured").lower()
        if tr_st in trace_counts:
            trace_counts[tr_st] += 1
        else:
            trace_counts["not_configured"] += 1

    total_items = len(row_docs)
    evaluated_count = (
        status_counts["PASS"] + status_counts["FAIL"] + status_counts["ERROR"]
    )
    pass_count = status_counts["PASS"]
    fail_count = status_counts["FAIL"]
    pass_rate = (pass_count / evaluated_count) if evaluated_count > 0 else None

    category_breakdown = []
    for cat, stats in sorted(cat_map.items()):
        ev = stats["evaluated"]
        category_breakdown.append(
            {
                "category": cat,
                "total": stats["total"],
                "evaluated": ev,
                "pass_count": stats["pass_count"],
                "fail_count": stats["fail_count"],
                "pass_rate": (stats["pass_count"] / ev) if ev > 0 else None,
            }
        )

    cost_status: Literal["known", "partial", "unknown"]
    if total_items == 0 or known_cost_turns == 0:
        cost_status = "unknown"
    elif unknown_cost_turns > 0:
        cost_status = "partial"
    else:
        cost_status = "known"

    usage_status: Literal["known", "partial", "unknown"]
    if total_items == 0 or known_token_turns == 0:
        usage_status = "unknown"
    elif known_token_turns < total_items:
        usage_status = "partial"
    else:
        usage_status = "known"

    trace_ok = trace_counts["collected"] + trace_counts["imported_offline"]
    trace_cov = (trace_ok / total_items) if total_items > 0 else None

    return {
        "total_items": total_items,
        "evaluated_count": evaluated_count,
        "pass_count": pass_count,
        "fail_count": fail_count,
        "pass_rate": pass_rate,
        "is_blind_active": is_blind_active,
        "status_counts": status_counts,
        "category_breakdown": category_breakdown,
        "latency_ms": {
            "count": len(latencies),
            "p50": nearest_rank_percentile(latencies, 50),
            "p95": nearest_rank_percentile(latencies, 95),
            "p99": nearest_rank_percentile(latencies, 99),
            "max": round(max(latencies), 2) if latencies else None,
        },
        "reliability": {
            "total_turns": total_items,
            "error_count": error_count,
            "blocked_count": blocked_count,
            "uncertain_count": uncertain_count,
            "cancelled_count": cancelled_count,
            "retried_turns": retried_turns,
            "parse_fail_count": parse_fail_count,
        },
        "cost_and_tokens": {
            "cost_usd": {
                "status": cost_status,
                "total": None if cost_status == "unknown" else round(total_cost_usd, 6),
                "known_turns": known_cost_turns,
                "unknown_turns": unknown_cost_turns,
            },
            "tokens": {
                "status": usage_status,
                "total": None if usage_status == "unknown" else total_tokens,
                "known_turns": known_token_turns,
            },
        },
        "trace_coverage": {
            "total": total_items,
            **trace_counts,
            "coverage_rate": trace_cov,
        },
    }


def sanitize_excel_formula(value: str) -> str:
    """Neutralize Excel formula injection (OWASP CSV/Excel formula injection guard)."""
    if not value:
        return value
    if value[0] in _FORMULA_PREFIXES:
        return f"'{value}"
    return value


def format_cell_value(
    val: Any,
    formatter: str = "auto",
) -> tuple[Any, bool]:
    """Redact secrets, preserve native numbers and valid JSON, neutralize formulas.

    Returns (typed_cell_value, is_overflow_needed).
    - Native int/float (excluding bool) are preserved as native Excel numbers when formatter
      allows it (auto/number) so Excel formulas and sorting work natively.
    - dict/list are serialized once as compact valid UTF-8 JSON (never double-encoded,
      never blindly sliced).
    - Strings > 32,767 chars are NOT blindly sliced here; render_xlsx_bytes moves them into
      ordered _Payload_Overflow chunks and writes a valid JSON overflow reference.
    """
    if val is None:
        return "", False

    safe_val = redact_sensitive_data(val)

    # Preserve native numeric values for Excel numeric cells (excluding bool)
    if (
        isinstance(safe_val, (int, float))
        and not isinstance(safe_val, bool)
        and formatter in {"auto", "number"}
        and math.isfinite(float(safe_val))
    ):
        return safe_val, False

    if isinstance(safe_val, (dict, list)):
        text = json.dumps(safe_val, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    elif isinstance(safe_val, bool):
        text = "true" if safe_val else "false"
    else:
        text = str(safe_val)

    text = _sanitize_xml_control_chars(sanitize_excel_formula(text))
    is_overflow = len(text) > MAX_EXCEL_CELL_CHARS
    return text, is_overflow


def resolve_field_value(doc: dict[str, Any], field_path: str) -> tuple[Any, bool]:
    """Safely resolve dotted / bracket path on a row document without eval()."""
    cleaned = field_path.strip()
    if cleaned.startswith("$."):
        cleaned = cleaned[2:]
    elif cleaned.startswith("$"):
        cleaned = cleaned[1:]
    if not cleaned or not _SAFE_PATH_RE.match(cleaned):
        return None, False
    if is_path_secret_restricted(cleaned):
        return None, False

    cur: Any = doc
    for seg in cleaned.split("."):
        if cur is None:
            return None, False
        if isinstance(cur, dict):
            if seg in cur:
                cur = cur[seg]
            else:
                return None, False
        elif isinstance(cur, list):
            if seg.isdigit():
                idx = int(seg)
                if 0 <= idx < len(cur):
                    cur = cur[idx]
                else:
                    return None, False
            else:
                return None, False
        else:
            return None, False
    return cur, True


def resolve_report_table(
    row_docs: list[dict[str, Any]],
    config: ReportTemplateConfig,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Resolve headers, sanitized rows, and missing/truncated diagnostics."""
    enabled_cols = [c for c in config.columns if c.enabled]
    headers = [c.header for c in enabled_cols]
    column_keys = [c.key for c in enabled_cols]

    target_docs = row_docs[:max_rows] if max_rows is not None else row_docs
    missing_counts: dict[str, int] = {c.key: 0 for c in enabled_cols}
    invalid_paths: set[str] = set()
    truncated_cells = 0
    rows_out: list[list[Any]] = []

    for doc in target_docs:
        row_cells: list[Any] = []
        for col in enabled_cols:
            if not _SAFE_PATH_RE.match(col.field_path.lstrip("$.")):
                invalid_paths.add(col.field_path)
            raw_val, found = resolve_field_value(doc, col.field_path)
            if not found or raw_val is None or raw_val == "":
                missing_counts[col.key] += 1
                cell_val, is_ovf = format_cell_value(col.fallback, col.formatter)
            else:
                cell_val, is_ovf = format_cell_value(raw_val, col.formatter)
            if is_ovf:
                truncated_cells += 1
            row_cells.append(cell_val)
        rows_out.append(row_cells)

    missing_fields = [
        {
            "key": col.key,
            "header": col.header,
            "field_path": col.field_path,
            "missing_count": missing_counts[col.key],
        }
        for col in enabled_cols
        if target_docs and missing_counts[col.key] == len(target_docs)
    ]

    return {
        "headers": headers,
        "column_keys": column_keys,
        "column_specs": enabled_cols,
        "rows": rows_out,
        "diagnostics": {
            "missing_fields": missing_fields,
            "truncated_cells": truncated_cells,
            "invalid_paths": sorted(invalid_paths),
        },
    }


def compute_independent_agreement(
    *,
    blind_verdict: str | None,
    ai_verdict: str | None,
) -> dict[str, Any]:
    """Compute independent blind-vs-AI agreement fields for a single case/turn."""
    b_norm = normalize_report_status(blind_verdict) if blind_verdict else None
    a_norm = normalize_report_status(ai_verdict) if ai_verdict else None
    if b_norm not in {"PASS", "FAIL"} or a_norm not in {"PASS", "FAIL"}:
        return {
            "agreement_status": "NOT_COMPARABLE",
            "is_agreed": None,
            "is_false_pass": False,
            "is_false_fail": False,
        }
    if b_norm == a_norm:
        return {
            "agreement_status": "AGREE",
            "is_agreed": True,
            "is_false_pass": False,
            "is_false_fail": False,
        }
    if a_norm == "PASS" and b_norm == "FAIL":
        return {
            "agreement_status": "FALSE_PASS",
            "is_agreed": False,
            "is_false_pass": True,
            "is_false_fail": False,
        }
    return {
        "agreement_status": "FALSE_FAIL",
        "is_agreed": False,
        "is_false_pass": False,
        "is_false_fail": True,
    }


def _source_group_for_path(path: str) -> str:
    root = path.split(".", 1)[0].lower()
    if root == "independent":
        return "independent"
    if root == "trace":
        return "trace"
    if root in {"eval", "evaluation", "verdict", "qc"}:
        return "evaluation"
    if root == "response":
        return "response"
    if root == "case" and ".metadata." in path:
        return "metadata"
    if root == "turn":
        return "conversation"
    return "core"


def _infer_type(val: Any) -> str:
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, (int, float)):
        return "number"
    if isinstance(val, list):
        return "array"
    if isinstance(val, dict):
        return "object"
    return "string"


def discover_report_fields(
    row_docs: list[dict[str, Any]],
    *,
    is_blind_active: bool = False,
    configured_trace_fields: list[str] | None = None,
    max_depth: int = 5,
    max_fields: int = 250,
    max_rows_scan: int = 500,
) -> dict[str, Any]:
    """R11-R12 Deterministic bounded Dynamic Field Discovery (0 LLM calls)."""
    total_rows = len(row_docs)
    scanned_docs = row_docs[:max_rows_scan]
    scanned_rows = len(scanned_docs)
    is_exact = scanned_rows == total_rows

    stats: dict[str, dict[str, Any]] = {}

    def _record(path: str, val: Any, *, configured: bool = False) -> None:
        if len(stats) >= max_fields and path not in stats:
            return
        if is_path_secret_restricted(path):
            return
        if is_blind_active and is_path_blind_restricted(path):
            return
        entry = stats.get(path)
        if entry is None:
            entry = {
                "path": path,
                "label": path.split(".")[-1],
                "source_group": _source_group_for_path(path),
                "data_type": _infer_type(val) if val is not None else "string",
                "non_empty_count": 0,
                "sample_value": None,
                "configured": configured,
            }
            stats[path] = entry
        if val is not None and val != "" and val != {} and val != []:
            entry["non_empty_count"] += 1
            if entry["data_type"] == "string":
                entry["data_type"] = _infer_type(val)
            if entry["sample_value"] is None:
                sample_val, _ = format_cell_value(val)
                entry["sample_value"] = str(sample_val)[:120]

    def _walk(obj: Any, prefix: str, depth: int) -> None:
        if depth > max_depth or not isinstance(obj, dict):
            return
        for k, v in obj.items():
            if not isinstance(k, str) or not k:
                continue
            path = f"{prefix}.{k}" if prefix else k
            if is_path_secret_restricted(path):
                continue
            if is_blind_active and is_path_blind_restricted(path):
                continue
            if isinstance(v, dict) and v and depth < max_depth:
                _walk(v, path, depth + 1)
            else:
                _record(path, v)

    for doc in scanned_docs:
        _walk(doc, "", 1)

    for cfg_path in configured_trace_fields or []:
        if cfg_path not in stats:
            _record(cfg_path, None, configured=True)

    fields_out: list[dict[str, Any]] = []
    denom = max(scanned_rows, 1)
    for entry in stats.values():
        non_empty = entry["non_empty_count"]
        ratio = round(non_empty / denom, 4) if scanned_rows > 0 else 0.0
        fields_out.append(
            {
                "path": entry["path"],
                "label": entry["label"],
                "source_group": entry["source_group"],
                "data_type": entry["data_type"],
                "non_empty_count": non_empty,
                "total_scanned": scanned_rows,
                "coverage_ratio": ratio,
                "sample_value": entry["sample_value"],
                "is_sparse": 0 < ratio < 0.5,
                "is_configured_missing": bool(entry["configured"] and non_empty == 0),
            }
        )

    fields_out.sort(key=lambda f: (f["source_group"], -f["coverage_ratio"], f["path"]))
    return {
        "total_rows": total_rows,
        "scanned_rows": scanned_rows,
        "is_exact": is_exact,
        "field_count": len(fields_out),
        "fields": fields_out,
    }


_STATUS_CELL_STYLES: dict[str, tuple[str, str]] = {
    "PASS": ("DCFCE7", "166534"),
    "FAIL": ("FEE2E2", "991B1B"),
    "ERROR": ("FEE2E2", "991B1B"),
    "BLOCKED": ("FEF3C7", "92400E"),
    "UNCERTAIN": ("FEF3C7", "92400E"),
    "PENDING": ("FEF3C7", "92400E"),
    "CANCELLED": ("F4F4F5", "3F3F46"),
    "NOT_EVALUATED": ("F4F4F5", "3F3F46"),
    "N/A": ("F4F4F5", "3F3F46"),
}

_LONG_COL_HINTS: tuple[str, ...] = (
    "response",
    "sample",
    "expected",
    "reason",
    "card",
    "suggestion",
    "precond",
    "json",
    "payload",
    "notes",
)


def _compute_column_widths(
    headers: list[str],
    rows: list[list[Any]],
    column_specs: list[ReportColumnSpec] | None = None,
) -> list[float]:
    """Compute header-, filter-, and content-aware Excel column widths (never cramped)."""
    sample_rows = rows[:200]
    widths: list[float] = []
    for idx, header in enumerate(headers):
        h_str = str(header or "")
        h_low = h_str.lower()
        spec = column_specs[idx] if column_specs and idx < len(column_specs) else None
        is_long = any(tok in h_low for tok in _LONG_COL_HINTS) or (
            spec is not None and spec.formatter == "json"
        )
        # +6 chars covers bold header font + AutoFilter dropdown arrow comfortably
        min_w = max(len(h_str) + 6, 28 if is_long else 16)
        max_w = 58 if is_long else 36
        if len(h_str) + 6 > max_w:
            max_w = min(len(h_str) + 6, 64)

        observed = min_w
        for row in sample_rows:
            if idx >= len(row):
                continue
            val = row[idx]
            if val is None or val == "":
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                s = f"{val:,.2f}" if isinstance(val, float) else f"{val:,}"
                observed = max(observed, len(s) + 4)
            else:
                s = str(val)
                longest_line = max((len(line) for line in s.splitlines()[:6]), default=0)
                observed = max(observed, min(longest_line + 3, max_w))

        if spec is not None and spec.width_hint is not None:
            observed = max(observed, min(spec.width_hint + 4, max_w))
        widths.append(float(max(min_w, min(observed, max_w))))
    return widths


def _estimate_row_height(row: list[Any], col_widths: list[float]) -> float:
    """Estimate readable top-aligned wrapped row height bounded to [20, 132] pt."""
    max_lines = 1
    for idx, val in enumerate(row):
        if val is None or val == "" or isinstance(val, (int, float)):
            continue
        s = str(val)
        w = max(int(col_widths[idx]) - 2, 12) if idx < len(col_widths) else 24
        lines = 0
        for part in s.splitlines() or [""]:
            lines += max(1, math.ceil(len(part) / w))
        max_lines = max(max_lines, lines)
    return float(max(20, min(max_lines * 15 + 6, 132)))


def _detect_content_type(text: str) -> str:
    stripped = text.strip()
    if (stripped.startswith("{") and stripped.endswith("}")) or (
        stripped.startswith("[") and stripped.endswith("]")
    ):
        try:
            json.loads(stripped)
            return "application/json"
        except Exception:
            return "text/plain"
    return "text/plain"


def _apply_overflow_guard(
    *,
    val: Any,
    row_number: int,
    column_header: str,
    overflow_rows: list[list[Any]],
    overflow_counter: list[int],
) -> Any:
    """Preserve >32,767-char payloads in ordered _Payload_Overflow chunks with a valid JSON ref."""
    if not isinstance(val, str) or len(val) <= MAX_EXCEL_CELL_CHARS:
        return val
    overflow_counter[0] += 1
    ovf_id = f"OVF-{overflow_counter[0]:04d}"
    digest = hashlib.sha256(val.encode("utf-8")).hexdigest()
    ctype = _detect_content_type(val)
    chunks = [
        val[i : i + OVERFLOW_CHUNK_SIZE] for i in range(0, len(val), OVERFLOW_CHUNK_SIZE)
    ]
    for c_idx, chunk in enumerate(chunks, start=1):
        overflow_rows.append(
            [
                ovf_id,
                row_number,
                column_header,
                ctype,
                len(val),
                digest,
                c_idx,
                len(chunks),
                chunk,
            ]
        )
    ref = {
        "_overflow": True,
        "overflow_id": ovf_id,
        "sheet": OVERFLOW_SHEET_NAME,
        "chunks": len(chunks),
        "total_chars": len(val),
        "sha256": digest,
        "content_type": ctype,
    }
    return json.dumps(ref, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def reconstruct_overflow_payload(wb: Workbook, cell_value: str) -> str:
    """Reconstruct and SHA-256-verify an overflowed cell payload from _Payload_Overflow."""
    ref = json.loads(cell_value)
    if not isinstance(ref, dict) or not ref.get("_overflow"):
        raise ValueError("Cell value is not a valid overflow reference.")
    ovf_id = ref["overflow_id"]
    expected_sha = ref["sha256"]
    expected_chunks = int(ref["chunks"])
    ws = wb[ref["sheet"]]
    parts: list[tuple[int, str]] = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row and row[0] == ovf_id:
            parts.append((int(row[6]), str(row[8] or "")))
    parts.sort(key=lambda item: item[0])
    if len(parts) != expected_chunks:
        raise ValueError(
            f"Overflow {ovf_id} expected {expected_chunks} chunks, found {len(parts)}."
        )
    full = "".join(p[1] for p in parts)
    actual_sha = hashlib.sha256(full.encode("utf-8")).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(f"Overflow {ovf_id} checksum mismatch: {actual_sha} != {expected_sha}")
    return full


def render_xlsx_bytes(
    *,
    headers: list[str],
    rows: list[list[Any]],
    sheet_name: str = "Report",
    freeze_header: bool = True,
    auto_filter: bool = True,
    wrap_text: bool = True,
    column_specs: list[ReportColumnSpec] | None = None,
    force_write_only: bool = False,
) -> bytes:
    """Render a professional, Excel-compatible .xlsx workbook with auto-sizing & overflow sheets.

    - Single-line high-contrast headers (wrap_text=False unless header > 64 chars).
    - Font/header/AutoFilter-aware column widths (never cramped 13-char defaults).
    - Native numeric cells for int/float; ALL string cells/headers/overflow chunks forced
      to literal string data_type='s' (never formula 'f' or Excel error 'e' like '#N/A').
    - Excel-illegal XML 1.0 control characters explicitly escaped to \\u00XX.
    - Subtle zebra striping, semantic status pill colors, top-aligned wrapped body,
      bounded row heights, freeze panes, and AutoFilter.
    - >32,767-char payloads stored losslessly in ordered _Payload_Overflow chunks.
    - Uses standard openpyxl Workbook for <=2,000 rows and write_only=True for >2,000 rows.
    """
    safe_headers = [_sanitize_xml_control_chars(sanitize_excel_formula(str(h))) for h in headers]
    overflow_rows: list[list[Any]] = []
    overflow_counter = [0]

    processed_rows: list[list[Any]] = []
    for r_idx, row in enumerate(rows, start=2):
        out_row: list[Any] = []
        for c_idx, val in enumerate(row):
            h_name = safe_headers[c_idx] if c_idx < len(safe_headers) else f"col_{c_idx + 1}"
            if isinstance(val, str):
                val = _sanitize_xml_control_chars(val)
            out_row.append(
                _apply_overflow_guard(
                    val=val,
                    row_number=r_idx,
                    column_header=h_name,
                    overflow_rows=overflow_rows,
                    overflow_counter=overflow_counter,
                )
            )
        processed_rows.append(out_row)

    col_widths = _compute_column_widths(safe_headers, processed_rows, column_specs)
    use_write_only = force_write_only or len(processed_rows) > 2000

    thin_side = Side(style="thin", color="E4E4E7")
    header_bottom = Side(style="medium", color="3F3F46")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    header_border = Border(
        left=thin_side, right=thin_side, top=thin_side, bottom=header_bottom
    )
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="18181B", end_color="18181B", fill_type="solid")
    body_font = Font(name="Calibri", size=10, color="18181B")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

    status_fills = {
        k: PatternFill(start_color=bg, end_color=bg, fill_type="solid")
        for k, (bg, _) in _STATUS_CELL_STYLES.items()
    }
    status_fonts = {
        k: Font(name="Calibri", size=10, bold=True, color=fg)
        for k, (_, fg) in _STATUS_CELL_STYLES.items()
    }

    text_align = Alignment(horizontal="left", vertical="top", wrap_text=wrap_text)
    num_align = Alignment(horizontal="right", vertical="top", wrap_text=False)
    status_align = Alignment(horizontal="center", vertical="top", wrap_text=False)

    wb = Workbook(write_only=use_write_only)
    if use_write_only:
        ws = wb.create_sheet(title=sheet_name[:31] or "Report")
    else:
        ws = wb.active
        ws.title = sheet_name[:31] or "Report"

    if freeze_header:
        ws.freeze_panes = "A2"

    # Set column widths BEFORE appending rows so both standard & write_only modes emit <cols>
    for idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    def _style_data_cell(cell: Any, val: Any, is_even_row: bool, header_low: str) -> None:
        cell.border = cell_border
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            cell.value = val
            cell.font = body_font
            cell.fill = zebra_fill if is_even_row else white_fill
            cell.alignment = num_align
            if isinstance(val, int):
                cell.number_format = "#,##0"
            elif "cost" in header_low or (0 < abs(val) < 1):
                cell.number_format = "0.000000"
            else:
                cell.number_format = "#,##0.00"
            return

        s_val = str(val) if val is not None else ""
        _assign_literal_string(cell, s_val)
        if s_val in status_fills:
            cell.fill = status_fills[s_val]
            cell.font = status_fonts[s_val]
            cell.alignment = status_align
            return

        cell.font = body_font
        cell.fill = zebra_fill if is_even_row else white_fill
        cell.alignment = text_align

    if use_write_only:
        header_cells = []
        for h in safe_headers:
            c = WriteOnlyCell(ws)
            _assign_literal_string(c, h)
            c.font = header_font
            c.fill = header_fill
            c.border = header_border
            c.alignment = Alignment(
                horizontal="left", vertical="center", wrap_text=len(h) > 64
            )
            header_cells.append(c)
        ws.append(header_cells)

        for r_idx, row in enumerate(processed_rows, start=2):
            is_even = r_idx % 2 == 0
            out_cells = []
            for c_idx, val in enumerate(row):
                c = WriteOnlyCell(ws)
                h_low = safe_headers[c_idx].lower() if c_idx < len(safe_headers) else ""
                _style_data_cell(c, val, is_even, h_low)
                out_cells.append(c)
            ws.append(out_cells)
    else:
        ws.row_dimensions[1].height = 28
        for c_idx, h in enumerate(safe_headers, start=1):
            c = ws.cell(row=1, column=c_idx)
            _assign_literal_string(c, h)
            c.font = header_font
            c.fill = header_fill
            c.border = header_border
            c.alignment = Alignment(
                horizontal="left", vertical="center", wrap_text=len(h) > 64
            )

        for r_idx, row in enumerate(processed_rows, start=2):
            is_even = r_idx % 2 == 0
            ws.row_dimensions[r_idx].height = _estimate_row_height(row, col_widths)
            for c_idx, val in enumerate(row, start=1):
                c = ws.cell(row=r_idx, column=c_idx)
                h_low = safe_headers[c_idx - 1].lower() if c_idx - 1 < len(safe_headers) else ""
                _style_data_cell(c, val, is_even, h_low)

    if auto_filter and safe_headers:
        last_col = get_column_letter(len(safe_headers))
        last_row = max(1, len(processed_rows) + 1)
        ws.auto_filter.ref = f"A1:{last_col}{last_row}"

    if overflow_rows:
        ovf_headers = [
            "overflow_id",
            "row_number",
            "column_header",
            "content_type",
            "total_chars",
            "sha256",
            "chunk_index",
            "chunk_count",
            "chunk_text",
        ]
        ws_ovf = wb.create_sheet(title=OVERFLOW_SHEET_NAME)
        ws_ovf.freeze_panes = "A2"
        ovf_widths = [14, 14, 28, 18, 14, 66, 14, 14, 60]
        for idx, w in enumerate(ovf_widths, start=1):
            ws_ovf.column_dimensions[get_column_letter(idx)].width = w
        if use_write_only:
            ovf_h_cells = []
            for oh in ovf_headers:
                oc = WriteOnlyCell(ws_ovf)
                _assign_literal_string(oc, oh)
                oc.font = header_font
                oc.fill = header_fill
                oc.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
                ovf_h_cells.append(oc)
            ws_ovf.append(ovf_h_cells)
            for orow in overflow_rows:
                ovf_r_cells = []
                for oval in orow:
                    oc = WriteOnlyCell(ws_ovf)
                    oc.font = body_font
                    if isinstance(oval, str):
                        _assign_literal_string(oc, oval)
                    else:
                        oc.value = oval
                    ovf_r_cells.append(oc)
                ws_ovf.append(ovf_r_cells)
        else:
            ws_ovf.row_dimensions[1].height = 24
            for c_idx, oh in enumerate(ovf_headers, start=1):
                oc = ws_ovf.cell(row=1, column=c_idx)
                _assign_literal_string(oc, oh)
                oc.font = header_font
                oc.fill = header_fill
                oc.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
            for r_idx, orow in enumerate(overflow_rows, start=2):
                for c_idx, oval in enumerate(orow, start=1):
                    oc = ws_ovf.cell(row=r_idx, column=c_idx)
                    oc.font = body_font
                    if isinstance(oval, str):
                        _assign_literal_string(oc, oval)
                    else:
                        oc.value = oval

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()
