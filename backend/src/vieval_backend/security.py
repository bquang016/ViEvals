"""Argon2id password hashing, session lifecycle, and CSRF protection (L06, P1-AC06, P1-AC07)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from vieval_backend.config import Settings
from vieval_backend.errors import AppError
from vieval_backend.models import User, UserSession

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise AppError(
            status_code=400,
            code="WEAK_PASSWORD",
            message="Password must be at least 8 characters.",
        )
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_csrf_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_csrf_token_hash(stored_hash: str, provided_token: str) -> bool:
    computed = hash_csrf_token(provided_token)
    return hmac.compare_digest(stored_hash, computed)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def create_user_session(
    db: Session,
    *,
    user: User,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[UserSession, str]:
    """Create a fresh rotated session ID and session-bound CSRF token."""
    current = now or datetime.now(UTC)
    session_id = generate_token(32)
    csrf_raw = generate_token(32)
    session = UserSession(
        id=session_id,
        user_id=user.id,
        csrf_token_hash=hash_csrf_token(csrf_raw),
        created_at=current,
        last_seen_at=current,
        expires_at=current + timedelta(hours=settings.session_absolute_hours),
        revoked_at=None,
    )
    db.add(session)
    db.flush()
    return session, csrf_raw


def validate_active_session(
    db: Session,
    *,
    session_id: str | None,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[User, UserSession]:
    """Verify session exists, is not revoked, and satisfies idle + absolute expiry."""
    if not session_id:
        raise AppError(
            status_code=401,
            code="UNAUTHENTICATED",
            message="Authentication required.",
        )
    current = now or datetime.now(UTC)
    session = db.get(UserSession, session_id)
    if session is None or session.revoked_at is not None:
        raise AppError(
            status_code=401,
            code="SESSION_INVALID",
            message="Session is invalid or revoked.",
        )
    if current >= _as_utc(session.expires_at):
        session.revoked_at = current
        db.commit()
        raise AppError(
            status_code=401,
            code="SESSION_EXPIRED",
            message="Session absolute lifetime has expired.",
        )
    idle_deadline = _as_utc(session.last_seen_at) + timedelta(minutes=settings.session_idle_minutes)
    if current >= idle_deadline:
        session.revoked_at = current
        db.commit()
        raise AppError(
            status_code=401,
            code="SESSION_IDLE_EXPIRED",
            message="Session idle timeout has expired.",
        )

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=401,
            code="USER_INACTIVE",
            message="User account is inactive.",
        )

    session.last_seen_at = current
    db.commit()
    return user, session


def revoke_session(db: Session, *, session_id: str) -> None:
    session = db.get(UserSession, session_id)
    if session and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.commit()


def revoke_all_user_sessions(
    db: Session, *, user_id: str, except_session_id: str | None = None
) -> None:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    if except_session_id:
        stmt = stmt.where(UserSession.id != except_session_id)
    db.execute(stmt)
    db.commit()


def validate_origin_or_referer(
    *, origin: str | None, referer: str | None, allowed_origins: list[str]
) -> None:
    """Validate Origin or Referer header against allowed origins for CSRF defense."""
    candidate = origin
    if not candidate and referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            candidate = f"{parsed.scheme}://{parsed.netloc}"
    if not candidate:
        raise AppError(
            status_code=403,
            code="CSRF_ORIGIN_MISSING",
            message="Missing Origin or Referer header on state-changing request.",
        )
    normalized = candidate.rstrip("/")
    if normalized not in allowed_origins:
        raise AppError(
            status_code=403,
            code="CSRF_ORIGIN_REJECTED",
            message="Request origin is not permitted.",
            details={"origin": normalized},
        )


def authenticate_user(db: Session, *, username: str, password: str) -> User:
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        raise AppError(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid username or password.",
        )
    return user
