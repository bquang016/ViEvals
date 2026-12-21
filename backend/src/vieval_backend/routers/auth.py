"""Local account authentication & CSRF lifecycle endpoints (L06, P1-AC06, P1-AC07)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response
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
    hash_password,
    revoke_all_user_sessions,
    revoke_session,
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
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> CsrfBootstrapResponse:
    """Issue a pre-login CSRF bootstrap token cookie (L06)."""
    token = generate_token(32)
    _set_csrf_cookie(response, token=token, settings=settings)
    return CsrfBootstrapResponse(csrf_token=token)


@router.post("/login", response_model=UserProfileResponse)
def login(
    payload: LoginRequest,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    _csrf: Annotated[None, Depends(require_pre_login_csrf)],
) -> UserProfileResponse:
    user = authenticate_user(db, username=payload.username, password=payload.password)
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
