"""Shared Provider Profiles, Dynamic Model Discovery & Health Check APIs (P2.5, P2.6, P2.10–12)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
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
from vieval_backend.models import (
    ProjectProviderAllowlist,
    ProviderHealthCheck,
    ProviderProfile,
    User,
    UserSession,
)
from vieval_backend.schemas import (
    DiscoveredModelItem,
    ProviderCatalogResponse,
    ProviderHealthCheckRequest,
    ProviderHealthCheckResponse,
    ProviderProfileCreateRequest,
    ProviderProfileResponse,
    ProviderProfileUpdateRequest,
    ProviderSelectModelRequest,
)
from vieval_core.network_guard import NetworkPolicy
from vieval_core.provider_adapters import DEFAULT_PROVIDER_BASE_URLS, DynamicProviderClient
from vieval_core.secrets import (
    AesGcmSecretStore,
    EncryptedSecretRecord,
    SecretStoreError,
    mask_secret,
)

router = APIRouter(prefix="/providers", tags=["providers"])


def _get_owned_provider(provider_id: str, db: Session, user: User) -> ProviderProfile:
    prov = db.get(ProviderProfile, provider_id)
    if prov is None or prov.owner_id != user.id:
        raise AppError(
            status_code=404,
            code="PROVIDER_NOT_FOUND",
            message="Provider profile not found.",
        )
    return prov


_CATALOG_TTL = timedelta(hours=24)


def _is_catalog_stale(prov: ProviderProfile) -> bool:
    if not prov.is_enabled:
        return True
    if not prov.discovered_catalog_json:
        return True
    if prov.catalog_credential_revision != prov.credential_revision:
        return True
    if prov.catalog_refreshed_at is None:
        return True
    refreshed = prov.catalog_refreshed_at
    if refreshed.tzinfo is None:
        refreshed = refreshed.replace(tzinfo=UTC)
    if (datetime.now(UTC) - refreshed) > _CATALOG_TTL:
        return True
    return False


def _serialize_provider(prov: ProviderProfile) -> ProviderProfileResponse:
    catalog_items = json.loads(prov.discovered_catalog_json) if prov.discovered_catalog_json else []
    stale = _is_catalog_stale(prov)
    return ProviderProfileResponse(
        id=prov.id,
        owner_id=prov.owner_id,
        name=prov.name,
        provider_type=prov.provider_type,  # type: ignore[arg-type]
        base_url=prov.base_url,
        is_enabled=prov.is_enabled,
        secret_source=prov.secret_source,
        key_version=prov.key_version,
        masked_key_preview=prov.masked_key_preview,
        credential_revision=prov.credential_revision,
        selected_model_id=prov.selected_model_id,
        selected_model_display_name=prov.selected_model_display_name,
        selected_model_verification="stale"
        if (stale and prov.selected_model_id)
        else prov.selected_model_verification,
        pricing_input_per_1m_usd=prov.pricing_input_per_1m_usd,
        pricing_output_per_1m_usd=prov.pricing_output_per_1m_usd,
        data_classification=prov.data_classification,
        catalog_is_stale=stale,
        catalog_model_count=len(catalog_items),
        catalog_provenance=prov.catalog_provenance,
        catalog_refreshed_at=prov.catalog_refreshed_at,
        last_health_status=prov.last_health_status,
        last_health_checked_at=prov.last_health_checked_at,
        created_at=prov.created_at,
        updated_at=prov.updated_at,
    )


def _apply_secret_fields(
    *,
    prov: ProviderProfile,
    secret_source: str,
    plaintext_api_key: str | None,
    env_var_name: str | None,
    secret_store: AesGcmSecretStore,
) -> None:
    aad = f"owner:{prov.owner_id}:provider:{prov.id}"
    if secret_source == "none":  # noqa: S105
        prov.secret_source = "none"  # noqa: S105
        prov.secret_ref = None
        prov.aad = None
        prov.ciphertext_b64 = None
        prov.nonce_b64 = None
        prov.masked_key_preview = ""
        return

    if secret_source == "env_ref":  # noqa: S105
        if not env_var_name:
            raise AppError(
                status_code=400,
                code="ENV_REF_REQUIRED",
                message="env_var_name is required when secret_source is env_ref.",
            )
        try:
            resolved = secret_store.resolve_env_ref(env_var_name)
        except SecretStoreError as exc:
            raise AppError(
                status_code=400,
                code="ENV_REF_NOT_ALLOWED",
                message=str(exc),
            ) from exc
        prov.secret_source = "env_ref"  # noqa: S105
        prov.secret_ref = env_var_name
        prov.aad = aad
        prov.ciphertext_b64 = None
        prov.nonce_b64 = None
        prov.key_version = secret_store.active_key_version
        prov.masked_key_preview = mask_secret(resolved)
        return

    if not plaintext_api_key:
        raise AppError(
            status_code=400,
            code="API_KEY_REQUIRED",
            message="plaintext_api_key is required when secret_source is encrypted_db.",
        )
    encrypted = secret_store.encrypt_secret(plaintext_api_key, aad=aad)
    prov.secret_source = "encrypted_db"  # noqa: S105
    prov.secret_ref = None
    prov.aad = aad
    prov.ciphertext_b64 = encrypted.ciphertext_b64
    prov.nonce_b64 = encrypted.nonce_b64
    prov.key_version = encrypted.key_version
    prov.masked_key_preview = encrypted.masked_preview


def _resolve_provider_api_key(prov: ProviderProfile, secret_store: AesGcmSecretStore) -> str | None:
    if prov.secret_source == "none":  # noqa: S105
        return None
    if prov.secret_source == "env_ref" and prov.secret_ref:  # noqa: S105
        return secret_store.resolve_env_ref(prov.secret_ref)
    if prov.secret_source == "encrypted_db" and prov.ciphertext_b64 and prov.nonce_b64 and prov.aad:  # noqa: S105
        rec = EncryptedSecretRecord(
            ciphertext_b64=prov.ciphertext_b64,
            nonce_b64=prov.nonce_b64,
            key_version=prov.key_version,
            masked_preview=prov.masked_key_preview,
        )
        return secret_store.decrypt_secret(rec, aad=prov.aad)
    return None


def _build_provider_client(
    request: Request, prov: ProviderProfile, secret_store: AesGcmSecretStore
) -> DynamicProviderClient:
    settings = request.app.state.settings
    policy = NetworkPolicy(
        allow_external_cloud=settings.allow_external_cloud,
        allowed_origins=settings.allowed_local_origins_list,
    )
    api_key = _resolve_provider_api_key(prov, secret_store)
    injected_client: httpx.AsyncClient | None = getattr(
        request.app.state, "provider_http_client", None
    )
    return DynamicProviderClient(
        provider_type=prov.provider_type,  # type: ignore[arg-type]
        base_url=prov.base_url,
        api_key=api_key,
        policy=policy,
        client=injected_client,
    )


@router.get("", response_model=list[ProviderProfileResponse])
def list_providers(
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> list[ProviderProfileResponse]:
    user, _ = auth
    rows = db.scalars(
        select(ProviderProfile)
        .where(ProviderProfile.owner_id == user.id)
        .order_by(ProviderProfile.created_at.desc())
    ).all()
    return [_serialize_provider(p) for p in rows]


@router.post("", response_model=ProviderProfileResponse, status_code=201)
def create_provider(
    payload: ProviderProfileCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> ProviderProfileResponse:
    user, _ = auth
    base_url = payload.base_url.strip() or DEFAULT_PROVIDER_BASE_URLS[payload.provider_type]
    if payload.provider_type == "openai_compatible" and not base_url:
        raise AppError(
            status_code=400,
            code="BASE_URL_REQUIRED",
            message="base_url is required for openai_compatible providers.",
        )

    prov = ProviderProfile(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        name=payload.name,
        provider_type=payload.provider_type,
        base_url=base_url,
        is_enabled=True,
        pricing_input_per_1m_usd=payload.pricing_input_per_1m_usd,
        pricing_output_per_1m_usd=payload.pricing_output_per_1m_usd,
        data_classification=payload.data_classification,
    )
    _apply_secret_fields(
        prov=prov,
        secret_source=payload.secret_source,
        plaintext_api_key=payload.plaintext_api_key,
        env_var_name=payload.env_var_name,
        secret_store=secret_store,
    )
    db.add(prov)
    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type="provider_profile",
        entity_id=prov.id,
        action="created",
        summary={
            "name": prov.name,
            "provider_type": prov.provider_type,
            "secret_source": prov.secret_source,
            "data_classification": prov.data_classification,
        },
    )
    db.commit()
    db.refresh(prov)
    return _serialize_provider(prov)


@router.patch("/{provider_id}", response_model=ProviderProfileResponse)
def update_provider(
    provider_id: str,
    payload: ProviderProfileUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> ProviderProfileResponse:
    """Update provider config/credentials; invalidates cached catalog on key/endpoint change."""
    user, _ = auth
    prov = _get_owned_provider(provider_id, db, user)
    invalidate_catalog = False

    if payload.name is not None:
        prov.name = payload.name
    if payload.is_enabled is not None:
        prov.is_enabled = payload.is_enabled
        if not payload.is_enabled:
            prov.catalog_credential_revision = None
            if prov.selected_model_id:
                prov.selected_model_verification = "stale"
    if payload.base_url is not None and payload.base_url.strip() != prov.base_url:
        prov.base_url = payload.base_url.strip()
        invalidate_catalog = True
    if payload.pricing_input_per_1m_usd is not None:
        prov.pricing_input_per_1m_usd = payload.pricing_input_per_1m_usd
    if payload.pricing_output_per_1m_usd is not None:
        prov.pricing_output_per_1m_usd = payload.pricing_output_per_1m_usd
    if payload.data_classification is not None:
        prov.data_classification = payload.data_classification

    if (
        payload.secret_source is not None
        or payload.plaintext_api_key is not None
        or payload.env_var_name is not None
    ):
        target_source = payload.secret_source or prov.secret_source
        _apply_secret_fields(
            prov=prov,
            secret_source=target_source,
            plaintext_api_key=payload.plaintext_api_key,
            env_var_name=payload.env_var_name,
            secret_store=secret_store,
        )
        invalidate_catalog = True

    if invalidate_catalog:
        # Increment credential_revision so cached catalog & selected model become stale (P2.12, M05)
        prov.credential_revision += 1
        prov.catalog_credential_revision = None
        if prov.selected_model_id:
            prov.selected_model_verification = "stale"

    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type="provider_profile",
        entity_id=prov.id,
        action="updated",
        summary={
            "is_enabled": prov.is_enabled,
            "credential_revision": prov.credential_revision,
            "catalog_invalidated": invalidate_catalog,
        },
    )
    db.commit()
    db.refresh(prov)
    return _serialize_provider(prov)


@router.post("/{provider_id}/rotate-key", response_model=ProviderProfileResponse)
def rotate_provider_key_encryption(
    provider_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> ProviderProfileResponse:
    """Re-encrypt stored provider API key under active AES-256-GCM key_version (P2.5)."""
    user, _ = auth
    prov = _get_owned_provider(provider_id, db, user)
    if (
        prov.secret_source != "encrypted_db"  # noqa: S105
        or not prov.ciphertext_b64
        or not prov.nonce_b64
        or not prov.aad
    ):
        raise AppError(
            status_code=400,
            code="PROVIDER_KEY_NOT_ROTATABLE",
            message="Only encrypted_db provider credentials can be rotated.",
        )
    old_rec = EncryptedSecretRecord(
        ciphertext_b64=prov.ciphertext_b64,
        nonce_b64=prov.nonce_b64,
        key_version=prov.key_version,
        masked_preview=prov.masked_key_preview,
    )
    rotated = secret_store.rotate_record(old_rec, aad=prov.aad)
    prov.ciphertext_b64 = rotated.ciphertext_b64
    prov.nonce_b64 = rotated.nonce_b64
    prov.key_version = rotated.key_version
    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type="provider_profile",
        entity_id=prov.id,
        action="key_rotated",
        summary={"key_version": prov.key_version},
    )
    db.commit()
    db.refresh(prov)
    return _serialize_provider(prov)


@router.get("/{provider_id}/models", response_model=ProviderCatalogResponse)
def get_cached_provider_models(
    provider_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> ProviderCatalogResponse:
    """Return per-profile cached discovered model catalog with explicit stale flag (P2.12)."""
    user, _ = auth
    prov = _get_owned_provider(provider_id, db, user)
    stale = _is_catalog_stale(prov)
    raw_items = json.loads(prov.discovered_catalog_json) if prov.discovered_catalog_json else []
    models = [DiscoveredModelItem.model_validate(item) for item in raw_items]
    return ProviderCatalogResponse(
        provider_profile_id=prov.id,
        status="stale" if stale else ("ok" if models else "empty"),
        credential_revision=prov.credential_revision,
        is_stale=stale,
        provenance=prov.catalog_provenance,
        refreshed_at=prov.catalog_refreshed_at,
        models=models,
    )


@router.post("/{provider_id}/models/refresh", response_model=ProviderCatalogResponse)
async def refresh_provider_models(
    provider_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> ProviderCatalogResponse:
    """Actively call provider dynamic discovery endpoint & cache scoped to credential_revision."""
    user, _ = auth
    prov = _get_owned_provider(provider_id, db, user)
    if not prov.is_enabled:
        raise AppError(
            status_code=400,
            code="PROVIDER_DISABLED",
            message="Cannot discover models on a disabled provider profile.",
        )

    start_revision = prov.credential_revision
    client = _build_provider_client(request, prov, secret_store)
    result = await client.list_models()
    now = datetime.now(UTC)

    # Re-read provider state to detect concurrent credential/endpoint changes (M05/A05)
    db.refresh(prov)
    if not prov.is_enabled or prov.credential_revision != start_revision:
        prov.catalog_credential_revision = None
        if prov.selected_model_id:
            prov.selected_model_verification = "stale"
        db.commit()
        db.refresh(prov)
        return ProviderCatalogResponse(
            provider_profile_id=prov.id,
            status="stale",
            credential_revision=prov.credential_revision,
            is_stale=True,
            provenance=result.provenance,
            refreshed_at=prov.catalog_refreshed_at,
            models=[],
            error_code="CATALOG_REVISION_CONFLICT",
            error_message=(
                "Provider credentials, endpoint, or enabled state changed during refresh; "
                "catalog invalidated, retry discovery."
            ),
        )

    if result.status == "ok":
        serialized_models = [m.model_dump() for m in result.models]
        prov.discovered_catalog_json = json.dumps(serialized_models)
        prov.catalog_credential_revision = start_revision
        prov.catalog_provenance = result.provenance
        prov.catalog_refreshed_at = now
        # Do NOT auto-switch if previously selected model disappeared; mark stale/unavailable
        if prov.selected_model_id:
            discovered_ids = {m.model_id for m in result.models}
            if prov.selected_model_id not in discovered_ids:
                prov.selected_model_verification = "stale"
    else:
        # Fail closed: failed/empty/unsupported refresh invalidates prior cached catalog (M05)
        prov.catalog_credential_revision = None
        prov.catalog_provenance = result.provenance
        if prov.selected_model_id:
            prov.selected_model_verification = "stale"

    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type="provider_profile",
        entity_id=prov.id,
        action="models_refreshed",
        summary={
            "status": result.status,
            "count": len(result.models),
            "provenance": result.provenance,
        },
    )
    db.commit()
    db.refresh(prov)

    return ProviderCatalogResponse(
        provider_profile_id=prov.id,
        status=result.status,
        credential_revision=prov.credential_revision,
        is_stale=_is_catalog_stale(prov),
        provenance=result.provenance,
        refreshed_at=prov.catalog_refreshed_at,
        models=[DiscoveredModelItem.model_validate(m.model_dump()) for m in result.models],
        error_code=result.error_code,
        error_message=result.error_message,
    )


@router.post("/{provider_id}/select-model", response_model=ProviderProfileResponse)
def select_provider_model(
    provider_id: str,
    payload: ProviderSelectModelRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> ProviderProfileResponse:
    """Select a model strictly from fresh discovered catalog & allowlist (P2.12, P2-AC28/29)."""
    user, _ = auth
    prov = _get_owned_provider(provider_id, db, user)
    if not prov.is_enabled:
        raise AppError(
            status_code=400,
            code="PROVIDER_DISABLED",
            message="Cannot select model on a disabled provider profile.",
        )

    if _is_catalog_stale(prov) or not prov.discovered_catalog_json:
        raise AppError(
            status_code=400,
            code="MODEL_CATALOG_STALE_OR_MISSING",
            message="Refresh model discovery before selecting a model.",
        )

    catalog = [
        DiscoveredModelItem.model_validate(item)
        for item in json.loads(prov.discovered_catalog_json)
    ]
    matched = next((m for m in catalog if m.model_id == payload.model_id), None)
    if matched is None:
        raise AppError(
            status_code=400,
            code="MODEL_NOT_DISCOVERED",
            message="Selected model ID was not found in the provider's discovered catalog.",
        )
    if not matched.judge_eligible:
        raise AppError(
            status_code=400,
            code="MODEL_NOT_JUDGE_ELIGIBLE",
            message="Selected model is not eligible for evaluation/generation.",
        )

    # Optional project allowlist & data classification revalidation (P2-AC17, P2-AC29, M05)
    if payload.project_id:
        project = get_owned_project(payload.project_id, db, user)
        if (
            project.data_classification == "restricted"
            and prov.data_classification == "external_restricted"
        ):
            raise AppError(
                status_code=403,
                code="DATA_POLICY_CONFLICT",
                message="Restricted project cannot use an external_restricted provider profile.",
            )
        allow_row = db.scalar(
            select(ProjectProviderAllowlist).where(
                ProjectProviderAllowlist.project_id == payload.project_id,
                ProjectProviderAllowlist.provider_profile_id == prov.id,
            )
        )
        if allow_row is None:
            raise AppError(
                status_code=403,
                code="PROVIDER_NOT_ALLOWLISTED_FOR_PROJECT",
                message="Provider profile is not allowlisted for this project.",
            )
        if allow_row.allowed_model_ids_json:
            allowed_ids = set(json.loads(allow_row.allowed_model_ids_json))
            if payload.model_id not in allowed_ids:
                raise AppError(
                    status_code=403,
                    code="MODEL_NOT_ALLOWLISTED_FOR_PROJECT",
                    message="Model ID is not permitted by this project's model allowlist.",
                )

    prov.selected_model_id = matched.model_id
    prov.selected_model_display_name = matched.display_name
    prov.selected_model_verification = "discovered"
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=payload.project_id,
        entity_type="provider_profile",
        entity_id=prov.id,
        action="model_selected",
        summary={
            "model_id": matched.model_id,
            "verification": "discovered",
        },
    )
    db.commit()
    db.refresh(prov)
    return _serialize_provider(prov)


@router.post("/{provider_id}/health-check", response_model=ProviderHealthCheckResponse)
async def run_provider_health_check(
    provider_id: str,
    payload: ProviderHealthCheckRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> ProviderHealthCheckResponse:
    """Run sanitized health check & append history; enforces fee warning and $0 guard."""
    user, _ = auth
    prov = _get_owned_provider(provider_id, db, user)
    if not prov.is_enabled:
        raise AppError(
            status_code=400,
            code="PROVIDER_DISABLED",
            message="Cannot run health check on a disabled provider profile.",
        )

    start_revision = prov.credential_revision
    client = _build_provider_client(request, prov, secret_store)
    outcome, discovery = await client.health_check(
        mode=payload.mode,
        selected_model_id=prov.selected_model_id,
        fee_warning_acknowledged=payload.fee_warning_acknowledged,
    )

    if outcome.status == "fee_confirmation_required":
        raise AppError(
            status_code=400,
            code="FEE_WARNING_ACK_REQUIRED",
            message=outcome.error_message or "Explicit fee warning acknowledgement is required.",
        )

    now = datetime.now(UTC)
    db.refresh(prov)
    if not prov.is_enabled or prov.credential_revision != start_revision:
        prov.catalog_credential_revision = None
        if prov.selected_model_id:
            prov.selected_model_verification = "stale"
        db.commit()
        raise AppError(
            status_code=409,
            code="PROVIDER_REVISION_CHANGED",
            message="Provider configuration changed during health check; retry after refresh.",
        )

    if discovery is not None and discovery.status == "ok":
        prov.discovered_catalog_json = json.dumps([m.model_dump() for m in discovery.models])
        prov.catalog_credential_revision = start_revision
        prov.catalog_provenance = discovery.provenance
        prov.catalog_refreshed_at = now
        if prov.selected_model_id and outcome.status == "model_unavailable":
            prov.selected_model_verification = "stale"
    else:
        # Fail closed when health check cannot confirm fresh catalog (M05)
        prov.catalog_credential_revision = None
        if prov.selected_model_id:
            prov.selected_model_verification = "stale"

    prov.last_health_status = outcome.status
    prov.last_health_checked_at = now
    if outcome.status == "healthy" and prov.selected_model_id:
        prov.selected_model_verification = outcome.verification_level
    elif outcome.status != "healthy" and prov.selected_model_id:
        prov.selected_model_verification = (
            "discovered"
            if outcome.verification_level == "discovered" and outcome.status != "model_unavailable"
            else "stale"
        )

    hist = ProviderHealthCheck(
        provider_profile_id=prov.id,
        mode=outcome.mode,
        status=outcome.status,
        verification_level=outcome.verification_level,
        latency_ms=int(round(outcome.latency_ms)),
        discovered_count=outcome.discovered_count,
        error_code=outcome.error_code,
        error_message=outcome.error_message,
        provenance=outcome.provenance,
        checked_by=user.id,
        checked_at=now,
    )
    db.add(hist)
    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type="provider_health_check",
        entity_id=prov.id,
        action="health_checked",
        summary={
            "mode": outcome.mode,
            "status": outcome.status,
            "verification_level": outcome.verification_level,
            "provenance": outcome.provenance,
        },
    )
    db.commit()
    db.refresh(hist)
    return ProviderHealthCheckResponse(
        id=hist.id,
        provider_profile_id=hist.provider_profile_id,
        mode=hist.mode,
        status=hist.status,
        verification_level=hist.verification_level,
        latency_ms=hist.latency_ms,
        discovered_count=hist.discovered_count,
        error_code=hist.error_code,
        error_message=hist.error_message,
        provenance=hist.provenance,
        checked_at=hist.checked_at,
    )


@router.get("/{provider_id}/health-checks", response_model=list[ProviderHealthCheckResponse])
def list_provider_health_checks(
    provider_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> list[ProviderHealthCheckResponse]:
    user, _ = auth
    _get_owned_provider(provider_id, db, user)
    rows = db.scalars(
        select(ProviderHealthCheck)
        .where(ProviderHealthCheck.provider_profile_id == provider_id)
        .order_by(ProviderHealthCheck.checked_at.desc())
        .limit(25)
    ).all()
    return [
        ProviderHealthCheckResponse(
            id=h.id,
            provider_profile_id=h.provider_profile_id,
            mode=h.mode,
            status=h.status,
            verification_level=h.verification_level,
            latency_ms=h.latency_ms,
            discovered_count=h.discovered_count,
            error_code=h.error_code,
            error_message=h.error_message,
            provenance=h.provenance,
            checked_at=h.checked_at,
        )
        for h in rows
    ]
