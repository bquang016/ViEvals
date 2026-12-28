"""Phase 5 Hybrid Evaluation Engine REST endpoints (/api/v1)."""

from __future__ import annotations

import json
import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from vieval_backend.config import Settings
from vieval_backend.deps import (
    get_app_settings,
    get_current_auth,
    get_db,
    get_secret_store,
    require_session_csrf,
)
from vieval_backend.errors import AppError
from vieval_backend.evaluation_service import (
    _resolve_judge_provider_status,
    create_evaluation_job,
    create_evaluator_profile,
    execute_evaluation_job_sync,
    get_run_evaluation_overview,
    list_evaluator_profiles,
)
from vieval_backend.models import EvaluationJob, EvaluatorProfile, Project, Run, User, UserSession
from vieval_core.evaluation_engine import (
    EvaluatorProfileConfig,
    aggregate_case_verdict,
    build_builtin_evaluator_templates,
    evaluate_scoped_criteria,
    evaluate_turn_criteria,
)
from vieval_core.interfaces import EvaluationContext
from vieval_core.secrets import AesGcmSecretStore

logger = logging.getLogger("vieval_backend.evaluations")
router = APIRouter(tags=["evaluations"])


class EvaluatorProfileCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    config: dict[str, Any]


class EvaluatorDryTestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config: dict[str, Any]
    user_input: Any = "Sample question"
    bot_response: Any = "Sample answer"
    expected_behavior: str | None = None
    expected_output: Any = None
    normalized_trace: dict[str, Any] | None = None
    execution_status: str = "completed"


class RunEvaluateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluator_profile_id: str | None = None
    inline_config: dict[str, Any] | None = None
    judge_enabled: bool = False
    judge_mode: Literal["off", "mock", "live"] | None = None
    judge_provider_profile_id: str | None = None
    judge_model_id: str | None = None
    fee_warning_acknowledged: bool = False
    max_judge_requests: int | None = Field(default=None, ge=1, le=500)
    max_judge_cost_usd: float | None = Field(default=None, gt=0.0, le=50.0)
    max_output_tokens: int = Field(default=512, ge=64, le=2048)
    force_re_evaluate: bool = False
    execute_inline: bool = False


def _ensure_project_owner(db: Session, project_id: str, user_id: str) -> Project:
    proj = db.get(Project, project_id)
    if proj is None or proj.owner_id != user_id:
        raise AppError(status_code=404, code="PROJECT_NOT_FOUND", message="Project not found.")
    return proj


def _ensure_run_owner(db: Session, run_id: str, user_id: str) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
    _ensure_project_owner(db, run.project_id, user_id)
    return run


def _serialize_profile(row: EvaluatorProfile) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "name": row.name,
        "version_number": row.version_number,
        "description": row.description,
        "judge_enabled_default": row.judge_enabled_default,
        "config": json.loads(row.config_json or "{}"),
        "config_hash": row.config_hash,
        "is_active": row.is_active,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/projects/{project_id}/evaluators/templates")
def get_evaluator_templates(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    return {"templates": build_builtin_evaluator_templates()}


@router.get("/projects/{project_id}/evaluators")
def get_project_evaluators(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    rows = list_evaluator_profiles(db, project_id=project_id)
    return {"evaluators": [_serialize_profile(r) for r in rows]}


@router.post(
    "/projects/{project_id}/evaluators",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_session_csrf)],
)
def post_project_evaluator(
    project_id: str,
    body: EvaluatorProfileCreateIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    row = create_evaluator_profile(
        db,
        project_id=project_id,
        user_id=user.id,
        name=body.name,
        description=body.description,
        config=body.config,
    )
    return _serialize_profile(row)


@router.post(
    "/projects/{project_id}/evaluators/dry-test",
    dependencies=[Depends(require_session_csrf)],
)
def post_evaluator_dry_test(
    project_id: str,
    body: EvaluatorDryTestIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    profile = EvaluatorProfileConfig.model_validate(body.config)

    # Fail-closed provider check (IA501-04): never assume available without allowlist & catalog!
    provider_ok = False
    resolved_model: str | None = None
    judge_status_reason: str | None = None
    if profile.judge_enabled:
        provider_ok, resolved_model, judge_status_reason = _resolve_judge_provider_status(
            db,
            project_id=project_id,
            provider_profile_id=profile.judge_provider_profile_id,
            requested_model_id=profile.judge_model_id,
        )
        profile.judge_model_id = resolved_model if provider_ok else None

    ctx = EvaluationContext(
        case_id="dry-test-case",
        turn_index=1,
        user_input=body.user_input,
        bot_response=body.bot_response,
        expected_behavior=body.expected_behavior,
        expected_output=body.expected_output,
        normalized_trace=body.normalized_trace,
    )
    results, agg = evaluate_turn_criteria(
        context=ctx,
        profile=profile,
        execution_status=body.execution_status,
        provider_available=provider_ok,
    )
    case_res = evaluate_scoped_criteria(
        scope="case",
        context=ctx,
        profile=profile,
        provider_available=provider_ok,
    )
    conv_trace = dict(body.normalized_trace) if isinstance(body.normalized_trace, dict) else {}
    if "_conversation_turns" not in conv_trace:
        conv_trace["_conversation_turns"] = [
            {
                "turn_index": 1,
                "session_id": "dry-test-session",
                "has_reset_marker": False,
                "execution_status": body.execution_status,
                "response_text": body.bot_response,
            }
        ]
    conv_ctx = ctx.model_copy(update={"normalized_trace": conv_trace})
    conv_res = evaluate_scoped_criteria(
        scope="conversation",
        context=conv_ctx,
        profile=profile,
        provider_available=provider_ok,
    )
    all_results = results + case_res + conv_res
    if case_res or conv_res:
        agg = aggregate_case_verdict(
            [agg] if results else [],
            conversation_results=conv_res,
            case_results=case_res,
        )
    return {
        "zero_network_verified": True,
        "judge_mode": "offline_mock" if profile.judge_enabled else "disabled",
        "judge_provider_available": provider_ok,
        "judge_status_reason": judge_status_reason,
        "aggregate": agg,
        "criteria_results": [r.model_dump(mode="json") for r in all_results],
    }


@router.post(
    "/runs/{run_id}/evaluate",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_session_csrf)],
)
def post_evaluate_run(
    run_id: str,
    body: RunEvaluateIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_run_owner(db, run_id, user.id)
    job, idempotent_reused = create_evaluation_job(
        db,
        run_id=run_id,
        user_id=user.id,
        evaluator_profile_id=body.evaluator_profile_id,
        inline_config=body.inline_config,
        judge_enabled=body.judge_enabled,
        judge_mode=body.judge_mode,
        judge_provider_profile_id=body.judge_provider_profile_id,
        judge_model_id=body.judge_model_id,
        fee_warning_acknowledged=body.fee_warning_acknowledged,
        max_judge_requests=body.max_judge_requests,
        max_judge_cost_usd=body.max_judge_cost_usd,
        max_output_tokens=body.max_output_tokens,
        force_re_evaluate=body.force_re_evaluate,
        settings=settings,
        secret_store=secret_store,
    )
    if body.execute_inline and job.status == "queued":
        execute_evaluation_job_sync(
            db,
            evaluation_job_id=job.id,
            worker_id="api-inline-eval",
            artifact_root=settings.artifact_root,
            settings=settings,
            secret_store=secret_store,
        )
        db.refresh(job)
    else:
        # Best-effort immediate Dramatiq relay; Outbox reconciler guarantees durability
        try:
            from vieval_worker.actors import dispatch_outbox_to_dramatiq

            dispatch_outbox_to_dramatiq(
                "evaluation_jobs",
                {"kind": "evaluate_run", "evaluation_job_id": job.id, "run_id": run_id},
            )
        except Exception as exc:
            logger.debug("Immediate evaluation dispatch deferred to outbox: %s", type(exc).__name__)

    return {
        "evaluation_job_id": job.id,
        "run_id": job.run_id,
        "status": job.status,
        "evaluation_attempt_no": job.evaluation_attempt_no,
        "config_hash": job.config_hash,
        "judge_enabled": job.judge_enabled,
        "idempotent_reused": idempotent_reused,
        "summary": json.loads(job.summary_json or "{}"),
    }


@router.get("/runs/{run_id}/evaluations")
def get_run_evaluations(
    run_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_run_owner(db, run_id, user.id)
    return get_run_evaluation_overview(db, run_id=run_id, reviewer_user_id=user.id)


@router.get("/evaluation-jobs/{job_id}")
def get_evaluation_job(
    job_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    job = db.get(EvaluationJob, job_id)
    if job is None:
        raise AppError(status_code=404, code="EVALUATION_JOB_NOT_FOUND", message="Job not found.")
    _ensure_project_owner(db, job.project_id, user.id)
    return {
        "id": job.id,
        "run_id": job.run_id,
        "status": job.status,
        "evaluation_attempt_no": job.evaluation_attempt_no,
        "is_current": job.is_current,
        "config_hash": job.config_hash,
        "judge_enabled": job.judge_enabled,
        "judge_model_id": job.judge_model_id,
        "same_model_disclosure": job.same_model_disclosure,
        "attempt_count": job.attempt_count,
        "summary": json.loads(job.summary_json or "{}"),
        "error_code": job.error_code,
        "error_message": job.error_message,
    }
