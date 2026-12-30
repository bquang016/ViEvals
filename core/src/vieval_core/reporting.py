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
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vieval_core.logging import redact_sensitive_data

ReportGrain = Literal["turn", "case"]
VerdictSource = Literal[
    "hybrid_ai",
    "rule_only",
    "llm_judge",
    "qc_final_strict",
    "qc_override_or_ai",
]
TemplateBuilderMode = Literal["default_13", "expanded_13_plus", "custom"]

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
BUILTIN_MENTOR_TEMPLATE_ID = "builtin:mentor_13_columns"
BUILTIN_MENTOR_TEMPLATE_NAME = "Preset Mentor (13 cột)"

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

MAX_EXCEL_CELL_CHARS = 32_000
_FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")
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


def build_mentor_13_columns_preset() -> ReportTemplateConfig:
    """Built-in Mentor 13-column preset (purely declarative config, never hardcoded in core)."""
    columns = [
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
            width_hint=20,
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
        name=BUILTIN_MENTOR_TEMPLATE_NAME,
        description="13 cột chuẩn Mentor (user_id .. eval_final_reason) ở mức Turn.",
        builder_mode="default_13",
        row_granularity="turn",
        verdict_source="qc_override_or_ai",
        columns=columns,
        filters=ReportFilterSpec(),
    )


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


def format_cell_value(val: Any, formatter: str = "auto") -> tuple[str, bool]:
    """Redact secrets, stringify Unicode/JSON safely, neutralize formulas, and bound length."""
    if val is None:
        return "", False
    safe_val = redact_sensitive_data(val)
    if isinstance(safe_val, (dict, list)):
        text = json.dumps(safe_val, ensure_ascii=False, sort_keys=True)
    elif isinstance(safe_val, bool):
        text = "true" if safe_val else "false"
    else:
        text = str(safe_val)

    del formatter
    truncated = False
    if len(text) > MAX_EXCEL_CELL_CHARS:
        text = text[:MAX_EXCEL_CELL_CHARS] + "... [TRUNCATED]"
        truncated = True
    text = sanitize_excel_formula(text)
    return text, truncated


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
    rows_out: list[list[str]] = []

    for doc in target_docs:
        row_cells: list[str] = []
        for col in enabled_cols:
            if not _SAFE_PATH_RE.match(col.field_path.lstrip("$.")):
                invalid_paths.add(col.field_path)
            raw_val, found = resolve_field_value(doc, col.field_path)
            if not found or raw_val is None or raw_val == "":
                missing_counts[col.key] += 1
                cell_str, trunc = format_cell_value(col.fallback, col.formatter)
            else:
                cell_str, trunc = format_cell_value(raw_val, col.formatter)
            if trunc:
                truncated_cells += 1
            row_cells.append(cell_str)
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
        "rows": rows_out,
        "diagnostics": {
            "missing_fields": missing_fields,
            "truncated_cells": truncated_cells,
            "invalid_paths": sorted(invalid_paths),
        },
    }


def _source_group_for_path(path: str) -> str:
    root = path.split(".", 1)[0].lower()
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
                sample_str, _ = format_cell_value(val)
                entry["sample_value"] = sample_str[:120]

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


def render_xlsx_bytes(
    *,
    headers: list[str],
    rows: list[list[str]],
    sheet_name: str = "Report",
    freeze_header: bool = True,
    auto_filter: bool = True,
    wrap_text: bool = True,
) -> bytes:
    """Stream .xlsx workbook bytes using openpyxl write_only=True for 100..1,000+ row scale."""
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title=sheet_name[:31] or "Report")
    if freeze_header:
        ws.freeze_panes = "A2"

    header_font = Font(bold=True, color="111113")
    header_fill = PatternFill(start_color="EFEFF1", end_color="EFEFF1", fill_type="solid")
    header_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    cell_align = Alignment(horizontal="left", vertical="top", wrap_text=wrap_text)

    header_cells = []
    for h in headers:
        c = WriteOnlyCell(ws, value=sanitize_excel_formula(str(h)))
        c.font = header_font
        c.fill = header_fill
        c.alignment = header_align
        header_cells.append(c)
    ws.append(header_cells)

    for row in rows:
        out_cells = []
        for val in row:
            c = WriteOnlyCell(ws, value=val)
            c.alignment = cell_align
            out_cells.append(c)
        ws.append(out_cells)

    if auto_filter and headers:
        from openpyxl.utils import get_column_letter

        last_col = get_column_letter(len(headers))
        last_row = max(1, len(rows) + 1)
        ws.auto_filter.ref = f"A1:{last_col}{last_row}"

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()
