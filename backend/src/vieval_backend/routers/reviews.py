"""Phase 6 Blind Human Review & Judge Calibration REST endpoints (/api/v1)."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from vieval_backend.deps import get_current_auth, get_db, require_session_csrf
from vieval_backend.errors import AppError
from vieval_backend.models import (
    CalibrationSet,
    Project,
    ReviewQueue,
    ReviewQueueItem,
    User,
    UserSession,
)
from vieval_backend.review_service import (
    create_calibration_set,
    create_review_queue,
    get_queue_calibration_metrics,
    serialize_queue_item,
    submit_blind_review,
    submit_review_revision_or_qc_final,
)

router = APIRouter(tags=["reviews"])


class CalibrationSetCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    set_kind: Literal["calibration", "held_out"]
    dataset_version_id: str = Field(min_length=1, max_length=36)
    evaluator_profile_id: str | None = Field(default=None, max_length=36)
    check_against_set_id: str | None = Field(default=None, max_length=36)


class ReviewQueueCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1, max_length=36)
    name: str = Field(min_length=1, max_length=200)
    sampling_strategy: Literal["random", "random_stratified", "full"] = "random_stratified"
    target_size: int = Field(default=20, ge=1, le=500)
    seed: str = Field(default="ojt-seed-v1", min_length=1, max_length=128)
    include_priority_critical_fail: bool = True
    evaluation_job_id: str | None = Field(default=None, max_length=36)
    calibration_set_id: str | None = Field(default=None, max_length=36)


class BlindReviewSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    human_verdict: Literal["PASS", "FAIL", "UNKNOWN", "EXCLUDED"]
    reason: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=4000)
    expected_version: int | None = Field(default=None, ge=1)
    expected_evidence_hash: str | None = Field(default=None, min_length=64, max_length=64)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class ReviewRevisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    human_verdict: Literal["PASS", "FAIL", "UNKNOWN", "EXCLUDED"]
    reason: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=4000)
    expected_version: int | None = Field(default=None, ge=1)
    expected_evidence_hash: str | None = Field(default=None, min_length=64, max_length=64)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


def _ensure_project_owner(db: Session, project_id: str, user_id: str) -> Project:
    proj = db.get(Project, project_id)
    if proj is None or proj.owner_id != user_id:
        raise AppError(status_code=404, code="PROJECT_NOT_FOUND", message="Project not found.")
    return proj


def _serialize_calibration_set(row: CalibrationSet) -> dict[str, Any]:
    try:
        items = json.loads(row.case_keys_json or "[]")
    except Exception:
        items = []
    return {
        "id": row.id,
        "project_id": row.project_id,
        "name": row.name,
        "set_kind": row.set_kind,
        "version_number": row.version_number,
        "dataset_version_id": row.dataset_version_id,
        "evaluator_profile_id": row.evaluator_profile_id,
        "frozen_evaluator_config_hash": row.frozen_evaluator_config_hash,
        "frozen_rubric_hash": row.frozen_rubric_hash,
        "case_count": len(items) if isinstance(items, list) else 0,
        "overlap_checked_against_id": row.overlap_checked_against_id,
        "is_locked": row.is_locked,
        "created_at": row.created_at.isoformat(),
    }


def _serialize_queue_summary(db: Session, row: ReviewQueue) -> dict[str, Any]:
    items = (
        db.execute(select(ReviewQueueItem).where(ReviewQueueItem.queue_id == row.id))
        .scalars()
        .all()
    )
    total = len(items)
    submitted = sum(
        1 for i in items if i.review_status in ("submitted", "qc_finalized", "excluded")
    )
    qc_finalized = sum(1 for i in items if i.review_status == "qc_finalized")
    return {
        "id": row.id,
        "project_id": row.project_id,
        "run_id": row.run_id,
        "evaluation_job_id": row.evaluation_job_id,
        "calibration_set_id": row.calibration_set_id,
        "name": row.name,
        "sampling_strategy": row.sampling_strategy,
        "sampling_seed": row.sampling_seed,
        "sampling_version": row.sampling_version,
        "status": row.status,
        "total_items": total,
        "reviewed_items": submitted,
        "qc_finalized_items": qc_finalized,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/projects/{project_id}/calibration-sets")
def list_calibration_sets_endpoint(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    rows = (
        db.execute(
            select(CalibrationSet)
            .where(CalibrationSet.project_id == project_id)
            .order_by(CalibrationSet.created_at.desc())
        )
        .scalars()
        .all()
    )
    return {"items": [_serialize_calibration_set(r) for r in rows]}


@router.post("/projects/{project_id}/calibration-sets", status_code=status.HTTP_201_CREATED)
def create_calibration_set_endpoint(
    project_id: str,
    body: CalibrationSetCreateIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    _: Annotated[UserSession, Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    row = create_calibration_set(
        db,
        project_id=project_id,
        user=user,
        name=body.name.strip(),
        set_kind=body.set_kind,
        dataset_version_id=body.dataset_version_id,
        evaluator_profile_id=body.evaluator_profile_id,
        check_against_set_id=body.check_against_set_id,
    )
    return _serialize_calibration_set(row)


@router.get("/projects/{project_id}/review-queues")
def list_review_queues_endpoint(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    run_id: str | None = Query(default=None),
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    stmt = select(ReviewQueue).where(ReviewQueue.project_id == project_id)
    if run_id:
        stmt = stmt.where(ReviewQueue.run_id == run_id)
    rows = db.execute(stmt.order_by(ReviewQueue.created_at.desc())).scalars().all()
    return {"items": [_serialize_queue_summary(db, r) for r in rows]}


@router.post("/projects/{project_id}/review-queues", status_code=status.HTTP_201_CREATED)
def create_review_queue_endpoint(
    project_id: str,
    body: ReviewQueueCreateIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    _: Annotated[UserSession, Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    queue = create_review_queue(
        db,
        project_id=project_id,
        run_id=body.run_id,
        user=user,
        name=body.name.strip(),
        sampling_strategy=body.sampling_strategy,
        target_size=body.target_size,
        seed=body.seed,
        include_priority_critical_fail=body.include_priority_critical_fail,
        evaluation_job_id=body.evaluation_job_id,
        calibration_set_id=body.calibration_set_id,
    )
    return _serialize_queue_summary(db, queue)


@router.get("/projects/{project_id}/review-queues/{queue_id}")
def get_review_queue_detail_endpoint(
    project_id: str,
    queue_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    queue = db.get(ReviewQueue, queue_id)
    if queue is None or queue.project_id != project_id:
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
    summary = _serialize_queue_summary(db, queue)
    summary["items"] = [
        serialize_queue_item(db, item=it, current_user_id=user.id, include_turns=False)
        for it in items
    ]
    return summary


@router.get("/projects/{project_id}/review-queues/{queue_id}/items/{item_id}")
def get_review_item_detail_endpoint(
    project_id: str,
    queue_id: str,
    item_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    item = db.get(ReviewQueueItem, item_id)
    if item is None or item.project_id != project_id or item.queue_id != queue_id:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )
    return serialize_queue_item(db, item=item, current_user_id=user.id, include_turns=True)


@router.post("/projects/{project_id}/review-queues/{queue_id}/items/{item_id}/submit")
def submit_blind_review_endpoint(
    project_id: str,
    queue_id: str,
    item_id: str,
    body: BlindReviewSubmitIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    _: Annotated[UserSession, Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    item = db.get(ReviewQueueItem, item_id)
    if item is None or item.project_id != project_id or item.queue_id != queue_id:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )
    return submit_blind_review(
        db,
        queue_item_id=item_id,
        project_id=project_id,
        user=user,
        human_verdict=body.human_verdict,
        reason=body.reason,
        notes=body.notes,
        expected_version=body.expected_version,
        expected_evidence_hash=body.expected_evidence_hash,
        idempotency_key=body.idempotency_key,
    )


@router.post("/projects/{project_id}/review-queues/{queue_id}/items/{item_id}/revision")
def submit_review_revision_endpoint(
    project_id: str,
    queue_id: str,
    item_id: str,
    body: ReviewRevisionIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    _: Annotated[UserSession, Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    item = db.get(ReviewQueueItem, item_id)
    if item is None or item.project_id != project_id or item.queue_id != queue_id:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )
    return submit_review_revision_or_qc_final(
        db,
        queue_item_id=item_id,
        project_id=project_id,
        user=user,
        review_kind="override_revision",
        human_verdict=body.human_verdict,
        reason=body.reason,
        notes=body.notes,
        expected_version=body.expected_version,
        expected_evidence_hash=body.expected_evidence_hash,
        idempotency_key=body.idempotency_key,
    )


@router.post("/projects/{project_id}/review-queues/{queue_id}/items/{item_id}/qc-final")
def submit_qc_final_endpoint(
    project_id: str,
    queue_id: str,
    item_id: str,
    body: ReviewRevisionIn,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    _: Annotated[UserSession, Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    item = db.get(ReviewQueueItem, item_id)
    if item is None or item.project_id != project_id or item.queue_id != queue_id:
        raise AppError(
            status_code=404, code="REVIEW_ITEM_NOT_FOUND", message="Review item not found."
        )
    return submit_review_revision_or_qc_final(
        db,
        queue_item_id=item_id,
        project_id=project_id,
        user=user,
        review_kind="qc_final",
        human_verdict=body.human_verdict,
        reason=body.reason,
        notes=body.notes,
        expected_version=body.expected_version,
        expected_evidence_hash=body.expected_evidence_hash,
        idempotency_key=body.idempotency_key,
    )


@router.get("/projects/{project_id}/review-queues/{queue_id}/metrics")
def get_queue_metrics_endpoint(
    project_id: str,
    queue_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    user, _ = auth
    _ensure_project_owner(db, project_id, user.id)
    return get_queue_calibration_metrics(
        db,
        queue_id=queue_id,
        project_id=project_id,
        reviewer_user_id=user.id,
    )
