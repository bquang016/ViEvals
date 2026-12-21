"""Health & readiness endpoints (P1.3, P1-AC02)."""

from __future__ import annotations

from typing import Annotated

import redis
from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from vieval_backend.config import Settings
from vieval_backend.deps import get_app_settings, get_db
from vieval_backend.errors import AppError
from vieval_backend.schemas import HealthResponse, ReadinessResponse
from vieval_core.secrets import AesGcmSecretStore, SecretStoreError

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse)
def liveness() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadinessResponse)
def readiness(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ReadinessResponse:
    checks: dict[str, str] = {}
    ok = True

    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
        ok = False

    if getattr(request.app.state, "skip_redis_health", False):
        checks["redis"] = "skipped_in_unit_test"
    else:
        try:
            client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2)
            client.ping()
            client.close()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "error"
            ok = False

    try:
        AesGcmSecretStore(
            active_key_b64=settings.master_key,
            active_key_version=settings.master_key_version,
            legacy_keys_b64=settings.legacy_master_keys_map,
        )
        checks["secret_store"] = "ok"  # noqa: S105
    except SecretStoreError:
        checks["secret_store"] = "error"  # noqa: S105
        ok = False

    if not ok:
        raise AppError(
            status_code=503,
            code="SERVICE_NOT_READY",
            message="One or more dependencies are not ready.",
            details={"checks": checks},
        )
    return ReadinessResponse(status="ready", checks=checks)
