"""Phase 2 schema: projects metadata, targets, target_versions, providers, allowlist, audits."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_phase2_ptp"
down_revision = "0001_phase1_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Extend existing Phase 1 projects table without losing existing rows
    op.add_column(
        "projects",
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "projects",
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
    )
    op.add_column(
        "projects",
        sa.Column(
            "data_classification", sa.String(length=32), nullable=False, server_default="internal"
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "default_policy_json",
            sa.Text(),
            nullable=False,
            server_default='{"concurrency":4,"timeout_sec":15,"max_retries":1,"judge_enabled_default":false}',
        ),
    )
    op.add_column(
        "projects",
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="90"),
    )
    op.add_column(
        "projects",
        sa.Column(
            "quality_gate_json",
            sa.Text(),
            nullable=False,
            server_default='{"require_zero_critical_fail":true,"min_pass_rate":null,"min_coverage":null}',
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_projects_status", "projects", ["status"])

    # 2. targets
    op.create_table(
        "targets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("target_type", sa.String(length=32), nullable=False, server_default="chatbot"),
        sa.Column("adapter_type", sa.String(length=32), nullable=False, server_default="rest"),
        sa.Column("environment", sa.String(length=32), nullable=False, server_default="test"),
        sa.Column(
            "allow_production_run", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_targets_project_id", "targets", ["project_id"])
    op.create_index("ix_targets_status", "targets", ["status"])

    # 3. target_versions (immutable)
    op.create_table(
        "target_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "target_id",
            sa.String(length=36),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("config_json", sa.Text(), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("capabilities_json", sa.Text(), nullable=False),
        sa.Column(
            "secret_ref_id",
            sa.String(length=36),
            sa.ForeignKey("encrypted_secrets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("target_id", "version_number", name="uq_target_ver_num"),
    )
    op.create_index("ix_target_versions_target_id", "target_versions", ["target_id"])
    op.create_index("ix_target_versions_config_hash", "target_versions", ["config_hash"])

    # 4. provider_profiles
    op.create_table(
        "provider_profiles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "owner_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("provider_type", sa.String(length=32), nullable=False),
        sa.Column("base_url", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("secret_source", sa.String(length=32), nullable=False, server_default="none"),
        sa.Column("secret_ref", sa.String(length=200), nullable=True),
        sa.Column("aad", sa.String(length=255), nullable=True),
        sa.Column("ciphertext_b64", sa.Text(), nullable=True),
        sa.Column("nonce_b64", sa.String(length=64), nullable=True),
        sa.Column("key_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("masked_key_preview", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("credential_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("selected_model_id", sa.String(length=200), nullable=True),
        sa.Column("selected_model_display_name", sa.String(length=200), nullable=True),
        sa.Column(
            "selected_model_verification",
            sa.String(length=32),
            nullable=False,
            server_default="not_checked",
        ),
        sa.Column("pricing_input_per_1m_usd", sa.String(length=32), nullable=True),
        sa.Column("pricing_output_per_1m_usd", sa.String(length=32), nullable=True),
        sa.Column(
            "data_classification", sa.String(length=32), nullable=False, server_default="local_only"
        ),
        sa.Column("discovered_catalog_json", sa.Text(), nullable=True),
        sa.Column("catalog_credential_revision", sa.Integer(), nullable=True),
        sa.Column("catalog_provenance", sa.String(length=32), nullable=True),
        sa.Column("catalog_refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_health_status",
            sa.String(length=32),
            nullable=False,
            server_default="not_checked",
        ),
        sa.Column("last_health_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_provider_profiles_owner_id", "provider_profiles", ["owner_id"])
    op.create_index("ix_provider_profiles_provider_type", "provider_profiles", ["provider_type"])

    # 5. project_provider_allowlist
    op.create_table(
        "project_provider_allowlist",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "provider_profile_id",
            sa.String(length=36),
            sa.ForeignKey("provider_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("allowed_model_ids_json", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "provider_profile_id", name="uq_proj_provider_allow"),
    )
    op.create_index(
        "ix_project_provider_allowlist_project_id", "project_provider_allowlist", ["project_id"]
    )
    op.create_index(
        "ix_project_provider_allowlist_provider_profile_id",
        "project_provider_allowlist",
        ["provider_profile_id"],
    )

    # 6. provider_health_checks
    op.create_table(
        "provider_health_checks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "provider_profile_id",
            sa.String(length=36),
            sa.ForeignKey("provider_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("verification_level", sa.String(length=32), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("discovered_count", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "provenance", sa.String(length=32), nullable=False, server_default="mock_transport"
        ),
        sa.Column(
            "checked_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_provider_health_checks_profile_id",
        "provider_health_checks",
        ["provider_profile_id"],
    )
    op.create_index(
        "ix_provider_health_checks_checked_at", "provider_health_checks", ["checked_at"]
    )

    # 7. audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "actor_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_actor_user_id", "audit_logs", ["actor_user_id"])
    op.create_index("ix_audit_logs_project_id", "audit_logs", ["project_id"])
    op.create_index("ix_audit_logs_entity_type", "audit_logs", ["entity_type"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("provider_health_checks")
    op.drop_table("project_provider_allowlist")
    op.drop_table("provider_profiles")
    op.drop_table("target_versions")
    op.drop_table("targets")
    op.drop_index("ix_projects_status", table_name="projects")
    op.drop_column("projects", "updated_at")
    op.drop_column("projects", "quality_gate_json")
    op.drop_column("projects", "retention_days")
    op.drop_column("projects", "default_policy_json")
    op.drop_column("projects", "data_classification")
    op.drop_column("projects", "status")
    op.drop_column("projects", "description")
