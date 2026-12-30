"""Phase 6 Blind Human Review & Judge Calibration Service (HV01-HV06, L04, RES10-11)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vieval_backend.errors import AppError
from vieval_backend.models import (
    CalibrationSet,
    CaseExecution,
    Dataset,
    DatasetVersion,
    EvaluationJob,
    EvaluationResult,
    EvaluatorProfile,
    HumanReview,
    ReviewQueue,
    ReviewQueueItem,
    Run,
    TestCase,
    TestTurn,
    TurnExecution,
    TurnTraceEvidence,
    User,
)
from vieval_core.evaluation_engine import aggregate_case_verdict
from vieval_core.human_review import (
    VALID_HUMAN_VERDICTS,
    CalibrationItemRef,
    ReviewObservation,
    SampleCandidate,
    compute_prompt_fingerprint,
    compute_split_calibration_report,
    generate_review_sample,
    validate_calibration_heldout_split,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _resolve_case_ai_verdict(
    db: Session,
    *,
    evaluation_job_id: str | None,
    case_execution_id: str,
) -> tuple[str | None, str | None, float | None]:
    """Read frozen AI verdict/reason/score for a CaseExecution without modifying anything."""
    if not evaluation_job_id:
        return None, None, None

    rows = (
        db.execute(
            select(EvaluationResult)
            .where(
                EvaluationResult.evaluation_job_id == evaluation_job_id,
                EvaluationResult.case_execution_id == case_execution_id,
            )
            .order_by(EvaluationResult.created_at.asc())
        )
        .scalars()
        .all()
    )
    if not rows:
        return None, None, None

    case_rows = [r for r in rows if r.scope == "case"]
    if case_rows:
        primary = case_rows[-1]
        return primary.verdict, primary.reason, primary.numeric_score

    # Fallback: aggregate from turn-level EvaluationResult rows
    turn_verdicts = [
        {
            "verdict": r.verdict,
            "requirement_level": r.requirement_level,
            "reason": r.reason,
        }
        for r in rows
    ]
    agg = aggregate_case_verdict(turn_verdicts)
    agg_verdict = str(agg.get("verdict") or "NOT_EVALUATED") if isinstance(agg, dict) else str(agg)
    reasons = [r.reason for r in rows if r.reason]
    scores = [r.numeric_score for r in rows if r.numeric_score is not None]
    avg_score = (sum(scores) / len(scores)) if scores else None
    return agg_verdict, ("; ".join(reasons[:3]) if reasons else None), avg_score


def _resolve_case_ai_breakdown(
    db: Session,
    *,
    evaluation_job_id: str | None,
    case_execution_id: str,
) -> dict[str, Any]:
    """Read frozen AI results separated by LLM Judge, Deterministic Rules, and Hybrid Final.

    Read-only: never mutates EvaluationResult or EvaluationJob. Must ONLY be attached
    to API responses when blind_unlocked is True (BUG-021).
    """
    hybrid_verdict, hybrid_reason, hybrid_score = _resolve_case_ai_verdict(
        db,
        evaluation_job_id=evaluation_job_id,
        case_execution_id=case_execution_id,
    )
    if not evaluation_job_id:
        return {
            "hybrid_final": {
                "verdict": None,
                "score": None,
                "reason": None,
                "source": "hybrid_case_aggregate",
            },
            "llm_judge": {
                "available": False,
                "verdict": None,
                "score": None,
                "reason": None,
                "model_id": None,
                "judge_mode": None,
                "items": [],
            },
            "rules": {
                "available": False,
                "verdict": None,
                "items": [],
            },
        }

    rows = (
        db.execute(
            select(EvaluationResult)
            .where(
                EvaluationResult.evaluation_job_id == evaluation_job_id,
                EvaluationResult.case_execution_id == case_execution_id,
            )
            .order_by(EvaluationResult.created_at.asc())
        )
        .scalars()
        .all()
    )
    turn_index_map: dict[str, int] = {
        tid: idx
        for tid, idx in db.execute(
            select(TurnExecution.id, TurnExecution.turn_index).where(
                TurnExecution.case_execution_id == case_execution_id
            )
        ).all()
    }

    llm_items: list[dict[str, Any]] = []
    rule_items: list[dict[str, Any]] = []
    llm_model_id: str | None = None
    llm_mode: str | None = None

    for r in rows:
        prov = _safe_json_loads(r.provenance_json, {})
        if not isinstance(prov, dict):
            prov = {}
        turn_idx = turn_index_map.get(r.turn_execution_id) if r.turn_execution_id else None
        if r.evaluator_kind == "llm_judge":
            if llm_model_id is None and isinstance(prov.get("judge_model_id"), str):
                llm_model_id = prov.get("judge_model_id")
            if llm_mode is None and isinstance(prov.get("judge_mode"), str):
                llm_mode = prov.get("judge_mode")
            llm_items.append(
                {
                    "criterion_code": r.criterion_code,
                    "scope": r.scope,
                    "turn_index": turn_idx,
                    "requirement_level": r.requirement_level,
                    "verdict": r.verdict,
                    "score": r.numeric_score,
                    "reason": r.reason,
                    "reason_code": r.reason_code,
                }
            )
        elif r.criterion_code not in ("__case_aggregate__", "__turn_aggregate__"):
            rule_items.append(
                {
                    "criterion_code": r.criterion_code,
                    "scope": r.scope,
                    "turn_index": turn_idx,
                    "requirement_level": r.requirement_level,
                    "verdict": r.verdict,
                    "score": r.numeric_score,
                    "reason": r.reason,
                    "reason_code": r.reason_code,
                }
            )

    llm_verdict: str | None = None
    llm_score: float | None = None
    llm_reason: str | None = None
    if llm_items:
        agg_llm = aggregate_case_verdict(
            [
                {
                    "verdict": it["verdict"],
                    "requirement_level": it["requirement_level"],
                    "reason": it["reason"],
                }
                for it in llm_items
            ]
        )
        llm_verdict = (
            str(agg_llm.get("verdict") or llm_items[-1]["verdict"])
            if isinstance(agg_llm, dict)
            else str(agg_llm)
        )
        llm_scores = [float(it["score"]) for it in llm_items if it["score"] is not None]
        llm_score = round(sum(llm_scores) / len(llm_scores), 4) if llm_scores else None
        llm_reasons = [str(it["reason"]).strip() for it in llm_items if it.get("reason")]
        llm_reason = " | ".join(llm_reasons) if llm_reasons else None

    rule_verdict: str | None = None
    if rule_items:
        agg_rule = aggregate_case_verdict(
            [
                {
                    "verdict": it["verdict"],
                    "requirement_level": it["requirement_level"],
                    "reason": it["reason"],
                }
                for it in rule_items
            ]
        )
        rule_verdict = (
            str(agg_rule.get("verdict") or rule_items[-1]["verdict"])
            if isinstance(agg_rule, dict)
            else str(agg_rule)
        )

    return {
        "hybrid_final": {
            "verdict": hybrid_verdict,
            "score": hybrid_score,
            "reason": hybrid_reason,
            "source": "hybrid_case_aggregate",
        },
        "llm_judge": {
            "available": bool(llm_items),
            "verdict": llm_verdict,
            "score": llm_score,
            "reason": llm_reason,
            "model_id": llm_model_id,
            "judge_mode": llm_mode,
            "items": llm_items,
        },
        "rules": {
            "available": bool(rule_items),
            "verdict": rule_verdict,
            "items": rule_items,
        },
    }


def _has_user_blind_review(
    db: Session,
    *,
    queue_item_id: str,
    reviewer_user_id: str,
) -> HumanReview | None:
    return (
        db.execute(
            select(HumanReview).where(
                HumanReview.queue_item_id == queue_item_id,
                HumanReview.reviewer_user_id == reviewer_user_id,
                HumanReview.is_original_blind.is_(True),
            )
        )
        .scalars()
        .first()
    )


def _get_item_reviews(db: Session, queue_item_id: str) -> list[HumanReview]:
    return list(
        db.execute(
            select(HumanReview)
            .where(HumanReview.queue_item_id == queue_item_id)
            .order_by(HumanReview.submitted_at.asc(), HumanReview.created_at.asc())
        )
        .scalars()
        .all()
    )


def _serialize_review(row: HumanReview) -> dict[str, Any]:
    return {
        "id": row.id,
        "queue_item_id": row.queue_item_id,
        "reviewer_user_id": row.reviewer_user_id,
        "reviewer_name": row.reviewer_name,
        "review_kind": row.review_kind,
        "is_original_blind": row.is_original_blind,
        "human_verdict": row.human_verdict,
        "reason": row.reason,
        "notes": row.notes,
        "evidence_snapshot_hash": row.evidence_snapshot_hash,
        "submitted_at": row.submitted_at.isoformat(),
    }


def _compute_evidence_snapshot(
    db: Session,
    *,
    case_execution: CaseExecution | None,
) -> tuple[list[dict[str, Any]], str]:
    """Compute canonical turn + trace evidence snapshot and SHA-256 hash (IA601-05)."""
    if case_execution is None:
        return [], hashlib.sha256(b"[]").hexdigest()
    turns = _build_turn_evidence_view(db, case_execution=case_execution)
    canonical = [
        {
            "turn_execution_id": t["turn_execution_id"],
            "turn_index": t["turn_index"],
            "execution_status": t["execution_status"],
            "actual_response": t["actual_response"],
            "trace_status": t["trace_status"],
            "trace_evidence_id": t["trace_evidence_id"],
            "trace_collection_attempt_no": t["trace_collection_attempt_no"],
            "trace_normalized_sha256": t["trace_normalized_sha256"],
        }
        for t in turns
    ]
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return canonical, hashlib.sha256(encoded).hexdigest()


def _build_turn_evidence_view(
    db: Session,
    *,
    case_execution: CaseExecution,
) -> list[dict[str, Any]]:
    turns = (
        db.execute(
            select(TurnExecution)
            .where(TurnExecution.case_execution_id == case_execution.id)
            .order_by(TurnExecution.turn_index.asc())
        )
        .scalars()
        .all()
    )
    test_turns = {
        tt.id: tt
        for tt in db.execute(
            select(TestTurn).where(TestTurn.test_case_id == case_execution.test_case_id)
        )
        .scalars()
        .all()
    }
    trace_rows = {
        tr.turn_execution_id: tr
        for tr in db.execute(
            select(TurnTraceEvidence).where(
                TurnTraceEvidence.run_id == case_execution.run_id,
                TurnTraceEvidence.is_current.is_(True),
            )
        )
        .scalars()
        .all()
    }

    result: list[dict[str, Any]] = []
    for t in turns:
        tt = test_turns.get(t.test_turn_id)
        tr = trace_rows.get(t.id)
        resolved_in = _safe_json_loads(t.resolved_input_json, {})
        input_text = (
            resolved_in.get("text")
            if isinstance(resolved_in, dict) and "text" in resolved_in
            else t.resolved_input_json
        )
        expected_behavior = tt.expected_behavior if tt else ""
        expected_output = _safe_json_loads(tt.expected_output_json, None) if tt else None
        normalized_trace = _safe_json_loads(tr.normalized_evidence_json, None) if tr else None
        provenance = (
            {
                "provenance": tr.provenance,
                "correlation_proof": _safe_json_loads(tr.correlation_proof_json, {}),
            }
            if tr
            else {}
        )
        trace_missing = t.trace_status in ("not_configured", "missing", "unavailable_not_enabled")

        result.append(
            {
                "turn_execution_id": t.id,
                "turn_index": t.turn_index,
                "execution_status": t.status,
                "input_text": input_text,
                "expected_behavior": expected_behavior,
                "expected_output": expected_output,
                "actual_response": t.response_preview,
                "latency_ms": t.latency_ms,
                "error_code": t.error_code,
                "error_message": t.error_message,
                "trace_status": t.trace_status,
                "trace_missing": trace_missing,
                "trace_evidence_id": tr.id if tr else None,
                "trace_collection_attempt_no": tr.collection_attempt_no if tr else None,
                "trace_is_current": tr.is_current if tr else None,
                "trace_normalized_sha256": tr.normalized_sha256 if tr else None,
                "trace_source": tr.provenance if tr else None,
                "trace_provenance": provenance,
                "normalized_trace": normalized_trace,
            }
        )
    return result


def serialize_queue_item(
    db: Session,
    *,
    item: ReviewQueueItem,
    current_user_id: str,
    include_turns: bool = False,
) -> dict[str, Any]:
    """Serialize a review queue item with STRICT blindness enforcement before submit (R02)."""
    blind_review = _has_user_blind_review(
        db, queue_item_id=item.id, reviewer_user_id=current_user_id
    )
    blind_unlocked = blind_review is not None

    case_exec = db.get(CaseExecution, item.case_execution_id)
    test_case = db.get(TestCase, case_exec.test_case_id) if case_exec else None

    reviews = _get_item_reviews(db, item.id) if blind_unlocked else []
    latest_review = reviews[-1] if reviews else None

    ai_comparison: dict[str, Any] | None = None
    if blind_unlocked:
        breakdown = _resolve_case_ai_breakdown(
            db,
            evaluation_job_id=item.evaluation_job_id,
            case_execution_id=item.case_execution_id,
        )
        hybrid_info = breakdown["hybrid_final"]
        ai_verdict = hybrid_info["verdict"]
        ai_reason = hybrid_info["reason"]
        ai_score = hybrid_info["score"]
        original_blind_rev = next((r for r in reviews if r.is_original_blind), None)
        qc_final_rev = next(
            (r for r in reversed(reviews) if r.review_kind == "qc_final"),
            None,
        )
        human_v = (
            original_blind_rev.human_verdict
            if original_blind_rev is not None
            else (latest_review.human_verdict if latest_review else None)
        )
        agreed: bool | None = None
        if human_v in ("PASS", "FAIL") and ai_verdict in ("PASS", "FAIL"):
            agreed = human_v == ai_verdict
        ai_comparison = {
            "evaluation_job_id": item.evaluation_job_id,
            "comparison_basis": "hybrid_case_aggregate",
            "ai_verdict": ai_verdict,
            "ai_reason": ai_reason,
            "ai_score": ai_score,
            "agreed_with_human": agreed,
            "qc_blind_verdict": original_blind_rev.human_verdict if original_blind_rev else None,
            "qc_final_verdict": qc_final_rev.human_verdict if qc_final_rev else None,
            "hybrid_final": breakdown["hybrid_final"],
            "llm_judge": breakdown["llm_judge"],
            "rules": breakdown["rules"],
            "frozen": True,
        }

    _, evidence_hash = _compute_evidence_snapshot(db, case_execution=case_exec)
    payload: dict[str, Any] = {
        "id": item.id,
        "queue_id": item.queue_id,
        "project_id": item.project_id,
        "run_id": item.run_id,
        "case_execution_id": item.case_execution_id,
        "case_key": item.case_key,
        "conversation_key": item.conversation_key,
        "stratum_key": item.stratum_key,
        # Mask sample_kind before blind submit so priority_critical_fail never leaks AI FAIL!
        "sample_kind": item.sample_kind if blind_unlocked else "blind_hidden",
        "selection_order": item.selection_order,
        "review_status": item.review_status,
        "version": item.version,
        "evidence_snapshot_hash": evidence_hash,
        "execution_status": case_exec.status if case_exec else "unknown",
        "case_title": test_case.title if test_case else item.case_key,
        "blind_locked": not blind_unlocked,
        "blind_submitted": blind_unlocked,
        "current_human_verdict": latest_review.human_verdict if latest_review else None,
        "current_review_kind": latest_review.review_kind if latest_review else None,
        "ai_comparison": ai_comparison,
        "review_history": [_serialize_review(r) for r in reviews] if blind_unlocked else [],
    }
    if include_turns and case_exec is not None:
        payload["turns"] = _build_turn_evidence_view(db, case_execution=case_exec)
    return payload


def create_calibration_set(
    db: Session,
    *,
    project_id: str,
    user: User,
    name: str,
    set_kind: Literal["calibration", "held_out"],
    dataset_version_id: str,
    evaluator_profile_id: str | None = None,
    check_against_set_id: str | None = None,
) -> CalibrationSet:
    ds_ver = db.get(DatasetVersion, dataset_version_id)
    if ds_ver is None:
        raise AppError(
            status_code=404, code="DATASET_VERSION_NOT_FOUND", message="Dataset version not found."
        )
    ds = db.get(Dataset, ds_ver.dataset_id)
    if ds is None or ds.project_id != project_id:
        raise AppError(
            status_code=404, code="DATASET_VERSION_NOT_FOUND", message="Dataset version not found."
        )

    eval_config_hash: str | None = None
    rubric_hash: str | None = None
    if evaluator_profile_id:
        profile = db.get(EvaluatorProfile, evaluator_profile_id)
        if profile is None or profile.project_id != project_id:
            raise AppError(
                status_code=404,
                code="EVALUATOR_PROFILE_NOT_FOUND",
                message="Evaluator profile not found.",
            )
        eval_config_hash = profile.config_hash
        cfg = _safe_json_loads(profile.config_json, {})
        rubric_raw = json.dumps(cfg.get("criteria", []), sort_keys=True, separators=(",", ":"))
        rubric_hash = hashlib.sha256(rubric_raw.encode("utf-8")).hexdigest()

    cases = (
        db.execute(
            select(TestCase)
            .where(TestCase.dataset_version_id == dataset_version_id)
            .order_by(TestCase.external_case_key.asc())
        )
        .scalars()
        .all()
    )
    if not cases:
        raise AppError(
            status_code=400,
            code="CALIBRATION_SET_EMPTY",
            message="Dataset version has no test cases.",
        )

    items_snapshot: list[dict[str, str]] = []
    item_refs: list[CalibrationItemRef] = []
    for tc in cases:
        first_turn = (
            db.execute(
                select(TestTurn)
                .where(TestTurn.test_case_id == tc.id)
                .order_by(TestTurn.turn_index.asc())
            )
            .scalars()
            .first()
        )
        fp = tc.input_fingerprint
        if not fp and first_turn:
            fp = compute_prompt_fingerprint(first_turn.input_payload_json)
        items_snapshot.append(
            {
                "case_key": tc.external_case_key,
                "conversation_key": tc.external_case_key,
                "prompt_fingerprint": fp,
            }
        )
        item_refs.append(
            CalibrationItemRef(
                case_key=tc.external_case_key,
                conversation_key=tc.external_case_key,
                prompt_fingerprint=fp,
            )
        )

    # Anti-leakage check against opposite set_kind in project (and explicit check_against_set_id)
    opposite_kind = "held_out" if set_kind == "calibration" else "calibration"
    existing_opposite = list(
        db.execute(
            select(CalibrationSet).where(
                CalibrationSet.project_id == project_id,
                CalibrationSet.set_kind == opposite_kind,
            )
        )
        .scalars()
        .all()
    )
    if check_against_set_id:
        explicit = db.get(CalibrationSet, check_against_set_id)
        if explicit is None or explicit.project_id != project_id:
            raise AppError(
                status_code=404,
                code="CALIBRATION_SET_NOT_FOUND",
                message="Comparison calibration set not found.",
            )
        if explicit.id not in {s.id for s in existing_opposite}:
            existing_opposite.append(explicit)

    for other in existing_opposite:
        other_raw = _safe_json_loads(other.case_keys_json, [])
        other_refs = [
            CalibrationItemRef(
                case_key=str(r.get("case_key", "")),
                conversation_key=str(r.get("conversation_key", "")),
                prompt_fingerprint=r.get("prompt_fingerprint"),
            )
            for r in other_raw
            if isinstance(r, dict)
        ]
        cal_refs = item_refs if set_kind == "calibration" else other_refs
        held_refs = other_refs if set_kind == "calibration" else item_refs
        cal_hash = (
            eval_config_hash if set_kind == "calibration" else other.frozen_evaluator_config_hash
        )
        held_hash = (
            other.frozen_evaluator_config_hash if set_kind == "calibration" else eval_config_hash
        )
        validation = validate_calibration_heldout_split(
            cal_refs,
            held_refs,
            calibration_evaluator_hash=cal_hash,
            heldout_evaluator_hash=held_hash,
        )
        if not validation.valid:
            raise AppError(
                status_code=409,
                code="CALIBRATION_SPLIT_LEAKAGE",
                message="; ".join(validation.errors),
                details={
                    "against_set_id": other.id,
                    "against_set_name": other.name,
                    "overlapping_case_keys": validation.overlapping_case_keys,
                    "overlapping_conversation_keys": validation.overlapping_conversation_keys,
                    "overlapping_fingerprints": validation.overlapping_fingerprints,
                },
            )

    max_ver = db.execute(
        select(func.coalesce(func.max(CalibrationSet.version_number), 0)).where(
            CalibrationSet.project_id == project_id,
            CalibrationSet.name == name,
        )
    ).scalar_one()

    cal_set = CalibrationSet(
        project_id=project_id,
        name=name,
        set_kind=set_kind,
        version_number=int(max_ver) + 1,
        dataset_version_id=dataset_version_id,
        evaluator_profile_id=evaluator_profile_id,
        frozen_evaluator_config_hash=eval_config_hash,
        frozen_rubric_hash=rubric_hash,
        case_keys_json=json.dumps(items_snapshot, separators=(",", ":")),
        overlap_checked_against_id=check_against_set_id,
        is_locked=True,
        created_by=user.id,
    )
    db.add(cal_set)
    db.commit()
    db.refresh(cal_set)
    return cal_set


def create_review_queue(
    db: Session,
    *,
    project_id: str,
    run_id: str,
    user: User,
    name: str,
    sampling_strategy: Literal["random", "random_stratified", "full"] = "random_stratified",
    target_size: int = 20,
    seed: str = "ojt-seed-v1",
    include_priority_critical_fail: bool = True,
    evaluation_job_id: str | None = None,
    calibration_set_id: str | None = None,
) -> ReviewQueue:
    run = db.get(Run, run_id)
    if run is None or run.project_id != project_id:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")

    if evaluation_job_id:
        eval_job = db.get(EvaluationJob, evaluation_job_id)
        if eval_job is None or eval_job.run_id != run_id:
            raise AppError(
                status_code=404,
                code="EVALUATION_JOB_NOT_FOUND",
                message="Evaluation job not found for this run.",
            )
    else:
        eval_job = (
            db.execute(
                select(EvaluationJob)
                .where(EvaluationJob.run_id == run_id, EvaluationJob.is_current.is_(True))
                .order_by(EvaluationJob.evaluation_attempt_no.desc())
            )
            .scalars()
            .first()
        )

    allowed_case_keys: set[str] | None = None
    if calibration_set_id:
        cal_set = db.get(CalibrationSet, calibration_set_id)
        if cal_set is None or cal_set.project_id != project_id:
            raise AppError(
                status_code=404,
                code="CALIBRATION_SET_NOT_FOUND",
                message="Calibration set not found.",
            )
        raw_keys = _safe_json_loads(cal_set.case_keys_json, [])
        allowed_case_keys = {
            str(r.get("case_key", ""))
            for r in raw_keys
            if isinstance(r, dict) and r.get("case_key")
        }

    case_execs = (
        db.execute(
            select(CaseExecution)
            .where(CaseExecution.run_id == run_id)
            .order_by(CaseExecution.external_case_key.asc(), CaseExecution.repeat_index.asc())
        )
        .scalars()
        .all()
    )
    if not case_execs:
        raise AppError(
            status_code=400,
            code="RUN_HAS_NO_CASES",
            message="Run has no executed cases to sample.",
        )

    test_cases = {
        tc.id: tc
        for tc in db.execute(
            select(TestCase).where(TestCase.id.in_([ce.test_case_id for ce in case_execs]))
        )
        .scalars()
        .all()
    }

    candidates: list[SampleCandidate] = []
    for ce in case_execs:
        if allowed_case_keys is not None and ce.external_case_key not in allowed_case_keys:
            continue
        tc = test_cases.get(ce.test_case_id)
        expected_meta = _safe_json_loads(tc.case_expected_json, {}) if tc else {}
        is_critical = bool(
            isinstance(expected_meta, dict)
            and (expected_meta.get("priority") == "critical" or expected_meta.get("is_critical"))
        )
        ai_verdict, _, _ = _resolve_case_ai_verdict(
            db,
            evaluation_job_id=eval_job.id if eval_job else None,
            case_execution_id=ce.id,
        )
        stratum = tc.business_domain if tc and tc.business_domain else "general"
        candidates.append(
            SampleCandidate(
                case_execution_id=ce.id,
                case_key=ce.external_case_key,
                conversation_key=ce.conversation_key or ce.external_case_key,
                stratum_key=stratum,
                is_critical=is_critical,
                ai_verdict=ai_verdict,
                execution_status=ce.status,
            )
        )

    if not candidates:
        raise AppError(
            status_code=400,
            code="NO_ELIGIBLE_REVIEW_CANDIDATES",
            message="No eligible cases found for review queue.",
        )

    manifest = generate_review_sample(
        candidates,
        target_size=target_size,
        seed=seed,
        strategy=sampling_strategy,
        include_priority_critical_fail=include_priority_critical_fail,
    )

    queue = ReviewQueue(
        project_id=project_id,
        run_id=run_id,
        evaluation_job_id=eval_job.id if eval_job else None,
        calibration_set_id=calibration_set_id,
        name=name,
        sampling_strategy=sampling_strategy,
        sampling_seed=seed,
        sampling_version=manifest.sampling_version,
        sampling_config_json=json.dumps(
            {
                "target_size": target_size,
                "include_priority_critical_fail": include_priority_critical_fail,
                "config_hash": manifest.config_hash,
            },
            separators=(",", ":"),
        ),
        sampling_manifest_json=json.dumps(manifest.to_dict(), separators=(",", ":")),
        status="active",
        created_by=user.id,
    )
    db.add(queue)
    db.flush()

    for sel in manifest.selected_items:
        db.add(
            ReviewQueueItem(
                queue_id=queue.id,
                project_id=project_id,
                run_id=run_id,
                case_execution_id=sel.case_execution_id,
                evaluation_job_id=eval_job.id if eval_job else None,
                case_key=sel.case_key,
                conversation_key=sel.conversation_key,
                stratum_key=sel.stratum_key,
                sample_kind=sel.sample_kind,
                selection_order=sel.selection_order,
                review_status="pending",
                version=1,
            )
        )

    db.commit()
    db.refresh(queue)
    return queue


def submit_blind_review(
    db: Session,
    *,
    queue_item_id: str,
    project_id: str,
    user: User,
    human_verdict: str,
    reason: str,
    notes: str = "",
    expected_version: int | None = None,
    expected_evidence_hash: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    verdict_norm = human_verdict.upper().strip()
    if verdict_norm not in VALID_HUMAN_VERDICTS:
        raise AppError(
            status_code=422,
            code="INVALID_HUMAN_VERDICT",
            message=(
                f"Invalid human_verdict '{human_verdict}'. Allowed: PASS, FAIL, UNKNOWN, EXCLUDED."
            ),
        )

    # Consistent lock ordering (ReviewQueue -> ReviewQueueItem) to prevent submit/cancel races (B03)
    item_queue_id = db.execute(
        select(ReviewQueueItem.queue_id).where(
            ReviewQueueItem.id == queue_item_id,
            ReviewQueueItem.project_id == project_id,
        )
    ).scalar_one_or_none()
    if item_queue_id is None:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )

    queue = (
        db.execute(
            select(ReviewQueue).where(ReviewQueue.id == item_queue_id).with_for_update()
        )
        .scalars()
        .first()
    )
    if queue is not None and queue.status == "cancelled":
        raise AppError(
            status_code=409,
            code="REVIEW_QUEUE_CANCELLED",
            message="Cannot submit review on a cancelled blind review session.",
        )

    item = (
        db.execute(
            select(ReviewQueueItem)
            .where(
                ReviewQueueItem.id == queue_item_id,
                ReviewQueueItem.project_id == project_id,
            )
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if item is None:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )

    if idempotency_key:
        existing_idem = (
            db.execute(
                select(HumanReview).where(
                    HumanReview.queue_item_id == item.id,
                    HumanReview.reviewer_user_id == user.id,
                    HumanReview.idempotency_key == idempotency_key,
                )
            )
            .scalars()
            .first()
        )
        if existing_idem is not None:
            return serialize_queue_item(db, item=item, current_user_id=user.id, include_turns=True)

    if expected_version is not None and item.version != expected_version:
        raise AppError(
            status_code=409,
            code="REVIEW_VERSION_CONFLICT",
            message=(
                f"Review item version conflict "
                f"(expected {expected_version}, current {item.version})."
            ),
        )

    existing_blind = _has_user_blind_review(db, queue_item_id=item.id, reviewer_user_id=user.id)
    if existing_blind is not None:
        raise AppError(
            status_code=409,
            code="BLIND_REVIEW_ALREADY_SUBMITTED",
            message="Blind review already submitted for this item; use revision or qc-final.",
        )

    ai_verdict, ai_reason, ai_score = _resolve_case_ai_verdict(
        db,
        evaluation_job_id=item.evaluation_job_id,
        case_execution_id=item.case_execution_id,
    )
    case_exec = db.get(CaseExecution, item.case_execution_id)
    ev_snapshot, ev_hash = _compute_evidence_snapshot(db, case_execution=case_exec)
    norm_expected_hash = (expected_evidence_hash or "").strip()
    if len(norm_expected_hash) != 64:
        raise AppError(
            status_code=422,
            code="REVIEW_EVIDENCE_HASH_REQUIRED",
            message="A valid 64-char expected_evidence_hash is required to submit a review.",
        )
    if norm_expected_hash != ev_hash:
        raise AppError(
            status_code=409,
            code="REVIEW_EVIDENCE_DRIFT",
            message="Turn/trace evidence changed since you viewed this item. Please reload.",
            details={
                "expected_evidence_hash": norm_expected_hash,
                "current_evidence_hash": ev_hash,
            },
        )

    review = HumanReview(
        queue_item_id=item.id,
        project_id=item.project_id,
        run_id=item.run_id,
        case_execution_id=item.case_execution_id,
        reviewer_user_id=user.id,
        reviewer_name=user.username,
        review_kind="blind_initial",
        is_original_blind=True,
        human_verdict=verdict_norm,
        reason=reason.strip(),
        notes=notes.strip(),
        idempotency_key=idempotency_key,
        ai_verdict_at_submit=ai_verdict,
        ai_reason_at_submit=ai_reason,
        ai_score_at_submit=ai_score,
        evidence_snapshot_json=json.dumps(ev_snapshot, separators=(",", ":")),
        evidence_snapshot_hash=ev_hash,
        submitted_at=_utcnow(),
    )
    db.add(review)
    item.version += 1
    item.review_status = "excluded" if verdict_norm == "EXCLUDED" else "submitted"
    db.flush()

    # Auto-mark queue completed once every sampled item has a valid original blind review
    if queue is not None and queue.status == "active":
        all_q_items = (
            db.execute(select(ReviewQueueItem.id).where(ReviewQueueItem.queue_id == queue.id))
            .scalars()
            .all()
        )
        submitted_q_items = set(
            db.execute(
                select(HumanReview.queue_item_id).where(
                    HumanReview.queue_item_id.in_(all_q_items),
                    HumanReview.is_original_blind.is_(True),
                )
            )
            .scalars()
            .all()
        )
        if all_q_items and len(submitted_q_items) >= len(all_q_items):
            queue.status = "completed"

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if idempotency_key:
            existing_idem = (
                db.execute(
                    select(HumanReview).where(
                        HumanReview.queue_item_id == item.id,
                        HumanReview.reviewer_user_id == user.id,
                        HumanReview.idempotency_key == idempotency_key,
                    )
                )
                .scalars()
                .first()
            )
            if existing_idem is not None:
                db.refresh(item)
                return serialize_queue_item(
                    db, item=item, current_user_id=user.id, include_turns=True
                )
        raise AppError(
            status_code=409,
            code="BLIND_REVIEW_ALREADY_SUBMITTED",
            message="Concurrent blind review submission conflict.",
        ) from exc

    db.refresh(item)
    return serialize_queue_item(db, item=item, current_user_id=user.id, include_turns=True)


def submit_review_revision_or_qc_final(
    db: Session,
    *,
    queue_item_id: str,
    project_id: str,
    user: User,
    review_kind: Literal["override_revision", "qc_final"],
    human_verdict: str,
    reason: str,
    notes: str = "",
    expected_version: int | None = None,
    expected_evidence_hash: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    verdict_norm = human_verdict.upper().strip()
    if verdict_norm not in VALID_HUMAN_VERDICTS:
        raise AppError(
            status_code=422,
            code="INVALID_HUMAN_VERDICT",
            message=f"Invalid human_verdict '{human_verdict}'.",
        )

    # Consistent lock ordering (ReviewQueue -> ReviewQueueItem) to prevent submit/cancel races (B03)
    item_queue_id = db.execute(
        select(ReviewQueueItem.queue_id).where(
            ReviewQueueItem.id == queue_item_id,
            ReviewQueueItem.project_id == project_id,
        )
    ).scalar_one_or_none()
    if item_queue_id is None:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )

    queue = (
        db.execute(
            select(ReviewQueue).where(ReviewQueue.id == item_queue_id).with_for_update()
        )
        .scalars()
        .first()
    )
    if queue is not None and queue.status == "cancelled":
        raise AppError(
            status_code=409,
            code="REVIEW_QUEUE_CANCELLED",
            message="Cannot submit review on a cancelled blind review session.",
        )

    item = (
        db.execute(
            select(ReviewQueueItem)
            .where(
                ReviewQueueItem.id == queue_item_id,
                ReviewQueueItem.project_id == project_id,
            )
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if item is None:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )

    if idempotency_key:
        existing_idem = (
            db.execute(
                select(HumanReview).where(
                    HumanReview.queue_item_id == item.id,
                    HumanReview.reviewer_user_id == user.id,
                    HumanReview.idempotency_key == idempotency_key,
                )
            )
            .scalars()
            .first()
        )
        if existing_idem is not None:
            return serialize_queue_item(db, item=item, current_user_id=user.id, include_turns=True)

    if _has_user_blind_review(db, queue_item_id=item.id, reviewer_user_id=user.id) is None:
        raise AppError(
            status_code=409,
            code="BLIND_REVIEW_REQUIRED_FIRST",
            message="Must submit blind initial review before recording revision or QC-final.",
        )

    if expected_version is not None and item.version != expected_version:
        raise AppError(
            status_code=409,
            code="REVIEW_VERSION_CONFLICT",
            message=(
                f"Review item version conflict "
                f"(expected {expected_version}, current {item.version})."
            ),
        )

    ai_verdict, ai_reason, ai_score = _resolve_case_ai_verdict(
        db,
        evaluation_job_id=item.evaluation_job_id,
        case_execution_id=item.case_execution_id,
    )
    case_exec = db.get(CaseExecution, item.case_execution_id)
    ev_snapshot, ev_hash = _compute_evidence_snapshot(db, case_execution=case_exec)
    norm_expected_hash = (expected_evidence_hash or "").strip()
    if len(norm_expected_hash) != 64:
        raise AppError(
            status_code=422,
            code="REVIEW_EVIDENCE_HASH_REQUIRED",
            message="A valid 64-char expected_evidence_hash is required to submit a review.",
        )
    if norm_expected_hash != ev_hash:
        raise AppError(
            status_code=409,
            code="REVIEW_EVIDENCE_DRIFT",
            message="Turn/trace evidence changed since you viewed this item. Please reload.",
            details={
                "expected_evidence_hash": norm_expected_hash,
                "current_evidence_hash": ev_hash,
            },
        )

    review = HumanReview(
        queue_item_id=item.id,
        project_id=item.project_id,
        run_id=item.run_id,
        case_execution_id=item.case_execution_id,
        reviewer_user_id=user.id,
        reviewer_name=user.username,
        review_kind=review_kind,
        is_original_blind=False,
        human_verdict=verdict_norm,
        reason=reason.strip(),
        notes=notes.strip(),
        idempotency_key=idempotency_key,
        ai_verdict_at_submit=ai_verdict,
        ai_reason_at_submit=ai_reason,
        ai_score_at_submit=ai_score,
        evidence_snapshot_json=json.dumps(ev_snapshot, separators=(",", ":")),
        evidence_snapshot_hash=ev_hash,
        submitted_at=_utcnow(),
    )
    db.add(review)
    item.version += 1
    if review_kind == "qc_final":
        item.review_status = "qc_finalized"
    elif verdict_norm == "EXCLUDED":
        item.review_status = "excluded"
    db.commit()
    db.refresh(item)
    return serialize_queue_item(db, item=item, current_user_id=user.id, include_turns=True)


def get_queue_calibration_metrics(
    db: Session,
    *,
    queue_id: str,
    project_id: str,
    reviewer_user_id: str,
) -> dict[str, Any]:
    queue = (
        db.execute(
            select(ReviewQueue)
            .where(ReviewQueue.id == queue_id, ReviewQueue.project_id == project_id)
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if queue is None:
        raise AppError(
            status_code=404, code="REVIEW_QUEUE_NOT_FOUND", message="Review queue not found."
        )

    items = (
        db.execute(
            select(ReviewQueueItem)
            .where(ReviewQueueItem.queue_id == queue.id)
            .order_by(ReviewQueueItem.selection_order.asc())
        )
        .scalars()
        .all()
    )

    # IA601-01: Hide AI-derived group counts/metrics until reviewer finishes all blind items
    item_ids = [i.id for i in items]
    submitted_by_user: set[str] = (
        set(
            db.execute(
                select(HumanReview.queue_item_id).where(
                    HumanReview.queue_item_id.in_(item_ids),
                    HumanReview.reviewer_user_id == reviewer_user_id,
                    HumanReview.is_original_blind.is_(True),
                )
            )
            .scalars()
            .all()
        )
        if item_ids
        else set()
    )
    pending_blind_count = sum(1 for i in items if i.id not in submitted_by_user)
    metric_basis = {
        "ai_verdict_source": "hybrid_case_aggregate",
        "human_verdict_source": "original_blind_only",
        "official_gate_pool": "random_stratified",
        "canonical_min_comparable_cases": 20,
        "canonical_min_agreement_rate": 0.80,
        "label_vi": (
            "Chỉ số chính thức (Đồng thuận, FP/FN, Ma trận, Cổng OJT) so sánh "
            "QC Blind gốc với Tổng hợp Hybrid đóng băng (case aggregate) trên nhóm mẫu phân tầng."
        ),
        "label_en": (
            "Official metrics (Agreement, FP/FN, Confusion Matrix, OJT Gate) compare "
            "original QC blind verdict against frozen Hybrid case aggregate on random_stratified."
        ),
    }

    if pending_blind_count > 0:
        return {
            "queue_id": queue.id,
            "run_id": queue.run_id,
            "blind_locked": True,
            "pending_blind_count": pending_blind_count,
            "total_items": len(items),
            "reviewed_by_user": len(items) - pending_blind_count,
            "calibration_basis": "original_blind_only",
            "metric_basis": metric_basis,
            "qc_finalized_count": 0,
            "sampling_strategy": queue.sampling_strategy,
            "sampling_seed": queue.sampling_seed,
            "sampling_version": queue.sampling_version,
            "random_stratified": None,
            "priority_critical_fail": None,
            "overall": None,
            "ojt_gate": {
                "status": "blind_locked",
                "target_agreement": 0.80,
                "min_comparable_cases": 20,
                "observed_comparable_cases": 0,
                "observed_agreement_rate": None,
                "false_pass_count": 0,
                "sample_size_limit_note": (
                    "AI-derived group statistics and OJT gate remain hidden until all blind "
                    "items in this queue are submitted (IA601-01)."
                ),
                "technical_vs_business_note": (
                    "Technical execution status (HTTP 200 / completed) is distinct from business "
                    "PASS verdict."
                ),
            },
        }

    manifest = _safe_json_loads(queue.sampling_manifest_json, {})
    pool_count = int(manifest.get("pool_count", len(items)))

    observations: list[ReviewObservation] = []
    qc_finalized_count = 0
    for item in items:
        reviews = _get_item_reviews(db, item.id)
        if any(r.review_kind == "qc_final" for r in reviews):
            qc_finalized_count += 1
        # IA601-02: Derive BOTH verdict AND status strictly from immutable original blind review
        blind_originals = [r for r in reviews if r.is_original_blind]
        original_blind = blind_originals[0] if blind_originals else None
        effective_human: str | None = original_blind.human_verdict if original_blind else None
        if original_blind is None:
            derived_status = "pending"
        elif original_blind.human_verdict == "EXCLUDED":
            derived_status = "excluded"
        else:
            derived_status = "submitted"

        ai_verdict, _, _ = _resolve_case_ai_verdict(
            db,
            evaluation_job_id=item.evaluation_job_id,
            case_execution_id=item.case_execution_id,
        )
        case_exec = db.get(CaseExecution, item.case_execution_id)
        observations.append(
            ReviewObservation(
                case_execution_id=item.case_execution_id,
                sample_kind=(
                    "priority_critical_fail"
                    if item.sample_kind == "priority_critical_fail"
                    else "random_stratified"
                ),
                human_verdict=effective_human,
                ai_verdict=ai_verdict,
                execution_status=case_exec.status if case_exec else "unknown",
                review_status=derived_status,
                case_key=item.case_key,
                conversation_key=item.conversation_key,
            )
        )

    report = compute_split_calibration_report(
        observations,
        total_pool_cases=pool_count,
    )
    return {
        "queue_id": queue.id,
        "run_id": queue.run_id,
        "blind_locked": False,
        "pending_blind_count": 0,
        "total_items": len(items),
        "reviewed_by_user": len(items),
        "calibration_basis": "original_blind_only",
        "metric_basis": metric_basis,
        "qc_finalized_count": qc_finalized_count,
        "sampling_strategy": queue.sampling_strategy,
        "sampling_seed": queue.sampling_seed,
        "sampling_version": queue.sampling_version,
        "random_stratified": asdict(report.random_stratified),
        "priority_critical_fail": asdict(report.priority_critical_fail),
        "overall": asdict(report.overall),
        "ojt_gate": asdict(report.ojt_gate),
    }


def get_blind_locked_case_ids_for_user(
    db: Session,
    *,
    run_id: str,
    user_id: str,
) -> set[str]:
    """Return case_execution_ids in active blind queues owned/opted-in by user_id not yet submitted.

    Scoped strictly to:
    - ReviewQueue.status == 'active' (cancelled or completed sessions never lock),
    - ReviewQueue.created_by == user_id (unrelated users are never locked),
    - ReviewQueueItem with no original blind review submitted yet by user_id.
    """
    queue_items = (
        db.execute(
            select(ReviewQueueItem)
            .join(ReviewQueue, ReviewQueue.id == ReviewQueueItem.queue_id)
            .where(
                ReviewQueue.run_id == run_id,
                ReviewQueue.status == "active",
                ReviewQueue.created_by == user_id,
                ReviewQueueItem.review_status == "pending",
            )
        )
        .scalars()
        .all()
    )
    if not queue_items:
        return set()

    item_ids = [it.id for it in queue_items]
    submitted_item_ids = set(
        db.execute(
            select(HumanReview.queue_item_id).where(
                HumanReview.queue_item_id.in_(item_ids),
                HumanReview.reviewer_user_id == user_id,
                HumanReview.is_original_blind.is_(True),
            )
        )
        .scalars()
        .all()
    )
    return {it.case_execution_id for it in queue_items if it.id not in submitted_item_ids}


def evaluate_queue_completion_state(
    db: Session,
    *,
    queue: ReviewQueue,
) -> dict[str, Any]:
    """Authoritative server-side check whether an independent blind session is completed."""
    items = (
        db.execute(
            select(ReviewQueueItem)
            .where(ReviewQueueItem.queue_id == queue.id)
            .order_by(ReviewQueueItem.selection_order.asc())
        )
        .scalars()
        .all()
    )
    total_items = len(items)
    if total_items == 0:
        return {
            "is_completed_valid": False,
            "reason_code": "INDEPENDENT_SESSION_EMPTY",
            "total_items": 0,
            "reviewed_items": 0,
            "pending_items": 0,
            "qc_finalized_items": 0,
        }

    item_ids = [i.id for i in items]
    blind_done_ids = set(
        db.execute(
            select(HumanReview.queue_item_id).where(
                HumanReview.queue_item_id.in_(item_ids),
                HumanReview.is_original_blind.is_(True),
            )
        )
        .scalars()
        .all()
    )
    reviewed_items = len(blind_done_ids)
    pending_items = max(0, total_items - reviewed_items)
    qc_finalized_items = sum(1 for i in items if i.review_status == "qc_finalized")

    if queue.status == "cancelled":
        return {
            "is_completed_valid": False,
            "reason_code": "INDEPENDENT_SESSION_CANCELLED",
            "total_items": total_items,
            "reviewed_items": reviewed_items,
            "pending_items": pending_items,
            "qc_finalized_items": qc_finalized_items,
        }
    if pending_items > 0:
        return {
            "is_completed_valid": False,
            "reason_code": "INDEPENDENT_SESSION_INCOMPLETE",
            "total_items": total_items,
            "reviewed_items": reviewed_items,
            "pending_items": pending_items,
            "qc_finalized_items": qc_finalized_items,
        }
    return {
        "is_completed_valid": True,
        "reason_code": None,
        "total_items": total_items,
        "reviewed_items": reviewed_items,
        "pending_items": 0,
        "qc_finalized_items": qc_finalized_items,
    }


def cancel_review_queue(
    db: Session,
    *,
    queue_id: str,
    project_id: str,
    user: User,
) -> ReviewQueue:
    """Withdraw/cancel an active blind review session safely (R07, R12, AC04).

    - Only the session participant/creator may cancel their own active session.
    - Completed sessions cannot be cancelled (preserves immutable independent history).
    - Never deletes existing HumanReview records or fakes completion of pending items.
    """
    queue = (
        db.execute(
            select(ReviewQueue)
            .where(ReviewQueue.id == queue_id, ReviewQueue.project_id == project_id)
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if queue is None:
        raise AppError(
            status_code=404, code="REVIEW_QUEUE_NOT_FOUND", message="Review queue not found."
        )
    if queue.created_by != user.id:
        raise AppError(
            status_code=403,
            code="REVIEW_QUEUE_FORBIDDEN",
            message=(
                "Only the participant who created this blind review session "
                "may withdraw from it."
            ),
        )
    if queue.status == "cancelled":
        return queue

    state = evaluate_queue_completion_state(db, queue=queue)
    if queue.status == "completed" or state["is_completed_valid"]:
        raise AppError(
            status_code=409,
            code="REVIEW_QUEUE_ALREADY_COMPLETED",
            message="Completed independent review sessions cannot be cancelled.",
        )

    queue.status = "cancelled"
    db.commit()
    db.refresh(queue)
    return queue


def submit_direct_qc_review(
    db: Session,
    *,
    run_id: str,
    case_execution_id: str,
    project_id: str,
    user: User,
    human_verdict: str,
    reason: str,
    notes: str = "",
    expected_review_count: int | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Record an append-only Direct QC verdict on an ordinary run without blind review (R06, AC03).

    - Blocked if this user has an active pending blind item for this case_execution_id.
    - Never mutates frozen AI EvaluationResult / EvaluationJob.
    - Stored with queue_item_id=None, review_kind='direct_qc', is_original_blind=False so it is
      never counted in independent blind Agreement / Calibration / OJT Gate metrics.
    """
    verdict_norm = human_verdict.upper().strip()
    if verdict_norm not in VALID_HUMAN_VERDICTS:
        raise AppError(
            status_code=422,
            code="INVALID_HUMAN_VERDICT",
            message=(
                f"Invalid human_verdict '{human_verdict}'. "
                "Allowed: PASS, FAIL, UNKNOWN, EXCLUDED."
            ),
        )

    case_exec = (
        db.execute(
            select(CaseExecution)
            .where(CaseExecution.id == case_execution_id, CaseExecution.run_id == run_id)
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if case_exec is None:
        raise AppError(
            status_code=404,
            code="CASE_EXECUTION_NOT_FOUND",
            message="Case execution not found for this run.",
        )

    locked_ids = get_blind_locked_case_ids_for_user(db, run_id=run_id, user_id=user.id)
    if case_execution_id in locked_ids:
        raise AppError(
            status_code=409,
            code="BLIND_REVIEW_ACTIVE",
            message=(
                "Cannot submit Direct QC while you have an active pending blind review "
                "for this case. Complete or withdraw from the blind session first."
            ),
        )

    if idempotency_key:
        existing_idem = (
            db.execute(
                select(HumanReview).where(
                    HumanReview.case_execution_id == case_execution_id,
                    HumanReview.reviewer_user_id == user.id,
                    HumanReview.review_kind == "direct_qc",
                    HumanReview.idempotency_key == idempotency_key,
                )
            )
            .scalars()
            .first()
        )
        if existing_idem is not None:
            return {
                **_serialize_review(existing_idem),
                "provenance": "direct_qc",
                "counts_toward_independent_agreement": False,
                "idempotent_reused": True,
            }

    existing_count = int(
        db.execute(
            select(func.count(HumanReview.id)).where(
                HumanReview.case_execution_id == case_execution_id,
                HumanReview.review_kind == "direct_qc",
            )
        ).scalar_one()
        or 0
    )
    if expected_review_count is not None and existing_count != expected_review_count:
        raise AppError(
            status_code=409,
            code="DIRECT_QC_VERSION_CONFLICT",
            message=(
                f"Direct QC history changed (expected {expected_review_count}, "
                f"current {existing_count}). Please reload and retry."
            ),
        )

    eval_job = (
        db.execute(
            select(EvaluationJob)
            .where(EvaluationJob.run_id == run_id, EvaluationJob.is_current.is_(True))
            .order_by(EvaluationJob.evaluation_attempt_no.desc())
        )
        .scalars()
        .first()
    )
    ai_verdict, ai_reason, ai_score = _resolve_case_ai_verdict(
        db,
        evaluation_job_id=eval_job.id if eval_job else None,
        case_execution_id=case_execution_id,
    )
    ev_snapshot, ev_hash = _compute_evidence_snapshot(db, case_execution=case_exec)

    review = HumanReview(
        queue_item_id=None,
        project_id=project_id,
        run_id=run_id,
        case_execution_id=case_execution_id,
        reviewer_user_id=user.id,
        reviewer_name=user.username,
        review_kind="direct_qc",
        is_original_blind=False,
        human_verdict=verdict_norm,
        reason=reason.strip(),
        notes=notes.strip(),
        idempotency_key=idempotency_key,
        ai_verdict_at_submit=ai_verdict,
        ai_reason_at_submit=ai_reason,
        ai_score_at_submit=ai_score,
        evidence_snapshot_json=json.dumps(ev_snapshot, separators=(",", ":")),
        evidence_snapshot_hash=ev_hash,
        submitted_at=_utcnow(),
    )
    db.add(review)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if idempotency_key:
            existing_idem = (
                db.execute(
                    select(HumanReview).where(
                        HumanReview.case_execution_id == case_execution_id,
                        HumanReview.reviewer_user_id == user.id,
                        HumanReview.review_kind == "direct_qc",
                        HumanReview.idempotency_key == idempotency_key,
                    )
                )
                .scalars()
                .first()
            )
            if existing_idem is not None:
                return {
                    **_serialize_review(existing_idem),
                    "provenance": "direct_qc",
                    "counts_toward_independent_agreement": False,
                    "idempotent_reused": True,
                }
        raise AppError(
            status_code=409,
            code="DIRECT_QC_VERSION_CONFLICT",
            message="Concurrent direct QC write conflict. Please reload and retry.",
        ) from exc
    db.refresh(review)
    return {
        **_serialize_review(review),
        "provenance": "direct_qc",
        "counts_toward_independent_agreement": False,
        "idempotent_reused": False,
    }


def list_run_direct_qc_reviews(
    db: Session,
    *,
    run_id: str,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Return append-only Direct QC review history grouped by case_execution_id.

    Omits records belonging to cases currently blind-locked for user_id (B02).
    """
    locked_ids = (
        get_blind_locked_case_ids_for_user(db, run_id=run_id, user_id=user_id)
        if user_id
        else set()
    )
    rows = (
        db.execute(
            select(HumanReview)
            .where(
                HumanReview.run_id == run_id,
                HumanReview.review_kind == "direct_qc",
            )
            .order_by(HumanReview.submitted_at.asc(), HumanReview.created_at.asc())
        )
        .scalars()
        .all()
    )
    by_case: dict[str, list[dict[str, Any]]] = {}
    visible_count = 0
    for r in rows:
        if r.case_execution_id in locked_ids:
            continue
        entry = {
            **_serialize_review(r),
            "provenance": "direct_qc",
            "counts_toward_independent_agreement": False,
        }
        by_case.setdefault(r.case_execution_id, []).append(entry)
        visible_count += 1
    return {
        "run_id": run_id,
        "by_case": by_case,
        "total_records": visible_count,
        "blind_masked_cases": len(locked_ids),
    }
