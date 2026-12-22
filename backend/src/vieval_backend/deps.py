"""FastAPI dependencies for DB, Auth, CSRF, Project Ownership, SecretStore, ArtifactStore."""

from __future__ import annotations

import hmac
from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from vieval_backend.config import Settings
from vieval_backend.errors import AppError
from vieval_backend.models import Project, User, UserSession
from vieval_backend.security import (
    validate_active_session,
    validate_origin_or_referer,
    verify_csrf_token_hash,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.secrets import AesGcmSecretStore, SecretStoreError


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def get_secret_store(request: Request) -> AesGcmSecretStore:
    store = getattr(request.app.state, "secret_store", None)
    if store is None:
        settings: Settings = request.app.state.settings
        try:
            store = AesGcmSecretStore(
                active_key_b64=settings.master_key,
                active_key_version=settings.master_key_version,
                legacy_keys_b64=settings.legacy_master_keys_map,
                allowed_env_refs=settings.allowed_env_secret_refs_set,
            )
            request.app.state.secret_store = store
        except SecretStoreError as exc:
            raise AppError(
                status_code=503,
                code="SECRET_STORE_UNAVAILABLE",
                message="Secret store is unavailable (master key missing or invalid).",
            ) from exc
    return store


def get_artifact_store(request: Request) -> LocalFilesystemArtifactStore:
    store: LocalFilesystemArtifactStore = request.app.state.artifact_store
    return store


def require_pre_login_csrf(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> None:
    """Verify pre-login bootstrap CSRF double-submit cookie + Origin/Referer (L06)."""
    validate_origin_or_referer(
        origin=request.headers.get("origin"),
        referer=request.headers.get("referer"),
        allowed_origins=settings.allowed_origins_list,
    )
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    header_token = request.headers.get("x-csrf-token")
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        raise AppError(
            status_code=403,
            code="CSRF_TOKEN_INVALID",
            message="Invalid or missing CSRF token.",
        )


def get_current_auth(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> tuple[User, UserSession]:
    session_id = request.cookies.get(settings.session_cookie_name)
    return validate_active_session(db, session_id=session_id, settings=settings)


def require_session_csrf(
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> tuple[User, UserSession]:
    """Verify Origin/Referer + session-bound CSRF token on authenticated state-changing calls."""
    user, session = auth
    validate_origin_or_referer(
        origin=request.headers.get("origin"),
        referer=request.headers.get("referer"),
        allowed_origins=settings.allowed_origins_list,
    )
    header_token = request.headers.get("x-csrf-token")
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    if (
        not header_token
        or not cookie_token
        or not hmac.compare_digest(cookie_token, header_token)
        or not verify_csrf_token_hash(session.csrf_token_hash, header_token)
    ):
        raise AppError(
            status_code=403,
            code="CSRF_TOKEN_INVALID",
            message="Session-bound CSRF token verification failed.",
        )
    return user, session


def get_owned_project(
    project_id: str,
    db: Session,
    user: User,
) -> Project:
    """Enforce minimal Phase 1 project ownership boundary (SEC02, L06)."""
    project = db.get(Project, project_id)
    if project is None:
        raise AppError(
            status_code=404,
            code="PROJECT_NOT_FOUND",
            message="Project not found.",
        )
    if project.owner_id != user.id:
        raise AppError(
            status_code=403,
            code="FORBIDDEN_RESOURCE",
            message="You do not have access to this project resource.",
        )
    return project
