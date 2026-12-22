"""Phase 1 mock job endpoints for Dramatiq queue -> PostgreSQL smoke verification (P1.5, P1.7)."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from vieval_backend.deps import get_current_auth, get_db, get_owned_project, require_session_csrf
from vieval_backend.errors import AppError
from vieval_backend.models import MockJob, User, UserSession
from vieval_backend.schemas import MockJobCreateRequest, MockJobResponse
from vieval_core.mock_adapters import MockEndpointNotAllowedError, validate_mock_endpoint_url

router = APIRouter(prefix="/projects/{project_id}/mock-jobs", tags=["mock-jobs-foundation"])

_ENDPOINT_PAYLOAD_KEYS: tuple[str, ...] = (
    "mock_endpoint_url",
    "endpoint_url",
    "target_url",
    "url",
)


def _validate_mock_job_payload(payload: dict[str, Any], allowed_endpoints: list[str]) -> None:
    """Reject arbitrary target URLs from API payload (F01, FA02 fail-closed)."""
    for key in _ENDPOINT_PAYLOAD_KEYS:
        if key not in payload or payload[key] is None:
            continue
        raw_url = payload[key]
        if not isinstance(raw_url, str):
            raise AppError(
                status_code=400,
                code="MOCK_ENDPOINT_NOT_ALLOWED",
                message="Mock endpoint URL must be a configured allowlisted string.",
            )
        try:
            validate_mock_endpoint_url(raw_url, allowed_endpoints=allowed_endpoints)
        except MockEndpointNotAllowedError as exc:
            raise AppError(
                status_code=400,
                code="MOCK_ENDPOINT_NOT_ALLOWED",
                message="Arbitrary or unconfigured mock endpoint URLs are not permitted.",
            ) from exc


def _to_response(row: MockJob) -> MockJobResponse:
    return MockJobResponse(
        id=row.id,
        project_id=row.project_id,
        queue_name=row.queue_name,
        status=row.status,
        payload=json.loads(row.payload_json),
        result=json.loads(row.result_json) if row.result_json else None,
        attempt_count=row.attempt_count,
        has_business_side_effects=row.has_business_side_effects,
        error_code=row.error_code,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _default_dispatch(queue_name: str, job_id: str, redis_url: str) -> None:
    import dramatiq
    from dramatiq.brokers.redis import RedisBroker

    broker = RedisBroker(url=redis_url)
    dramatiq.set_broker(broker)
    actor_name = (
        "run_mock_execution_job" if queue_name == "execution_jobs" else "run_mock_evaluation_job"
    )
    msg: dramatiq.Message[Any] = dramatiq.Message(
        queue_name=queue_name,
        actor_name=actor_name,
        args=(job_id,),
        kwargs={},
        options={},
    )
    broker.enqueue(msg)


@router.get("", response_model=list[MockJobResponse])
def list_mock_jobs(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> list[MockJobResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = db.scalars(
        select(MockJob).where(MockJob.project_id == project_id).order_by(MockJob.created_at.desc())
    ).all()
    return [_to_response(r) for r in rows]


@router.post("", response_model=MockJobResponse, status_code=202)
def enqueue_mock_job(
    project_id: str,
    payload: MockJobCreateRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> MockJobResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    _validate_mock_job_payload(
        payload.payload,
        request.app.state.settings.allowed_mock_endpoints_list,
    )

    row = MockJob(
        project_id=project_id,
        queue_name=payload.queue_name,
        status="queued",
        payload_json=json.dumps(payload.payload),
        has_business_side_effects=payload.has_business_side_effects,
        created_by=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    dispatcher: Any = getattr(request.app.state, "mock_job_dispatcher", None)
    if dispatcher is not None:
        dispatcher(row.queue_name, row.id)
    else:
        _default_dispatch(row.queue_name, row.id, request.app.state.settings.redis_url)

    return _to_response(row)


@router.get("/{job_id}", response_model=MockJobResponse)
def get_mock_job(
    project_id: str,
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> MockJobResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = db.get(MockJob, job_id)
    if row is None or row.project_id != project_id:
        raise AppError(status_code=404, code="MOCK_JOB_NOT_FOUND", message="Mock job not found.")
    return _to_response(row)
