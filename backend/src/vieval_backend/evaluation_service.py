"""Phase 5 Hybrid Evaluation Service: profiles, durable jobs, idempotency, workers (R01-R10).

Strictly separated from target execution — zero chatbot replay ever.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.errors import AppError
from vieval_backend.models import (
    CaseExecution,
    EvaluationJob,
    EvaluationResult,
    EvaluatorProfile,
    OutboxEvent,
    Project,
    ProjectProviderAllowlist,
    ProviderProfile,
    Run,
    TestTurn,
    TurnAttempt,
    TurnExecution,
    TurnTraceEvidence,
)
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.evaluation_engine import (
    DEFAULT_EVALUATOR_REGISTRY,
    EvaluatorProfileConfig,
    aggregate_case_verdict,
    aggregate_run_summary,
    canonical_eval_hash,
    evaluate_turn_criteria,
)
from vieval_core.interfaces import CriterionResult, EvaluationContext

logger = logging.getLogger("vieval_backend.evaluation")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _lock_row(db: Session, model: Any, pk_col: Any, pk_val: Any) -> Any:
    stmt = select(model).where(pk_col == pk_val).execution_options(populate_existing=True)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()


def create_evaluator_profile(
    db: Session,
    *,
    project_id: str,
    user_id: str,
    name: str,
    description: str,
    config: dict[str, Any],
) -> EvaluatorProfile:
    """Create a new versioned immutable EvaluatorProfile (R01, R05, EV09)."""
    proj = db.get(Project, project_id)
    if proj is None:
        raise AppError(status_code=404, code="PROJECT_NOT_FOUND", message="Project not found.")

    validated = EvaluatorProfileConfig.model_validate({**config, "profile_name": name})
    max_ver = db.execute(
        select(func.max(EvaluatorProfile.version_number)).where(
            EvaluatorProfile.project_id == project_id,
            EvaluatorProfile.name == name,
        )
    ).scalar_one_or_none()
    next_ver = int(max_ver or 0) + 1
    cfg_dump = validated.model_dump(mode="json")
    cfg_hash = canonical_eval_hash(cfg_dump)

    row = EvaluatorProfile(
        id=str(uuid.uuid4()),
        project_id=project_id,
        name=name,
        version_number=next_ver,
        description=description,
        judge_enabled_default=bool(validated.judge_enabled),
        config_json=json.dumps(cfg_dump, ensure_ascii=False, sort_keys=True),
        config_hash=cfg_hash,
        is_active=True,
        created_by=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_evaluator_profiles(db: Session, *, project_id: str) -> list[EvaluatorProfile]:
    return list(
        db.execute(
            select(EvaluatorProfile)
            .where(EvaluatorProfile.project_id == project_id, EvaluatorProfile.is_active.is_(True))
            .order_by(EvaluatorProfile.created_at.desc())
        )
        .scalars()
        .all()
    )


def _resolve_judge_provider_status(
    db: Session,
    *,
    project_id: str,
    provider_profile_id: str | None,
    requested_model_id: str | None,
) -> tuple[bool, str | None, str | None]:
    """Verify provider profile via allowlist & discovered catalog (R04: no manual arbitrary IDs)."""
    if not provider_profile_id:
        return False, None, "JUDGE_PROVIDER_NOT_SELECTED"

    allow = db.execute(
        select(ProjectProviderAllowlist).where(
            ProjectProviderAllowlist.project_id == project_id,
            ProjectProviderAllowlist.provider_profile_id == provider_profile_id,
        )
    ).scalar_one_or_none()
    if allow is None:
        return False, None, "JUDGE_PROVIDER_NOT_ALLOWLISTED"

    pp = db.get(ProviderProfile, provider_profile_id)
    if pp is None or not pp.is_enabled:
        return False, None, "JUDGE_PROVIDER_DISABLED_OR_MISSING"

    # Discover judge_eligible models from catalog (never accept arbitrary unverified model IDs!)
    catalog_raw = json.loads(pp.discovered_catalog_json or "[]")
    discovered_ids: set[str] = set()
    if isinstance(catalog_raw, list):
        for item in catalog_raw:
            if isinstance(item, dict):
                mid = str(item.get("id") or item.get("model_id") or "").strip()
                eligible = item.get("judge_eligible", True)
                if mid and eligible:
                    discovered_ids.add(mid)
    elif isinstance(catalog_raw, dict) and isinstance(catalog_raw.get("models"), list):
        for item in catalog_raw["models"]:
            if isinstance(item, dict):
                mid = str(item.get("id") or item.get("model_id") or "").strip()
                eligible = item.get("judge_eligible", True)
                if mid and eligible:
                    discovered_ids.add(mid)

    if pp.selected_model_id:
        discovered_ids.add(pp.selected_model_id)

    chosen = requested_model_id or pp.selected_model_id
    if not chosen:
        return False, None, "JUDGE_MODEL_NOT_DISCOVERED"
    if discovered_ids and chosen not in discovered_ids:
        return False, None, "JUDGE_MODEL_NOT_IN_DISCOVERED_CATALOG"

    allowed_models_raw = json.loads(allow.allowed_model_ids_json or "[]")
    if (
        isinstance(allowed_models_raw, list)
        and allowed_models_raw
        and chosen not in allowed_models_raw
    ):
        return False, None, "JUDGE_MODEL_NOT_ALLOWLISTED"

    return True, chosen, None


def create_evaluation_job(
    db: Session,
    *,
    run_id: str,
    user_id: str,
    evaluator_profile_id: str | None = None,
    inline_config: dict[str, Any] | None = None,
    judge_enabled: bool = False,
    judge_provider_profile_id: str | None = None,
    judge_model_id: str | None = None,
    force_re_evaluate: bool = False,
) -> tuple[EvaluationJob, bool]:
    """Create & enqueue a durable EvaluationJob via Outbox (idempotent, zero target replay)."""
    run = _lock_row(db, Run, Run.id, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")

    profile_row: EvaluatorProfile | None = None
    if evaluator_profile_id:
        profile_row = db.get(EvaluatorProfile, evaluator_profile_id)
        if profile_row is None or profile_row.project_id != run.project_id:
            raise AppError(
                status_code=404,
                code="EVALUATOR_PROFILE_NOT_FOUND",
                message="Evaluator profile not found in this project.",
            )
        raw_cfg = json.loads(profile_row.config_json or "{}")
    elif inline_config is not None:
        raw_cfg = dict(inline_config)
    else:
        raise AppError(
            status_code=400,
            code="EVALUATOR_CONFIG_REQUIRED",
            message="Either evaluator_profile_id or inline_config is required.",
        )

    eff_judge = bool(judge_enabled)
    eff_provider = judge_provider_profile_id or raw_cfg.get("judge_provider_profile_id")
    eff_model = judge_model_id or raw_cfg.get("judge_model_id")
    merged_cfg = EvaluatorProfileConfig.model_validate(
        {
            **raw_cfg,
            "judge_enabled": eff_judge,
            "judge_provider_profile_id": eff_provider,
            "judge_model_id": eff_model,
        }
    )
    frozen_dict = merged_cfg.model_dump(mode="json")
    cfg_hash = canonical_eval_hash(frozen_dict)

    # DB-authoritative idempotency: reuse existing job for same (run_id, config_hash) unless forced
    existing_jobs = list(
        db.execute(
            select(EvaluationJob)
            .where(EvaluationJob.run_id == run_id)
            .order_by(EvaluationJob.evaluation_attempt_no.desc())
        )
        .scalars()
        .all()
    )
    if not force_re_evaluate:
        for ej in existing_jobs:
            if ej.config_hash == cfg_hash and ej.status in {"queued", "running", "completed"}:
                return ej, True

    # Mark prior jobs non-current while preserving immutable history (R10)
    for ej in existing_jobs:
        if ej.is_current:
            ej.is_current = False

    next_attempt_no = (existing_jobs[0].evaluation_attempt_no + 1) if existing_jobs else 1
    job = EvaluationJob(
        id=str(uuid.uuid4()),
        project_id=run.project_id,
        run_id=run.id,
        evaluator_profile_id=profile_row.id if profile_row else None,
        evaluation_attempt_no=next_attempt_no,
        is_current=True,
        status="queued",
        frozen_config_json=json.dumps(frozen_dict, ensure_ascii=False, sort_keys=True),
        config_hash=cfg_hash,
        judge_enabled=eff_judge,
        judge_provider_profile_id=str(eff_provider) if eff_provider else None,
        judge_model_id=str(eff_model) if eff_model else None,
        same_model_disclosure=False,
        created_by=user_id,
    )
    db.add(job)
    db.flush()

    # Durable transactional outbox event for Dramatiq EVALUATION_QUEUE (R09)
    outbox = OutboxEvent(
        run_id=run.id,
        queue_name="evaluation_jobs",
        payload_json=json.dumps(
            {"kind": "evaluate_run", "evaluation_job_id": job.id, "run_id": run.id}
        ),
        dedupe_key=f"eval_job:{job.id}:attempt:{job.evaluation_attempt_no}",
    )
    db.add(outbox)
    db.commit()
    db.refresh(job)
    return job, False


def execute_evaluation_job_sync(
    db: Session,
    *,
    evaluation_job_id: str,
    worker_id: str = "eval-worker-local",
    lease_duration_sec: int = 90,
) -> dict[str, Any]:
    """Claim lease, evaluate turns/cases/conversations offline (0 replay), persist evidence."""
    job = _lock_row(db, EvaluationJob, EvaluationJob.id, evaluation_job_id)
    if job is None:
        return {"status": "not_found", "evaluation_job_id": evaluation_job_id}
    if job.status in {"completed", "failed"}:
        return {"status": "already_terminal", "job_status": job.status, "evaluation_job_id": job.id}

    now = _utcnow()
    if job.status == "running" and job.lease_expires_at is not None:
        exp = (
            job.lease_expires_at
            if job.lease_expires_at.tzinfo
            else job.lease_expires_at.replace(tzinfo=UTC)
        )
        if exp > now:
            return {"status": "already_leased", "evaluation_job_id": job.id}

    # Claim monotonic lease
    job.status = "running"
    job.lease_owner = worker_id
    job.lease_epoch += 1
    job.lease_expires_at = now + timedelta(seconds=lease_duration_sec)
    job.attempt_count += 1
    claimed_epoch = job.lease_epoch
    db.commit()

    try:
        run = db.get(Run, job.run_id)
        if run is None:
            raise ValueError("Run not found for evaluation job.")

        profile = EvaluatorProfileConfig.model_validate(json.loads(job.frozen_config_json or "{}"))
        run_snap = json.loads(run.config_snapshot_json or "{}")
        target_snap = run_snap.get("target_version") or {}
        target_caps = AdapterCapabilities.model_validate(target_snap.get("capabilities") or {})
        target_model_id = str(target_snap.get("config_non_secret", {}).get("model") or "") or None

        # Resolve provider profile for optional mock judge (R04)
        provider_ok = False
        resolved_model = profile.judge_model_id
        if profile.judge_enabled:
            provider_ok, resolved_model, _err = _resolve_judge_provider_status(
                db,
                project_id=job.project_id,
                provider_profile_id=profile.judge_provider_profile_id,
                requested_model_id=profile.judge_model_id,
            )
            profile.judge_model_id = resolved_model

        same_model = bool(
            profile.judge_enabled
            and resolved_model
            and target_model_id
            and resolved_model.casefold() == target_model_id.casefold()
        )

        cases = list(
            db.execute(
                select(CaseExecution)
                .where(CaseExecution.run_id == run.id)
                .order_by(CaseExecution.external_case_key.asc())
            )
            .scalars()
            .all()
        )
        turns = list(
            db.execute(
                select(TurnExecution)
                .where(TurnExecution.run_id == run.id)
                .order_by(TurnExecution.case_execution_id.asc(), TurnExecution.turn_index.asc())
            )
            .scalars()
            .all()
        )
        turns_by_case: dict[str, list[TurnExecution]] = {}
        for t in turns:
            turns_by_case.setdefault(t.case_execution_id, []).append(t)

        # Load test turns for expected_behavior / expected_output / preconditions
        tt_ids = [t.test_turn_id for t in turns if t.test_turn_id]
        tt_map: dict[str, TestTurn] = {}
        if tt_ids:
            for tt in db.execute(select(TestTurn).where(TestTurn.id.in_(tt_ids))).scalars().all():
                tt_map[tt.id] = tt

        # Load latest TurnAttempt per turn for exact per-turn session_id
        turn_ids = [t.id for t in turns]
        attempt_session_map: dict[str, str] = {}
        if turn_ids:
            for ta in (
                db.execute(
                    select(TurnAttempt)
                    .where(TurnAttempt.turn_execution_id.in_(turn_ids))
                    .order_by(TurnAttempt.attempt_no.asc())
                )
                .scalars()
                .all()
            ):
                attempt_session_map[ta.turn_execution_id] = ta.session_id

        # Load current P4.2 TurnTraceEvidence strictly scoped to this run (never cross-session!)
        trace_map: dict[str, TurnTraceEvidence] = {}
        if turn_ids:
            for te_ev in (
                db.execute(
                    select(TurnTraceEvidence).where(
                        TurnTraceEvidence.run_id == run.id,
                        TurnTraceEvidence.is_current.is_(True),
                    )
                )
                .scalars()
                .all()
            ):
                trace_map[te_ev.turn_execution_id] = te_ev

        conv_specs = [c for c in profile.criteria if c.enabled and c.scope == "conversation"]
        result_rows: list[EvaluationResult] = []
        case_verdicts_for_run: list[dict[str, Any]] = []

        for ce in cases:
            ce_turns = turns_by_case.get(ce.id, [])
            turn_aggs: list[dict[str, Any]] = []
            conv_turn_records: list[dict[str, Any]] = []

            for te in ce_turns:
                tt_row: TestTurn | None = tt_map.get(te.test_turn_id) if te.test_turn_id else None
                preconds = json.loads(tt_row.preconditions_json or "{}") if tt_row else {}
                has_reset = bool(
                    isinstance(preconds, dict)
                    and (
                        preconds.get("has_reset_marker")
                        or preconds.get("session_policy") == "new_session"
                        or "$RESET" in str(preconds.get("raw", ""))
                    )
                )
                turn_sess = attempt_session_map.get(te.id, ce.session_id)
                conv_turn_records.append(
                    {
                        "turn_index": te.turn_index,
                        "session_id": turn_sess,
                        "has_reset_marker": has_reset,
                        "execution_status": te.status,
                        "response_text": te.response_preview,
                    }
                )

                trace_row = trace_map.get(te.id)
                norm_trace: dict[str, Any] | None = None
                if trace_row is not None and trace_row.status in {
                    "collected",
                    "partial",
                    "imported_offline",
                }:
                    parsed_ev = json.loads(trace_row.normalized_evidence_json or "{}")
                    if isinstance(parsed_ev, dict):
                        norm_trace = {**parsed_ev, "_trace_status": trace_row.status}
                elif trace_row is not None:
                    norm_trace = {"_trace_status": trace_row.status}

                exp_out = (
                    json.loads(tt_row.expected_output_json)
                    if (tt_row and tt_row.expected_output_json)
                    else None
                )
                ctx = EvaluationContext(
                    case_id=ce.external_case_key,
                    turn_index=te.turn_index,
                    user_input=json.loads(te.resolved_input_json or "{}"),
                    bot_response=te.response_preview,
                    expected_behavior=tt_row.expected_behavior if tt_row else None,
                    expected_output=exp_out,
                    normalized_trace=norm_trace,
                    capabilities=target_caps,
                )
                crit_results, turn_agg = evaluate_turn_criteria(
                    context=ctx,
                    profile=profile,
                    execution_status=te.status,
                    provider_available=provider_ok,
                    target_model_id=target_model_id,
                )
                turn_aggs.append(turn_agg)

                provenance_base = {
                    "run_id": run.id,
                    "case_execution_id": ce.id,
                    "turn_execution_id": te.id,
                    "session_id": turn_sess,
                    "execution_status": te.status,
                    "trace_evidence_id": trace_row.id if trace_row else None,
                    "trace_status": trace_row.status if trace_row else te.trace_status,
                    "config_hash": job.config_hash,
                    "judge_enabled": profile.judge_enabled,
                    "judge_model_id": resolved_model if profile.judge_enabled else None,
                    "same_model_disclosure": same_model,
                    "separated_from_expected_and_observed": True,
                }

                for cr in crit_results:
                    result_rows.append(
                        EvaluationResult(
                            id=str(uuid.uuid4()),
                            evaluation_job_id=job.id,
                            run_id=run.id,
                            case_execution_id=ce.id,
                            turn_execution_id=te.id,
                            scope="criterion",
                            criterion_code=cr.criterion_code,
                            evaluator_kind=cr.evaluator_kind,
                            evaluator_version="1.0.0",
                            requirement_level=cr.requirement_level,
                            verdict=cr.verdict,
                            numeric_score=cr.numeric_score,
                            categorical_label=cr.categorical_label,
                            reason=cr.reason,
                            reason_code=cr.reason_code,
                            evidence_json=json.dumps(cr.evidence, ensure_ascii=False),
                            provenance_json=json.dumps(provenance_base, ensure_ascii=False),
                        )
                    )

                result_rows.append(
                    EvaluationResult(
                        id=str(uuid.uuid4()),
                        evaluation_job_id=job.id,
                        run_id=run.id,
                        case_execution_id=ce.id,
                        turn_execution_id=te.id,
                        scope="turn",
                        criterion_code="__turn_aggregate__",
                        evaluator_kind="deterministic",
                        evaluator_version="1.0.0",
                        requirement_level="required",
                        verdict=str(turn_agg["verdict"]),
                        numeric_score=turn_agg.get("numeric_score"),
                        categorical_label=None,
                        reason=str(turn_agg.get("reason", "")),
                        reason_code=turn_agg.get("reason_code"),
                        evidence_json="[]",
                        provenance_json=json.dumps(provenance_base, ensure_ascii=False),
                    )
                )

            # Conversation-scope criteria (R08: $RESET isolation & multi-turn completion)
            conv_results: list[CriterionResult] = []
            if conv_specs:
                conv_ctx = EvaluationContext(
                    case_id=ce.external_case_key,
                    user_input="conversation",
                    normalized_trace={"_conversation_turns": conv_turn_records},
                    capabilities=target_caps,
                )
                for cs in conv_specs:
                    ev = DEFAULT_EVALUATOR_REGISTRY.build(cs)
                    cr = ev.evaluate(conv_ctx)
                    conv_results.append(cr)
                    result_rows.append(
                        EvaluationResult(
                            id=str(uuid.uuid4()),
                            evaluation_job_id=job.id,
                            run_id=run.id,
                            case_execution_id=ce.id,
                            turn_execution_id=None,
                            scope="conversation",
                            criterion_code=cr.criterion_code,
                            evaluator_kind=cr.evaluator_kind,
                            evaluator_version=cs.evaluator_version,
                            requirement_level=cr.requirement_level,
                            verdict=cr.verdict,
                            numeric_score=cr.numeric_score,
                            categorical_label=cr.categorical_label,
                            reason=cr.reason,
                            reason_code=cr.reason_code,
                            evidence_json=json.dumps(cr.evidence, ensure_ascii=False),
                            provenance_json=json.dumps(
                                {
                                    "run_id": run.id,
                                    "case_execution_id": ce.id,
                                    "config_hash": job.config_hash,
                                },
                                ensure_ascii=False,
                            ),
                        )
                    )

            case_agg = aggregate_case_verdict(turn_aggs, conv_results)
            case_verdicts_for_run.append(case_agg)
            result_rows.append(
                EvaluationResult(
                    id=str(uuid.uuid4()),
                    evaluation_job_id=job.id,
                    run_id=run.id,
                    case_execution_id=ce.id,
                    turn_execution_id=None,
                    scope="case",
                    criterion_code="__case_aggregate__",
                    evaluator_kind="deterministic",
                    evaluator_version="1.0.0",
                    requirement_level="required",
                    verdict=str(case_agg["verdict"]),
                    numeric_score=case_agg.get("numeric_score"),
                    categorical_label=None,
                    reason=str(case_agg.get("reason", "")),
                    reason_code=case_agg.get("reason_code"),
                    evidence_json="[]",
                    provenance_json=json.dumps(
                        {
                            "run_id": run.id,
                            "case_execution_id": ce.id,
                            "config_hash": job.config_hash,
                        },
                        ensure_ascii=False,
                    ),
                )
            )

        run_summary = aggregate_run_summary(case_verdicts_for_run)
        run_summary["judge_enabled"] = profile.judge_enabled
        run_summary["judge_model_id"] = resolved_model if profile.judge_enabled else None
        run_summary["same_model_disclosure"] = same_model
        run_summary["chatbot_replayed"] = False

        # Re-lock job and verify monotonic lease epoch before committing immutable results
        job_commit = _lock_row(db, EvaluationJob, EvaluationJob.id, evaluation_job_id)
        if job_commit is None or job_commit.lease_epoch != claimed_epoch:
            return {"status": "stale_lease_ignored", "evaluation_job_id": evaluation_job_id}

        db.add_all(result_rows)
        job_commit.status = "completed"
        job_commit.judge_model_id = resolved_model
        job_commit.same_model_disclosure = same_model
        job_commit.summary_json = json.dumps(run_summary, ensure_ascii=False)
        job_commit.completed_at = _utcnow()
        job_commit.lease_owner = None
        job_commit.lease_expires_at = None
        db.commit()

        return {
            "status": "completed",
            "evaluation_job_id": job_commit.id,
            "summary": run_summary,
            "results_count": len(result_rows),
        }
    except Exception as exc:
        job_err = _lock_row(db, EvaluationJob, EvaluationJob.id, evaluation_job_id)
        if job_err is not None and job_err.lease_epoch == claimed_epoch:
            job_err.status = "failed"
            job_err.error_code = "EVALUATION_JOB_FAILED"
            job_err.error_message = f"{type(exc).__name__}: {exc}"[:1000]
            job_err.lease_owner = None
            job_err.lease_expires_at = None
            db.commit()
        return {"status": "failed", "evaluation_job_id": evaluation_job_id, "error": str(exc)}


def get_run_evaluation_overview(db: Session, *, run_id: str) -> dict[str, Any]:
    """Return latest + historical evaluation jobs and case/turn/criterion results for UI."""
    jobs = list(
        db.execute(
            select(EvaluationJob)
            .where(EvaluationJob.run_id == run_id)
            .order_by(EvaluationJob.evaluation_attempt_no.desc())
        )
        .scalars()
        .all()
    )
    if not jobs:
        return {
            "run_id": run_id,
            "has_evaluation": False,
            "latest_job": None,
            "jobs": [],
            "case_results": {},
            "turn_results": {},
            "criteria_by_turn": {},
            "conversation_criteria_by_case": {},
        }

    latest = jobs[0]
    res_rows = list(
        db.execute(
            select(EvaluationResult)
            .where(EvaluationResult.evaluation_job_id == latest.id)
            .order_by(EvaluationResult.created_at.asc())
        )
        .scalars()
        .all()
    )

    case_results: dict[str, dict[str, Any]] = {}
    turn_results: dict[str, dict[str, Any]] = {}
    criteria_by_turn: dict[str, list[dict[str, Any]]] = {}
    conv_by_case: dict[str, list[dict[str, Any]]] = {}

    for r in res_rows:
        item = {
            "id": r.id,
            "scope": r.scope,
            "criterion_code": r.criterion_code,
            "evaluator_kind": r.evaluator_kind,
            "evaluator_version": r.evaluator_version,
            "requirement_level": r.requirement_level,
            "verdict": r.verdict,
            "numeric_score": r.numeric_score,
            "categorical_label": r.categorical_label,
            "reason": r.reason,
            "reason_code": r.reason_code,
            "evidence": json.loads(r.evidence_json or "[]"),
            "provenance": json.loads(r.provenance_json or "{}"),
        }
        if r.scope == "case" and r.case_execution_id:
            case_results[r.case_execution_id] = item
        elif r.scope == "turn" and r.turn_execution_id:
            turn_results[r.turn_execution_id] = item
        elif r.scope == "criterion" and r.turn_execution_id:
            criteria_by_turn.setdefault(r.turn_execution_id, []).append(item)
        elif r.scope == "conversation" and r.case_execution_id:
            conv_by_case.setdefault(r.case_execution_id, []).append(item)

    def _ser_job(j: EvaluationJob) -> dict[str, Any]:
        return {
            "id": j.id,
            "run_id": j.run_id,
            "evaluator_profile_id": j.evaluator_profile_id,
            "evaluation_attempt_no": j.evaluation_attempt_no,
            "is_current": j.is_current,
            "status": j.status,
            "config_hash": j.config_hash,
            "judge_enabled": j.judge_enabled,
            "judge_provider_profile_id": j.judge_provider_profile_id,
            "judge_model_id": j.judge_model_id,
            "same_model_disclosure": j.same_model_disclosure,
            "attempt_count": j.attempt_count,
            "summary": json.loads(j.summary_json or "{}"),
            "error_code": j.error_code,
            "error_message": j.error_message,
            "created_at": j.created_at.isoformat() if j.created_at else None,
            "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        }

    return {
        "run_id": run_id,
        "has_evaluation": True,
        "latest_job": _ser_job(latest),
        "jobs": [_ser_job(j) for j in jobs],
        "case_results": case_results,
        "turn_results": turn_results,
        "criteria_by_turn": criteria_by_turn,
        "conversation_criteria_by_case": conv_by_case,
    }


def reconcile_evaluation_jobs(
    db: Session,
    *,
    dispatch_fn: Any,
    max_attempts: int = 3,
) -> int:
    """Re-dispatch queued or stale-leased EvaluationJobs after Redis loss/worker crash (R09)."""
    now = _utcnow()
    reconciled = 0
    jobs = list(
        db.execute(select(EvaluationJob).where(EvaluationJob.status.in_(["queued", "running"])))
        .scalars()
        .all()
    )
    for j in jobs:
        if j.status == "running":
            exp = j.lease_expires_at
            if exp is not None:
                exp_utc = exp if exp.tzinfo else exp.replace(tzinfo=UTC)
                if exp_utc > now:
                    continue
            if j.attempt_count >= max_attempts:
                j.status = "failed"
                j.error_code = "EVALUATION_MAX_RETRIES_EXHAUSTED"
                j.error_message = f"Exceeded bounded retries ({max_attempts}) after stale lease."
                j.lease_owner = None
                j.lease_expires_at = None
                db.commit()
                continue
            j.status = "queued"
            j.lease_owner = None
            j.lease_expires_at = None
            db.commit()
        try:
            dispatch_fn(
                "evaluation_jobs",
                {"kind": "evaluate_run", "evaluation_job_id": j.id, "run_id": j.run_id},
            )
            reconciled += 1
        except Exception as exc:
            logger.warning("Deferred evaluation job %s dispatch: %s", j.id, type(exc).__name__)
            continue
    return reconciled
