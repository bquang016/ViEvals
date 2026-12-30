"""Phase 7 Reporting Dashboard, Dynamic Field Discovery & Reproducible Excel Export REST API."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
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
from vieval_backend.models import ArtifactRef, ReportExport, ReviewQueue, Run, User, UserSession
from vieval_backend.report_service import (
    archive_report_template,
    clone_report_template,
    create_report_template,
    discover_independent_report_fields,
    discover_run_report_fields,
    export_independent_report_xlsx,
    export_run_report_xlsx,
    get_pending_blind_case_ids,
    get_project_reports_summary,
    get_run_report,
    get_run_report_rows,
    list_project_report_templates,
    preview_independent_report,
    preview_run_report,
    serialize_report_export,
    serialize_report_template,
    update_report_template,
)
from vieval_backend.review_service import evaluate_queue_completion_state
from vieval_core.artifacts import (
    ArtifactIntegrityError,
    ArtifactPathError,
    LocalFilesystemArtifactStore,
)
from vieval_core.reporting import ReportFilterSpec, ReportTemplateConfig

router = APIRouter(tags=["reporting"])


class ReportTemplateCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    is_default: bool = False
    config: ReportTemplateConfig


class ReportTemplateUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    is_default: bool | None = None
    config: ReportTemplateConfig | None = None
    expected_version: int | None = Field(default=None, ge=1)


class ReportTemplateCloneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)


class ReportPreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_id: str | None = Field(default=None, max_length=64)
    template_config: ReportTemplateConfig | None = None
    filters: ReportFilterSpec | None = None
    limit: int = Field(default=20, ge=1, le=20)


class ReportExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_id: str | None = Field(default=None, max_length=64)
    template_config: ReportTemplateConfig | None = None
    filters: ReportFilterSpec | None = None
    file_name_prefix: str | None = Field(default=None, max_length=120)


def _get_owned_run(db: Session, run_id: str, user: User) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
    get_owned_project(run.project_id, db, user)
    return run


def _get_owned_queue(db: Session, queue_id: str, user: User) -> ReviewQueue:
    queue = db.get(ReviewQueue, queue_id)
    if queue is None:
        raise AppError(
            status_code=404, code="REVIEW_QUEUE_NOT_FOUND", message="Review queue not found."
        )
    get_owned_project(queue.project_id, db, user)
    return queue


@router.get("/projects/{project_id}/reports/summary")
def project_reports_summary(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    user, _ = auth
    project = get_owned_project(project_id, db, user)
    return get_project_reports_summary(
        db,
        project=project,
        user=user,
        artifact_store=artifact_store,
        limit=limit,
    )


@router.get("/runs/{run_id}/report")
def run_report_dashboard(
    run_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
    verdict_source: Literal[
        "hybrid_ai", "rule_only", "llm_judge", "qc_final_strict", "qc_override_or_ai"
    ] = "qc_override_or_ai",
    row_granularity: Literal["turn", "case"] = "turn",
    category: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    filters = ReportFilterSpec(
        statuses=[status_filter] if status_filter else [],
        categories=[category] if category else [],
    )
    return get_run_report(
        db,
        run=run,
        user=user,
        artifact_store=artifact_store,
        verdict_source=verdict_source,
        row_granularity=row_granularity,
        filters=filters,
    )


@router.get("/runs/{run_id}/report/rows")
def run_report_rows(
    run_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
    verdict_source: Literal[
        "hybrid_ai", "rule_only", "llm_judge", "qc_final_strict", "qc_override_or_ai"
    ] = "qc_override_or_ai",
    row_granularity: Literal["turn", "case"] = "turn",
    category: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = None,
    has_trace: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    filters = ReportFilterSpec(
        statuses=[status_filter] if status_filter else [],
        categories=[category] if category else [],
        search=search or "",
        has_trace=has_trace,
    )
    return get_run_report_rows(
        db,
        run=run,
        user=user,
        artifact_store=artifact_store,
        verdict_source=verdict_source,
        row_granularity=row_granularity,
        filters=filters,
        limit=limit,
        offset=offset,
    )


@router.get("/runs/{run_id}/report/discover-fields")
def run_report_discover_fields(
    run_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
    row_granularity: Literal["turn", "case"] = "turn",
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    return discover_run_report_fields(
        db,
        run=run,
        user=user,
        artifact_store=artifact_store,
        row_granularity=row_granularity,
    )


@router.post("/runs/{run_id}/report/preview")
def run_report_preview(
    run_id: str,
    payload: ReportPreviewIn,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    return preview_run_report(
        db,
        run=run,
        user=user,
        artifact_store=artifact_store,
        template_id=payload.template_id,
        template_config=payload.template_config,
        filters=payload.filters,
        limit=payload.limit,
    )


@router.post("/runs/{run_id}/report/export", status_code=status.HTTP_201_CREATED)
def run_report_export(
    run_id: str,
    payload: ReportExportIn,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    export_row = export_run_report_xlsx(
        db,
        run=run,
        user=user,
        artifact_store=artifact_store,
        template_id=payload.template_id,
        template_config=payload.template_config,
        filters=payload.filters,
        file_name_prefix=payload.file_name_prefix,
    )
    return serialize_report_export(export_row)


@router.get("/runs/{run_id}/report/exports")
def list_run_report_exports(
    run_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> dict[str, Any]:
    user, _ = auth
    run = _get_owned_run(db, run_id, user)
    rows = db.execute(
        select(ReportExport)
        .where(ReportExport.run_id == run.id)
        .order_by(ReportExport.created_at.desc())
    ).scalars().all()
    pending_blind = get_pending_blind_case_ids(db, run_id=run.id, user_id=user.id)
    items = []
    for r in rows:
        item = serialize_report_export(r)
        item["download_blocked_by_blind"] = bool(pending_blind and not r.blind_mode_applied)
        items.append(item)
    return {"run_id": run.id, "items": items}


@router.get("/report-exports/{export_id}/download")
def download_report_export(
    export_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> Response:
    user, _ = auth
    export_row = db.get(ReportExport, export_id)
    if export_row is None:
        raise AppError(
            status_code=404,
            code="REPORT_EXPORT_NOT_FOUND",
            message="Report export not found.",
        )
    get_owned_project(export_row.project_id, db, user)

    if export_row.report_context == "independent" and export_row.review_queue_id:
        queue = db.get(ReviewQueue, export_row.review_queue_id)
        if queue is not None:
            state = evaluate_queue_completion_state(db, queue=queue)
            if not state["is_completed_valid"]:
                raise AppError(
                    status_code=(
                        409 if state["reason_code"] == "INDEPENDENT_SESSION_CANCELLED" else 403
                    ),
                    code=str(state["reason_code"] or "INDEPENDENT_SESSION_INCOMPLETE"),
                    message="Independent review session is not validly completed.",
                )

    if not export_row.blind_mode_applied:
        pending_blind = get_pending_blind_case_ids(
            db, run_id=export_row.run_id, user_id=user.id
        )
        if (
            pending_blind
            and export_row.report_context == "independent"
            and export_row.review_queue_id
        ):
            from vieval_backend.models import ReviewQueueItem

            q_case_ids = set(
                db.execute(
                    select(ReviewQueueItem.case_execution_id).where(
                        ReviewQueueItem.queue_id == export_row.review_queue_id
                    )
                ).scalars().all()
            )
            pending_blind = pending_blind & q_case_ids
        if pending_blind:
            raise AppError(
                status_code=403,
                code="BLIND_REVIEW_PENDING",
                message=(
                    "Cannot download report export containing AI verdicts while "
                    "blind human review items are still pending for this run."
                ),
            )

    art = db.get(ArtifactRef, export_row.artifact_ref_id)
    if art is None:
        raise AppError(
            status_code=404,
            code="ARTIFACT_NOT_FOUND",
            message="Export artifact record not found.",
        )
    try:
        data = artifact_store.read_bytes(
            relative_uri=art.artifact_uri,
            expected_sha256=art.sha256,
        )
    except ArtifactIntegrityError as exc:
        raise AppError(
            status_code=500,
            code="ARTIFACT_INTEGRITY_FAILED",
            message="Export artifact failed checksum verification.",
        ) from exc
    except (ArtifactPathError, FileNotFoundError) as exc:
        raise AppError(
            status_code=404,
            code="ARTIFACT_UNAVAILABLE",
            message="Export artifact file is unavailable.",
        ) from exc

    return Response(
        content=data,
        media_type=art.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{export_row.file_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


# --- Project Report Templates CRUD ---


@router.get("/projects/{project_id}/report-templates")
def get_project_report_templates(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> dict[str, Any]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    return {
        "project_id": project_id,
        "items": list_project_report_templates(db, project_id=project_id),
    }


@router.post("/projects/{project_id}/report-templates", status_code=status.HTTP_201_CREATED)
def post_project_report_template(
    project_id: str,
    payload: ReportTemplateCreateIn,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> dict[str, Any]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = create_report_template(
        db,
        project_id=project_id,
        user=user,
        name=payload.name,
        description=payload.description,
        config=payload.config,
        is_default=payload.is_default,
    )
    return serialize_report_template(row)


@router.patch("/projects/{project_id}/report-templates/{template_id}")
def patch_project_report_template(
    project_id: str,
    template_id: str,
    payload: ReportTemplateUpdateIn,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> dict[str, Any]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = update_report_template(
        db,
        project_id=project_id,
        template_id=template_id,
        user=user,
        name=payload.name,
        description=payload.description,
        config=payload.config,
        is_default=payload.is_default,
        expected_version=payload.expected_version,
    )
    return serialize_report_template(row)


@router.post(
    "/projects/{project_id}/report-templates/{template_id}/clone",
    status_code=status.HTTP_201_CREATED,
)
def post_clone_report_template(
    project_id: str,
    template_id: str,
    payload: ReportTemplateCloneIn,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> dict[str, Any]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = clone_report_template(
        db,
        project_id=project_id,
        template_id=template_id,
        user=user,
        new_name=payload.name,
    )
    return serialize_report_template(row)


@router.delete(
    "/projects/{project_id}/report-templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_project_report_template(
    project_id: str,
    template_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> Response:
    user, _ = auth
    get_owned_project(project_id, db, user)
    archive_report_template(
        db,
        project_id=project_id,
        template_id=template_id,
        user=user,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Independent Blind Review Session Smart Custom Export (R11-R14) ---


@router.get("/review-queues/{queue_id}/report/discover-fields")
def independent_report_discover_fields(
    queue_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
    row_granularity: Literal["turn", "case"] = "turn",
) -> dict[str, Any]:
    user, _ = auth
    queue = _get_owned_queue(db, queue_id, user)
    return discover_independent_report_fields(
        db,
        queue=queue,
        user=user,
        artifact_store=artifact_store,
        row_granularity=row_granularity,
    )


@router.post("/review-queues/{queue_id}/report/preview")
def independent_report_preview(
    queue_id: str,
    payload: ReportPreviewIn,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> dict[str, Any]:
    user, _ = auth
    queue = _get_owned_queue(db, queue_id, user)
    return preview_independent_report(
        db,
        queue=queue,
        user=user,
        artifact_store=artifact_store,
        template_id=payload.template_id,
        template_config=payload.template_config,
        filters=payload.filters,
        limit=payload.limit,
    )


@router.post("/review-queues/{queue_id}/report/export", status_code=status.HTTP_201_CREATED)
def independent_report_export(
    queue_id: str,
    payload: ReportExportIn,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> dict[str, Any]:
    user, _ = auth
    queue = _get_owned_queue(db, queue_id, user)
    export_row = export_independent_report_xlsx(
        db,
        queue=queue,
        user=user,
        artifact_store=artifact_store,
        template_id=payload.template_id,
        template_config=payload.template_config,
        filters=payload.filters,
        file_name_prefix=payload.file_name_prefix,
    )
    return serialize_report_export(export_row)


@router.get("/review-queues/{queue_id}/report/exports")
def list_independent_report_exports(
    queue_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> dict[str, Any]:
    user, _ = auth
    queue = _get_owned_queue(db, queue_id, user)
    state = evaluate_queue_completion_state(db, queue=queue)
    from vieval_backend.models import ReviewQueueItem

    q_case_ids = set(
        db.execute(
            select(ReviewQueueItem.case_execution_id).where(ReviewQueueItem.queue_id == queue.id)
        ).scalars().all()
    )
    overlap_ids = get_pending_blind_case_ids(db, run_id=queue.run_id, user_id=user.id) & q_case_ids
    rows = (
        db.execute(
            select(ReportExport)
            .where(
                ReportExport.review_queue_id == queue.id,
                ReportExport.report_context == "independent",
            )
            .order_by(ReportExport.created_at.desc())
        )
        .scalars()
        .all()
    )
    items = []
    for r in rows:
        item = serialize_report_export(r)
        item["download_blocked_by_blind"] = bool(not state["is_completed_valid"] or overlap_ids)
        items.append(item)
    return {
        "review_queue_id": queue.id,
        "run_id": queue.run_id,
        "is_completed_valid": state["is_completed_valid"],
        "blocked_by_overlapping_blind": bool(overlap_ids),
        "items": items,
    }
