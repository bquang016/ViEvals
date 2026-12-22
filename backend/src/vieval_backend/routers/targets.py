"""Target Management, Immutable TargetVersion & Connection Check APIs (P2.3, P2.4, P2.7)."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.deps import (
    get_current_auth,
    get_db,
    get_owned_project,
    get_secret_store,
    require_session_csrf,
)
from vieval_backend.errors import AppError
from vieval_backend.models import EncryptedSecret, Target, TargetVersion, User, UserSession
from vieval_backend.schemas import (
    TargetConnectionTestResponse,
    TargetCreateRequest,
    TargetResponse,
    TargetUpdateRequest,
    TargetVersionCreateRequest,
    TargetVersionResponse,
)
from vieval_core.network_guard import NetworkPolicy, NetworkPolicyError, is_mock_async_client
from vieval_core.secrets import AesGcmSecretStore, EncryptedSecretRecord
from vieval_core.target_adapters import (
    LangflowTargetAdapter,
    LangflowTargetConfig,
    RestTargetAdapter,
    RestTargetConfig,
    validate_target_config,
)

router = APIRouter(tags=["targets"])


def _get_owned_target(target_id: str, db: Session, user: User) -> Target:
    target = db.get(Target, target_id)
    if target is None:
        raise AppError(status_code=404, code="TARGET_NOT_FOUND", message="Target not found.")
    get_owned_project(target.project_id, db, user)
    return target


def _serialize_target(db: Session, t: Target) -> TargetResponse:
    latest = db.scalar(
        select(TargetVersion)
        .where(TargetVersion.target_id == t.id)
        .order_by(TargetVersion.version_number.desc())
        .limit(1)
    )
    return TargetResponse(
        id=t.id,
        project_id=t.project_id,
        name=t.name,
        description=t.description,
        target_type=t.target_type,
        adapter_type=t.adapter_type,
        environment=t.environment,
        allow_production_run=t.allow_production_run,
        status=t.status,
        latest_version_number=latest.version_number if latest else 0,
        latest_version_id=latest.id if latest else None,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def _serialize_version(v: TargetVersion) -> TargetVersionResponse:
    return TargetVersionResponse(
        id=v.id,
        target_id=v.target_id,
        version_number=v.version_number,
        config=json.loads(v.config_json),
        config_hash=v.config_hash,
        capabilities=json.loads(v.capabilities_json),
        secret_ref_id=v.secret_ref_id,
        created_at=v.created_at,
    )


def _create_immutable_version(
    db: Session,
    *,
    target: Target,
    raw_config: dict[str, Any],
    user: User,
) -> TargetVersion:
    # Reject any plaintext credentials in target config (secret_ref_id only — P2.3)
    lowered = json.dumps(raw_config).lower()
    for bad in ('"api_key"', '"password"', '"plaintext"', '"bearer_token"'):
        if bad in lowered:
            raise AppError(
                status_code=400,
                code="TARGET_PLAINTEXT_SECRET_FORBIDDEN",
                message="Target config must use secret_ref_id, never plaintext secrets.",
            )

    adapter_type: Literal["rest", "langflow"] = (
        "langflow" if target.adapter_type == "langflow" else "rest"
    )
    try:
        validated = validate_target_config(adapter_type, raw_config)
    except ValidationError as exc:
        raise AppError(
            status_code=422,
            code="TARGET_CONFIG_INVALID",
            message="Target configuration validation failed.",
            details={"error_count": len(exc.errors())},
        ) from exc

    secret_ref_id = validated.secret_ref_id
    if secret_ref_id:
        sec = db.get(EncryptedSecret, secret_ref_id)
        if sec is None or sec.project_id != target.project_id:
            raise AppError(
                status_code=400,
                code="TARGET_SECRET_REF_INVALID",
                message="Referenced secret does not exist in this project.",
            )

    max_ver = (
        db.scalar(
            select(func.max(TargetVersion.version_number)).where(
                TargetVersion.target_id == target.id
            )
        )
        or 0
    )
    canonical = json.dumps(validated.model_dump(), sort_keys=True)
    config_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    version = TargetVersion(
        target_id=target.id,
        version_number=int(max_ver) + 1,
        config_json=canonical,
        config_hash=config_hash,
        capabilities_json=validated.capabilities.model_dump_json(),
        secret_ref_id=secret_ref_id,
        created_by=user.id,
    )
    db.add(version)
    db.flush()
    return version


@router.get("/projects/{project_id}/targets", response_model=list[TargetResponse])
def list_targets(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> list[TargetResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = db.scalars(
        select(Target)
        .where(Target.project_id == project_id, Target.status != "archived")
        .order_by(Target.created_at.desc())
    ).all()
    return [_serialize_target(db, t) for t in rows]


@router.post("/projects/{project_id}/targets", response_model=TargetResponse, status_code=201)
def create_target(
    project_id: str,
    payload: TargetCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> TargetResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)

    target = Target(
        project_id=project_id,
        name=payload.name,
        description=payload.description,
        target_type=payload.target_type,
        adapter_type=payload.adapter_type,
        environment=payload.environment,
        allow_production_run=(
            payload.allow_production_run if payload.environment == "production" else False
        ),
        status="active",
        created_by=user.id,
    )
    db.add(target)
    db.flush()

    if payload.initial_config is not None:
        _create_immutable_version(db, target=target, raw_config=payload.initial_config, user=user)

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="target",
        entity_id=target.id,
        action="created",
        summary={
            "name": target.name,
            "target_type": target.target_type,
            "adapter_type": target.adapter_type,
            "environment": target.environment,
        },
    )
    db.commit()
    db.refresh(target)
    return _serialize_target(db, target)


@router.patch("/targets/{target_id}", response_model=TargetResponse)
def update_target(
    target_id: str,
    payload: TargetUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> TargetResponse:
    user, _ = auth
    target = _get_owned_target(target_id, db, user)
    if payload.name is not None:
        target.name = payload.name
    if payload.description is not None:
        target.description = payload.description
    if payload.environment is not None:
        target.environment = payload.environment
        if payload.environment != "production":
            target.allow_production_run = False
    if payload.allow_production_run is not None:
        target.allow_production_run = (
            payload.allow_production_run if target.environment == "production" else False
        )
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=target.project_id,
        entity_type="target",
        entity_id=target.id,
        action="updated",
        summary={"environment": target.environment},
    )
    db.commit()
    db.refresh(target)
    return _serialize_target(db, target)


@router.get("/targets/{target_id}/versions", response_model=list[TargetVersionResponse])
def list_target_versions(
    target_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> list[TargetVersionResponse]:
    user, _ = auth
    _get_owned_target(target_id, db, user)
    rows = db.scalars(
        select(TargetVersion)
        .where(TargetVersion.target_id == target_id)
        .order_by(TargetVersion.version_number.desc())
    ).all()
    return [_serialize_version(v) for v in rows]


@router.post(
    "/targets/{target_id}/versions",
    response_model=TargetVersionResponse,
    status_code=201,
)
def create_target_version(
    target_id: str,
    payload: TargetVersionCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> TargetVersionResponse:
    """Create a new immutable TargetVersion with SHA-256 config_hash (P2.3, P2-AC09)."""
    user, _ = auth
    target = _get_owned_target(target_id, db, user)
    version = _create_immutable_version(db, target=target, raw_config=payload.config, user=user)
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=target.project_id,
        entity_type="target_version",
        entity_id=version.id,
        action="created",
        summary={
            "target_id": target.id,
            "version_number": version.version_number,
            "config_hash": version.config_hash,
        },
    )
    db.commit()
    db.refresh(version)
    return _serialize_version(version)


def _resolve_target_secret(
    db: Session, *, secret_ref_id: str | None, secret_store: AesGcmSecretStore
) -> str | None:
    if not secret_ref_id:
        return None
    row = db.get(EncryptedSecret, secret_ref_id)
    if row is None:
        return None
    if row.secret_source == "env_ref" and row.secret_ref:  # noqa: S105
        return secret_store.resolve_env_ref(row.secret_ref)
    if row.ciphertext_b64 and row.nonce_b64:
        rec = EncryptedSecretRecord(
            ciphertext_b64=row.ciphertext_b64,
            nonce_b64=row.nonce_b64,
            key_version=row.key_version,
            masked_preview=row.masked_key_preview,
        )
        return secret_store.decrypt_secret(rec, aad=row.aad)
    return None


@router.post(
    "/targets/{target_id}/versions/{version_id}/test-connection",
    response_model=TargetConnectionTestResponse,
)
async def test_target_version_connection(
    target_id: str,
    version_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> TargetConnectionTestResponse:
    """Test connectivity to a TargetVersion enforcing SSRF & local-first policy (P2.3, P2.7)."""
    user, _ = auth
    target = _get_owned_target(target_id, db, user)
    if target.environment == "production":
        raise AppError(
            status_code=403,
            code="PRODUCTION_TEST_BLOCKED",
            message="Production target connection tests are disabled in Phase 2.",
        )

    version = db.get(TargetVersion, version_id)
    if version is None or version.target_id != target.id:
        raise AppError(
            status_code=404,
            code="TARGET_VERSION_NOT_FOUND",
            message="Target version not found.",
        )

    settings = request.app.state.settings
    policy = NetworkPolicy(
        allow_external_cloud=settings.allow_external_cloud,
        allowed_origins=settings.allowed_local_origins_list,
    )
    injected_client: httpx.AsyncClient | None = getattr(
        request.app.state, "target_http_client", None
    )
    provenance: Literal["mock_transport", "local_authorized"] = (
        "mock_transport" if is_mock_async_client(injected_client) else "local_authorized"
    )
    secret_val = _resolve_target_secret(
        db, secret_ref_id=version.secret_ref_id, secret_store=secret_store
    )
    raw_cfg = json.loads(version.config_json)

    try:
        if target.adapter_type == "langflow":
            lf_adapter = LangflowTargetAdapter(
                config=LangflowTargetConfig.model_validate(raw_cfg),
                policy=policy,
                secret_value=secret_val,
                client=injected_client,
            )
            outcome = await lf_adapter.test_connection()
        else:
            rest_adapter = RestTargetAdapter(
                config=RestTargetConfig.model_validate(raw_cfg),
                policy=policy,
                secret_value=secret_val,
                client=injected_client,
            )
            outcome = await rest_adapter.test_connection()
    except NetworkPolicyError as exc:
        return TargetConnectionTestResponse(
            target_id=target.id,
            version_id=version.id,
            status="policy_blocked",
            latency_ms=0.0,
            error_message=str(exc),
            provenance=provenance,
        )

    mapped_status: Literal["healthy", "auth_failed", "unreachable", "policy_blocked"] = (
        "healthy"
        if outcome.status == "healthy"
        else ("auth_failed" if outcome.status == "auth_failed" else "unreachable")
    )
    return TargetConnectionTestResponse(
        target_id=target.id,
        version_id=version.id,
        status=mapped_status,
        latency_ms=round(outcome.latency_ms, 2),
        error_message=outcome.error_message,
        provenance=provenance,
    )
