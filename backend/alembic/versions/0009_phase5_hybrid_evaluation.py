"""Phase 5 Hybrid Evaluation Engine tables (forward-only).

Revision ID: 0009_phase5_hybrid_evaluation
Revises: 0008_phase42_trace_collection
Create Date: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_phase5_hybrid_evaluation"
down_revision = "0008_phase42_trace_collection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evaluator_profiles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "judge_enabled_default", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "project_id", "name", "version_number", name="uq_evaluator_profile_ver"
        ),
    )
    op.create_index("idx_evaluator_profiles_project", "evaluator_profiles", ["project_id"])

    op.create_table(
        "evaluation_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "evaluator_profile_id",
            sa.String(length=36),
            sa.ForeignKey("evaluator_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("evaluation_attempt_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("frozen_config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("judge_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("judge_provider_profile_id", sa.String(length=36), nullable=True),
        sa.Column("judge_model_id", sa.String(length=200), nullable=True),
        sa.Column(
            "same_model_disclosure", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("lease_owner", sa.String(length=128), nullable=True),
        sa.Column("lease_epoch", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("run_id", "evaluation_attempt_no", name="uq_eval_job_run_attempt"),
    )
    op.create_index("idx_eval_jobs_run_current", "evaluation_jobs", ["run_id", "is_current"])
    op.create_index("idx_eval_jobs_status", "evaluation_jobs", ["status"])

    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "evaluation_job_id",
            sa.String(length=36),
            sa.ForeignKey("evaluation_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
            nullable=True,
        ),
        sa.Column(
            "turn_execution_id",
            sa.String(length=36),
            sa.ForeignKey("turn_executions.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("criterion_code", sa.String(length=120), nullable=False),
        sa.Column("evaluator_kind", sa.String(length=32), nullable=False),
        sa.Column(
            "evaluator_version", sa.String(length=32), nullable=False, server_default="1.0.0"
        ),
        sa.Column(
            "requirement_level", sa.String(length=32), nullable=False, server_default="required"
        ),
        sa.Column("verdict", sa.String(length=32), nullable=False),
        sa.Column("numeric_score", sa.Float(), nullable=True),
        sa.Column("categorical_label", sa.String(length=120), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("evidence_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("provenance_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "idx_eval_results_job_scope", "evaluation_results", ["evaluation_job_id", "scope"]
    )
    op.create_index(
        "idx_eval_results_run_turn", "evaluation_results", ["run_id", "turn_execution_id"]
    )


def downgrade() -> None:
    op.drop_table("evaluation_results")
    op.drop_table("evaluation_jobs")
    op.drop_table("evaluator_profiles")
