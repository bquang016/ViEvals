"""Minimal synthetic project ownership boundary endpoints for Phase 1 authz tests (L06)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from vieval_backend.deps import get_current_auth, get_db, get_owned_project, require_session_csrf
from vieval_backend.errors import AppError
from vieval_backend.models import Project, User, UserSession
from vieval_backend.schemas import SyntheticProjectCreateRequest, SyntheticProjectResponse

router = APIRouter(prefix="/projects", tags=["projects-foundation"])


@router.get("", response_model=list[SyntheticProjectResponse])
def list_owned_projects(
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> list[SyntheticProjectResponse]:
    user, _ = auth
    rows = db.scalars(select(Project).where(Project.owner_id == user.id)).all()
    return [
        SyntheticProjectResponse(
            id=p.id, owner_id=p.owner_id, name=p.name, slug=p.slug, created_at=p.created_at
        )
        for p in rows
    ]


@router.post("", response_model=SyntheticProjectResponse, status_code=201)
def create_synthetic_project(
    payload: SyntheticProjectCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> SyntheticProjectResponse:
    user, _ = auth
    existing = db.scalar(select(Project).where(Project.slug == payload.slug))
    if existing is not None:
        raise AppError(
            status_code=409,
            code="PROJECT_SLUG_CONFLICT",
            message="Project slug already exists.",
        )
    project = Project(owner_id=user.id, name=payload.name, slug=payload.slug)
    db.add(project)
    db.commit()
    db.refresh(project)
    return SyntheticProjectResponse(
        id=project.id,
        owner_id=project.owner_id,
        name=project.name,
        slug=project.slug,
        created_at=project.created_at,
    )


@router.get("/{project_id}", response_model=SyntheticProjectResponse)
def get_project(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> SyntheticProjectResponse:
    user, _ = auth
    project = get_owned_project(project_id, db, user)
    return SyntheticProjectResponse(
        id=project.id,
        owner_id=project.owner_id,
        name=project.name,
        slug=project.slug,
        created_at=project.created_at,
    )
