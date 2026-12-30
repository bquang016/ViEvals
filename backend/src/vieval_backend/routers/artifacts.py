"""Authorized, path-safe ArtifactStore API (DR-03C, P1-AC09, R06, F04)."""

from __future__ import annotations

import base64
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from vieval_backend.deps import (
    get_artifact_store,
    get_current_auth,
    get_db,
    get_owned_project,
    require_session_csrf,
)
from vieval_backend.errors import AppError
from vieval_backend.models import ArtifactRef, User, UserSession
from vieval_backend.report_service import assert_artifact_not_blind_blocked
from vieval_backend.schemas import ArtifactCreateRequest, ArtifactResponse
from vieval_core.artifacts import (
    CONTENT_TYPE_EXTENSIONS,
    ArtifactIntegrityError,
    ArtifactPathError,
    ArtifactSizeLimitError,
    ArtifactValidationError,
    LocalFilesystemArtifactStore,
)

router = APIRouter(tags=["artifacts-foundation"])


@router.post(
    "/projects/{project_id}/artifacts",
    response_model=ArtifactResponse,
    status_code=201,
)
def upload_artifact(
    project_id: str,
    payload: ArtifactCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> ArtifactResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)

    # Pre-decode base64 bound to prevent memory exhaustion before decoding (F04).
    max_b64_chars = ((artifact_store.max_bytes + 2) // 3) * 4 + 16
    if len(payload.content_base64) > max_b64_chars:
        raise AppError(
            status_code=413,
            code="ARTIFACT_TOO_LARGE",
            message=f"Artifact exceeds maximum allowed size of {artifact_store.max_bytes} bytes.",
        )

    try:
        raw_bytes = base64.b64decode(payload.content_base64, validate=True)
    except Exception as exc:
        raise AppError(
            status_code=400,
            code="INVALID_BASE64_PAYLOAD",
            message="Artifact content_base64 is not valid base64.",
        ) from exc

    artifact_id = str(uuid.uuid4())
    try:
        meta = artifact_store.write_bytes(
            project_id=project_id,
            run_id="phase1-synthetic",
            artifact_id=artifact_id,
            data=raw_bytes,
            content_type=payload.content_type,
        )
    except ArtifactSizeLimitError as exc:
        raise AppError(
            status_code=413,
            code="ARTIFACT_TOO_LARGE",
            message=str(exc),
        ) from exc
    except ArtifactValidationError as exc:
        raise AppError(
            status_code=400,
            code="ARTIFACT_VALIDATION_FAILED",
            message=str(exc),
        ) from exc
    row = ArtifactRef(
        id=artifact_id,
        project_id=project_id,
        storage_backend="filesystem",
        artifact_uri=meta.relative_uri,
        content_type=meta.content_type,
        byte_size=meta.byte_size,
        sha256=meta.sha256,
        is_raw_sensitive=payload.is_raw_sensitive,
        created_by=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ArtifactResponse(
        id=row.id,
        project_id=row.project_id,
        storage_backend=row.storage_backend,
        content_type=row.content_type,
        byte_size=row.byte_size,
        sha256=row.sha256,
        is_raw_sensitive=row.is_raw_sensitive,
        created_at=row.created_at,
    )


@router.get("/artifacts/{artifact_id}")
def download_artifact(
    artifact_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    artifact_store: Annotated[LocalFilesystemArtifactStore, Depends(get_artifact_store)],
) -> Response:
    user, _ = auth
    row = db.get(ArtifactRef, artifact_id)
    if row is None:
        raise AppError(status_code=404, code="ARTIFACT_NOT_FOUND", message="Artifact not found.")

    get_owned_project(row.project_id, db, user)
    assert_artifact_not_blind_blocked(db, artifact_id=row.id, user_id=user.id)

    if row.is_raw_sensitive and not user.can_read_raw_artifacts:
        raise AppError(
            status_code=403,
            code="RAW_ARTIFACT_FORBIDDEN",
            message="Explicit raw artifact access permission is required.",
        )

    try:
        data = artifact_store.read_bytes(
            relative_uri=row.artifact_uri,
            expected_sha256=row.sha256,
        )
    except ArtifactIntegrityError as exc:
        raise AppError(
            status_code=500,
            code="ARTIFACT_INTEGRITY_FAILED",
            message="Artifact failed checksum verification.",
        ) from exc
    except (ArtifactPathError, FileNotFoundError) as exc:
        raise AppError(
            status_code=404,
            code="ARTIFACT_UNAVAILABLE",
            message="Artifact blob is unavailable.",
        ) from exc

    ext = CONTENT_TYPE_EXTENSIONS.get(row.content_type, ".bin")
    return Response(
        content=data,
        media_type=row.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{row.id}{ext}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
