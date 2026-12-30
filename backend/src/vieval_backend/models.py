"""SQLAlchemy 2.0 models for Phase 1 Foundation + Phase 2 Project/Target/Provider."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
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


# --- Phase 4.1: Execution Engine, Outbox, Lease Fencing, Budget & Durable Events ---


class PreflightToken(Base):
    """Short-lived preflight token bound to exact run config fingerprint (P4.1 R02, R08)."""

    __tablename__ = "preflight_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    config_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    preflight_result_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_by_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class Run(Base):
    """Execution Run with immutable snapshot, lifecycle state machine & rerun lineage (P4.1)."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    run_mode: Mapped[str] = mapped_column(String(16), default="mock", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False, index=True)
    dataset_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    target_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("target_versions.id", ondelete="RESTRICT"), nullable=True
    )
    suite_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("suites.id", ondelete="SET NULL"), nullable=True
    )
    config_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    offline_provenance_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    judge_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    unknown_cost_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    concurrency_limit: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    request_timeout_sec: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    max_safe_retries: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    lease_duration_sec: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    lease_heartbeat_sec: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    repeats: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_turns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_turns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_turns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    blocked_turns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uncertain_turns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancelled_turns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_event_seq: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class RunBudgetLedger(Base):
    """Atomic per-run concurrency, request & monetary budget ledger (P4.1 R17-R19)."""

    __tablename__ = "run_budget_ledgers"

    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
    )
    cost_classification: Mapped[str] = mapped_column(
        String(32), default="synthetic_zero", nullable=False
    )
    execution_budget_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    evaluation_budget_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    total_budget_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    max_requests: Mapped[int] = mapped_column(Integer, default=1000, nullable=False)
    max_concurrency: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    active_concurrency: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    peak_concurrency: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserved_execution_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0"), nullable=False
    )
    actual_execution_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0"), nullable=False
    )
    reserved_evaluation_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0"), nullable=False
    )
    actual_evaluation_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0"), nullable=False
    )
    uncertain_reserved_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0"), nullable=False
    )
    reserved_requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unknown_cost_requests_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class CaseExecution(Base):
    """Expanded conversation/case instance per (run, case, repeat) with isolated session."""

    __tablename__ = "case_executions"
    __table_args__ = (
        UniqueConstraint(
            "run_id", "test_case_id", "repeat_index", name="uq_case_exec_run_case_repeat"
        ),
        UniqueConstraint("session_id", name="uq_case_exec_session_id"),
        Index("idx_case_exec_run_status", "run_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    test_case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("test_cases.id", ondelete="RESTRICT"), nullable=False
    )
    external_case_key: Mapped[str] = mapped_column(String(200), nullable=False)
    conversation_key: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    repeat_index: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False)
    reset_policy_applied: Mapped[str] = mapped_column(
        String(64), default="isolated_new", nullable=False
    )
    fixture_status: Mapped[str] = mapped_column(String(32), default="not_required", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TurnExecution(Base):
    """Per-turn logical execution with monotonic lease fencing, evidence refs & idempotency."""

    __tablename__ = "turn_executions"
    __table_args__ = (
        UniqueConstraint("case_execution_id", "turn_index", name="uq_turn_exec_case_turn"),
        UniqueConstraint("idempotency_key", name="uq_turn_exec_idempotency_key"),
        Index("idx_turn_exec_lease", "status", "lease_expires_at"),
        Index("idx_turn_exec_run_status", "run_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    case_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("case_executions.id", ondelete="CASCADE"), nullable=False
    )
    test_turn_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("test_turns.id", ondelete="RESTRICT"), nullable=False
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    lease_epoch: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    stale_job_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    session_continuity_status: Mapped[str] = mapped_column(
        String(32), default="unknown", nullable=False
    )
    resolved_input_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    request_metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    response_preview: Mapped[str] = mapped_column(Text, default="", nullable=False)
    parse_status: Mapped[str] = mapped_column(String(32), default="not_applicable", nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    response_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usage_metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    cost_classification: Mapped[str] = mapped_column(
        String(32), default="synthetic_zero", nullable=False
    )
    raw_request_artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="SET NULL"), nullable=True
    )
    raw_response_artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="SET NULL"), nullable=True
    )
    trace_ref_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    trace_status: Mapped[str] = mapped_column(String(32), default="not_configured", nullable=False)
    external_verdict_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    external_verdict_provenance: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TurnAttempt(Base):
    """Per-attempt raw request/response evidence and outcome history (P4.1 R12, R20)."""

    __tablename__ = "turn_attempts"
    __table_args__ = (
        UniqueConstraint("turn_execution_id", "attempt_no", name="uq_turn_attempt_no"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    turn_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("turn_executions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    lease_epoch: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    request_correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    session_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    response_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parse_status: Mapped[str] = mapped_column(String(32), default="not_applicable", nullable=False)
    raw_request_artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="SET NULL"), nullable=True
    )
    raw_response_artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="SET NULL"), nullable=True
    )
    usage_metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class OutboxEvent(Base):
    """Transactional durable outbox committed atomically with run/turn state (P4.1 L02, R10)."""

    __tablename__ = "outbox_events"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_outbox_dedupe_key"),
        Index("idx_outbox_unpublished", "published_at", "id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    queue_name: Mapped[str] = mapped_column(String(64), default="execution_jobs", nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    publish_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class RunEvent(Base):
    """Durable commit-ordered run event stream for SSE replay & polling catchup (P4.1 L03, R23)."""

    __tablename__ = "run_events"
    __table_args__ = (
        UniqueConstraint("run_id", "run_event_seq", name="uq_run_events_run_seq"),
        Index("idx_run_events_run_seq", "run_id", "run_event_seq"),
    )

    event_seq: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    run_event_seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class TraceConnector(Base):
    """Project-scoped Trace Connector decoupled from TargetAdapter (P4.2 R01-R02, TC01)."""

    __tablename__ = "trace_connectors"
    __table_args__ = (
        Index("idx_trace_connectors_project_active", "project_id", "is_active"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    connector_type: Mapped[str] = mapped_column(
        String(32), default="langfuse_mock", nullable=False
    )
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    secret_ref_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("encrypted_secrets.id", ondelete="SET NULL"), nullable=True
    )
    config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TraceExtractionProfile(Base):
    """Versioned No-code + Optional JSONPath Trace Extraction Profile (P4.2 R04-R05)."""

    __tablename__ = "trace_extraction_profiles"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "profile_key",
            "version_number",
            name="uq_trace_profile_project_key_ver",
        ),
        Index("idx_trace_profiles_project_key", "project_id", "profile_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    profile_key: Mapped[str] = mapped_column(String(120), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class TurnTraceEvidence(Base):
    """Immutable per-turn trace evidence snapshot preserving collection history (P4.2 R07/R12)."""

    __tablename__ = "turn_trace_evidences"
    __table_args__ = (
        UniqueConstraint(
            "turn_execution_id",
            "collection_attempt_no",
            name="uq_turn_trace_evidence_attempt",
        ),
        Index("idx_turn_trace_evidence_run_current", "run_id", "is_current"),
        Index("idx_turn_trace_evidence_turn_current", "turn_execution_id", "is_current"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    case_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("case_executions.id", ondelete="CASCADE"), nullable=False
    )
    turn_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("turn_executions.id", ondelete="CASCADE"), nullable=False
    )
    collection_attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    provenance: Mapped[str] = mapped_column(String(64), default="none", nullable=False)
    connector_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trace_connectors.id", ondelete="SET NULL"), nullable=True
    )
    extraction_profile_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trace_extraction_profiles.id", ondelete="SET NULL"), nullable=True
    )
    extraction_profile_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    matched_trace_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    correlation_proof_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    raw_trace_artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="SET NULL"), nullable=True
    )
    raw_trace_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parse_status: Mapped[str] = mapped_column(String(32), default="unavailable", nullable=False)
    normalized_evidence_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    normalized_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    missing_evidence_flags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    redaction_summary_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    poll_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    idempotent_noop: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class EvaluatorProfile(Base):
    """Project-scoped versioned evaluator/rubric profile (Phase 5 R01, R05, EV09)."""

    __tablename__ = "evaluator_profiles"
    __table_args__ = (
        UniqueConstraint("project_id", "name", "version_number", name="uq_evaluator_profile_ver"),
        Index("idx_evaluator_profiles_project", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    judge_enabled_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class EvaluationJob(Base):
    """Durable background evaluation job separated from target execution (Phase 5 R09, R10)."""

    __tablename__ = "evaluation_jobs"
    __table_args__ = (
        UniqueConstraint("run_id", "evaluation_attempt_no", name="uq_eval_job_run_attempt"),
        Index("idx_eval_jobs_run_current", "run_id", "is_current"),
        Index("idx_eval_jobs_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    evaluator_profile_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("evaluator_profiles.id", ondelete="SET NULL"), nullable=True
    )
    evaluation_attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    frozen_config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    judge_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    judge_provider_profile_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    judge_model_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    same_model_disclosure: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_epoch: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class EvaluationResult(Base):
    """Immutable per-criterion / turn / case / conversation evaluation evidence (Phase 5 R10)."""

    __tablename__ = "evaluation_results"
    __table_args__ = (
        Index("idx_eval_results_job_scope", "evaluation_job_id", "scope"),
        Index("idx_eval_results_run_turn", "run_id", "turn_execution_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    evaluation_job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluation_jobs.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    case_execution_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("case_executions.id", ondelete="CASCADE"), nullable=True
    )
    turn_execution_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("turn_executions.id", ondelete="CASCADE"), nullable=True
    )
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    criterion_code: Mapped[str] = mapped_column(String(120), nullable=False)
    evaluator_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    evaluator_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    requirement_level: Mapped[str] = mapped_column(String(32), default="required", nullable=False)
    verdict: Mapped[str] = mapped_column(String(32), nullable=False)
    numeric_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    categorical_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    provenance_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class CalibrationSet(Base):
    """Versioned calibration or held-out split with anti-leakage snapshot (Phase 6 HV05)."""

    __tablename__ = "calibration_sets"
    __table_args__ = (
        UniqueConstraint("project_id", "name", "version_number", name="uq_calibration_set_ver"),
        Index("idx_calibration_sets_project", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    set_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    dataset_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    evaluator_profile_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("evaluator_profiles.id", ondelete="SET NULL"), nullable=True
    )
    frozen_evaluator_config_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    frozen_rubric_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    case_keys_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    overlap_checked_against_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ReviewQueue(Base):
    """Blind human review queue bound to a Run + Evaluation snapshot (Phase 6 HV01, HV03)."""

    __tablename__ = "review_queues"
    __table_args__ = (
        Index("idx_review_queues_project_run", "project_id", "run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    evaluation_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("evaluation_jobs.id", ondelete="SET NULL"), nullable=True
    )
    calibration_set_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("calibration_sets.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    sampling_strategy: Mapped[str] = mapped_column(
        String(32), default="random_stratified", nullable=False
    )
    sampling_seed: Mapped[str] = mapped_column(String(128), nullable=False)
    sampling_version: Mapped[str] = mapped_column(
        String(32), default="p6-sampler-v1", nullable=False
    )
    sampling_config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    sampling_manifest_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ReviewQueueItem(Base):
    """Individual sampled case in a blind review queue with OCC version (Phase 6)."""

    __tablename__ = "review_queue_items"
    __table_args__ = (
        UniqueConstraint("queue_id", "case_execution_id", name="uq_review_queue_item_case"),
        Index("idx_review_queue_items_queue", "queue_id", "selection_order"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    queue_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("review_queues.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    case_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("case_executions.id", ondelete="CASCADE"), nullable=False
    )
    evaluation_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("evaluation_jobs.id", ondelete="SET NULL"), nullable=True
    )
    case_key: Mapped[str] = mapped_column(String(200), nullable=False)
    conversation_key: Mapped[str] = mapped_column(String(200), nullable=False)
    stratum_key: Mapped[str] = mapped_column(String(120), default="general", nullable=False)
    sample_kind: Mapped[str] = mapped_column(
        String(32), default="random_stratified", nullable=False
    )
    selection_order: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class HumanReview(Base):
    """Append-only human review & QC-final history preserving frozen AI verdicts (HV02, L04)."""

    __tablename__ = "human_reviews"
    __table_args__ = (
        Index("idx_human_reviews_item", "queue_item_id", "submitted_at"),
        Index(
            "uq_human_reviews_direct_qc_idem",
            "case_execution_id",
            "reviewer_user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("review_kind = 'direct_qc' AND idempotency_key IS NOT NULL"),
            sqlite_where=text("review_kind = 'direct_qc' AND idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    queue_item_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("review_queue_items.id", ondelete="CASCADE"), nullable=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    case_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("case_executions.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    review_kind: Mapped[str] = mapped_column(String(32), default="blind_initial", nullable=False)
    is_original_blind: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    human_verdict: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ai_verdict_at_submit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_reason_at_submit: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_score_at_submit: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_snapshot_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    evidence_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# --- Phase 7: Reporting Dashboard & Configurable Excel Export ---


class ReportTemplate(Base):
    """Project-scoped reusable report template (Mentor 13-col, Expanded 13+N, or Custom)."""

    __tablename__ = "report_templates"
    __table_args__ = (
        Index("idx_report_templates_project", "project_id", "is_archived", "updated_at"),
        Index(
            "uq_report_templates_project_default",
            "project_id",
            unique=True,
            postgresql_where=text("is_default = true AND is_archived = false"),
            sqlite_where=text("is_default = 1 AND is_archived = 0"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    template_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ReportExport(Base):
    """Immutable reproducible export snapshot with frozen template, source manifest & artifact."""

    __tablename__ = "report_exports"
    __table_args__ = (
        Index("idx_report_exports_run", "run_id", "created_at"),
        Index("idx_report_exports_project", "project_id", "created_at"),
        Index("idx_report_exports_artifact", "artifact_ref_id"),
        Index("idx_report_exports_queue", "review_queue_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    report_context: Mapped[str] = mapped_column(String(32), default="ordinary", nullable=False)
    review_queue_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("review_queues.id", ondelete="SET NULL"), nullable=True
    )
    template_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("report_templates.id", ondelete="SET NULL"), nullable=True
    )
    template_name: Mapped[str] = mapped_column(String(200), nullable=False)
    template_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    frozen_template_json: Mapped[str] = mapped_column(Text, nullable=False)
    filters_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    source_manifest_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    source_manifest_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    format: Mapped[str] = mapped_column(String(16), default="xlsx", nullable=False)
    row_granularity: Mapped[str] = mapped_column(String(16), default="turn", nullable=False)
    verdict_source: Mapped[str] = mapped_column(
        String(32), default="qc_override_or_ai", nullable=False
    )
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    artifact_ref_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifact_refs.id", ondelete="RESTRICT"), nullable=False
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    blind_mode_applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
