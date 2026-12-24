"""Phase 4.2 Trace Integration & Evidence Collection tables (forward-only).

Revision ID: 0008_phase42_trace_collection
Revises: 0007_phase41_execution_engine
Create Date: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_phase42_trace_collection"
down_revision = "0007_phase41_execution_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trace_connectors",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "connector_type",
            sa.String(length=32),
            nullable=False,
            server_default="langfuse_mock",
        ),
        sa.Column("base_url", sa.String(length=500), nullable=True),
        sa.Column(
            "secret_ref_id",
            sa.String(length=36),
            sa.ForeignKey("encrypted_secrets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_trace_connectors_project_id", "trace_connectors", ["project_id"])
    op.create_index(
        "idx_trace_connectors_project_active", "trace_connectors", ["project_id", "is_active"]
    )

    op.create_table(
        "trace_extraction_profiles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("profile_key", sa.String(length=120), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id",
            "profile_key",
            "version_number",
            name="uq_trace_profile_project_key_ver",
        ),
    )
    op.create_index(
        "ix_trace_extraction_profiles_project_id", "trace_extraction_profiles", ["project_id"]
    )
    op.create_index(
        "idx_trace_profiles_project_key",
        "trace_extraction_profiles",
        ["project_id", "profile_key"],
    )

    op.create_table(
        "turn_trace_evidences",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "case_execution_id",
            sa.String(length=36),
            sa.ForeignKey("case_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "turn_execution_id",
            sa.String(length=36),
            sa.ForeignKey("turn_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("collection_attempt_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("provenance", sa.String(length=64), nullable=False, server_default="none"),
        sa.Column(
            "connector_id",
            sa.String(length=36),
            sa.ForeignKey("trace_connectors.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "extraction_profile_id",
            sa.String(length=36),
            sa.ForeignKey("trace_extraction_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("extraction_profile_hash", sa.String(length=64), nullable=True),
        sa.Column("matched_trace_id", sa.String(length=128), nullable=True),
        sa.Column("correlation_proof_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "raw_trace_artifact_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("raw_trace_sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "parse_status", sa.String(length=32), nullable=False, server_default="unavailable"
        ),
        sa.Column("normalized_evidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("normalized_sha256", sa.String(length=64), nullable=True),
        sa.Column("missing_evidence_flags_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("redaction_summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("poll_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idempotent_noop", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "turn_execution_id",
            "collection_attempt_no",
            name="uq_turn_trace_evidence_attempt",
        ),
    )
    op.create_index(
        "idx_turn_trace_evidence_run_current",
        "turn_trace_evidences",
        ["run_id", "is_current"],
    )
    op.create_index(
        "idx_turn_trace_evidence_turn_current",
        "turn_trace_evidences",
        ["turn_execution_id", "is_current"],
    )


def downgrade() -> None:
    op.drop_index("idx_turn_trace_evidence_turn_current", table_name="turn_trace_evidences")
    op.drop_index("idx_turn_trace_evidence_run_current", table_name="turn_trace_evidences")
    op.drop_table("turn_trace_evidences")

    op.drop_index("idx_trace_profiles_project_key", table_name="trace_extraction_profiles")
    op.drop_index("ix_trace_extraction_profiles_project_id", table_name="trace_extraction_profiles")
    op.drop_table("trace_extraction_profiles")

    op.drop_index("idx_trace_connectors_project_active", table_name="trace_connectors")
    op.drop_index("ix_trace_connectors_project_id", table_name="trace_connectors")
    op.drop_table("trace_connectors")
