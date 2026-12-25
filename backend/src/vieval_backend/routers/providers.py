"""Shared Provider Profiles, Dynamic Model Discovery & Health Check APIs (P2.5, P2.6, P2.10–12)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.config import Settings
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
from vieval_core.target_adapters import assert_safe_url, sanitize_url_for_display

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


def _next_monotonic_utc(prev: datetime | None) -> datetime:
    now = datetime.now(UTC)
    if prev is None:
        return now
    prev_utc = prev if prev.tzinfo is not None else prev.replace(tzinfo=UTC)
    if now <= prev_utc:
        return prev_utc + timedelta(microseconds=1)
    return now


def _validate_provider_base_url(base_url: str) -> str:
    try:
        return assert_safe_url(base_url, "base_url")
    except ValueError:
        raise AppError(
            status_code=400,
            code="PROVIDER_BASE_URL_UNSAFE",
            message=(
                "Provider base_url must be a valid http/https URL without embedded credentials."
            ),
        ) from None


def _invalidate_provider_cache_fail_closed(db: Session, prov: ProviderProfile) -> None:
    prov.catalog_credential_revision = None
    prov.state_generation = prov.state_generation + 1
    if prov.selected_model_id:
        prov.selected_model_verification = "stale"
    db.commit()


def _serialize_provider(prov: ProviderProfile) -> ProviderProfileResponse:
    catalog_items = json.loads(prov.discovered_catalog_json) if prov.discovered_catalog_json else []
    stale = _is_catalog_stale(prov)
    return ProviderProfileResponse(
        id=prov.id,
        owner_id=prov.owner_id,
        name=prov.name,
        provider_type=prov.provider_type,  # type: ignore[arg-type]
        base_url=sanitize_url_for_display(prov.base_url),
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
    try:
        if prov.secret_source == "env_ref":  # noqa: S105
            if not prov.secret_ref:
                raise SecretStoreError("Missing env_ref secret reference.")
            return secret_store.resolve_env_ref(prov.secret_ref)
        if prov.secret_source == "encrypted_db":  # noqa: S105
            if not (prov.ciphertext_b64 and prov.nonce_b64 and prov.aad):
                raise SecretStoreError("Incomplete encrypted_db secret record.")
            rec = EncryptedSecretRecord(
                ciphertext_b64=prov.ciphertext_b64,
                nonce_b64=prov.nonce_b64,
                key_version=prov.key_version,
                masked_preview=prov.masked_key_preview,
            )
            return secret_store.decrypt_secret(rec, aad=prov.aad)
    except SecretStoreError:
        raise AppError(
            status_code=400,
            code="PROVIDER_SECRET_RESOLUTION_FAILED",
            message="Unable to resolve provider credential.",
        ) from None
    raise AppError(
        status_code=400,
        code="PROVIDER_SECRET_RESOLUTION_FAILED",
        message="Unsupported provider credential source.",
    )


def _build_provider_network_policy(settings: Settings) -> NetworkPolicy:
    """Build fail-closed NetworkPolicy for provider discovery/health checks.

    Always permits explicit local origins (`VIEVALS_ALLOWED_LOCAL_ORIGINS`).
    Only adds exact user-authorized Live Judge origins (`VIEVALS_LIVE_JUDGE_ALLOWED_ORIGINS`)
    when `VIEVALS_ALLOW_LIMITED_LIVE_JUDGE=true`. Never unlocks global external cloud.
    """
    allowed_origins: list[str] = list(settings.allowed_local_origins_list)
    if settings.allow_limited_live_judge:
        for origin in settings.live_judge_allowed_origins_list:
            if origin not in allowed_origins:
                allowed_origins.append(origin)
    return NetworkPolicy(
        allow_external_cloud=settings.allow_external_cloud,
        allowed_origins=allowed_origins,
    )


def _refine_policy_blocked_error(
    *,
    settings: Settings,
    error_code: str | None,
    error_message: str | None,
) -> tuple[str | None, str | None]:
    """Differentiate opt-in disabled vs origin-not-allowlisted vs SSRF/redirect blocks."""
    if error_code != "PROVIDER_POLICY_BLOCKED":
        return error_code, error_message
    msg = error_message or ""
    if "local-first guard" not in msg:
        return error_code, error_message
    if not settings.allow_limited_live_judge and not settings.allow_external_cloud:
        return (
            "LIVE_JUDGE_OPT_IN_REQUIRED",
            "Live provider discovery is disabled by default ($0 local-first policy). "
            "Enable VIEVALS_ALLOW_LIMITED_LIVE_JUDGE=true and add this exact origin to "
            "VIEVALS_LIVE_JUDGE_ALLOWED_ORIGINS (or VIEVALS_ALLOWED_LOCAL_ORIGINS for local "
            "gateways), then restart backend and worker.",
        )
    return (
        "PROVIDER_ORIGIN_NOT_ALLOWED",
        "Provider origin is not in VIEVALS_LIVE_JUDGE_ALLOWED_ORIGINS or "
        "VIEVALS_ALLOWED_LOCAL_ORIGINS. Add the exact scheme://host[:port] origin and restart "
        "backend and worker.",
    )


def _build_provider_client(
    request: Request, prov: ProviderProfile, secret_store: AesGcmSecretStore
) -> DynamicProviderClient:
    settings: Settings = request.app.state.settings
    policy = _build_provider_network_policy(settings)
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
    base_url = _validate_provider_base_url(base_url)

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
    if payload.base_url is not None:
        cleaned_url = payload.base_url.strip()
        if not cleaned_url:
            if prov.provider_type == "openai_compatible":
                raise AppError(
                    status_code=400,
                    code="BASE_URL_REQUIRED",
                    message="base_url is required for openai_compatible providers.",
                )
            cleaned_url = DEFAULT_PROVIDER_BASE_URLS[prov.provider_type]  # type: ignore[index]
        cleaned_url = _validate_provider_base_url(cleaned_url)
        if cleaned_url != prov.base_url:
            prov.base_url = cleaned_url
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

    # Always advance monotonic state_generation on any config/enable/credential change (OC01/IA09)
    prov.state_generation += 1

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
    prov.state_generation += 1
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
    start_generation = prov.state_generation
    start_catalog_rev = prov.catalog_credential_revision
    start_catalog_refreshed_at = prov.catalog_refreshed_at
    start_selected_model_id = prov.selected_model_id
    start_selected_verification = prov.selected_model_verification

    try:
        client = _build_provider_client(request, prov, secret_store)
    except AppError:
        _invalidate_provider_cache_fail_closed(db, prov)
        raise

    result = await client.list_models()
    if result.status == "policy_blocked":
        refined_code, refined_msg = _refine_policy_blocked_error(
            settings=request.app.state.settings,
            error_code=result.error_code,
            error_message=result.error_message,
        )
        result = result.model_copy(
            update={"error_code": refined_code, "error_message": refined_msg}
        )
    now = _next_monotonic_utc(start_catalog_refreshed_at)

    # Atomic conditional OCC update tied to state_generation, selected model, catalog & config
    # Prevents ABA, refresh-vs-selection, refresh-vs-refresh, disable-reenable & key races (OC01)
    where_clauses = [
        ProviderProfile.id == prov.id,
        ProviderProfile.owner_id == user.id,
        ProviderProfile.is_enabled.is_(True),
        ProviderProfile.credential_revision == start_revision,
        ProviderProfile.state_generation == start_generation,
        (
            ProviderProfile.selected_model_id == start_selected_model_id
            if start_selected_model_id is not None
            else ProviderProfile.selected_model_id.is_(None)
        ),
        (
            ProviderProfile.catalog_credential_revision == start_catalog_rev
            if start_catalog_rev is not None
            else ProviderProfile.catalog_credential_revision.is_(None)
        ),
        (
            ProviderProfile.catalog_refreshed_at == start_catalog_refreshed_at
            if start_catalog_refreshed_at is not None
            else ProviderProfile.catalog_refreshed_at.is_(None)
        ),
    ]

    if result.status == "ok":
        serialized_models = [m.model_dump() for m in result.models]
        discovered_ids = {m.model_id for m in result.models}
        # Do NOT auto-switch if previously selected model disappeared; mark stale/unavailable
        new_verification = start_selected_verification
        if start_selected_model_id and start_selected_model_id not in discovered_ids:
            new_verification = "stale"
        update_values: dict[str, object] = {
            "discovered_catalog_json": json.dumps(serialized_models),
            "catalog_credential_revision": start_revision,
            "catalog_provenance": result.provenance,
            "catalog_refreshed_at": now,
            "selected_model_verification": new_verification,
            "state_generation": start_generation + 1,
            "updated_at": now,
        }
    else:
        # Fail closed: failed/empty/unsupported refresh invalidates prior cached catalog (M05)
        new_verification = "stale" if start_selected_model_id else start_selected_verification
        update_values = {
            "catalog_credential_revision": None,
            "catalog_provenance": result.provenance,
            "catalog_refreshed_at": now,
            "selected_model_verification": new_verification,
            "state_generation": start_generation + 1,
            "updated_at": now,
        }

    exec_res = db.execute(update(ProviderProfile).where(*where_clauses).values(**update_values))
    assert isinstance(exec_res, CursorResult)
    if exec_res.rowcount != 1:
        db.rollback()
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
                "Provider credentials, endpoint, catalog, or enabled state changed concurrently; "
                "stale refresh discarded, retry discovery."
            ),
        )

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

    start_revision = prov.credential_revision
    start_generation = prov.state_generation
    start_catalog_refreshed_at = prov.catalog_refreshed_at
    start_data_classification = prov.data_classification
    exec_res = db.execute(
        update(ProviderProfile)
        .where(
            ProviderProfile.id == prov.id,
            ProviderProfile.owner_id == user.id,
            ProviderProfile.is_enabled.is_(True),
            ProviderProfile.credential_revision == start_revision,
            ProviderProfile.catalog_credential_revision == start_revision,
            ProviderProfile.state_generation == start_generation,
            ProviderProfile.data_classification == start_data_classification,
            (
                ProviderProfile.catalog_refreshed_at == start_catalog_refreshed_at
                if start_catalog_refreshed_at is not None
                else ProviderProfile.catalog_refreshed_at.is_(None)
            ),
        )
        .values(
            selected_model_id=matched.model_id,
            selected_model_display_name=matched.display_name,
            selected_model_verification="discovered",
            state_generation=start_generation + 1,
            updated_at=datetime.now(UTC),
        )
    )
    assert isinstance(exec_res, CursorResult)
    if exec_res.rowcount != 1:
        db.rollback()
        raise AppError(
            status_code=409,
            code="PROVIDER_REVISION_CHANGED",
            message="Provider state changed during model selection; refresh catalog and retry.",
        )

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
    start_generation = prov.state_generation
    start_selected_model_id = prov.selected_model_id
    start_selected_verification = prov.selected_model_verification
    start_catalog_rev = prov.catalog_credential_revision
    start_catalog_refreshed_at = prov.catalog_refreshed_at

    try:
        client = _build_provider_client(request, prov, secret_store)
    except AppError:
        _invalidate_provider_cache_fail_closed(db, prov)
        raise

    outcome, discovery = await client.health_check(
        mode=payload.mode,
        selected_model_id=start_selected_model_id,
        fee_warning_acknowledged=payload.fee_warning_acknowledged,
    )
    if outcome.status == "policy_blocked":
        refined_code, refined_msg = _refine_policy_blocked_error(
            settings=request.app.state.settings,
            error_code=outcome.error_code,
            error_message=outcome.error_message,
        )
        outcome = outcome.model_copy(
            update={"error_code": refined_code, "error_message": refined_msg}
        )

    if outcome.status == "fee_confirmation_required":
        raise AppError(
            status_code=400,
            code="FEE_WARNING_ACK_REQUIRED",
            message=outcome.error_message or "Explicit fee warning acknowledgement is required.",
        )

    now = _next_monotonic_utc(start_catalog_refreshed_at)
    hc_values: dict[str, object] = {
        "last_health_status": outcome.status,
        "last_health_checked_at": now,
        "state_generation": start_generation + 1,
        "updated_at": now,
    }
    if discovery is not None and discovery.status == "ok" and outcome.status == "healthy":
        hc_values["discovered_catalog_json"] = json.dumps(
            [m.model_dump() for m in discovery.models]
        )
        hc_values["catalog_credential_revision"] = start_revision
        hc_values["catalog_provenance"] = discovery.provenance
        hc_values["catalog_refreshed_at"] = now
        if start_selected_model_id:
            hc_values["selected_model_verification"] = outcome.verification_level
    else:
        # Fail closed per MA05/FH02: failed health check or failed probe invalidates usable
        # catalog cache even if discovery succeeded, while ProviderHealthCheck history
        # preserves the honest discovery vs inference verification_level.
        hc_values["catalog_credential_revision"] = None
        if discovery is not None:
            hc_values["catalog_provenance"] = discovery.provenance
        if start_selected_model_id:
            hc_values["selected_model_verification"] = "stale"
        else:
            hc_values["selected_model_verification"] = start_selected_verification

    exec_res = db.execute(
        update(ProviderProfile)
        .where(
            ProviderProfile.id == prov.id,
            ProviderProfile.owner_id == user.id,
            ProviderProfile.is_enabled.is_(True),
            ProviderProfile.credential_revision == start_revision,
            ProviderProfile.state_generation == start_generation,
            (
                ProviderProfile.selected_model_id == start_selected_model_id
                if start_selected_model_id is not None
                else ProviderProfile.selected_model_id.is_(None)
            ),
            (
                ProviderProfile.catalog_credential_revision == start_catalog_rev
                if start_catalog_rev is not None
                else ProviderProfile.catalog_credential_revision.is_(None)
            ),
            (
                ProviderProfile.catalog_refreshed_at == start_catalog_refreshed_at
                if start_catalog_refreshed_at is not None
                else ProviderProfile.catalog_refreshed_at.is_(None)
            ),
        )
        .values(**hc_values)
    )
    assert isinstance(exec_res, CursorResult)
    if exec_res.rowcount != 1:
        db.rollback()
        raise AppError(
            status_code=409,
            code="PROVIDER_REVISION_CHANGED",
            message="Provider configuration changed during health check; retry after refresh.",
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
