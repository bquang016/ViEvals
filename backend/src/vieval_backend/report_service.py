"""Phase 7 Reporting Dashboard, Dynamic Field Discovery & Reproducible Excel Export service."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.errors import AppError
from vieval_backend.models import (
    ArtifactRef,
    CaseExecution,
    DatasetVersion,
    EvaluationJob,
    EvaluationResult,
    HumanReview,
    Project,
    ReportExport,
    ReportTemplate,
    ReviewQueue,
    ReviewQueueItem,
    Run,
    RunBudgetLedger,
    TestCase,
    TestTurn,
    TraceExtractionProfile,
    TurnExecution,
    TurnTraceEvidence,
    User,
)
from vieval_backend.review_service import (
    evaluate_queue_completion_state,
    get_blind_locked_case_ids_for_user,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.reporting import (
    AI_VERDICT_SOURCE_PREFIXES,
    BUILTIN_MENTOR_TEMPLATE_ID,
    BUILTIN_MENTOR_TEMPLATE_NAME,
    VALID_TRACE_STATUSES,
    XLSX_CONTENT_TYPE,
    ReportFilterSpec,
    ReportTemplateConfig,
    build_mentor_13_columns_preset,
    compute_independent_agreement,
    compute_run_report_metrics,
    compute_template_hash,
    discover_report_fields,
    normalize_report_status,
    render_xlsx_bytes,
    resolve_report_table,
    resolve_verdict_bundle,
)

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_PREVIEW_ROWS = 20


def _json_loads_safe(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _safe_filename(name: str) -> str:
    cleaned = _SAFE_FILENAME_RE.sub("_", name.strip()).strip("._")
    return cleaned[:120] or "vieval_report"


def get_pending_blind_case_ids(
    db: Session,
    *,
    run_id: str,
    user_id: str,
) -> set[str]:
    """Return case_execution_ids with active pending blind reviews scoped to this user."""
    return get_blind_locked_case_ids_for_user(db, run_id=run_id, user_id=user_id)


def assert_artifact_not_blind_blocked(
    db: Session,
    *,
    artifact_id: str,
    user_id: str,
) -> None:
    """Centralized blind & independent-session guard for direct /api/v1/artifacts/{id} downloads."""
    export_row = db.execute(
        select(ReportExport).where(ReportExport.artifact_ref_id == artifact_id)
    ).scalar_one_or_none()
    if export_row is None:
        return
    if export_row.report_context == "independent" and export_row.review_queue_id:
        queue = db.get(ReviewQueue, export_row.review_queue_id)
        if queue is not None:
            state = evaluate_queue_completion_state(db, queue=queue)
            if not state["is_completed_valid"]:
                err_status = (
                    409 if state["reason_code"] == "INDEPENDENT_SESSION_CANCELLED" else 403
                )
                raise AppError(
                    status_code=err_status,
                    code=str(state["reason_code"] or "INDEPENDENT_SESSION_INCOMPLETE"),
                    message=(
                        "Independent review session is not validly completed; "
                        "export download blocked."
                    ),
                )
    if not export_row.blind_mode_applied:
        pending_ids = get_pending_blind_case_ids(
            db, run_id=export_row.run_id, user_id=user_id
        )
        if (
            pending_ids
            and export_row.report_context == "independent"
            and export_row.review_queue_id
        ):
            q_case_ids = set(
                db.execute(
                    select(ReviewQueueItem.case_execution_id).where(
                        ReviewQueueItem.queue_id == export_row.review_queue_id
                    )
                ).scalars().all()
            )
            pending_ids = pending_ids & q_case_ids
        if pending_ids:
            raise AppError(
                status_code=403,
                code="BLIND_REVIEW_PENDING",
                message=(
                    "Cannot download report export containing AI verdicts while "
                    "blind human review items are still pending for this run."
                ),
            )


def _is_ai_sensitive_template(config: ReportTemplateConfig) -> bool:
    """Return True if template requests AI verdicts or AI-derived columns."""
    if config.verdict_source != "qc_final_strict":
        return True
    for col in config.columns:
        if not col.enabled:
            continue
        p = col.field_path.strip()
        if p.startswith(AI_VERDICT_SOURCE_PREFIXES) or p in {
            "verdict.status",
            "verdict.pic",
            "verdict.reason",
            "verdict.score",
            "verdict.source",
        }:
            return True
    return False


def _load_artifact_text(
    db: Session,
    artifact_store: LocalFilesystemArtifactStore,
    artifact_id: str | None,
) -> tuple[str | None, Any]:
    """Read raw response artifact text & parsed JSON if available."""
    if not artifact_id:
        return None, None
    art = db.get(ArtifactRef, artifact_id)
    if art is None:
        return None, None
    try:
        raw_bytes = artifact_store.read_bytes(
            relative_uri=art.artifact_uri,
            expected_sha256=art.sha256,
        )
        text_val = raw_bytes.decode("utf-8", errors="replace")
        parsed: Any = None
        try:
            parsed = json.loads(text_val)
        except Exception:
            parsed = None
        return text_val, parsed
    except Exception:
        return None, None


def _extract_response_text(parsed: Any, fallback_text: str) -> str:
    """Extract clean human-readable chatbot reply from parsed JSON response if structured."""
    if isinstance(parsed, dict):
        for key in (
            "actual_chatbot_response",
            "response_text",
            "answer",
            "message",
            "text",
            "content",
            "output",
            "reply",
        ):
            val = parsed.get(key)
            if isinstance(val, str) and val.strip():
                return val
        data = parsed.get("data")
        if isinstance(data, dict):
            for key in ("text", "answer", "message", "content", "reply", "response"):
                val = data.get(key)
                if isinstance(val, str) and val.strip():
                    return val
    return fallback_text


def _extract_structured_field(parsed: Any, keys: tuple[str, ...]) -> Any:
    if not isinstance(parsed, dict):
        return None
    for k in keys:
        if k in parsed and parsed[k] is not None:
            return parsed[k]
    data = parsed.get("data")
    if isinstance(data, dict):
        for k in keys:
            if k in data and data[k] is not None:
                return data[k]
    return None


def _qc_provenance_label(hr: HumanReview | None) -> str:
    if hr is None:
        return "none"
    if hr.review_kind == "direct_qc":
        return "direct_qc"
    if hr.review_kind == "qc_final":
        return "independent_qc_final"
    if hr.is_original_blind or hr.review_kind == "blind_initial":
        return "independent_blind"
    return "independent_revision"


def _human_review_status_label(hr: HumanReview | None, *, is_blind: bool) -> str:
    if is_blind:
        return "blind_pending"
    if hr is None:
        return "none"
    if hr.review_kind == "direct_qc":
        return "direct_qc"
    if hr.review_kind == "qc_final":
        return "qc_finalized"
    if hr.human_verdict == "EXCLUDED":
        return "excluded"
    return "blind_submitted"


def _build_run_row_context(
    db: Session,
    *,
    run: Run,
    artifact_store: LocalFilesystemArtifactStore,
    verdict_source: str,
    row_granularity: str,
    pending_blind_case_ids: set[str],
    allowed_case_execution_ids: set[str] | None = None,
    evaluation_job_id_override: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """Build normalized row documents, source manifest, and configured trace field paths."""
    case_stmt = (
        select(CaseExecution)
        .where(CaseExecution.run_id == run.id)
        .order_by(CaseExecution.external_case_key.asc(), CaseExecution.repeat_index.asc())
    )
    if allowed_case_execution_ids is not None:
        if not allowed_case_execution_ids:
            return [], {"run_id": run.id, "row_granularity": row_granularity}, []
        case_stmt = case_stmt.where(CaseExecution.id.in_(allowed_case_execution_ids))
    case_execs = db.execute(case_stmt).scalars().all()

    turn_stmt = (
        select(TurnExecution)
        .where(TurnExecution.run_id == run.id)
        .order_by(TurnExecution.case_execution_id.asc(), TurnExecution.turn_index.asc())
    )
    if allowed_case_execution_ids is not None:
        turn_stmt = turn_stmt.where(TurnExecution.case_execution_id.in_(allowed_case_execution_ids))
    turn_execs = db.execute(turn_stmt).scalars().all()

    test_case_ids = {c.test_case_id for c in case_execs}
    test_turn_ids = {t.test_turn_id for t in turn_execs}

    test_cases: dict[str, TestCase] = {}
    if test_case_ids:
        for tc in db.execute(select(TestCase).where(TestCase.id.in_(test_case_ids))).scalars():
            test_cases[tc.id] = tc

    test_turns: dict[str, TestTurn] = {}
    if test_turn_ids:
        for tt in db.execute(select(TestTurn).where(TestTurn.id.in_(test_turn_ids))).scalars():
            test_turns[tt.id] = tt

    # Current trace evidences for this run
    trace_rows = db.execute(
        select(TurnTraceEvidence)
        .where(
            TurnTraceEvidence.run_id == run.id,
            TurnTraceEvidence.is_current.is_(True),
        )
    ).scalars().all()
    trace_by_turn: dict[str, TurnTraceEvidence] = {tr.turn_execution_id: tr for tr in trace_rows}

    # Discover configured trace extraction fields (so missing fields still appear with 0/n coverage)
    configured_trace_fields: list[str] = []
    profile_ids = {tr.extraction_profile_id for tr in trace_rows if tr.extraction_profile_id}
    if profile_ids:
        for prof in db.execute(
            select(TraceExtractionProfile).where(TraceExtractionProfile.id.in_(profile_ids))
        ).scalars():
            cfg = _json_loads_safe(prof.config_json, {})
            if isinstance(cfg, dict):
                for fld in cfg.get("fields", []) or []:
                    if isinstance(fld, dict) and fld.get("key"):
                        configured_trace_fields.append(f"trace.extracted.{fld['key']}")
                for fld in cfg.get("custom_jsonpaths", []) or []:
                    if isinstance(fld, dict) and fld.get("key"):
                        configured_trace_fields.append(f"trace.extracted.{fld['key']}")

    # Current evaluation job & results (or pinned override for independent review sessions)
    if evaluation_job_id_override:
        eval_job = db.get(EvaluationJob, evaluation_job_id_override)
    else:
        eval_job = db.execute(
            select(EvaluationJob)
            .where(EvaluationJob.run_id == run.id, EvaluationJob.is_current.is_(True))
            .order_by(EvaluationJob.evaluation_attempt_no.desc())
        ).scalar_one_or_none()

    eval_results: list[EvaluationResult] = []
    if eval_job is not None:
        eval_results = list(
            db.execute(
                select(EvaluationResult).where(EvaluationResult.evaluation_job_id == eval_job.id)
            ).scalars().all()
        )

    eval_by_turn: dict[str, list[EvaluationResult]] = defaultdict(list)
    eval_by_case: dict[str, list[EvaluationResult]] = defaultdict(list)
    for er in eval_results:
        if er.turn_execution_id:
            eval_by_turn[er.turn_execution_id].append(er)
        elif er.case_execution_id:
            eval_by_case[er.case_execution_id].append(er)

    # Latest HumanReview per case_execution_id
    human_reviews = db.execute(
        select(HumanReview)
        .where(HumanReview.run_id == run.id)
        .order_by(HumanReview.submitted_at.asc(), HumanReview.created_at.asc())
    ).scalars().all()
    latest_human_by_case: dict[str, HumanReview] = {}
    for hr in human_reviews:
        latest_human_by_case[hr.case_execution_id] = hr

    # Budget ledger for cost metadata
    ledger = db.get(RunBudgetLedger, run.id)

    # Group turns by case
    turns_by_case: dict[str, list[TurnExecution]] = defaultdict(list)
    for t in turn_execs:
        turns_by_case[t.case_execution_id].append(t)

    def _summarize_eval_list(items: list[EvaluationResult]) -> dict[str, Any]:
        hybrid_row = next((r for r in items if r.criterion_code == "overall_hybrid"), None)
        if hybrid_row is None:
            hybrid_row = next((r for r in items if r.evaluator_kind == "hybrid"), None)
        rule_rows = [r for r in items if r.evaluator_kind in ("rule", "deterministic")]
        judge_rows = [r for r in items if r.evaluator_kind in ("llm_judge", "judge")]

        rule_verdict = None
        rule_reason = None
        if rule_rows:
            verdicts = [normalize_report_status(r.verdict) for r in rule_rows]
            if "FAIL" in verdicts:
                rule_verdict = "FAIL"
            elif "ERROR" in verdicts:
                rule_verdict = "ERROR"
            elif "UNCERTAIN" in verdicts:
                rule_verdict = "UNCERTAIN"
            elif all(v == "PASS" for v in verdicts):
                rule_verdict = "PASS"
            else:
                rule_verdict = verdicts[0]
            rule_reason = "; ".join(
                f"{r.criterion_code}: {r.reason}" for r in rule_rows if r.reason
            ) or None

        judge_verdict = None
        judge_reason = None
        judge_score = None
        if judge_rows:
            jr = judge_rows[0]
            judge_verdict = normalize_report_status(jr.verdict)
            judge_reason = jr.reason or None
            judge_score = jr.numeric_score

        hybrid_verdict = (
            normalize_report_status(hybrid_row.verdict)
            if hybrid_row is not None
            else (judge_verdict or rule_verdict)
        )
        hybrid_reason = (
            hybrid_row.reason
            if hybrid_row is not None and hybrid_row.reason
            else (judge_reason or rule_reason)
        )
        hybrid_score = (
            hybrid_row.numeric_score
            if hybrid_row is not None and hybrid_row.numeric_score is not None
            else judge_score
        )
        criteria_map = {
            r.criterion_code: {
                "verdict": normalize_report_status(r.verdict),
                "score": r.numeric_score,
                "reason": r.reason,
                "evaluator_kind": r.evaluator_kind,
            }
            for r in items
        }
        return {
            "hybrid_verdict": hybrid_verdict,
            "hybrid_reason": hybrid_reason,
            "hybrid_score": hybrid_score,
            "rule_verdict": rule_verdict,
            "rule_reason": rule_reason,
            "judge_verdict": judge_verdict,
            "judge_reason": judge_reason,
            "judge_score": judge_score,
            "criteria": criteria_map,
        }

    row_docs: list[dict[str, Any]] = []

    for ce in case_execs:
        tc = test_cases.get(ce.test_case_id)
        tc_vars = _json_loads_safe(tc.variables_json if tc else None, {})
        if not isinstance(tc_vars, dict):
            tc_vars = {}
        tc_expected = _json_loads_safe(tc.case_expected_json if tc else None, {})
        if not isinstance(tc_expected, dict):
            tc_expected = {}

        case_category = (
            (tc.business_domain if tc and tc.business_domain else None)
            or str(tc_vars.get("section_name") or tc_vars.get("category") or "general")
        )
        is_blind = ce.id in pending_blind_case_ids
        hr = latest_human_by_case.get(ce.id)
        case_eval_summary = _summarize_eval_list(eval_by_case.get(ce.id, []))

        case_turns = turns_by_case.get(ce.id, [])
        if row_granularity == "case":
            # Build one aggregated case-level row document
            turn_latencies = [t.latency_ms for t in case_turns if t.latency_ms is not None]
            total_latency = sum(turn_latencies) if turn_latencies else None
            first_turn = case_turns[0] if case_turns else None
            last_turn = case_turns[-1] if case_turns else None

            # Use case-level eval if present, else aggregate from turns
            eff_eval = case_eval_summary
            if eff_eval["hybrid_verdict"] is None and case_turns:
                all_turn_evals: list[EvaluationResult] = []
                for t in case_turns:
                    all_turn_evals.extend(eval_by_turn.get(t.id, []))
                eff_eval = _summarize_eval_list(all_turn_evals)

            verdict_bundle = resolve_verdict_bundle(
                verdict_source=verdict_source,
                row_granularity="case",
                execution_status=ce.status,
                hybrid_verdict=eff_eval["hybrid_verdict"],
                hybrid_reason=eff_eval["hybrid_reason"],
                hybrid_score=eff_eval["hybrid_score"],
                rule_verdict=eff_eval["rule_verdict"],
                rule_reason=eff_eval["rule_reason"],
                judge_verdict=eff_eval["judge_verdict"],
                judge_reason=eff_eval["judge_reason"],
                judge_score=eff_eval["judge_score"],
                qc_verdict=hr.human_verdict if hr else None,
                qc_reviewer=hr.reviewer_name if hr else None,
                qc_reason=hr.reason if hr else None,
                is_blind_pending=is_blind,
            )

            # Trace status at case level: take last turn's canonical trace if available
            last_trace = trace_by_turn.get(last_turn.id) if last_turn else None
            canonical_trace_id = (
                last_trace.matched_trace_id
                if last_trace
                and last_trace.is_current
                and last_trace.status in VALID_TRACE_STATUSES
                else None
            )
            trace_extracted = (
                _json_loads_safe(last_trace.normalized_evidence_json, {})
                if last_trace
                else {}
            )

            # Cost & usage aggregation for case
            case_cost: float | None = None
            has_unknown_cost = False
            case_tokens: int | None = None
            for t in case_turns:
                if t.cost_classification == "unknown" or t.cost_usd is None:
                    if t.cost_classification != "synthetic_zero":
                        has_unknown_cost = True
                else:
                    case_cost = (case_cost or 0.0) + float(t.cost_usd)
                usage = _json_loads_safe(t.usage_metadata_json, {})
                if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), (int, float)):
                    case_tokens = (case_tokens or 0) + int(usage["total_tokens"])

            first_tt = test_turns.get(first_turn.test_turn_id) if first_turn else None
            first_input = _json_loads_safe(first_tt.input_payload_json if first_tt else None, {})
            input_text = (
                first_input.get("text", "")
                if isinstance(first_input, dict)
                else str(first_input or "")
            )
            last_resp_text = last_turn.response_preview if last_turn else ""

            doc = {
                "run": {
                    "id": run.id,
                    "name": run.name,
                    "status": run.status,
                    "run_mode": run.run_mode,
                    "snapshot_hash": run.snapshot_hash,
                },
                "case": {
                    "id": ce.id,
                    "external_case_key": ce.external_case_key,
                    "conversation_key": ce.conversation_key,
                    "title": tc.title if tc else ce.external_case_key,
                    "category": case_category,
                    "section_name": str(tc_vars.get("section_name") or case_category),
                    "sheet_name": str(tc_vars.get("sheet_name") or ""),
                    "user_id": str(tc_vars.get("user_id") or ce.external_case_key),
                    "precond": str(tc_vars.get("custom_precond") or tc_vars.get("precond") or ""),
                    "repeat_index": ce.repeat_index,
                    "session_id": ce.session_id,
                    "status": ce.status,
                    "turn_count": len(case_turns),
                    "metadata": tc_vars,
                },
                "turn": {
                    "id": last_turn.id if last_turn else "",
                    "turn_index": len(case_turns),
                    "status": ce.status,
                    "input_text": input_text,
                    "expected_behavior": first_tt.expected_behavior if first_tt else "",
                    "expected_output": _json_loads_safe(
                        first_tt.expected_output_json if first_tt else None, None
                    ),
                    "attempt_count": sum(t.attempt_count for t in case_turns),
                    "latency_ms": total_latency,
                    "http_status": last_turn.http_status if last_turn else None,
                    "parse_status": last_turn.parse_status if last_turn else "not_applicable",
                    "error_code": last_turn.error_code if last_turn else None,
                    "error_message": last_turn.error_message if last_turn else None,
                    "cost_usd": None if has_unknown_cost else case_cost,
                    "cost_classification": "unknown"
                    if has_unknown_cost
                    else (last_turn.cost_classification if last_turn else "synthetic_zero"),
                    "tokens_total": case_tokens,
                    "is_blind_pending": is_blind,
                },
                "response": {
                    "full_text": last_resp_text,
                    "preview": last_resp_text,
                    "is_truncated_preview": False,
                    "card_render_object": None,
                    "suggestion": None,
                    "raw_json": None,
                },
                "trace": {
                    "trace_id": canonical_trace_id,
                    "status": last_trace.status if last_trace else "not_configured",
                    "provenance": last_trace.provenance if last_trace else "none",
                    "extracted": trace_extracted if isinstance(trace_extracted, dict) else {},
                },
                "eval": {}
                if is_blind
                else {
                    "hybrid_verdict": eff_eval["hybrid_verdict"],
                    "hybrid_reason": eff_eval["hybrid_reason"],
                    "hybrid_score": eff_eval["hybrid_score"],
                    "rule_verdict": eff_eval["rule_verdict"],
                    "rule_reason": eff_eval["rule_reason"],
                    "judge_verdict": eff_eval["judge_verdict"],
                    "judge_reason": eff_eval["judge_reason"],
                    "judge_score": eff_eval["judge_score"],
                    "criteria": eff_eval["criteria"],
                },
                "qc": {
                    "verdict": normalize_report_status(hr.human_verdict) if hr else None,
                    "reviewer": hr.reviewer_name if hr else None,
                    "reason": hr.reason if hr else None,
                    "notes": hr.notes if hr else None,
                    "review_kind": hr.review_kind if hr else None,
                    "provenance": _qc_provenance_label(hr),
                    "review_status": _human_review_status_label(hr, is_blind=is_blind),
                },
                "verdict": verdict_bundle,
            }
            row_docs.append(doc)
            continue

        # Turn-level granularity (default, OJT-first)
        for te in case_turns:
            tt = test_turns.get(te.test_turn_id)
            tt_input = _json_loads_safe(tt.input_payload_json if tt else None, {})
            resolved_input = _json_loads_safe(te.resolved_input_json, {})
            req_meta = _json_loads_safe(te.request_metadata_json, {})
            if not isinstance(req_meta, dict):
                req_meta = {}

            input_text = ""
            if isinstance(resolved_input, dict) and resolved_input.get("text"):
                input_text = str(resolved_input["text"])
            elif isinstance(tt_input, dict) and tt_input.get("text"):
                input_text = str(tt_input["text"])
            elif tt_input:
                input_text = str(tt_input)

            raw_text, parsed_resp = _load_artifact_text(
                db, artifact_store, te.raw_response_artifact_id
            )
            if raw_text is not None:
                full_resp_text = _extract_response_text(parsed_resp, raw_text)
                is_truncated_preview = False
            else:
                full_resp_text = te.response_preview or ""
                is_truncated_preview = bool(te.raw_response_artifact_id)
                parsed_resp = _json_loads_safe(te.response_preview, None)

            card_render = _extract_structured_field(
                parsed_resp,
                ("card_render_object", "cards", "card_render", "attachments", "ui_cards"),
            )
            suggestion = _extract_structured_field(
                parsed_resp,
                (
                    "custom_actual_chatbot_suggestion",
                    "suggestions",
                    "suggested_replies",
                    "quick_replies",
                ),
            )

            tr = trace_by_turn.get(te.id)
            canonical_trace_id = (
                tr.matched_trace_id
                if tr and tr.is_current and tr.status in VALID_TRACE_STATUSES
                else None
            )
            trace_extracted = (
                _json_loads_safe(tr.normalized_evidence_json, {}) if tr else {}
            )
            if not isinstance(trace_extracted, dict):
                trace_extracted = {}

            # Fallback card/suggestion from trace extracted if not in raw response
            if card_render is None and "card_render_object" in trace_extracted:
                card_render = trace_extracted.get("card_render_object")
            if suggestion is None and "custom_actual_chatbot_suggestion" in trace_extracted:
                suggestion = trace_extracted.get("custom_actual_chatbot_suggestion")

            turn_eval_summary = _summarize_eval_list(eval_by_turn.get(te.id, []))
            if turn_eval_summary["hybrid_verdict"] is None and case_eval_summary["hybrid_verdict"]:
                turn_eval_summary = case_eval_summary

            verdict_bundle = resolve_verdict_bundle(
                verdict_source=verdict_source,
                row_granularity="turn",
                execution_status=te.status,
                hybrid_verdict=turn_eval_summary["hybrid_verdict"],
                hybrid_reason=turn_eval_summary["hybrid_reason"],
                hybrid_score=turn_eval_summary["hybrid_score"],
                rule_verdict=turn_eval_summary["rule_verdict"],
                rule_reason=turn_eval_summary["rule_reason"],
                judge_verdict=turn_eval_summary["judge_verdict"],
                judge_reason=turn_eval_summary["judge_reason"],
                judge_score=turn_eval_summary["judge_score"],
                qc_verdict=hr.human_verdict if hr else None,
                qc_reviewer=hr.reviewer_name if hr else None,
                qc_reason=hr.reason if hr else None,
                is_blind_pending=is_blind,
            )

            usage_dict = _json_loads_safe(te.usage_metadata_json, {})
            tokens_total = (
                int(usage_dict["total_tokens"])
                if isinstance(usage_dict, dict)
                and isinstance(usage_dict.get("total_tokens"), (int, float))
                else None
            )

            # Merge case metadata + turn request metadata
            merged_meta = dict(tc_vars)
            for k, v in req_meta.items():
                if k not in merged_meta:
                    merged_meta[k] = v

            doc = {
                "run": {
                    "id": run.id,
                    "name": run.name,
                    "status": run.status,
                    "run_mode": run.run_mode,
                    "snapshot_hash": run.snapshot_hash,
                },
                "case": {
                    "id": ce.id,
                    "external_case_key": ce.external_case_key,
                    "conversation_key": ce.conversation_key,
                    "title": tc.title if tc else ce.external_case_key,
                    "category": case_category,
                    "section_name": str(
                        merged_meta.get("section_name") or case_category
                    ),
                    "sheet_name": str(merged_meta.get("sheet_name") or ""),
                    "user_id": str(
                        merged_meta.get("user_id") or ce.external_case_key
                    ),
                    "precond": str(
                        merged_meta.get("custom_precond")
                        or merged_meta.get("precond")
                        or ""
                    ),
                    "repeat_index": ce.repeat_index,
                    "session_id": ce.session_id,
                    "status": ce.status,
                    "metadata": merged_meta,
                },
                "turn": {
                    "id": te.id,
                    "turn_index": te.turn_index,
                    "status": te.status,
                    "input_text": input_text,
                    "expected_behavior": (
                        tt.expected_behavior
                        if tt and tt.expected_behavior
                        else str(merged_meta.get("custom_nlp_expected_dialog") or "")
                    ),
                    "expected_output": _json_loads_safe(
                        tt.expected_output_json if tt else None, None
                    ),
                    "attempt_count": te.attempt_count,
                    "latency_ms": te.latency_ms,
                    "http_status": te.http_status,
                    "parse_status": te.parse_status,
                    "error_code": te.error_code,
                    "error_message": te.error_message,
                    "blocked_reason": te.blocked_reason,
                    "cost_usd": float(te.cost_usd) if te.cost_usd is not None else None,
                    "cost_classification": te.cost_classification,
                    "tokens_total": tokens_total,
                    "is_blind_pending": is_blind,
                },
                "response": {
                    "full_text": full_resp_text,
                    "preview": te.response_preview or "",
                    "is_truncated_preview": is_truncated_preview,
                    "card_render_object": card_render,
                    "suggestion": suggestion,
                    "raw_json": parsed_resp if isinstance(parsed_resp, (dict, list)) else None,
                },
                "trace": {
                    "trace_id": canonical_trace_id,
                    "status": tr.status if tr else te.trace_status,
                    "provenance": tr.provenance if tr else "none",
                    "extracted": trace_extracted,
                },
                "eval": {}
                if is_blind
                else {
                    "hybrid_verdict": turn_eval_summary["hybrid_verdict"],
                    "hybrid_reason": turn_eval_summary["hybrid_reason"],
                    "hybrid_score": turn_eval_summary["hybrid_score"],
                    "rule_verdict": turn_eval_summary["rule_verdict"],
                    "rule_reason": turn_eval_summary["rule_reason"],
                    "judge_verdict": turn_eval_summary["judge_verdict"],
                    "judge_reason": turn_eval_summary["judge_reason"],
                    "judge_score": turn_eval_summary["judge_score"],
                    "criteria": turn_eval_summary["criteria"],
                },
                "qc": {
                    "verdict": normalize_report_status(hr.human_verdict) if hr else None,
                    "reviewer": hr.reviewer_name if hr else None,
                    "reason": hr.reason if hr else None,
                    "notes": hr.notes if hr else None,
                    "review_kind": hr.review_kind if hr else None,
                    "provenance": _qc_provenance_label(hr),
                    "review_status": _human_review_status_label(hr, is_blind=is_blind),
                },
                "verdict": verdict_bundle,
            }
            row_docs.append(doc)

    # Build immutable source manifest (R06)
    manifest = {
        "run_id": run.id,
        "run_snapshot_hash": run.snapshot_hash,
        "evaluation_job_id": eval_job.id if eval_job else None,
        "evaluation_config_hash": eval_job.config_hash if eval_job else None,
        "trace_evidence_ids": sorted(tr.id for tr in trace_rows),
        "human_review_ids": sorted(hr.id for hr in human_reviews),
        "budget_ledger_cost_classification": ledger.cost_classification if ledger else None,
        "row_granularity": row_granularity,
        "verdict_source": verdict_source,
        "blind_case_count": len(pending_blind_case_ids),
    }
    return row_docs, manifest, sorted(set(configured_trace_fields))


def _filter_row_docs(
    rows: list[dict[str, Any]],
    filters: ReportFilterSpec | None,
) -> list[dict[str, Any]]:
    """Filter row documents AFTER blind masking so filters never leak hidden AI verdicts."""
    if filters is None:
        return rows
    allowed_statuses = (
        {normalize_report_status(s) for s in filters.statuses}
        if filters.statuses
        else None
    )
    allowed_categories = set(filters.categories) if filters.categories else None
    q = (filters.search or "").strip().lower()

    out: list[dict[str, Any]] = []
    for doc in rows:
        if allowed_statuses is not None:
            st = normalize_report_status(doc.get("verdict", {}).get("status"))
            if st not in allowed_statuses:
                continue
        if allowed_categories is not None:
            cat = str(doc.get("case", {}).get("category") or "general")
            if cat not in allowed_categories:
                continue
        if filters.has_trace is True and not doc.get("trace", {}).get("trace_id"):
            continue
        if filters.has_trace is False and doc.get("trace", {}).get("trace_id"):
            continue
        if q:
            haystack = " ".join(
                [
                    str(doc.get("case", {}).get("external_case_key") or ""),
                    str(doc.get("case", {}).get("title") or ""),
                    str(doc.get("case", {}).get("category") or ""),
                    str(doc.get("turn", {}).get("input_text") or ""),
                    str(doc.get("response", {}).get("preview") or ""),
                    str(doc.get("trace", {}).get("trace_id") or ""),
                    str(doc.get("verdict", {}).get("reason") or ""),
                ]
            ).lower()
            if q not in haystack:
                continue
        out.append(doc)
    return out


def get_run_report(
    db: Session,
    *,
    run: Run,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    verdict_source: str = "qc_override_or_ai",
    row_granularity: str = "turn",
    filters: ReportFilterSpec | None = None,
) -> dict[str, Any]:
    """Compute full Reporting Dashboard payload for a run (R01-R03, R08)."""
    pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)
    row_docs, manifest, _ = _build_run_row_context(
        db,
        run=run,
        artifact_store=artifact_store,
        verdict_source=verdict_source,
        row_granularity=row_granularity,
        pending_blind_case_ids=pending_blind,
    )
    filtered_docs = _filter_row_docs(row_docs, filters)
    metrics = compute_run_report_metrics(filtered_docs, is_blind_active=bool(pending_blind))

    ds_ver = db.get(DatasetVersion, run.dataset_version_id)
    return {
        "run": {
            "id": run.id,
            "project_id": run.project_id,
            "name": run.name,
            "status": run.status,
            "run_mode": run.run_mode,
            "snapshot_hash": run.snapshot_hash,
            "dataset_version_id": run.dataset_version_id,
            "dataset_version_number": ds_ver.version_number if ds_ver else None,
            "total_cases": run.total_cases,
            "total_turns": run.total_turns,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "created_at": run.created_at.isoformat(),
        },
        "verdict_source": verdict_source,
        "row_granularity": row_granularity,
        "blind_review": {
            "is_active": bool(pending_blind),
            "pending_case_count": len(pending_blind),
        },
        "metrics": metrics,
        "source_manifest": manifest,
    }


def get_run_report_rows(
    db: Session,
    *,
    run: Run,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    verdict_source: str = "qc_override_or_ai",
    row_granularity: str = "turn",
    filters: ReportFilterSpec | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return paginated drill-down rows for the Reporting Dashboard."""
    pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)
    row_docs, _, _ = _build_run_row_context(
        db,
        run=run,
        artifact_store=artifact_store,
        verdict_source=verdict_source,
        row_granularity=row_granularity,
        pending_blind_case_ids=pending_blind,
    )
    filtered = _filter_row_docs(row_docs, filters)
    total = len(filtered)
    page = filtered[offset : offset + limit]

    items: list[dict[str, Any]] = []
    for doc in page:
        is_masked = bool(doc["verdict"]["is_blind_masked"])
        eval_dict = doc.get("eval") or {}
        if is_masked:
            eval_status = "BLIND_LOCKED"
        elif verdict_source == "rule_only":
            eval_status = eval_dict.get("rule_verdict") or "NOT_EVALUATED"
        elif verdict_source == "llm_judge":
            eval_status = eval_dict.get("judge_verdict") or "NOT_EVALUATED"
        else:
            eval_status = eval_dict.get("hybrid_verdict") or "NOT_EVALUATED"
        items.append(
            {
                "case_execution_id": doc["case"]["id"],
                "turn_execution_id": doc["turn"]["id"],
                "external_case_key": doc["case"]["external_case_key"],
                "title": doc["case"]["title"],
                "category": doc["case"]["category"],
                "turn_index": doc["turn"]["turn_index"],
                "input_text": doc["turn"]["input_text"],
                "expected_behavior": doc["turn"]["expected_behavior"],
                "response_preview": (
                    doc["response"]["preview"] or doc["response"]["full_text"][:500]
                ),
                "trace_id": doc["trace"]["trace_id"],
                "trace_status": doc["trace"]["status"],
                "latency_ms": doc["turn"]["latency_ms"],
                "execution_status": doc["turn"]["status"],
                "evaluation_status": eval_status,
                "human_review_status": doc["qc"].get("review_status", "none"),
                "qc_provenance": doc["qc"].get("provenance", "none"),
                "status": doc["verdict"]["status"],
                "pic": doc["verdict"]["pic"],
                "reason": doc["verdict"]["reason"],
                "verdict_source": doc["verdict"]["source"],
                "verdict_grain": doc["verdict"]["verdict_grain"],
                "is_blind_masked": is_masked,
            }
        )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "is_blind_active": bool(pending_blind),
        "items": items,
    }


def get_project_reports_summary(
    db: Session,
    *,
    project: Project,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    limit: int = 20,
) -> dict[str, Any]:
    """List recent runs in project with quick blind-safe report KPIs."""
    runs = db.execute(
        select(Run)
        .where(Run.project_id == project.id)
        .order_by(Run.created_at.desc())
        .limit(limit)
    ).scalars().all()

    items: list[dict[str, Any]] = []
    for run in runs:
        pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)
        row_docs, _, _ = _build_run_row_context(
            db,
            run=run,
            artifact_store=artifact_store,
            verdict_source="qc_override_or_ai",
            row_granularity="turn",
            pending_blind_case_ids=pending_blind,
        )
        metrics = compute_run_report_metrics(row_docs, is_blind_active=bool(pending_blind))
        export_count = db.execute(
            select(func.count(ReportExport.id)).where(ReportExport.run_id == run.id)
        ).scalar_one()
        items.append(
            {
                "run_id": run.id,
                "name": run.name,
                "status": run.status,
                "run_mode": run.run_mode,
                "total_cases": run.total_cases,
                "total_turns": run.total_turns,
                "pass_rate": metrics["pass_rate"],
                "pass_count": metrics["pass_count"],
                "evaluated_count": metrics["evaluated_count"],
                "status_counts": metrics["status_counts"],
                "trace_coverage_rate": metrics["trace_coverage"]["coverage_rate"],
                "p95_latency_ms": metrics["latency_ms"]["p95"],
                "is_blind_active": bool(pending_blind),
                "export_count": int(export_count or 0),
                "created_at": run.created_at.isoformat(),
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            }
        )
    return {"project_id": project.id, "items": items}


def discover_run_report_fields(
    db: Session,
    *,
    run: Run,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    row_granularity: str = "turn",
) -> dict[str, Any]:
    """Run deterministic dynamic field discovery on persisted run data (R11-R12)."""
    pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)
    row_docs, _, configured_trace_fields = _build_run_row_context(
        db,
        run=run,
        artifact_store=artifact_store,
        verdict_source="qc_override_or_ai",
        row_granularity=row_granularity,
        pending_blind_case_ids=pending_blind,
    )
    discovery = discover_report_fields(
        row_docs,
        is_blind_active=bool(pending_blind),
        configured_trace_fields=configured_trace_fields,
    )
    discovery["run_id"] = run.id
    discovery["row_granularity"] = row_granularity
    discovery["is_blind_active"] = bool(pending_blind)
    return discovery


def _resolve_template_config(
    db: Session,
    *,
    project_id: str,
    template_id: str | None,
    template_config: ReportTemplateConfig | None,
) -> tuple[ReportTemplateConfig, str | None, str]:
    """Resolve effective ReportTemplateConfig from payload, saved template, or preset."""
    if template_config is not None:
        persisted_tid = (
            None
            if (not template_id or template_id == BUILTIN_MENTOR_TEMPLATE_ID)
            else template_id
        )
        if persisted_tid is not None:
            tpl_row = db.get(ReportTemplate, persisted_tid)
            if tpl_row is None or tpl_row.project_id != project_id or tpl_row.is_archived:
                persisted_tid = None
        return template_config, persisted_tid, template_config.name or "Custom Report"

    if template_id and template_id != BUILTIN_MENTOR_TEMPLATE_ID:
        row = db.get(ReportTemplate, template_id)
        if row is None or row.project_id != project_id or row.is_archived:
            raise AppError(
                status_code=404,
                code="REPORT_TEMPLATE_NOT_FOUND",
                message="Report template not found.",
            )
        parsed = ReportTemplateConfig.model_validate(_json_loads_safe(row.config_json, {}))
        return parsed, row.id, row.name

    preset = build_mentor_13_columns_preset()
    return preset, None, BUILTIN_MENTOR_TEMPLATE_NAME


def preview_run_report(
    db: Session,
    *,
    run: Run,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    template_id: str | None = None,
    template_config: ReportTemplateConfig | None = None,
    filters: ReportFilterSpec | None = None,
    limit: int = _MAX_PREVIEW_ROWS,
) -> dict[str, Any]:
    """Live preview (<=20 rows) with zero DB mutations and zero target/Judge calls (R04, R13)."""
    eff_limit = max(1, min(limit, _MAX_PREVIEW_ROWS))
    config, resolved_template_id, resolved_name = _resolve_template_config(
        db,
        project_id=run.project_id,
        template_id=template_id,
        template_config=template_config,
    )
    eff_filters = filters or config.filters
    pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)

    row_docs, _, _ = _build_run_row_context(
        db,
        run=run,
        artifact_store=artifact_store,
        verdict_source=config.verdict_source,
        row_granularity=config.row_granularity,
        pending_blind_case_ids=pending_blind,
    )
    filtered = _filter_row_docs(row_docs, eff_filters)
    has_locked_row = any(doc["case"]["id"] in pending_blind for doc in filtered)
    preview_docs = filtered[:eff_limit]
    table = resolve_report_table(preview_docs, config, max_rows=eff_limit)

    return {
        "run_id": run.id,
        "report_context": "ordinary",
        "template_id": resolved_template_id or BUILTIN_MENTOR_TEMPLATE_ID,
        "template_name": resolved_name,
        "template_hash": compute_template_hash(config),
        "builder_mode": config.builder_mode,
        "row_granularity": config.row_granularity,
        "verdict_source": config.verdict_source,
        "total_matching_rows": len(filtered),
        "preview_row_count": len(table["rows"]),
        "is_blind_active": bool(pending_blind),
        "blind_export_blocked": bool(has_locked_row and _is_ai_sensitive_template(config)),
        "headers": table["headers"],
        "column_keys": table["column_keys"],
        "rows": [["" if v is None else str(v) for v in r] for r in table["rows"]],
        "diagnostics": table["diagnostics"],
    }


def export_run_report_xlsx(
    db: Session,
    *,
    run: Run,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    template_id: str | None = None,
    template_config: ReportTemplateConfig | None = None,
    filters: ReportFilterSpec | None = None,
    file_name_prefix: str | None = None,
) -> ReportExport:
    """Generate immutable .xlsx artifact + ReportExport snapshot with scoped blind guard."""
    config, resolved_template_id, resolved_name = _resolve_template_config(
        db,
        project_id=run.project_id,
        template_id=template_id,
        template_config=template_config,
    )
    pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)
    eff_filters = filters or config.filters
    row_docs, manifest, _ = _build_run_row_context(
        db,
        run=run,
        artifact_store=artifact_store,
        verdict_source=config.verdict_source,
        row_granularity=config.row_granularity,
        pending_blind_case_ids=pending_blind,
    )
    filtered = _filter_row_docs(row_docs, eff_filters)
    has_locked_row = any(doc["case"]["id"] in pending_blind for doc in filtered)
    if has_locked_row and _is_ai_sensitive_template(config):
        raise AppError(
            status_code=403,
            code="BLIND_REVIEW_PENDING",
            message=(
                "Cannot export AI verdicts while blind human review items are pending "
                "for this run. Complete blind review, withdraw from the blind session, "
                "or switch to QC-final only."
            ),
        )
    table = resolve_report_table(filtered, config)
    xlsx_bytes = render_xlsx_bytes(
        headers=table["headers"],
        rows=table["rows"],
        sheet_name="Report",
        freeze_header=config.freeze_header,
        auto_filter=config.auto_filter,
        wrap_text=config.wrap_text,
        column_specs=table["column_specs"],
    )

    artifact_id = str(uuid.uuid4())
    meta = artifact_store.write_bytes(
        project_id=run.project_id,
        run_id=run.id,
        artifact_id=artifact_id,
        data=xlsx_bytes,
        content_type=XLSX_CONTENT_TYPE,
    )
    art_row = ArtifactRef(
        id=artifact_id,
        project_id=run.project_id,
        storage_backend="filesystem",
        artifact_uri=meta.relative_uri,
        content_type=meta.content_type,
        byte_size=meta.byte_size,
        sha256=meta.sha256,
        is_raw_sensitive=False,
        created_by=user.id,
    )
    db.add(art_row)
    db.flush()

    frozen_template_json = json.dumps(
        config.model_dump(mode="json"), sort_keys=True, ensure_ascii=False
    )
    template_hash = compute_template_hash(config)
    filters_json = json.dumps(
        eff_filters.model_dump(mode="json") if eff_filters else {},
        sort_keys=True,
        ensure_ascii=False,
    )
    source_manifest_json = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
    source_manifest_hash = hashlib.sha256(source_manifest_json.encode("utf-8")).hexdigest()

    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    prefix = _safe_filename(file_name_prefix or f"{run.name}_{resolved_name}")
    file_name = f"{prefix}_{ts}.xlsx"

    export_row = ReportExport(
        project_id=run.project_id,
        run_id=run.id,
        template_id=resolved_template_id,
        template_name=resolved_name,
        template_hash=template_hash,
        frozen_template_json=frozen_template_json,
        filters_json=filters_json,
        source_manifest_json=source_manifest_json,
        source_manifest_hash=source_manifest_hash,
        format="xlsx",
        row_granularity=config.row_granularity,
        verdict_source=config.verdict_source,
        row_count=len(table["rows"]),
        column_count=len(table["headers"]),
        artifact_ref_id=art_row.id,
        file_name=file_name,
        file_sha256=meta.sha256,
        file_bytes=meta.byte_size,
        blind_mode_applied=bool(pending_blind),
        status="completed",
        created_by=user.id,
    )
    db.add(export_row)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=run.project_id,
        entity_type="report_export",
        entity_id=export_row.id,
        action="report_exported",
        summary={
            "run_id": run.id,
            "template_name": resolved_name,
            "template_hash": template_hash,
            "source_manifest_hash": source_manifest_hash,
            "row_count": export_row.row_count,
            "column_count": export_row.column_count,
            "file_sha256": meta.sha256,
            "blind_mode_applied": export_row.blind_mode_applied,
        },
    )
    db.commit()
    db.refresh(export_row)
    return export_row


# --- Report Template CRUD (R04, R13, R14) ---


def list_project_report_templates(
    db: Session,
    *,
    project_id: str,
) -> list[dict[str, Any]]:
    """Return built-in Mentor 13-col preset plus saved non-archived project templates."""
    saved = db.execute(
        select(ReportTemplate)
        .where(
            ReportTemplate.project_id == project_id,
            ReportTemplate.is_archived.is_(False),
        )
        .order_by(ReportTemplate.is_default.desc(), ReportTemplate.updated_at.desc())
    ).scalars().all()

    has_custom_default = any(t.is_default for t in saved)
    preset = build_mentor_13_columns_preset()
    items: list[dict[str, Any]] = [
        {
            "id": BUILTIN_MENTOR_TEMPLATE_ID,
            "project_id": project_id,
            "name": BUILTIN_MENTOR_TEMPLATE_NAME,
            "description": preset.description,
            "is_builtin": True,
            "is_default": not has_custom_default,
            "is_archived": False,
            "template_version": 1,
            "config": preset.model_dump(mode="json"),
            "config_hash": compute_template_hash(preset),
            "created_at": None,
            "updated_at": None,
        }
    ]
    for row in saved:
        items.append(serialize_report_template(row))
    return items


def serialize_report_template(row: ReportTemplate) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "name": row.name,
        "description": row.description,
        "is_builtin": row.is_builtin,
        "is_default": row.is_default,
        "is_archived": row.is_archived,
        "template_version": row.template_version,
        "config": _json_loads_safe(row.config_json, {}),
        "config_hash": row.config_hash,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def serialize_report_export(row: ReportExport) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "run_id": row.run_id,
        "report_context": row.report_context,
        "review_queue_id": row.review_queue_id,
        "template_id": row.template_id or BUILTIN_MENTOR_TEMPLATE_ID,
        "template_name": row.template_name,
        "template_hash": row.template_hash,
        "source_manifest_hash": row.source_manifest_hash,
        "source_manifest": _json_loads_safe(row.source_manifest_json, {}),
        "format": row.format,
        "row_granularity": row.row_granularity,
        "verdict_source": row.verdict_source,
        "row_count": row.row_count,
        "column_count": row.column_count,
        "artifact_ref_id": row.artifact_ref_id,
        "file_name": row.file_name,
        "file_sha256": row.file_sha256,
        "file_bytes": row.file_bytes,
        "blind_mode_applied": row.blind_mode_applied,
        "status": row.status,
        "created_at": row.created_at.isoformat(),
    }


def _clear_project_default_templates(
    db: Session, *, project_id: str, exclude_id: str | None = None
) -> None:
    rows = db.execute(
        select(ReportTemplate).where(
            ReportTemplate.project_id == project_id,
            ReportTemplate.is_default.is_(True),
            ReportTemplate.is_archived.is_(False),
        )
    ).scalars().all()
    for row in rows:
        if exclude_id is None or row.id != exclude_id:
            row.is_default = False
    db.flush()


def create_report_template(
    db: Session,
    *,
    project_id: str,
    user: User,
    name: str,
    description: str,
    config: ReportTemplateConfig,
    is_default: bool = False,
) -> ReportTemplate:
    if is_default:
        _clear_project_default_templates(db, project_id=project_id)

    cfg = config.model_copy(update={"name": name, "description": description})
    cfg_json = json.dumps(cfg.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    row = ReportTemplate(
        project_id=project_id,
        name=name.strip(),
        description=description.strip(),
        is_builtin=False,
        is_default=is_default,
        is_archived=False,
        template_version=1,
        config_json=cfg_json,
        config_hash=compute_template_hash(cfg),
        created_by=user.id,
    )
    db.add(row)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="report_template",
        entity_id=row.id,
        action="report_template_created",
        summary={"name": row.name, "is_default": row.is_default, "builder_mode": cfg.builder_mode},
    )
    db.commit()
    db.refresh(row)
    return row


def update_report_template(
    db: Session,
    *,
    project_id: str,
    template_id: str,
    user: User,
    name: str | None = None,
    description: str | None = None,
    config: ReportTemplateConfig | None = None,
    is_default: bool | None = None,
    expected_version: int | None = None,
) -> ReportTemplate:
    row = db.get(ReportTemplate, template_id)
    if row is None or row.project_id != project_id or row.is_archived:
        raise AppError(
            status_code=404,
            code="REPORT_TEMPLATE_NOT_FOUND",
            message="Report template not found.",
        )
    if expected_version is not None and row.template_version != expected_version:
        raise AppError(
            status_code=409,
            code="VERSION_CONFLICT",
            message="Report template was modified by another request. Reload and retry.",
        )
    if is_default is True:
        _clear_project_default_templates(db, project_id=project_id, exclude_id=row.id)
        row.is_default = True
    elif is_default is False:
        row.is_default = False

    if name is not None:
        row.name = name.strip()
    if description is not None:
        row.description = description.strip()
    if config is not None:
        cfg = config.model_copy(update={"name": row.name, "description": row.description})
        row.config_json = json.dumps(
            cfg.model_dump(mode="json"), sort_keys=True, ensure_ascii=False
        )
        row.config_hash = compute_template_hash(cfg)

    row.template_version += 1
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="report_template",
        entity_id=row.id,
        action="report_template_updated",
        summary={"name": row.name, "version": row.template_version, "is_default": row.is_default},
    )
    db.commit()
    db.refresh(row)
    return row


def clone_report_template(
    db: Session,
    *,
    project_id: str,
    template_id: str,
    user: User,
    new_name: str | None = None,
) -> ReportTemplate:
    if template_id == BUILTIN_MENTOR_TEMPLATE_ID:
        src_cfg = build_mentor_13_columns_preset()
        src_name = BUILTIN_MENTOR_TEMPLATE_NAME
        src_desc = src_cfg.description
    else:
        src = db.get(ReportTemplate, template_id)
        if src is None or src.project_id != project_id or src.is_archived:
            raise AppError(
                status_code=404,
                code="REPORT_TEMPLATE_NOT_FOUND",
                message="Report template not found.",
            )
        src_cfg = ReportTemplateConfig.model_validate(_json_loads_safe(src.config_json, {}))
        src_name = src.name
        src_desc = src.description

    target_name = (new_name or f"{src_name} (Copy)").strip()[:200]
    return create_report_template(
        db,
        project_id=project_id,
        user=user,
        name=target_name,
        description=src_desc,
        config=src_cfg,
        is_default=False,
    )


def archive_report_template(
    db: Session,
    *,
    project_id: str,
    template_id: str,
    user: User,
) -> None:
    row = db.get(ReportTemplate, template_id)
    if row is None or row.project_id != project_id or row.is_archived:
        raise AppError(
            status_code=404,
            code="REPORT_TEMPLATE_NOT_FOUND",
            message="Report template not found.",
        )
    row.is_archived = True
    row.is_default = False
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="report_template",
        entity_id=row.id,
        action="report_template_archived",
        summary={"name": row.name},
    )
    db.commit()


# --- Independent Blind Review Session Smart Custom Export (R11-R14, AC05-AC06) ---


def _require_completed_independent_queue(
    db: Session,
    *,
    queue: ReviewQueue,
    user: User,
) -> tuple[Run, list[ReviewQueueItem], dict[str, Any]]:
    """Enforce server-side that an Independent session is completed & has no blind overlap."""
    state = evaluate_queue_completion_state(db, queue=queue)
    if not state["is_completed_valid"]:
        reason_code = str(state["reason_code"] or "INDEPENDENT_SESSION_INCOMPLETE")
        if reason_code == "INDEPENDENT_SESSION_CANCELLED":
            raise AppError(
                status_code=409,
                code="INDEPENDENT_SESSION_CANCELLED",
                message=(
                    "This independent blind review session was cancelled/withdrawn and "
                    "cannot be exported as a completed independent comparison."
                ),
            )
        raise AppError(
            status_code=403,
            code=reason_code,
            message=(
                f"Independent blind review session is incomplete "
                f"({state['pending_items']} pending item(s) remaining). "
                "Complete all blind reviews before previewing or exporting AI/QC comparisons."
            ),
            details={"pending_items": state["pending_items"], "total_items": state["total_items"]},
        )

    run = db.get(Run, queue.run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")

    items = list(
        db.execute(
            select(ReviewQueueItem)
            .where(ReviewQueueItem.queue_id == queue.id)
            .order_by(ReviewQueueItem.selection_order.asc())
        )
        .scalars()
        .all()
    )

    # B01: Block if ANY case in this completed queue overlaps user's active pending blind queue
    pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)
    overlap_ids = pending_blind & {it.case_execution_id for it in items}
    if overlap_ids:
        raise AppError(
            status_code=403,
            code="BLIND_REVIEW_PENDING",
            message=(
                "Cannot access independent AI/QC comparison while you have an active "
                "pending blind review overlapping these cases. Complete or withdraw "
                "from the active blind session first."
            ),
            details={"overlapping_case_count": len(overlap_ids)},
        )

    return run, items, state


def _build_independent_queue_row_context(
    db: Session,
    *,
    queue: ReviewQueue,
    run: Run,
    queue_items: list[ReviewQueueItem],
    artifact_store: LocalFilesystemArtifactStore,
    verdict_source: str,
    row_granularity: str,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """Build session-scoped row documents enriched with independent blind/QC/AI fields."""
    allowed_case_ids = {it.case_execution_id for it in queue_items}
    item_by_case = {it.case_execution_id: it for it in queue_items}
    item_ids = [it.id for it in queue_items]

    queue_reviews = (
        db.execute(
            select(HumanReview)
            .where(HumanReview.queue_item_id.in_(item_ids))
            .order_by(HumanReview.submitted_at.asc(), HumanReview.created_at.asc())
        )
        .scalars()
        .all()
        if item_ids
        else []
    )
    reviews_by_item: dict[str, list[HumanReview]] = defaultdict(list)
    for hr in queue_reviews:
        if hr.queue_item_id:
            reviews_by_item[hr.queue_item_id].append(hr)

    row_docs, base_manifest, configured_trace_fields = _build_run_row_context(
        db,
        run=run,
        artifact_store=artifact_store,
        verdict_source=verdict_source,
        row_granularity=row_granularity,
        pending_blind_case_ids=set(),
        allowed_case_execution_ids=allowed_case_ids,
        evaluation_job_id_override=queue.evaluation_job_id,
    )

    ai_source_key = (
        verdict_source
        if verdict_source in {"hybrid_ai", "rule_only", "llm_judge"}
        else "hybrid_ai"
    )

    for doc in row_docs:
        ce_id = doc["case"]["id"]
        q_item = item_by_case.get(ce_id)
        item_revs = reviews_by_item.get(q_item.id, []) if q_item else []
        orig_blind = next((r for r in item_revs if r.is_original_blind), None)
        qc_final = next((r for r in reversed(item_revs) if r.review_kind == "qc_final"), None)
        latest_rev = item_revs[-1] if item_revs else None

        ev = doc.get("eval") or {}
        if ai_source_key == "rule_only":
            ai_v = ev.get("rule_verdict")
            ai_s = None
            ai_r = ev.get("rule_reason")
        elif ai_source_key == "llm_judge":
            ai_v = ev.get("judge_verdict")
            ai_s = ev.get("judge_score")
            ai_r = ev.get("judge_reason")
        else:
            ai_v = ev.get("hybrid_verdict")
            ai_s = ev.get("hybrid_score")
            ai_r = ev.get("hybrid_reason")

        agr = compute_independent_agreement(
            blind_verdict=orig_blind.human_verdict if orig_blind else None,
            ai_verdict=ai_v,
        )

        # Ensure qc & verdict reflect strictly this independent queue's reviews
        eff_qc = qc_final or latest_rev
        doc["qc"] = {
            "verdict": normalize_report_status(eff_qc.human_verdict) if eff_qc else None,
            "reviewer": eff_qc.reviewer_name if eff_qc else None,
            "reason": eff_qc.reason if eff_qc else None,
            "notes": eff_qc.notes if eff_qc else None,
            "review_kind": eff_qc.review_kind if eff_qc else None,
            "provenance": _qc_provenance_label(eff_qc),
            "review_status": _human_review_status_label(eff_qc, is_blind=False),
        }
        # Recompute verdict strictly from THIS queue's eff_qc (no bleed from other queues)
        exec_st = (
            doc["case"]["status"] if row_granularity == "case" else doc["turn"]["status"]
        )
        doc["verdict"] = resolve_verdict_bundle(
            verdict_source=verdict_source,
            row_granularity=row_granularity,
            execution_status=exec_st,
            hybrid_verdict=ev.get("hybrid_verdict"),
            hybrid_reason=ev.get("hybrid_reason"),
            hybrid_score=ev.get("hybrid_score"),
            rule_verdict=ev.get("rule_verdict"),
            rule_reason=ev.get("rule_reason"),
            judge_verdict=ev.get("judge_verdict"),
            judge_reason=ev.get("judge_reason"),
            judge_score=ev.get("judge_score"),
            qc_verdict=eff_qc.human_verdict if eff_qc else None,
            qc_reviewer=eff_qc.reviewer_name if eff_qc else None,
            qc_reason=eff_qc.reason if eff_qc else None,
            is_blind_pending=False,
        )
        doc["independent"] = {
            "queue_id": queue.id,
            "queue_name": queue.name,
            "session_status": "completed",
            "sampling_strategy": queue.sampling_strategy,
            "sampling_seed": queue.sampling_seed,
            "sampling_version": queue.sampling_version,
            "sample_kind": q_item.sample_kind if q_item else None,
            "stratum_key": q_item.stratum_key if q_item else None,
            "selection_order": q_item.selection_order if q_item else None,
            "blind_verdict": orig_blind.human_verdict if orig_blind else None,
            "blind_reason": orig_blind.reason if orig_blind else None,
            "blind_notes": orig_blind.notes if orig_blind else None,
            "blind_pic": orig_blind.reviewer_name if orig_blind else None,
            "blind_submitted_at": (
                orig_blind.submitted_at.isoformat() if orig_blind else None
            ),
            "qc_final_verdict": qc_final.human_verdict if qc_final else None,
            "qc_final_reason": qc_final.reason if qc_final else None,
            "qc_final_pic": qc_final.reviewer_name if qc_final else None,
            "qc_final_submitted_at": (
                qc_final.submitted_at.isoformat() if qc_final else None
            ),
            "ai_source": ai_source_key,
            "ai_verdict": ai_v,
            "ai_score": ai_s,
            "ai_reason": ai_r,
            "agreement_status": agr["agreement_status"],
            "is_agreed": agr["is_agreed"],
            "is_false_pass": agr["is_false_pass"],
            "is_false_fail": agr["is_false_fail"],
            "comparison_basis": f"original_blind_vs_{ai_source_key}",
        }

    # Sort deterministically by queue selection_order, then turn_index
    row_docs.sort(
        key=lambda d: (
            int((d.get("independent") or {}).get("selection_order") or 0),
            int((d.get("turn") or {}).get("turn_index") or 0),
        )
    )

    ind_manifest = {
        **base_manifest,
        "report_context": "independent",
        "review_queue_id": queue.id,
        "review_queue_name": queue.name,
        "sampling_strategy": queue.sampling_strategy,
        "sampling_seed": queue.sampling_seed,
        "sampling_version": queue.sampling_version,
        "queue_item_ids": [it.id for it in queue_items],
        "queue_human_review_ids": sorted(hr.id for hr in queue_reviews),
        "ai_comparison_source": ai_source_key,
    }
    return row_docs, ind_manifest, configured_trace_fields


def discover_independent_report_fields(
    db: Session,
    *,
    queue: ReviewQueue,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    row_granularity: str = "turn",
) -> dict[str, Any]:
    """R13 Deterministic dynamic field discovery for a validly completed Independent session."""
    run, queue_items, _ = _require_completed_independent_queue(db, queue=queue, user=user)
    row_docs, _, configured_trace_fields = _build_independent_queue_row_context(
        db,
        queue=queue,
        run=run,
        queue_items=queue_items,
        artifact_store=artifact_store,
        verdict_source="qc_override_or_ai",
        row_granularity=row_granularity,
    )
    discovery = discover_report_fields(
        row_docs,
        is_blind_active=False,
        configured_trace_fields=configured_trace_fields,
    )
    discovery["run_id"] = run.id
    discovery["review_queue_id"] = queue.id
    discovery["report_context"] = "independent"
    discovery["row_granularity"] = row_granularity
    discovery["is_blind_active"] = False
    return discovery


def preview_independent_report(
    db: Session,
    *,
    queue: ReviewQueue,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    template_id: str | None = None,
    template_config: ReportTemplateConfig | None = None,
    filters: ReportFilterSpec | None = None,
    limit: int = _MAX_PREVIEW_ROWS,
) -> dict[str, Any]:
    """R12-R14 Live preview for a validly completed Independent Blind Review session."""
    run, queue_items, _ = _require_completed_independent_queue(db, queue=queue, user=user)
    eff_limit = max(1, min(limit, _MAX_PREVIEW_ROWS))
    config, resolved_template_id, resolved_name = _resolve_template_config(
        db,
        project_id=run.project_id,
        template_id=template_id,
        template_config=template_config,
    )
    eff_filters = filters or config.filters
    row_docs, _, _ = _build_independent_queue_row_context(
        db,
        queue=queue,
        run=run,
        queue_items=queue_items,
        artifact_store=artifact_store,
        verdict_source=config.verdict_source,
        row_granularity=config.row_granularity,
    )
    filtered = _filter_row_docs(row_docs, eff_filters)
    preview_docs = filtered[:eff_limit]
    table = resolve_report_table(preview_docs, config, max_rows=eff_limit)

    return {
        "run_id": run.id,
        "review_queue_id": queue.id,
        "report_context": "independent",
        "template_id": resolved_template_id or BUILTIN_MENTOR_TEMPLATE_ID,
        "template_name": resolved_name,
        "template_hash": compute_template_hash(config),
        "builder_mode": config.builder_mode,
        "row_granularity": config.row_granularity,
        "verdict_source": config.verdict_source,
        "total_matching_rows": len(filtered),
        "preview_row_count": len(table["rows"]),
        "is_blind_active": False,
        "blind_export_blocked": False,
        "headers": table["headers"],
        "column_keys": table["column_keys"],
        "rows": [["" if v is None else str(v) for v in r] for r in table["rows"]],
        "diagnostics": table["diagnostics"],
    }


def export_independent_report_xlsx(
    db: Session,
    *,
    queue: ReviewQueue,
    user: User,
    artifact_store: LocalFilesystemArtifactStore,
    template_id: str | None = None,
    template_config: ReportTemplateConfig | None = None,
    filters: ReportFilterSpec | None = None,
    file_name_prefix: str | None = None,
) -> ReportExport:
    """R11-R14 Generate immutable .xlsx artifact for a validly completed Independent session."""
    run, queue_items, _ = _require_completed_independent_queue(db, queue=queue, user=user)
    config, resolved_template_id, resolved_name = _resolve_template_config(
        db,
        project_id=run.project_id,
        template_id=template_id,
        template_config=template_config,
    )
    eff_filters = filters or config.filters
    row_docs, manifest, _ = _build_independent_queue_row_context(
        db,
        queue=queue,
        run=run,
        queue_items=queue_items,
        artifact_store=artifact_store,
        verdict_source=config.verdict_source,
        row_granularity=config.row_granularity,
    )
    filtered = _filter_row_docs(row_docs, eff_filters)
    table = resolve_report_table(filtered, config)
    xlsx_bytes = render_xlsx_bytes(
        headers=table["headers"],
        rows=table["rows"],
        sheet_name="Independent_Report",
        freeze_header=config.freeze_header,
        auto_filter=config.auto_filter,
        wrap_text=config.wrap_text,
        column_specs=table["column_specs"],
    )

    artifact_id = str(uuid.uuid4())
    meta = artifact_store.write_bytes(
        project_id=run.project_id,
        run_id=run.id,
        artifact_id=artifact_id,
        data=xlsx_bytes,
        content_type=XLSX_CONTENT_TYPE,
    )
    art_row = ArtifactRef(
        id=artifact_id,
        project_id=run.project_id,
        storage_backend="filesystem",
        artifact_uri=meta.relative_uri,
        content_type=meta.content_type,
        byte_size=meta.byte_size,
        sha256=meta.sha256,
        is_raw_sensitive=False,
        created_by=user.id,
    )
    db.add(art_row)
    db.flush()

    frozen_template_json = json.dumps(
        config.model_dump(mode="json"), sort_keys=True, ensure_ascii=False
    )
    template_hash = compute_template_hash(config)
    filters_json = json.dumps(
        eff_filters.model_dump(mode="json") if eff_filters else {},
        sort_keys=True,
        ensure_ascii=False,
    )
    source_manifest_json = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
    source_manifest_hash = hashlib.sha256(source_manifest_json.encode("utf-8")).hexdigest()

    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    prefix = _safe_filename(file_name_prefix or f"independent_{queue.name}_{resolved_name}")
    file_name = f"{prefix}_{ts}.xlsx"

    export_row = ReportExport(
        project_id=run.project_id,
        run_id=run.id,
        report_context="independent",
        review_queue_id=queue.id,
        template_id=resolved_template_id,
        template_name=resolved_name,
        template_hash=template_hash,
        frozen_template_json=frozen_template_json,
        filters_json=filters_json,
        source_manifest_json=source_manifest_json,
        source_manifest_hash=source_manifest_hash,
        format="xlsx",
        row_granularity=config.row_granularity,
        verdict_source=config.verdict_source,
        row_count=len(table["rows"]),
        column_count=len(table["headers"]),
        artifact_ref_id=art_row.id,
        file_name=file_name,
        file_sha256=meta.sha256,
        file_bytes=meta.byte_size,
        blind_mode_applied=False,
        status="completed",
        created_by=user.id,
    )
    db.add(export_row)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=run.project_id,
        entity_type="report_export",
        entity_id=export_row.id,
        action="independent_report_exported",
        summary={
            "run_id": run.id,
            "review_queue_id": queue.id,
            "report_context": "independent",
            "template_name": resolved_name,
            "template_hash": template_hash,
            "source_manifest_hash": source_manifest_hash,
            "row_count": export_row.row_count,
            "column_count": export_row.column_count,
            "file_sha256": meta.sha256,
        },
    )
    db.commit()
    db.refresh(export_row)
    return export_row
