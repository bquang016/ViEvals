"""Local account authentication & CSRF lifecycle endpoints (L06, P1-AC06, P1-AC07, F05)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from vieval_backend.config import Settings
from vieval_backend.deps import (
    get_app_settings,
    get_current_auth,
    get_db,
    require_pre_login_csrf,
    require_session_csrf,
)
from vieval_backend.errors import AppError
from vieval_backend.models import User, UserSession
from vieval_backend.schemas import (
    ChangePasswordRequest,
    CsrfBootstrapResponse,
    LoginRequest,
    LogoutResponse,
    UserProfileResponse,
)
from vieval_backend.security import (
    authenticate_user,
    create_user_session,
    generate_token,
    hash_csrf_token,
    hash_password,
    revoke_all_user_sessions,
    revoke_session,
    validate_active_session,
    verify_csrf_token_hash,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_csrf_cookie(response: Response, *, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _set_session_cookie(response: Response, *, session_id: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_id,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.get("/csrf", response_model=CsrfBootstrapResponse)
def bootstrap_csrf(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> CsrfBootstrapResponse:
    """Issue or preserve CSRF token without breaking an active authenticated session (F05)."""
    existing_csrf = request.cookies.get(settings.csrf_cookie_name)
    session_id = request.cookies.get(settings.session_cookie_name)

    if session_id:
        try:
            _user, session = validate_active_session(db, session_id=session_id, settings=settings)
        except AppError:
            session = None
        if session is not None:
            if existing_csrf and verify_csrf_token_hash(session.csrf_token_hash, existing_csrf):
                # Active session already has a valid CSRF cookie: preserve it for multi-tab safety.
                return CsrfBootstrapResponse(csrf_token=existing_csrf)
            # Active session exists but CSRF cookie is missing/stale: re-sync safely.
            refreshed = generate_token(32)
            session.csrf_token_hash = hash_csrf_token(refreshed)
            db.commit()
            _set_csrf_cookie(response, token=refreshed, settings=settings)
            return CsrfBootstrapResponse(csrf_token=refreshed)

    # Unauthenticated bootstrap: reuse existing pre-login cookie if present to avoid multi-tab race.
    if existing_csrf:
        return CsrfBootstrapResponse(csrf_token=existing_csrf)

    token = generate_token(32)
    _set_csrf_cookie(response, token=token, settings=settings)
    return CsrfBootstrapResponse(csrf_token=token)


@router.post("/login", response_model=UserProfileResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    _csrf: Annotated[None, Depends(require_pre_login_csrf)],
) -> UserProfileResponse:
    user = authenticate_user(db, username=payload.username, password=payload.password)
    # Revoke any prior session carried on the request to prevent session fixation/orphans.
    prior_session_id = request.cookies.get(settings.session_cookie_name)
    if prior_session_id:
        revoke_session(db, session_id=prior_session_id)

    session, rotated_csrf = create_user_session(db, user=user, settings=settings)
    db.commit()

    _set_session_cookie(response, session_id=session.id, settings=settings)
    _set_csrf_cookie(response, token=rotated_csrf, settings=settings)
    return UserProfileResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        preferred_locale=user.preferred_locale,
        can_read_raw_artifacts=user.can_read_raw_artifacts,
        csrf_token=rotated_csrf,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> LogoutResponse:
    _user, session = auth
    revoke_session(db, session_id=session.id)
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    return LogoutResponse(logged_out=True)


@router.post("/change-password", response_model=UserProfileResponse)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> UserProfileResponse:
    user, _old_session = auth
    if not verify_password(user.password_hash, payload.current_password):
        raise AppError(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Current password is incorrect.",
        )
    user.password_hash = hash_password(payload.new_password)
    # Revoke all existing sessions and issue a fresh rotated session + CSRF token
    revoke_all_user_sessions(db, user_id=user.id)
    new_session, rotated_csrf = create_user_session(db, user=user, settings=settings)
    db.commit()

    _set_session_cookie(response, session_id=new_session.id, settings=settings)
    _set_csrf_cookie(response, token=rotated_csrf, settings=settings)
    return UserProfileResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        preferred_locale=user.preferred_locale,
        can_read_raw_artifacts=user.can_read_raw_artifacts,
        csrf_token=rotated_csrf,
    )


@router.get("/me", response_model=UserProfileResponse)
def get_me(
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> UserProfileResponse:
    user, _session = auth
    return UserProfileResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        preferred_locale=user.preferred_locale,
        can_read_raw_artifacts=user.can_read_raw_artifacts,
    )
