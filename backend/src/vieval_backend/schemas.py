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
    description: str = ""
    data_classification: Literal["internal", "restricted", "public_synthetic"] = "internal"
    retention_days: int = Field(default=90, ge=1, le=3650)
    default_policy: dict[str, Any] | None = None
    quality_gate: dict[str, Any] | None = None
    template_id: Literal["blank", "foodgo_langflow", "synthetic_json_rest"] | None = None


class ProjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    data_classification: Literal["internal", "restricted", "public_synthetic"] | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    default_policy: dict[str, Any] | None = None
    quality_gate: dict[str, Any] | None = None


class ProjectImportPreviewRequest(BaseModel):
    config_json: dict[str, Any]


class ProjectImportPreviewResponse(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    normalized_project: dict[str, Any] | None = None
    target_count: int = 0


class SyntheticProjectResponse(BaseModel):
    id: str
    owner_id: str
    name: str
    slug: str
    description: str = ""
    status: str = "active"
    data_classification: str = "internal"
    retention_days: int = 90
    default_policy: dict[str, Any] = Field(default_factory=dict)
    quality_gate: dict[str, Any] = Field(default_factory=dict)
    target_count: int = 0
    allowed_provider_count: int = 0
    created_at: datetime
    updated_at: datetime | None = None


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


# --- Phase 2: Targets & Immutable TargetVersions (P2.3, P2.4) ---


class TargetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    target_type: Literal["chatbot", "agent", "rag", "workflow"] = "chatbot"
    adapter_type: Literal["rest", "langflow"] = "rest"
    environment: Literal["test", "staging", "production"] = "test"
    allow_production_run: bool = False
    initial_config: dict[str, Any] | None = None


class TargetUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    environment: Literal["test", "staging", "production"] | None = None
    allow_production_run: bool | None = None


class TargetVersionCreateRequest(BaseModel):
    config: dict[str, Any]


class TargetVersionResponse(BaseModel):
    id: str
    target_id: str
    version_number: int
    config: dict[str, Any]
    config_hash: str
    capabilities: dict[str, Any]
    secret_ref_id: str | None = None
    created_at: datetime


class TargetResponse(BaseModel):
    id: str
    project_id: str
    name: str
    description: str
    target_type: str
    adapter_type: str
    environment: str
    allow_production_run: bool
    status: str
    latest_version_number: int = 0
    latest_version_id: str | None = None
    created_at: datetime
    updated_at: datetime


class TargetConnectionTestResponse(BaseModel):
    target_id: str
    version_id: str
    status: Literal["healthy", "auth_failed", "unreachable", "policy_blocked"]
    latency_ms: float
    error_message: str | None = None
    provenance: Literal["mock_transport", "local_authorized"]


# --- Phase 2: Shared Provider Profiles & Dynamic Model Discovery (P2.5, P2.6, P2.10–12) ---

ProviderTypeLiteral = Literal["openai", "anthropic", "gemini", "deepseek", "openai_compatible"]


class ProviderProfileCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    provider_type: ProviderTypeLiteral
    base_url: str = ""
    secret_source: Literal["none", "env_ref", "encrypted_db"] = "none"  # noqa: S105
    plaintext_api_key: str | None = Field(default=None, min_length=1)
    env_var_name: str | None = Field(default=None, min_length=1)
    pricing_input_per_1m_usd: str | None = None
    pricing_output_per_1m_usd: str | None = None
    data_classification: Literal["local_only", "internal_approved", "external_restricted"] = (
        "local_only"
    )


class ProviderProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = None
    is_enabled: bool | None = None
    secret_source: Literal["none", "env_ref", "encrypted_db"] | None = None
    plaintext_api_key: str | None = Field(default=None, min_length=1)
    env_var_name: str | None = Field(default=None, min_length=1)
    pricing_input_per_1m_usd: str | None = None
    pricing_output_per_1m_usd: str | None = None
    data_classification: (
        Literal["local_only", "internal_approved", "external_restricted"] | None
    ) = None


class DiscoveredModelItem(BaseModel):
    model_id: str
    display_name: str
    provider_type: ProviderTypeLiteral
    owned_by: str | None = None
    created_at: str | None = None
    supports_generation: bool | None = None
    judge_eligible: bool = True
    lifecycle_status: str = "unknown"
    raw_capabilities: list[str] = Field(default_factory=list)


class ProviderProfileResponse(BaseModel):
    id: str
    owner_id: str
    name: str
    provider_type: ProviderTypeLiteral
    base_url: str
    is_enabled: bool
    secret_source: str
    key_version: int
    masked_key_preview: str
    credential_revision: int
    selected_model_id: str | None = None
    selected_model_display_name: str | None = None
    selected_model_verification: str
    pricing_input_per_1m_usd: str | None = None
    pricing_output_per_1m_usd: str | None = None
    data_classification: str
    catalog_is_stale: bool
    catalog_model_count: int
    catalog_provenance: str | None = None
    catalog_refreshed_at: datetime | None = None
    last_health_status: str
    last_health_checked_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ProviderCatalogResponse(BaseModel):
    provider_profile_id: str
    status: str
    credential_revision: int
    is_stale: bool
    provenance: str | None = None
    refreshed_at: datetime | None = None
    models: list[DiscoveredModelItem] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class ProviderSelectModelRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    project_id: str | None = None


class ProviderHealthCheckRequest(BaseModel):
    mode: Literal["connect_only", "model_list", "minimal_probe"] = "model_list"
    fee_warning_acknowledged: bool = False


class ProviderHealthCheckResponse(BaseModel):
    id: str
    provider_profile_id: str
    mode: str
    status: str
    verification_level: str
    latency_ms: int
    discovered_count: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    provenance: str
    checked_at: datetime


class ProjectProviderAllowlistRequest(BaseModel):
    provider_profile_id: str
    allowed_model_ids: list[str] | None = None


class ProjectProviderAllowlistResponse(BaseModel):
    id: str
    project_id: str
    provider_profile_id: str
    provider_name: str
    provider_type: ProviderTypeLiteral
    allowed_model_ids: list[str] | None = None
    created_at: datetime


class AuditLogResponse(BaseModel):
    id: str
    actor_user_id: str
    project_id: str | None = None
    entity_type: str
    entity_id: str
    action: str
    correlation_id: str
    summary: dict[str, Any]
    created_at: datetime


class OverviewSummaryResponse(BaseModel):
    project_count: int
    active_project_count: int
    target_count: int
    provider_count: int
    enabled_provider_count: int
    recent_mock_jobs: list[MockJobResponse] = Field(default_factory=list)
    recent_audit_logs: list[AuditLogResponse] = Field(default_factory=list)
