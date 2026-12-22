"""Shared target configuration & scoped secret authorization service (M03/A03, M04/A04)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy.orm import Session

from vieval_backend.errors import AppError
from vieval_backend.models import EncryptedSecret
from vieval_core.secrets import AesGcmSecretStore, EncryptedSecretRecord, SecretStoreError
from vieval_core.target_adapters import (
    LangflowTargetConfig,
    RestTargetConfig,
    assert_no_embedded_credentials,
    validate_target_config,
)


def validate_safe_target_config(
    adapter_type: Literal["rest", "langflow"],
    raw_config: dict[str, Any],
) -> RestTargetConfig | LangflowTargetConfig:
    """Validate target config with strict schema & credential-safety checks (no secret echo)."""
    try:
        assert_no_embedded_credentials(raw_config, "config")
    except ValueError as exc:
        raise AppError(
            status_code=400,
            code="TARGET_PLAINTEXT_SECRET_FORBIDDEN",
            message=(
                "Target configuration must use secret_ref_id and never embed plaintext credentials."
            ),
        ) from exc

    try:
        return validate_target_config(adapter_type, raw_config)
    except ValidationError as exc:
        safe_locs = [
            ".".join(str(part) for part in err.get("loc", ())) or "config" for err in exc.errors()
        ]
        # Detect credential-related errors without echoing any input value
        is_cred_error = any(
            "credential" in str(err.get("msg", "")).lower()
            or "secret_ref_id" in str(err.get("msg", "")).lower()
            for err in exc.errors()
        )
        raise AppError(
            status_code=400 if is_cred_error else 422,
            code=(
                "TARGET_PLAINTEXT_SECRET_FORBIDDEN" if is_cred_error else "TARGET_CONFIG_INVALID"
            ),
            message=(
                "Target configuration must use secret_ref_id and never embed plaintext credentials."
                if is_cred_error
                else "Target configuration validation failed."
            ),
            details={"error_count": len(exc.errors()), "fields": safe_locs[:10]},
        ) from exc


def validate_scoped_secret_ref(
    db: Session,
    *,
    project_id: str | None,
    secret_ref_id: str | None,
    auth_type: str,
    is_new_project_import: bool = False,
) -> EncryptedSecret | None:
    """Verify secret_ref_id ownership & scoping on create/version/import (fail closed — M03)."""
    if not secret_ref_id:
        if auth_type != "none":
            raise AppError(
                status_code=400,
                code="TARGET_SECRET_REF_REQUIRED",
                message="secret_ref_id is required when target auth_type is not 'none'.",
            )
        return None

    if is_new_project_import or not project_id:
        raise AppError(
            status_code=400,
            code="IMPORT_SECRET_REF_FORBIDDEN",
            message=(
                "Project import cannot reference existing secrets from another project; "
                "configure project-scoped secret_ref_id after import."
            ),
        )

    sec = db.get(EncryptedSecret, secret_ref_id)
    if sec is None or sec.project_id != project_id:
        raise AppError(
            status_code=400,
            code="TARGET_SECRET_REF_INVALID",
            message="Referenced secret does not exist in this project.",
        )
    return sec


def resolve_scoped_target_secret(
    db: Session,
    *,
    project_id: str,
    secret_ref_id: str | None,
    auth_type: str,
    secret_store: AesGcmSecretStore,
) -> str | None:
    """Resolve a target's secret strictly within its owning project at use time (fail closed)."""
    if not secret_ref_id:
        if auth_type != "none":
            raise AppError(
                status_code=400,
                code="TARGET_SECRET_REF_MISSING",
                message="Target requires a project-scoped secret_ref_id for authentication.",
            )
        return None

    row = db.get(EncryptedSecret, secret_ref_id)
    if row is None or row.project_id != project_id:
        raise AppError(
            status_code=403,
            code="TARGET_SECRET_REF_UNAUTHORIZED_OR_REVOKED",
            message="Referenced secret is missing, revoked, or does not belong to this project.",
        )

    try:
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
    except SecretStoreError as exc:
        raise AppError(
            status_code=400,
            code="TARGET_SECRET_RESOLUTION_FAILED",
            message="Unable to resolve referenced target secret.",
        ) from exc

    raise AppError(
        status_code=400,
        code="TARGET_SECRET_RESOLUTION_FAILED",
        message="Referenced target secret record is incomplete.",
    )
