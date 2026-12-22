"""Phase 1 AES-256-GCM SecretStore API (never returns plaintext — L06, P1-AC08)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from vieval_backend.deps import (
    get_current_auth,
    get_db,
    get_owned_project,
    get_secret_store,
    require_session_csrf,
)
from vieval_backend.errors import AppError
from vieval_backend.models import EncryptedSecret, User, UserSession
from vieval_backend.schemas import SecretCreateRequest, SecretResponse
from vieval_core.secrets import (
    AesGcmSecretStore,
    EncryptedSecretRecord,
    SecretStoreError,
    mask_secret,
)

router = APIRouter(prefix="/projects/{project_id}/secrets", tags=["secrets-foundation"])


@router.post("", response_model=SecretResponse, status_code=201)
def store_secret(
    project_id: str,
    payload: SecretCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> SecretResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)

    secret_id = str(uuid.uuid4())
    aad = f"project:{project_id}:secret:{secret_id}"

    if payload.secret_source == "env_ref":  # noqa: S105
        if not payload.env_var_name:
            raise AppError(
                status_code=400,
                code="ENV_REF_REQUIRED",
                message="env_var_name is required when secret_source is env_ref.",
            )
        try:
            resolved = secret_store.resolve_env_ref(payload.env_var_name)
        except SecretStoreError as exc:
            msg = str(exc)
            is_disallowed = "allowlist" in msg or "Invalid" in msg
            code = "ENV_REF_NOT_ALLOWED" if is_disallowed else "ENV_REF_MISSING"
            raise AppError(
                status_code=400,
                code=code,
                message=msg,
            ) from exc
        row = EncryptedSecret(
            id=secret_id,
            project_id=project_id,
            name=payload.name,
            secret_source="env_ref",  # noqa: S106
            secret_ref=payload.env_var_name,
            aad=aad,
            ciphertext_b64=None,
            nonce_b64=None,
            key_version=secret_store.active_key_version,
            masked_key_preview=mask_secret(resolved),
            created_by=user.id,
        )
    else:
        if not payload.plaintext:
            raise AppError(
                status_code=400,
                code="PLAINTEXT_REQUIRED",
                message="plaintext is required when secret_source is encrypted_db.",
            )
        encrypted = secret_store.encrypt_secret(payload.plaintext, aad=aad)
        row = EncryptedSecret(
            id=secret_id,
            project_id=project_id,
            name=payload.name,
            secret_source="encrypted_db",  # noqa: S106
            secret_ref=None,
            aad=aad,
            ciphertext_b64=encrypted.ciphertext_b64,
            nonce_b64=encrypted.nonce_b64,
            key_version=encrypted.key_version,
            masked_key_preview=encrypted.masked_preview,
            created_by=user.id,
        )

    db.add(row)
    db.commit()
    db.refresh(row)
    return SecretResponse(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        secret_source=row.secret_source,
        key_version=row.key_version,
        masked_key_preview=row.masked_key_preview,
        updated_at=row.updated_at,
    )


@router.get("/{secret_id}", response_model=SecretResponse)
def get_secret_metadata(
    project_id: str,
    secret_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> SecretResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = db.get(EncryptedSecret, secret_id)
    if row is None or row.project_id != project_id:
        raise AppError(status_code=404, code="SECRET_NOT_FOUND", message="Secret not found.")
    return SecretResponse(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        secret_source=row.secret_source,
        key_version=row.key_version,
        masked_key_preview=row.masked_key_preview,
        updated_at=row.updated_at,
    )


@router.post("/{secret_id}/rotate", response_model=SecretResponse)
def rotate_secret(
    project_id: str,
    secret_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    secret_store: Annotated[AesGcmSecretStore, Depends(get_secret_store)],
) -> SecretResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = db.get(EncryptedSecret, secret_id)
    if row is None or row.project_id != project_id:
        raise AppError(status_code=404, code="SECRET_NOT_FOUND", message="Secret not found.")
    if (
        row.secret_source != "encrypted_db"  # noqa: S105
        or not row.ciphertext_b64
        or not row.nonce_b64
    ):
        raise AppError(
            status_code=400,
            code="SECRET_NOT_ROTATABLE",
            message="Only encrypted_db secrets can be rotated.",
        )

    old_record = EncryptedSecretRecord(
        ciphertext_b64=row.ciphertext_b64,
        nonce_b64=row.nonce_b64,
        key_version=row.key_version,
        masked_preview=row.masked_key_preview,
    )
    rotated = secret_store.rotate_record(old_record, aad=row.aad)
    row.ciphertext_b64 = rotated.ciphertext_b64
    row.nonce_b64 = rotated.nonce_b64
    row.key_version = rotated.key_version
    db.commit()
    db.refresh(row)
    return SecretResponse(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        secret_source=row.secret_source,
        key_version=row.key_version,
        masked_key_preview=row.masked_key_preview,
        updated_at=row.updated_at,
    )
