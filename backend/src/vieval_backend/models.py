"""SQLAlchemy 2.0 models for Phase 1 Foundation + Phase 2 Project/Target/Provider."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from vieval_backend.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    preferred_locale: Mapped[str] = mapped_column(String(10), default="vi", nullable=False)
    can_read_raw_artifacts: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    csrf_token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Project(Base):
    """Project entity with ownership, policy metadata, and soft archive (P1.4, P2.2)."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    data_classification: Mapped[str] = mapped_column(String(32), default="internal", nullable=False)
    default_policy_json: Mapped[str] = mapped_column(
        Text,
        default='{"concurrency":4,"timeout_sec":15,"max_retries":1,"judge_enabled_default":false}',
        nullable=False,
    )
    retention_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    quality_gate_json: Mapped[str] = mapped_column(
        Text,
        default='{"require_zero_critical_fail":true,"min_pass_rate":null,"min_coverage":null}',
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class EncryptedSecret(Base):
    """Phase 1 AES-256-GCM SecretStore persistence (L06, P1-AC08)."""

    __tablename__ = "encrypted_secrets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    secret_source: Mapped[str] = mapped_column(String(32), nullable=False)
    secret_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    aad: Mapped[str] = mapped_column(String(255), nullable=False)
    ciphertext_b64: Mapped[str | None] = mapped_column(Text, nullable=True)
    nonce_b64: Mapped[str | None] = mapped_column(String(64), nullable=True)
    key_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    masked_key_preview: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ArtifactRef(Base):
    """Phase 1 ArtifactStore PostgreSQL metadata (DR-03C, P1-AC09)."""

    __tablename__ = "artifact_refs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    storage_backend: Mapped[str] = mapped_column(String(32), default="filesystem", nullable=False)
    artifact_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(
        String(128), default="application/json", nullable=False
    )
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    is_raw_sensitive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class MockJob(Base):
    """Phase 1 mock job state persisted in PostgreSQL for Dramatiq queue verification (P1.5)."""

    __tablename__ = "mock_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    queue_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    has_business_side_effects: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class Target(Base):
    """AI evaluation target (chatbot/agent/rag/workflow) scoped to a project (P2.3)."""

    __tablename__ = "targets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), default="chatbot", nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(32), default="rest", nullable=False)
    environment: Mapped[str] = mapped_column(String(32), default="test", nullable=False)
    allow_production_run: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TargetVersion(Base):
    """Immutable snapshot of a target configuration (P2.3, P2-AC09)."""

    __tablename__ = "target_versions"
    __table_args__ = (UniqueConstraint("target_id", "version_number", name="uq_target_ver_num"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    target_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("targets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    config_json: Mapped[str] = mapped_column(Text, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    capabilities_json: Mapped[str] = mapped_column(Text, nullable=False)
    secret_ref_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("encrypted_secrets.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ProviderProfile(Base):
    """Shared LLM Provider Profile supporting 5 first-class providers (P2.5, P2.11, P2.12)."""

    __tablename__ = "provider_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    provider_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    base_url: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    secret_source: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    secret_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    aad: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ciphertext_b64: Mapped[str | None] = mapped_column(Text, nullable=True)
    nonce_b64: Mapped[str | None] = mapped_column(String(64), nullable=True)
    key_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    masked_key_preview: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    credential_revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    state_generation: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    selected_model_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    selected_model_display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    selected_model_verification: Mapped[str] = mapped_column(
        String(32), default="not_checked", nullable=False
    )

    pricing_input_per_1m_usd: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pricing_output_per_1m_usd: Mapped[str | None] = mapped_column(String(32), nullable=True)
    data_classification: Mapped[str] = mapped_column(
        String(32), default="local_only", nullable=False
    )

    discovered_catalog_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    catalog_credential_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    catalog_provenance: Mapped[str | None] = mapped_column(String(32), nullable=True)
    catalog_refreshed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    last_health_status: Mapped[str] = mapped_column(
        String(32), default="not_checked", nullable=False
    )
    last_health_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ProjectProviderAllowlist(Base):
    """Per-project allowlist linking projects to permitted shared provider profiles (P2.2, P2.7)."""

    __tablename__ = "project_provider_allowlist"
    __table_args__ = (
        UniqueConstraint("project_id", "provider_profile_id", name="uq_proj_provider_allow"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider_profile_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("provider_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    allowed_model_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ProviderHealthCheck(Base):
    """Append-only provider health check history (P2.6, P2-AC15)."""

    __tablename__ = "provider_health_checks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    provider_profile_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("provider_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    verification_level: Mapped[str] = mapped_column(String(32), nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    discovered_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance: Mapped[str] = mapped_column(String(32), default="mock_transport", nullable=False)
    checked_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class AuditLog(Base):
    """Append-only sanitized audit log for critical config changes (SEC08, P2.7, P2-AC19)."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    actor_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


# --- Phase 3: Datasets, Test Cases, Turns, Documents, Rules, Personas, Fixtures, Suites ---


class Document(Base):
    """Project-scoped document container for versioned business rules (P3.10, DT11)."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class DocumentVersion(Base):
    """Immutable versioned document snapshot with optional artifact_ref and SHA-256 checksum."""

    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_number", name="uq_doc_ver_num"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version_label: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_ref_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="SET NULL"), nullable=True
    )
    content_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class RuleVersion(Base):
    """Immutable versioned business rule linked to a DocumentVersion (P3.10, DT11)."""

    __tablename__ = "rule_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "rule_code", "version_number", name="uq_rule_ver_code_num"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("document_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rule_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="major", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class Persona(Base):
    """Project-scoped versioned persona/test-user profile (P3.08, DT08, R05)."""

    __tablename__ = "personas"
    __table_args__ = (
        UniqueConstraint("project_id", "persona_key", "version_number", name="uq_persona_key_ver"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    persona_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    attributes_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class Fixture(Base):
    """Project-scoped versioned fixture setup/teardown spec (P3.09, DT09, R05)."""

    __tablename__ = "fixtures"
    __table_args__ = (
        UniqueConstraint("project_id", "fixture_key", "version_number", name="uq_fixture_key_ver"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fixture_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    setup_spec_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    teardown_spec_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    manual_instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    capabilities_json: Mapped[str] = mapped_column(
        Text,
        default='{"supports_automated_setup":false,"manual_required":true,"hook_execution_phase":"phase4_deferred"}',
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class Dataset(Base):
    """Project-scoped Dataset container with Draft/Published versioning (P3.02, DT06)."""

    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    current_draft_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    latest_published_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class DatasetVersion(Base):
    """Dataset version snapshot: mutable Draft (with OCC draft_revision) -> immutable Published."""

    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "version_number", name="uq_dataset_ver_num"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False, index=True)
    is_immutable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    draft_revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    default_persona_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("personas.id", ondelete="SET NULL"), nullable=True
    )
    variables_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    frozen_refs_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    parent_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TestCase(Base):
    """Test case belonging to a DatasetVersion (P3.03, DT01-DT02, DT13-DT14)."""

    __tablename__ = "test_cases"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "external_case_key", name="uq_case_ver_ext_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    dataset_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_case_key: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(
        String(32), default="draft", nullable=False, index=True
    )
    business_domain: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    persona_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("personas.id", ondelete="SET NULL"), nullable=True
    )
    fixture_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("fixtures.id", ondelete="SET NULL"), nullable=True
    )
    variables_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    case_expected_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(
        String(64), default="", nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TestTurn(Base):
    """Ordered turn (1..n) in a TestCase with text/JSON inputs and assertions (P3.03-04)."""

    __tablename__ = "test_turns"
    __table_args__ = (UniqueConstraint("test_case_id", "turn_index", name="uq_turn_case_index"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    test_case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    input_type: Mapped[str] = mapped_column(String(16), default="text", nullable=False)
    input_payload_json: Mapped[str] = mapped_column(Text, default='{"text":""}', nullable=False)
    expected_behavior: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expected_output_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    structured_assertions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    preconditions_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    rule_version_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TestCaseRuleLink(Base):
    """Many-to-many link between TestCase and RuleVersion (DT11)."""

    __tablename__ = "test_case_rule_links"

    test_case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("test_cases.id", ondelete="CASCADE"), primary_key=True
    )
    rule_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rule_versions.id", ondelete="CASCADE"), primary_key=True
    )


class DatasetImportPreview(Base):
    """Expiring scoped import preview token bound to user/project/dataset/revision/hash."""

    __tablename__ = "dataset_import_previews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    dataset_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    expected_draft_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    mapping_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_cases_json: Mapped[str] = mapped_column(Text, nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class Suite(Base):
    """Project-scoped Suite with safe typed filter DSL or explicit case membership (P3.11, DT12)."""

    __tablename__ = "suites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    suite_type: Mapped[str] = mapped_column(String(32), default="custom", nullable=False)
    filter_query_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    explicit_case_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


# --- Phase 4.0: QA/QC Workbook Format & Integration Preparation ---


class ImportProfile(Base):
    """Project-scoped versioned reusable Import Profile (P4.0 CP02, P40-AC03-AC04)."""

    __tablename__ = "import_profiles"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "profile_key", "version_number", name="uq_import_profile_key_ver"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    profile_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class MetadataSchemaProfile(Base):
    """Project-scoped versioned No-code Metadata Schema Profile (P4.0 CP05, P40-AC09-AC12)."""

    __tablename__ = "metadata_schema_profiles"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "schema_key", "version_number", name="uq_metadata_schema_key_ver"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    schema_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    schema_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class TargetPayloadMapping(Base):
    """Project-scoped versioned Target Payload Mapping (P4.0 CP08, P40-AC16-AC17)."""

    __tablename__ = "target_payload_mappings"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "mapping_key", "version_number", name="uq_payload_mapping_key_ver"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("targets.id", ondelete="SET NULL"), nullable=True
    )
    mapping_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(32), default="rest", nullable=False)
    mapping_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class DatasetIntegrationConfig(Base):
    """Per-DatasetVersion Phase 4.0 workbook provenance, blocking guard & frozen snapshot."""

    __tablename__ = "dataset_integration_configs"
    __table_args__ = (UniqueConstraint("dataset_version_id", name="uq_dataset_integration_ver"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    dataset_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    import_profile_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("import_profiles.id", ondelete="SET NULL"), nullable=True
    )
    metadata_schema_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("metadata_schema_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    payload_mapping_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("target_payload_mappings.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_artifact_ref_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="SET NULL"), nullable=True
    )
    source_filename: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    source_checksum_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    selected_sheet: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    header_row: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    blocking_issue_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    compiled_preview_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    frozen_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_immutable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
