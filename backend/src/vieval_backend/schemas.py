"""Typed Pydantic v2 request/response schemas for OpenAPI 3.1 codegen (AR16, AR17)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str = "vieval-backend"


class ReadinessResponse(BaseModel):
    status: Literal["ready", "degraded"]
    checks: dict[str, str]


class CsrfBootstrapResponse(BaseModel):
    csrf_token: str


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class UserProfileResponse(BaseModel):
    id: str
    username: str
    email: str
    preferred_locale: str
    can_read_raw_artifacts: bool
    csrf_token: str | None = None


class LogoutResponse(BaseModel):
    logged_out: bool = True


class SyntheticProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=120)


class SyntheticProjectResponse(BaseModel):
    id: str
    owner_id: str
    name: str
    slug: str
    created_at: datetime


class SecretCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    secret_source: Literal["env_ref", "encrypted_db"] = "encrypted_db"  # noqa: S105
    plaintext: str | None = Field(default=None, min_length=1)
    env_var_name: str | None = Field(default=None, min_length=1)


class SecretResponse(BaseModel):
    id: str
    project_id: str
    name: str
    secret_source: str
    key_version: int
    masked_key_preview: str
    updated_at: datetime


class ArtifactCreateRequest(BaseModel):
    content_base64: str = Field(min_length=1)
    content_type: str = "application/json"
    is_raw_sensitive: bool = False


class ArtifactResponse(BaseModel):
    id: str
    project_id: str
    storage_backend: str
    content_type: str
    byte_size: int
    sha256: str
    is_raw_sensitive: bool
    created_at: datetime


class MockJobCreateRequest(BaseModel):
    queue_name: Literal["execution_jobs", "evaluation_jobs"] = "execution_jobs"
    payload: dict[str, Any] = Field(default_factory=dict)
    has_business_side_effects: bool = False


class MockJobResponse(BaseModel):
    id: str
    project_id: str
    queue_name: str
    status: str
    payload: dict[str, Any]
    result: dict[str, Any] | None = None
    attempt_count: int
    has_business_side_effects: bool
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime
