"""Typed Pydantic v2 request/response schemas for OpenAPI 3.1 codegen (AR16, AR17)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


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


# --- Phase 3: Datasets, Cases, Turns, Import/Export, Variables, Personas, Fixtures, Suites ---


class StrictRequestModel(BaseModel):
    """Strict Pydantic v2 request base enforcing extra='forbid' (P3.13)."""

    model_config = ConfigDict(extra="forbid")


LifecycleStatusLiteral = Literal["draft", "ready", "archived"]
InputTypeLiteral = Literal["text", "json"]
ImportFormatLiteral = Literal["xlsx", "csv", "json", "jsonl"]
RuleSeverityLiteral = Literal["critical", "major", "minor"]
SuiteTypeLiteral = Literal["business", "smoke", "regression", "guardrail", "custom"]


class DatasetCreateRequest(StrictRequestModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    variables: dict[str, Any] = Field(default_factory=dict)
    default_persona_id: str | None = None


class DatasetUpdateRequest(StrictRequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class DatasetResponse(BaseModel):
    id: str
    project_id: str
    name: str
    description: str
    status: str
    current_draft_version_id: str | None = None
    latest_published_version_id: str | None = None
    draft_case_count: int = 0
    published_version_count: int = 0
    created_at: datetime
    updated_at: datetime


class DatasetVersionResponse(BaseModel):
    id: str
    dataset_id: str
    version_number: int
    status: Literal["draft", "published"]
    is_immutable: bool
    draft_revision: int
    default_persona_id: str | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    frozen_refs: dict[str, Any] | None = None
    content_hash: str | None = None
    parent_version_id: str | None = None
    case_count: int = 0
    ready_case_count: int = 0
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DatasetDraftVariablesUpdateRequest(StrictRequestModel):
    variables: dict[str, Any] | None = None
    default_persona_id: str | None = None
    clear_default_persona: bool = False
    expected_draft_revision: int = Field(ge=1)


class DatasetPublishRequest(StrictRequestModel):
    expected_draft_revision: int | None = Field(default=None, ge=1)


class DatasetNewDraftRequest(StrictRequestModel):
    source_version_id: str | None = None


class TestTurnInput(StrictRequestModel):
    turn_index: int = Field(ge=1, le=500)
    input_type: InputTypeLiteral = "text"
    input_payload: dict[str, Any]
    expected_behavior: str = ""
    expected_output: dict[str, Any] | None = None
    structured_assertions: list[dict[str, Any]] = Field(default_factory=list)
    preconditions: dict[str, Any] = Field(default_factory=dict)
    rule_version_ids: list[str] = Field(default_factory=list)


class TestTurnUpdateRequest(StrictRequestModel):
    turn_index: int | None = Field(default=None, ge=1, le=500)
    input_type: InputTypeLiteral | None = None
    input_payload: dict[str, Any] | None = None
    expected_behavior: str | None = None
    expected_output: dict[str, Any] | None = None
    structured_assertions: list[dict[str, Any]] | None = None
    preconditions: dict[str, Any] | None = None
    rule_version_ids: list[str] | None = None
    expected_draft_revision: int | None = Field(default=None, ge=1)


class TestTurnResponse(BaseModel):
    id: str
    test_case_id: str
    turn_index: int
    input_type: InputTypeLiteral
    input_payload: dict[str, Any]
    expected_behavior: str
    expected_output: dict[str, Any] | None = None
    structured_assertions: list[dict[str, Any]] = Field(default_factory=list)
    preconditions: dict[str, Any] = Field(default_factory=dict)
    rule_version_ids: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TestCaseCreateRequest(StrictRequestModel):
    external_case_key: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=300)
    lifecycle_status: LifecycleStatusLiteral = "draft"
    business_domain: str = ""
    persona_id: str | None = None
    fixture_id: str | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    case_expected: dict[str, Any] = Field(default_factory=dict)
    rule_version_ids: list[str] = Field(default_factory=list)
    turns: list[TestTurnInput] = Field(min_length=1, max_length=100)
    expected_draft_revision: int | None = Field(default=None, ge=1)


class TestCaseUpdateRequest(StrictRequestModel):
    external_case_key: str | None = Field(default=None, min_length=1, max_length=120)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    lifecycle_status: LifecycleStatusLiteral | None = None
    business_domain: str | None = None
    persona_id: str | None = None
    fixture_id: str | None = None
    clear_persona: bool = False
    clear_fixture: bool = False
    variables: dict[str, Any] | None = None
    case_expected: dict[str, Any] | None = None
    rule_version_ids: list[str] | None = None
    turns: list[TestTurnInput] | None = Field(default=None, min_length=1, max_length=100)
    expected_draft_revision: int | None = Field(default=None, ge=1)


class TestCaseResponse(BaseModel):
    id: str
    dataset_version_id: str
    external_case_key: str
    title: str
    lifecycle_status: LifecycleStatusLiteral
    business_domain: str
    persona_id: str | None = None
    fixture_id: str | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    case_expected: dict[str, Any] = Field(default_factory=dict)
    rule_version_ids: list[str] = Field(default_factory=list)
    input_fingerprint: str
    is_exact_duplicate: bool = False
    turns: list[TestTurnResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TestCasePageResponse(BaseModel):
    items: list[TestCaseResponse] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    dataset_version_id: str
    draft_revision: int
    is_immutable: bool


class ExactDuplicateGroupResponse(BaseModel):
    input_fingerprint: str
    case_ids: list[str]
    external_case_keys: list[str]
    count: int


class ImportPreviewRequest(StrictRequestModel):
    format: ImportFormatLiteral
    content_base64: str = Field(min_length=1)
    column_mapping: dict[str, str] | None = None
    ref_resolutions: dict[str, str] | None = None


class ImportRowErrorResponse(BaseModel):
    row_number: int
    case_key: str | None = None
    field: str | None = None
    code: str
    message: str


class ImportPreviewCaseSummary(BaseModel):
    external_case_key: str
    title: str
    lifecycle_status: LifecycleStatusLiteral
    business_domain: str
    turn_count: int
    input_fingerprint: str
    is_duplicate_in_file: bool
    is_duplicate_in_dataset: bool


class ImportPreviewResponse(BaseModel):
    preview_token: str | None = None
    expires_at: datetime | None = None
    dataset_version_id: str
    expected_draft_revision: int
    format: ImportFormatLiteral
    payload_sha256: str
    total_rows: int
    valid_case_count: int
    invalid_row_count: int
    duplicate_count: int
    imported_default_persona_ref: str | None = None
    imported_default_persona_id: str | None = None
    current_default_persona_id: str | None = None
    default_persona_conflict: bool = False
    default_persona_action_required: bool = False
    imported_dataset_variables: dict[str, Any] | None = None
    current_dataset_variables: dict[str, Any] = Field(default_factory=dict)
    dataset_variables_conflict: bool = False
    dataset_variables_action_required: bool = False
    dataset_variables_diff: dict[str, list[str]] = Field(default_factory=dict)
    detected_columns: list[str] = Field(default_factory=list)
    applied_mapping: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    valid_cases: list[ImportPreviewCaseSummary] = Field(default_factory=list)
    row_errors: list[ImportRowErrorResponse] = Field(default_factory=list)
    unresolved_refs: list[ImportRowErrorResponse] = Field(default_factory=list)


class ImportCommitRequest(StrictRequestModel):
    preview_token: str = Field(min_length=16, max_length=256)
    confirm_valid_rows_only: Literal[True]
    skip_duplicates: bool = False
    default_persona_policy: Literal["apply_if_unset", "overwrite_default", "keep_existing"] = (
        "apply_if_unset"
    )
    dataset_variables_policy: Literal[
        "apply_if_unset",
        "overwrite_variables",
        "merge_prefer_imported",
        "merge_prefer_existing",
        "keep_existing",
    ] = "apply_if_unset"


class ImportCommitResponse(BaseModel):
    dataset_id: str
    dataset_version_id: str
    new_draft_revision: int
    imported_case_count: int
    skipped_duplicate_count: int
    default_persona_id: str | None = None
    dataset_variables: dict[str, Any] = Field(default_factory=dict)
    imported_case_ids: list[str] = Field(default_factory=list)


class VariablePreviewRequest(StrictRequestModel):
    case_id: str | None = None
    override_variables: dict[str, Any] = Field(default_factory=dict)
    expected_types: dict[str, str] = Field(default_factory=dict)


class ResolvedTurnPreview(BaseModel):
    turn_index: int
    input_type: InputTypeLiteral
    resolved_input: dict[str, Any]
    missing_variables: list[str] = Field(default_factory=list)
    type_errors: list[str] = Field(default_factory=list)
    cycle_errors: list[str] = Field(default_factory=list)
    used_variables: dict[str, Any] = Field(default_factory=dict)


class ResolvedCasePreview(BaseModel):
    case_id: str
    external_case_key: str
    title: str
    is_valid: bool
    fixture_manual_required: bool = False
    fixture_capabilities: dict[str, Any] | None = None
    turns: list[ResolvedTurnPreview] = Field(default_factory=list)


class VariablePreviewResponse(BaseModel):
    dataset_version_id: str
    is_immutable: bool
    all_valid: bool
    cases: list[ResolvedCasePreview] = Field(default_factory=list)


class DocumentCreateRequest(StrictRequestModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    version_label: str = Field(default="v1.0", min_length=1, max_length=64)
    content_text: str = ""
    artifact_ref_id: str | None = None


class DocumentVersionCreateRequest(StrictRequestModel):
    version_label: str = Field(min_length=1, max_length=64)
    content_text: str = ""
    artifact_ref_id: str | None = None


class DocumentVersionResponse(BaseModel):
    id: str
    document_id: str
    version_number: int
    version_label: str
    artifact_ref_id: str | None = None
    content_text: str
    checksum: str
    status: str
    created_at: datetime


class DocumentResponse(BaseModel):
    id: str
    project_id: str
    title: str
    description: str
    status: str
    versions: list[DocumentVersionResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class RuleVersionCreateRequest(StrictRequestModel):
    document_version_id: str
    rule_code: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    severity: RuleSeverityLiteral = "major"


class RuleVersionStatusUpdateRequest(StrictRequestModel):
    is_active: bool


class RuleVersionResponse(BaseModel):
    id: str
    project_id: str
    document_version_id: str
    rule_code: str
    version_number: int
    title: str
    description: str
    severity: RuleSeverityLiteral
    is_active: bool
    created_at: datetime


class PersonaCreateRequest(StrictRequestModel):
    persona_key: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    attributes: dict[str, Any] = Field(default_factory=dict)


class PersonaResponse(BaseModel):
    id: str
    project_id: str
    persona_key: str
    name: str
    version_number: int
    attributes: dict[str, Any] = Field(default_factory=dict)
    status: str
    created_at: datetime


class FixtureCreateRequest(StrictRequestModel):
    fixture_key: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    setup_spec: dict[str, Any] = Field(default_factory=dict)
    teardown_spec: dict[str, Any] = Field(default_factory=dict)
    manual_instructions: str = ""
    supports_automated_setup: bool = False


class FixtureResponse(BaseModel):
    id: str
    project_id: str
    fixture_key: str
    name: str
    version_number: int
    setup_spec: dict[str, Any] = Field(default_factory=dict)
    teardown_spec: dict[str, Any] = Field(default_factory=dict)
    manual_instructions: str
    capabilities: dict[str, Any] = Field(default_factory=dict)
    status: str
    created_at: datetime


class SuiteFilterRuleSchema(StrictRequestModel):
    field: Literal[
        "lifecycle_status",
        "business_domain",
        "title",
        "external_case_key",
        "persona_id",
        "fixture_id",
        "turn_count",
        "has_multi_turn",
        "rule_version_id",
    ]
    op: Literal["eq", "neq", "in", "not_in", "contains", "gte", "lte"]
    value: Any


class SuiteFilterQuerySchema(StrictRequestModel):
    match_mode: Literal["all", "any"] = "all"
    rules: list[SuiteFilterRuleSchema] = Field(default_factory=list, max_length=25)


class SuiteCreateRequest(StrictRequestModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    suite_type: SuiteTypeLiteral = "custom"
    filter_query: SuiteFilterQuerySchema = Field(default_factory=SuiteFilterQuerySchema)
    explicit_case_ids: list[str] = Field(default_factory=list, max_length=5000)


class SuiteUpdateRequest(StrictRequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    suite_type: SuiteTypeLiteral | None = None
    filter_query: SuiteFilterQuerySchema | None = None
    explicit_case_ids: list[str] | None = Field(default=None, max_length=5000)


class SuiteResponse(BaseModel):
    id: str
    project_id: str
    name: str
    description: str
    suite_type: SuiteTypeLiteral
    filter_query: dict[str, Any] = Field(default_factory=dict)
    explicit_case_ids: list[str] = Field(default_factory=list)
    status: str
    created_at: datetime
    updated_at: datetime


class SuiteResolveRequest(StrictRequestModel):
    dataset_version_id: str


class SuiteResolveResponse(BaseModel):
    suite_id: str
    dataset_version_id: str
    matched_count: int
    matched_case_ids: list[str] = Field(default_factory=list)
    matched_case_keys: list[str] = Field(default_factory=list)
