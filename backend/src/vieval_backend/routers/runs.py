"""Phase 4.1 Runs REST API, Offline Import, Lifecycle Controls & Durable SSE Replay (R01-R26)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Callable
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.deps import (
    get_artifact_store,
    get_current_auth,
    get_db,
    get_owned_project,
    require_session_csrf,
)
from vieval_backend.errors import AppError
from vieval_backend.execution_service import (
    control_run,
    create_run_from_preflight,
    import_offline_run,
    preview_offline_import,
    relay_outbox_events,
    rerun_run,
    run_preflight,
    sweep_stale_leases,
)
from vieval_backend.models import (
    CaseExecution,
    Run,
    RunBudgetLedger,
    RunEvent,
    TestTurn,
    TurnAttempt,
    TurnExecution,
    User,
    UserSession,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.execution_engine import (
    DEFAULT_CONCURRENCY,
    DEFAULT_LEASE_DURATION_SEC,
    DEFAULT_LEASE_HEARTBEAT_SEC,
    DEFAULT_MAX_SAFE_RETRIES,
    DEFAULT_REPEATS,
    DEFAULT_REQUEST_TIMEOUT_SEC,
    DEFAULT_SSE_HEARTBEAT_SEC,
    TERMINAL_RUN_STATUSES,
    ExecutionPolicyConfig,
    OfflineImportMapping,
    RunMode,
)

logger = logging.getLogger("vieval_backend.runs")
router = APIRouter(tags=["runs"])


# --- Pydantic Schemas ---


class RunPolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concurrency_limit: int = Field(default=DEFAULT_CONCURRENCY, ge=1, le=20)
    request_timeout_sec: float = Field(default=DEFAULT_REQUEST_TIMEOUT_SEC, ge=1.0, le=120.0)
    max_safe_retries: int = Field(default=DEFAULT_MAX_SAFE_RETRIES, ge=0, le=5)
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


class RunPreflightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="Execution Run", min_length=1, max_length=200)
    dataset_version_id: str
    target_version_id: str | None = None
    run_mode: RunMode = "mock"
    suite_id: str | None = None
    selected_case_ids: list[str] | None = None
    trace_connector_id: str | None = None
    trace_extraction_profile_id: str | None = None
    policy: RunPolicyInput = Field(default_factory=RunPolicyInput)


class RunPreflightIssueOut(BaseModel):
    code: str
    message: str


class RunPreflightResponse(BaseModel):
    can_create: bool
    config_fingerprint: str
    preflight_token: str | None
    expires_at: str | None
    run_mode: str
    judge_enabled: bool
    expanded_cases: int
    planned_turns: int
    estimated_max_requests: int
    effective_max_requests: int
    cost_classification: str
    estimated_cost_usd: str | None
    manual_fixture_cases: list[str]
    blocking_issues: list[RunPreflightIssueOut]
    warnings: list[RunPreflightIssueOut]
    selection_meta: dict[str, Any]
    zero_network_verified: bool


class RunCreateRequest(RunPreflightRequest):
    preflight_token: str
    auto_start: bool = True


class RunBudgetLedgerOut(BaseModel):
    cost_classification: str
    execution_budget_cap_usd: str | None
    evaluation_budget_cap_usd: str | None
    total_budget_cap_usd: str | None
    max_requests: int
    max_concurrency: int
    active_concurrency: int
    peak_concurrency: int
    reserved_execution_usd: str
    actual_execution_usd: str
    reserved_evaluation_usd: str
    actual_evaluation_usd: str
    uncertain_reserved_usd: str
    reserved_requests: int
    completed_requests: int
    unknown_cost_requests_count: int


class RunSummaryOut(BaseModel):
    id: str
    project_id: str
    parent_run_id: str | None
    name: str
    run_mode: str
    status: str
    dataset_version_id: str
    target_version_id: str | None
    suite_id: str | None
    snapshot_hash: str
    judge_enabled: bool
    unknown_cost_opt_in: bool
    concurrency_limit: int
    request_timeout_sec: float
    max_safe_retries: int
    repeats: int
    total_cases: int
    total_turns: int
    completed_cases: int
    completed_turns: int
    error_turns: int
    blocked_turns: int
    uncertain_turns: int
    cancelled_turns: int
    last_event_seq: int
    started_at: str | None
    completed_at: str | None
    created_at: str
    updated_at: str


class RunDetailOut(RunSummaryOut):
    config_snapshot: dict[str, Any]
    offline_provenance: dict[str, Any] | None
    budget_ledger: RunBudgetLedgerOut | None


class RunListResponse(BaseModel):
    items: list[RunSummaryOut]
    total: int
    page: int
    page_size: int


class RunControlResponse(BaseModel):
    run: RunSummaryOut
    changed: bool
    outbox_published: int = 0
    outbox_failed: int = 0


class RunRerunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["errors", "blocked", "uncertain", "selected", "all", "failed"] = "errors"
    selected_case_ids: list[str] | None = None
    name: str | None = Field(default=None, max_length=200)
    auto_start: bool = True


class CaseExecutionOut(BaseModel):
    id: str
    run_id: str
    test_case_id: str
    external_case_key: str
    conversation_key: str
    repeat_index: int
    session_id: str
    reset_policy_applied: str
    fixture_status: str
    status: str
    total_turns: int = 0
    completed_turns: int = 0
    started_at: str | None
    completed_at: str | None


class CaseExecutionListResponse(BaseModel):
    items: list[CaseExecutionOut]
    total: int
    page: int
    page_size: int


class TurnAttemptOut(BaseModel):
    id: str
    attempt_no: int
    lease_epoch: int
    worker_id: str
    request_correlation_id: str
    target_version_id: str | None
    session_id: str
    outcome: str
    http_status: int | None
    latency_ms: float | None
    response_size_bytes: int | None
    parse_status: str
    raw_request_artifact_id: str | None
    raw_response_artifact_id: str | None
    usage_metadata: dict[str, Any] | None
    cost_usd: str | None
    error_code: str | None
    error_message: str | None
    started_at: str
    finished_at: str


class TurnExecutionOut(BaseModel):
    id: str
    run_id: str
    case_execution_id: str
    test_turn_id: str
    turn_index: int
    status: str
    idempotency_key: str
    request_fingerprint: str
    attempt_count: int
    lease_epoch: int
    stale_job_flag: bool
    session_continuity_status: str
    resolved_input: dict[str, Any]
    request_metadata: dict[str, Any]
    response_preview: str
    parse_status: str
    http_status: int | None
    latency_ms: float | None
    response_size_bytes: int | None
    usage_metadata: dict[str, Any] | None
    cost_usd: str | None
    cost_classification: str
    raw_request_artifact_id: str | None
    raw_response_artifact_id: str | None
    trace_ref_id: str | None
    trace_status: str
    external_verdict_raw: str | None
    external_verdict_provenance: str | None
    error_code: str | None
    error_message: str | None
    blocked_reason: str | None
    started_at: str | None
    completed_at: str | None
    attempts: list[TurnAttemptOut]


class RunEventOut(BaseModel):
    event_seq: int
    run_event_seq: int
    run_id: str
    event_type: str
    payload: dict[str, Any]
    created_at: str


class RunEventHistoryResponse(BaseModel):
    run_id: str
    run_status: str
    last_event_seq: int
    items: list[RunEventOut]


class OfflineImportPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_version_id: str
    filename: str = Field(min_length=1, max_length=255)
    file_format: Literal["json", "jsonl", "csv", "xlsx"]
    content_b64: str
    mapping: OfflineImportMapping = Field(default_factory=OfflineImportMapping)


class OfflineImportCommitRequest(OfflineImportPreviewRequest):
    name: str = Field(default="Offline Imported Run", min_length=1, max_length=200)
    provenance_label: str = Field(default="offline_import", max_length=120)


# --- Helpers ---


def _to_policy_config(inp: RunPolicyInput) -> ExecutionPolicyConfig:
    try:
        return ExecutionPolicyConfig.model_validate(inp.model_dump())
    except ValueError as exc:
        raise AppError(status_code=400, code="INVALID_RUN_POLICY", message=str(exc)) from exc


def _serialize_run_summary(run: Run) -> RunSummaryOut:
    return RunSummaryOut(
        id=run.id,
        project_id=run.project_id,
        parent_run_id=run.parent_run_id,
        name=run.name,
        run_mode=run.run_mode,
        status=run.status,
        dataset_version_id=run.dataset_version_id,
        target_version_id=run.target_version_id,
        suite_id=run.suite_id,
        snapshot_hash=run.snapshot_hash,
        judge_enabled=run.judge_enabled,
        unknown_cost_opt_in=run.unknown_cost_opt_in,
        concurrency_limit=run.concurrency_limit,
        request_timeout_sec=run.request_timeout_sec,
        max_safe_retries=run.max_safe_retries,
        repeats=run.repeats,
        total_cases=run.total_cases,
        total_turns=run.total_turns,
        completed_cases=run.completed_cases,
        completed_turns=run.completed_turns,
        error_turns=run.error_turns,
        blocked_turns=run.blocked_turns,
        uncertain_turns=run.uncertain_turns,
        cancelled_turns=run.cancelled_turns,
        last_event_seq=int(run.last_event_seq),
        started_at=run.started_at.isoformat() if run.started_at else None,
        completed_at=run.completed_at.isoformat() if run.completed_at else None,
        created_at=run.created_at.isoformat(),
        updated_at=run.updated_at.isoformat(),
    )


def _serialize_budget(ledger: RunBudgetLedger | None) -> RunBudgetLedgerOut | None:
    if ledger is None:
        return None
    return RunBudgetLedgerOut(
        cost_classification=ledger.cost_classification,
        execution_budget_cap_usd=(
            str(ledger.execution_budget_cap_usd)
            if ledger.execution_budget_cap_usd is not None
            else None
        ),
        evaluation_budget_cap_usd=(
            str(ledger.evaluation_budget_cap_usd)
            if ledger.evaluation_budget_cap_usd is not None
            else None
        ),
        total_budget_cap_usd=(
            str(ledger.total_budget_cap_usd) if ledger.total_budget_cap_usd is not None else None
        ),
        max_requests=ledger.max_requests,
        max_concurrency=ledger.max_concurrency,
        active_concurrency=ledger.active_concurrency,
        peak_concurrency=ledger.peak_concurrency,
        reserved_execution_usd=str(ledger.reserved_execution_usd),
        actual_execution_usd=str(ledger.actual_execution_usd),
        reserved_evaluation_usd=str(ledger.reserved_evaluation_usd),
        actual_evaluation_usd=str(ledger.actual_evaluation_usd),
        uncertain_reserved_usd=str(ledger.uncertain_reserved_usd),
        reserved_requests=ledger.reserved_requests,
        completed_requests=ledger.completed_requests,
        unknown_cost_requests_count=ledger.unknown_cost_requests_count,
    )


def _serialize_run_detail(db: Session, run: Run) -> RunDetailOut:
    ledger = db.get(RunBudgetLedger, run.id)
    summary = _serialize_run_summary(run)
    return RunDetailOut(
        **summary.model_dump(),
        config_snapshot=json.loads(run.config_snapshot_json or "{}"),
        offline_provenance=(
            json.loads(run.offline_provenance_json) if run.offline_provenance_json else None
        ),
        budget_ledger=_serialize_budget(ledger),
    )


def _get_owned_run(db: Session, run_id: str, user: User) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
    get_owned_project(run.project_id, db, user)
    return run


def _get_outbox_dispatcher(request: Request) -> Callable[[str, dict[str, Any]], None]:
    custom = getattr(request.app.state, "outbox_dispatcher", None)
    if custom is not None:
        return custom

    def _default_dramatiq_dispatch(queue_name: str, payload: dict[str, Any]) -> None:
        from vieval_worker.actors import dispatch_outbox_to_dramatiq

        dispatch_outbox_to_dramatiq(queue_name, payload)

    return _default_dramatiq_dispatch


def _best_effort_relay(request: Request, db: Session, run_id: str) -> tuple[int, int]:
    try:
        dispatcher = _get_outbox_dispatcher(request)
        return relay_outbox_events(db, dispatch_fn=dispatcher, run_id=run_id)
    except Exception as exc:
        logger.warning("Outbox relay deferred for run %s: %s", run_id, type(exc).__name__)
        return 0, 1


# --- Endpoints ---


@router.post("/projects/{project_id}/runs/preflight", response_model=RunPreflightResponse)
def preflight_run_endpoint(
    project_id: str,
    body: RunPreflightRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RunPreflightResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    policy = _to_policy_config(body.policy)
    result = run_preflight(
        db,
        project_id=project_id,
        user_id=user.id,
        name=body.name,
        dataset_version_id=body.dataset_version_id,
        target_version_id=body.target_version_id,
        run_mode=body.run_mode,
        suite_id=body.suite_id,
        selected_case_ids=body.selected_case_ids,
        trace_connector_id=body.trace_connector_id,
        trace_extraction_profile_id=body.trace_extraction_profile_id,
        policy=policy,
    )
    return RunPreflightResponse.model_validate(result)


@router.post("/projects/{project_id}/runs", response_model=RunDetailOut, status_code=201)
def create_run_endpoint(
    project_id: str,
    body: RunCreateRequest,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RunDetailOut:
    user, _ = auth
    get_owned_project(project_id, db, user)
    policy = _to_policy_config(body.policy)
    run = create_run_from_preflight(
        db,
        project_id=project_id,
        user_id=user.id,
        name=body.name,
        dataset_version_id=body.dataset_version_id,
        target_version_id=body.target_version_id,
        run_mode=body.run_mode,
        suite_id=body.suite_id,
        selected_case_ids=body.selected_case_ids,
        trace_connector_id=body.trace_connector_id,
        trace_extraction_profile_id=body.trace_extraction_profile_id,
        policy=policy,
        preflight_token=body.preflight_token,
        auto_start=body.auto_start,
    )
    if body.auto_start:
        _best_effort_relay(request, db, run.id)
    db.refresh(run)
    return _serialize_run_detail(db, run)


@router.get("/projects/{project_id}/runs", response_model=RunListResponse)
def list_runs_endpoint(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    status: str | None = None,
    run_mode: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
) -> RunListResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    stmt = select(Run).where(Run.project_id == project_id)
    count_stmt = select(func.count()).select_from(Run).where(Run.project_id == project_id)
    if status:
        stmt = stmt.where(Run.status == status)
        count_stmt = count_stmt.where(Run.status == status)
    if run_mode:
        stmt = stmt.where(Run.run_mode == run_mode)
        count_stmt = count_stmt.where(Run.run_mode == run_mode)
    if search:
        like_pat = f"%{search.strip()}%"
        stmt = stmt.where(Run.name.ilike(like_pat))
        count_stmt = count_stmt.where(Run.name.ilike(like_pat))

    total = int(db.execute(count_stmt).scalar_one())
    rows = (
        db.execute(
            stmt.order_by(Run.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return RunListResponse(
        items=[_serialize_run_summary(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/runs/{run_id}", response_model=RunDetailOut)
def get_run_detail_endpoint(
    run_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> RunDetailOut:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    return _serialize_run_detail(db, run)


@router.post("/runs/{run_id}/start", response_model=RunControlResponse)
def start_run_endpoint(
    run_id: str,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RunControlResponse:
    user, _ = auth
    _get_owned_run(db, run_id, user)
    run, changed = control_run(db, run_id=run_id, user_id=user.id, command="start")
    pub, fail = _best_effort_relay(request, db, run.id)
    db.refresh(run)
    return RunControlResponse(
        run=_serialize_run_summary(run),
        changed=changed,
        outbox_published=pub,
        outbox_failed=fail,
    )


@router.post("/runs/{run_id}/pause", response_model=RunControlResponse)
def pause_run_endpoint(
    run_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RunControlResponse:
    user, _ = auth
    _get_owned_run(db, run_id, user)
    run, changed = control_run(db, run_id=run_id, user_id=user.id, command="pause")
    return RunControlResponse(run=_serialize_run_summary(run), changed=changed)


@router.post("/runs/{run_id}/resume", response_model=RunControlResponse)
def resume_run_endpoint(
    run_id: str,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RunControlResponse:
    user, _ = auth
    _get_owned_run(db, run_id, user)
    run, changed = control_run(db, run_id=run_id, user_id=user.id, command="resume")
    pub, fail = _best_effort_relay(request, db, run.id)
    db.refresh(run)
    return RunControlResponse(
        run=_serialize_run_summary(run),
        changed=changed,
        outbox_published=pub,
        outbox_failed=fail,
    )


@router.post("/runs/{run_id}/cancel", response_model=RunControlResponse)
def cancel_run_endpoint(
    run_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RunControlResponse:
    user, _ = auth
    _get_owned_run(db, run_id, user)
    run, changed = control_run(db, run_id=run_id, user_id=user.id, command="cancel")
    return RunControlResponse(run=_serialize_run_summary(run), changed=changed)


@router.post("/runs/{run_id}/rerun", response_model=RunDetailOut, status_code=201)
def rerun_run_endpoint(
    run_id: str,
    body: RunRerunRequest,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RunDetailOut:
    user, _ = auth
    _get_owned_run(db, run_id, user)
    child = rerun_run(
        db,
        source_run_id=run_id,
        user_id=user.id,
        scope=body.scope,
        selected_case_ids=body.selected_case_ids,
        name=body.name,
        auto_start=body.auto_start,
    )
    if body.auto_start:
        _best_effort_relay(request, db, child.id)
    db.refresh(child)
    return _serialize_run_detail(db, child)


@router.post("/runs/{run_id}/recover", response_model=dict[str, int])
def recover_run_endpoint(
    run_id: str,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, int]:
    """Trigger stale lease sweep & outbox relay recovery for a run."""
    user, _ = auth
    _get_owned_run(db, run_id, user)
    sweep = sweep_stale_leases(db, run_id=run_id)
    pub, fail = _best_effort_relay(request, db, run_id)
    return {**sweep, "outbox_published": pub, "outbox_failed": fail}


@router.get("/runs/{run_id}/case-executions", response_model=CaseExecutionListResponse)
def list_case_executions_endpoint(
    run_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    status: str | None = None,
    repeat_index: int | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> CaseExecutionListResponse:
    user, _ = auth
    _get_owned_run(db, run_id, user)
    stmt = select(CaseExecution).where(CaseExecution.run_id == run_id)
    count_stmt = (
        select(func.count()).select_from(CaseExecution).where(CaseExecution.run_id == run_id)
    )
    if status:
        stmt = stmt.where(CaseExecution.status == status)
        count_stmt = count_stmt.where(CaseExecution.status == status)
    if repeat_index is not None:
        stmt = stmt.where(CaseExecution.repeat_index == repeat_index)
        count_stmt = count_stmt.where(CaseExecution.repeat_index == repeat_index)
    if search:
        like_pat = f"%{search.strip()}%"
        stmt = stmt.where(CaseExecution.external_case_key.ilike(like_pat))
        count_stmt = count_stmt.where(CaseExecution.external_case_key.ilike(like_pat))

    total = int(db.execute(count_stmt).scalar_one())
    rows = (
        db.execute(
            stmt.order_by(CaseExecution.repeat_index.asc(), CaseExecution.external_case_key.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    expected_ids_by_tc: dict[str, set[str]] = {}
    actual_ids_by_ce: dict[str, set[str]] = {}
    completed_ids_by_ce: dict[str, set[str]] = {}
    if rows:
        tc_ids = list({c.test_case_id for c in rows})
        for tc_id, tt_id in db.execute(
            select(TestTurn.test_case_id, TestTurn.id).where(TestTurn.test_case_id.in_(tc_ids))
        ).all():
            expected_ids_by_tc.setdefault(tc_id, set()).add(tt_id)

        case_ids = [c.id for c in rows]
        turn_rows = db.execute(
            select(
                TurnExecution.case_execution_id,
                TurnExecution.test_turn_id,
                TurnExecution.status,
            ).where(TurnExecution.case_execution_id.in_(case_ids))
        ).all()
        for cid, tt_id, t_status in turn_rows:
            actual_ids_by_ce.setdefault(cid, set()).add(tt_id)
            if t_status == "completed":
                completed_ids_by_ce.setdefault(cid, set()).add(tt_id)

    items_out: list[CaseExecutionOut] = []
    for c in rows:
        expected_ids = expected_ids_by_tc.get(c.test_case_id, set())
        actual_ids = actual_ids_by_ce.get(c.id, set())
        completed_ids = completed_ids_by_ce.get(c.id, set())
        tot_t = max(len(expected_ids), len(actual_ids))
        comp_t = len(completed_ids & expected_ids) if expected_ids else len(completed_ids)
        all_expected_completed = bool(expected_ids) and expected_ids.issubset(completed_ids)

        effective_status = c.status
        effective_completed_at = c.completed_at.isoformat() if c.completed_at else None
        if effective_status == "completed" and (
            not all_expected_completed or tot_t == 0 or comp_t < tot_t
        ):
            effective_status = "running"
            effective_completed_at = None
        items_out.append(
            CaseExecutionOut(
                id=c.id,
                run_id=c.run_id,
                test_case_id=c.test_case_id,
                external_case_key=c.external_case_key,
                conversation_key=c.conversation_key,
                repeat_index=c.repeat_index,
                session_id=c.session_id,
                reset_policy_applied=c.reset_policy_applied,
                fixture_status=c.fixture_status,
                status=effective_status,
                total_turns=tot_t,
                completed_turns=comp_t,
                started_at=c.started_at.isoformat() if c.started_at else None,
                completed_at=effective_completed_at,
            )
        )
    return CaseExecutionListResponse(
        items=items_out,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/case-executions/{case_exec_id}/turns", response_model=list[TurnExecutionOut])
def list_case_turns_endpoint(
    case_exec_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TurnExecutionOut]:
    user, _ = auth
    ce = db.get(CaseExecution, case_exec_id)
    if ce is None:
        raise AppError(
            status_code=404, code="CASE_EXECUTION_NOT_FOUND", message="Case execution not found."
        )
    _get_owned_run(db, ce.run_id, user)

    turns = (
        db.execute(
            select(TurnExecution)
            .where(TurnExecution.case_execution_id == ce.id)
            .order_by(TurnExecution.turn_index.asc())
        )
        .scalars()
        .all()
    )
    out: list[TurnExecutionOut] = []
    for t in turns:
        attempts = (
            db.execute(
                select(TurnAttempt)
                .where(TurnAttempt.turn_execution_id == t.id)
                .order_by(TurnAttempt.attempt_no.asc())
            )
            .scalars()
            .all()
        )
        out.append(
            TurnExecutionOut(
                id=t.id,
                run_id=t.run_id,
                case_execution_id=t.case_execution_id,
                test_turn_id=t.test_turn_id,
                turn_index=t.turn_index,
                status=t.status,
                idempotency_key=t.idempotency_key,
                request_fingerprint=t.request_fingerprint,
                attempt_count=t.attempt_count,
                lease_epoch=int(t.lease_epoch),
                stale_job_flag=t.stale_job_flag,
                session_continuity_status=t.session_continuity_status,
                resolved_input=json.loads(t.resolved_input_json or "{}"),
                request_metadata=json.loads(t.request_metadata_json or "{}"),
                response_preview=t.response_preview,
                parse_status=t.parse_status,
                http_status=t.http_status,
                latency_ms=t.latency_ms,
                response_size_bytes=t.response_size_bytes,
                usage_metadata=(
                    json.loads(t.usage_metadata_json) if t.usage_metadata_json else None
                ),
                cost_usd=str(t.cost_usd) if t.cost_usd is not None else None,
                cost_classification=t.cost_classification,
                raw_request_artifact_id=t.raw_request_artifact_id,
                raw_response_artifact_id=t.raw_response_artifact_id,
                trace_ref_id=t.trace_ref_id,
                trace_status=t.trace_status,
                external_verdict_raw=t.external_verdict_raw,
                external_verdict_provenance=t.external_verdict_provenance,
                error_code=t.error_code,
                error_message=t.error_message,
                blocked_reason=t.blocked_reason,
                started_at=t.started_at.isoformat() if t.started_at else None,
                completed_at=t.completed_at.isoformat() if t.completed_at else None,
                attempts=[
                    TurnAttemptOut(
                        id=a.id,
                        attempt_no=a.attempt_no,
                        lease_epoch=int(a.lease_epoch),
                        worker_id=a.worker_id,
                        request_correlation_id=a.request_correlation_id,
                        target_version_id=a.target_version_id,
                        session_id=a.session_id,
                        outcome=a.outcome,
                        http_status=a.http_status,
                        latency_ms=a.latency_ms,
                        response_size_bytes=a.response_size_bytes,
                        parse_status=a.parse_status,
                        raw_request_artifact_id=a.raw_request_artifact_id,
                        raw_response_artifact_id=a.raw_response_artifact_id,
                        usage_metadata=(
                            json.loads(a.usage_metadata_json) if a.usage_metadata_json else None
                        ),
                        cost_usd=str(a.cost_usd) if a.cost_usd is not None else None,
                        error_code=a.error_code,
                        error_message=a.error_message,
                        started_at=a.started_at.isoformat(),
                        finished_at=a.finished_at.isoformat(),
                    )
                    for a in attempts
                ],
            )
        )
    return out


@router.get("/runs/{run_id}/events/history", response_model=RunEventHistoryResponse)
def get_run_event_history_endpoint(
    run_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=1000),
) -> RunEventHistoryResponse:
    """REST polling catch-up endpoint returning commit-ordered durable RunEvents (L03, R23)."""
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    rows = (
        db.execute(
            select(RunEvent)
            .where(RunEvent.run_id == run.id, RunEvent.run_event_seq > after_seq)
            .order_by(RunEvent.run_event_seq.asc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return RunEventHistoryResponse(
        run_id=run.id,
        run_status=run.status,
        last_event_seq=int(run.last_event_seq),
        items=[
            RunEventOut(
                event_seq=int(ev.event_seq),
                run_event_seq=int(ev.run_event_seq),
                run_id=ev.run_id,
                event_type=ev.event_type,
                payload=json.loads(ev.payload_json or "{}"),
                created_at=ev.created_at.isoformat(),
            )
            for ev in rows
        ],
    )


@router.get("/runs/{run_id}/events")
async def stream_run_events_sse(
    run_id: str,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    last_event_id: int | None = Query(default=None, ge=0),
    once: bool = Query(default=False),
) -> StreamingResponse:
    """Durable SSE stream with Last-Event-ID replay from PostgreSQL run_events (L03, R23)."""
    user, _ = auth
    run = _get_owned_run(db, run_id, user)

    cursor = 0
    header_last_id = request.headers.get("last-event-id")
    if last_event_id is not None:
        cursor = last_event_id
    elif header_last_id and header_last_id.strip().isdigit():
        cursor = int(header_last_id.strip())

    session_factory = request.app.state.session_factory
    run_id_str = run.id

    async def _event_stream() -> AsyncGenerator[str, None]:
        nonlocal cursor
        idle_ticks = 0
        heartbeat_ticks = max(1, int(DEFAULT_SSE_HEARTBEAT_SEC / 0.5))

        while True:
            if await request.is_disconnected():
                break

            with session_factory() as poll_db:
                cur_run = poll_db.get(Run, run_id_str)
                if cur_run is None:
                    break
                new_events = (
                    poll_db.execute(
                        select(RunEvent)
                        .where(
                            RunEvent.run_id == run_id_str,
                            RunEvent.run_event_seq > cursor,
                        )
                        .order_by(RunEvent.run_event_seq.asc())
                        .limit(200)
                    )
                    .scalars()
                    .all()
                )
                run_status = cur_run.status

            if new_events:
                idle_ticks = 0
                for ev in new_events:
                    seq = int(ev.run_event_seq)
                    cursor = seq
                    data = json.dumps(
                        {
                            "event_seq": int(ev.event_seq),
                            "run_event_seq": seq,
                            "run_id": ev.run_id,
                            "event_type": ev.event_type,
                            "payload": json.loads(ev.payload_json or "{}"),
                            "created_at": ev.created_at.isoformat(),
                        }
                    )
                    yield f"id: {seq}\nevent: {ev.event_type}\ndata: {data}\n\n"
                # If a full page of 200 events was returned, continue draining ALL pages
                # before terminating even when once=true or run is terminal (R06, L03, IA410-06)!
                if len(new_events) == 200:
                    continue
            else:
                idle_ticks += 1
                if idle_ticks >= heartbeat_ticks:
                    idle_ticks = 0
                    yield f": heartbeat seq={cursor} status={run_status}\n\n"

            if once or run_status in TERMINAL_RUN_STATUSES:
                break

            await asyncio.sleep(0.5)

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# --- Offline Response Import Endpoints (R22, P41-AC28) ---


@router.post("/projects/{project_id}/runs/offline/preview", response_model=dict[str, Any])
def preview_offline_import_endpoint(
    project_id: str,
    body: OfflineImportPreviewRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    return preview_offline_import(
        db,
        project_id=project_id,
        dataset_version_id=body.dataset_version_id,
        filename=body.filename,
        file_format=body.file_format,
        content_b64=body.content_b64,
        mapping=body.mapping,
    )


@router.post(
    "/projects/{project_id}/runs/offline/import", response_model=RunDetailOut, status_code=201
)
def commit_offline_import_endpoint(
    project_id: str,
    body: OfflineImportCommitRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> RunDetailOut:
    user, _ = auth
    get_owned_project(project_id, db, user)
    run = import_offline_run(
        db,
        artifact_store=artifact_store,
        project_id=project_id,
        user_id=user.id,
        name=body.name,
        dataset_version_id=body.dataset_version_id,
        filename=body.filename,
        file_format=body.file_format,
        content_b64=body.content_b64,
        mapping=body.mapping,
        provenance_label=body.provenance_label,
    )
    return _serialize_run_detail(db, run)
