"""Phase 4.2 Trace Connectors, Versioned Extraction Profiles, Re-fetch & Offline Import API."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from vieval_backend.deps import (
    get_artifact_store,
    get_current_auth,
    get_db,
    get_owned_project,
    require_session_csrf,
)
from vieval_backend.errors import AppError
from vieval_backend.models import (
    Run,
    TraceConnector,
    TraceExtractionProfile,
    TurnExecution,
    User,
    UserSession,
)
from vieval_backend.trace_service import (
    check_trace_connector_health,
    commit_offline_trace_import,
    create_trace_connector,
    create_trace_extraction_profile_version,
    get_run_trace_summary,
    list_turn_trace_evidences,
    preview_offline_trace_import,
    request_trace_refetch_for_run,
    request_trace_refetch_for_turn,
    update_trace_connector,
    validate_trace_extraction_profile_config,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.trace_collector import (
    TraceConnectorType,
    build_default_langfuse_extraction_profile,
    build_it_helpdesk_extraction_profile,
    extract_and_normalize_trace,
)

router = APIRouter(tags=["traces"])


# --- Schemas ---


class TraceConnectorCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    connector_type: TraceConnectorType = "langfuse_mock"
    base_url: str | None = Field(default=None, max_length=500)
    secret_ref_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class TraceConnectorUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    secret_ref_id: str | None = None
    clear_secret_ref: bool = False
    config: dict[str, Any] | None = None
    is_active: bool | None = None


class TraceConnectorOut(BaseModel):
    id: str
    project_id: str
    name: str
    connector_type: str
    base_url: str | None
    secret_ref_id: str | None
    has_secret_ref: bool
    config: dict[str, Any]
    is_active: bool
    created_at: str
    updated_at: str


class TraceProfileCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_key: str = Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9_.-]+$")
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=500)
    config: dict[str, Any]


class TraceProfileOut(BaseModel):
    id: str
    project_id: str
    profile_key: str
    version_number: int
    name: str
    description: str
    config: dict[str, Any]
    config_hash: str
    is_active: bool
    created_at: str


class TraceDryExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_trace_text: str = Field(min_length=1, max_length=500_000)
    config: dict[str, Any]


class TraceRefetchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connector_override_id: str | None = None
    profile_override_id: str | None = None
    execute_sync: bool = False


class RunTraceBulkRefetchRequest(TraceRefetchRequest):
    scope: Literal["missing_or_error", "all"] = "missing_or_error"


class OfflineTraceImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_text: str = Field(min_length=1, max_length=5_000_000)
    extraction_profile_id: str | None = None


def _connector_to_out(row: TraceConnector) -> TraceConnectorOut:
    return TraceConnectorOut(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        connector_type=row.connector_type,
        base_url=row.base_url,
        secret_ref_id=row.secret_ref_id,
        has_secret_ref=row.secret_ref_id is not None,
        config=json.loads(row.config_json or "{}"),
        is_active=row.is_active,
        created_at=row.created_at.isoformat(),
        updated_at=row.updated_at.isoformat(),
    )


def _profile_to_out(row: TraceExtractionProfile) -> TraceProfileOut:
    return TraceProfileOut(
        id=row.id,
        project_id=row.project_id,
        profile_key=row.profile_key,
        version_number=row.version_number,
        name=row.name,
        description=row.description,
        config=json.loads(row.config_json or "{}"),
        config_hash=row.config_hash,
        is_active=row.is_active,
        created_at=row.created_at.isoformat(),
    )


def _get_owned_run(db: Session, run_id: str, user: User) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
    get_owned_project(run.project_id, db, user)
    return run


def _get_dispatch_fn(request: Request) -> Callable[[str, dict[str, Any]], None]:
    custom = getattr(request.app.state, "outbox_dispatcher", None)
    if callable(custom):
        return custom

    def _default_dramatiq_dispatch(queue_name: str, payload: dict[str, Any]) -> None:
        from vieval_worker.actors import dispatch_outbox_to_dramatiq

        dispatch_outbox_to_dramatiq(queue_name, payload)

    return _default_dramatiq_dispatch


# --- Trace Connector Endpoints ---


@router.get("/projects/{project_id}/trace-connectors", response_model=list[TraceConnectorOut])
def list_trace_connectors(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TraceConnectorOut]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = (
        db.execute(
            select(TraceConnector)
            .where(TraceConnector.project_id == project_id)
            .order_by(TraceConnector.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_connector_to_out(r) for r in rows]


@router.post("/projects/{project_id}/trace-connectors", response_model=TraceConnectorOut)
def create_project_trace_connector(
    project_id: str,
    body: TraceConnectorCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TraceConnectorOut:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = create_trace_connector(
        db,
        project_id=project_id,
        user_id=user.id,
        name=body.name,
        connector_type=body.connector_type,
        base_url=body.base_url,
        secret_ref_id=body.secret_ref_id,
        config=body.config,
    )
    return _connector_to_out(row)


@router.patch(
    "/projects/{project_id}/trace-connectors/{connector_id}",
    response_model=TraceConnectorOut,
)
def update_project_trace_connector(
    project_id: str,
    connector_id: str,
    body: TraceConnectorUpdateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TraceConnectorOut:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = update_trace_connector(
        db,
        project_id=project_id,
        connector_id=connector_id,
        name=body.name,
        base_url=body.base_url,
        secret_ref_id=body.secret_ref_id,
        clear_secret_ref=body.clear_secret_ref,
        config=body.config,
        is_active=body.is_active,
    )
    return _connector_to_out(row)


@router.post("/projects/{project_id}/trace-connectors/{connector_id}/health")
def health_check_trace_connector(
    project_id: str,
    connector_id: str,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    settings = getattr(request.app.state, "settings", None)
    origins = settings.allowed_local_origins_list if settings is not None else []
    return check_trace_connector_health(
        db,
        project_id=project_id,
        connector_id=connector_id,
        allowed_local_origins=origins,
    )


# --- Versioned Trace Extraction Profile Endpoints ---


@router.get("/projects/{project_id}/trace-profiles/presets")
def get_trace_profile_presets(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    return {
        "presets": [
            {
                "profile_key": "default_langfuse_preset",
                "name": "Langfuse Chatbot Chuẩn (No-code Preset)",
                "description": (
                    "Trích xuất response, card_items, suggestions, observed_trace_flow, "
                    "last_turn_tools, turn_facts, prompt_chars."
                ),
                "config": build_default_langfuse_extraction_profile().model_dump(mode="json"),
            },
            {
                "profile_key": "it_helpdesk_json_preset",
                "name": "IT Helpdesk JSON Target (Độc lập, không Langfuse)",
                "description": (
                    "Trích xuất resolution_summary, suggested_kb_articles, "
                    "routing_queue, escalation_required."
                ),
                "config": build_it_helpdesk_extraction_profile().model_dump(mode="json"),
            },
        ]
    }


@router.get("/projects/{project_id}/trace-profiles", response_model=list[TraceProfileOut])
def list_trace_profiles(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TraceProfileOut]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = (
        db.execute(
            select(TraceExtractionProfile)
            .where(TraceExtractionProfile.project_id == project_id)
            .order_by(
                TraceExtractionProfile.profile_key.asc(),
                TraceExtractionProfile.version_number.desc(),
            )
        )
        .scalars()
        .all()
    )
    return [_profile_to_out(r) for r in rows]


@router.post("/projects/{project_id}/trace-profiles", response_model=TraceProfileOut)
def create_trace_profile(
    project_id: str,
    body: TraceProfileCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TraceProfileOut:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = create_trace_extraction_profile_version(
        db,
        project_id=project_id,
        user_id=user.id,
        profile_key=body.profile_key,
        name=body.name,
        description=body.description,
        config=body.config,
    )
    return _profile_to_out(row)


@router.post("/projects/{project_id}/trace-profiles/test-extract")
def dry_test_trace_extraction(
    project_id: str,
    body: TraceDryExtractRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Zero-network dry-test of no-code / JSONPath extraction against sample raw trace JSON."""
    user, _ = auth
    get_owned_project(project_id, db, user)
    cfg = validate_trace_extraction_profile_config(body.config)
    res = extract_and_normalize_trace(body.raw_trace_text.encode("utf-8"), cfg)
    return {
        "zero_network_verified": True,
        **res.model_dump(mode="json"),
    }


# --- Run & Turn Trace Evidence, Re-fetch & Offline Import Endpoints ---


@router.get("/runs/{run_id}/traces/summary")
def read_run_trace_summary(
    run_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    return get_run_trace_summary(db, run_id=run.id)


@router.get("/runs/{run_id}/turns/{turn_execution_id}/trace")
def read_turn_trace_evidence(
    run_id: str,
    turn_execution_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    turn = db.get(TurnExecution, turn_execution_id)
    if turn is None or turn.run_id != run.id:
        raise AppError(
            status_code=404,
            code="TURN_EXECUTION_NOT_FOUND",
            message="Turn execution not found in this run.",
        )
    history = list_turn_trace_evidences(db, turn_execution_id=turn.id)
    current = next((item for item in history if item["is_current"]), None)
    return {
        "turn_execution_id": turn.id,
        "trace_status": turn.trace_status,
        "trace_ref_id": turn.trace_ref_id,
        "current_evidence": current,
        "history": history,
    }


@router.post("/runs/{run_id}/turns/{turn_execution_id}/trace/refetch")
def refetch_turn_trace(
    run_id: str,
    turn_execution_id: str,
    body: TraceRefetchRequest,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    settings = getattr(request.app.state, "settings", None)
    origins = settings.allowed_local_origins_list if settings is not None else []
    return request_trace_refetch_for_turn(
        db,
        run=run,
        turn_execution_id=turn_execution_id,
        artifact_store=artifact_store,
        connector_override_id=body.connector_override_id,
        profile_override_id=body.profile_override_id,
        execute_sync=body.execute_sync,
        dispatch_fn=_get_dispatch_fn(request),
        allowed_local_origins=origins,
    )


@router.post("/runs/{run_id}/traces/refetch")
def refetch_run_traces(
    run_id: str,
    body: RunTraceBulkRefetchRequest,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    settings = getattr(request.app.state, "settings", None)
    origins = settings.allowed_local_origins_list if settings is not None else []
    return request_trace_refetch_for_run(
        db,
        run=run,
        artifact_store=artifact_store,
        scope=body.scope,
        connector_override_id=body.connector_override_id,
        profile_override_id=body.profile_override_id,
        execute_sync=body.execute_sync,
        dispatch_fn=_get_dispatch_fn(request),
        allowed_local_origins=origins,
    )


@router.post("/runs/{run_id}/traces/import/preview")
def preview_run_offline_trace_import(
    run_id: str,
    body: OfflineTraceImportRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    return preview_offline_trace_import(db, run=run, raw_bytes=body.content_text.encode("utf-8"))


@router.post("/runs/{run_id}/traces/import/commit")
def commit_run_offline_trace_import(
    run_id: str,
    body: OfflineTraceImportRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    return commit_offline_trace_import(
        db,
        run=run,
        raw_bytes=body.content_text.encode("utf-8"),
        artifact_store=artifact_store,
        extraction_profile_id=body.extraction_profile_id,
    )
