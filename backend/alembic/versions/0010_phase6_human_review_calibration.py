"""Phase 6 Blind Human Review & Judge Calibration tables (forward-only, L04).

Revision ID: 0010_phase6_human_review_calibration
Revises: 0009_phase5_hybrid_evaluation
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_phase6_human_review_calibration"
down_revision = "0009_phase5_hybrid_evaluation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "calibration_sets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("set_kind", sa.String(length=32), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "dataset_version_id",
            sa.String(length=36),
            sa.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "evaluator_profile_id",
            sa.String(length=36),
            sa.ForeignKey("evaluator_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("frozen_evaluator_config_hash", sa.String(length=64), nullable=True),
        sa.Column("frozen_rubric_hash", sa.String(length=64), nullable=True),
        sa.Column("case_keys_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("overlap_checked_against_id", sa.String(length=36), nullable=True),
        sa.Column("is_locked", sa.Boolean(), nullable=False, server_default=sa.text("true")),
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
        sa.UniqueConstraint("project_id", "name", "version_number", name="uq_calibration_set_ver"),
    )
    op.create_index("idx_calibration_sets_project", "calibration_sets", ["project_id"])

    op.create_table(
        "review_queues",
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
            "evaluation_job_id",
            sa.String(length=36),
            sa.ForeignKey("evaluation_jobs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "calibration_set_id",
            sa.String(length=36),
            sa.ForeignKey("calibration_sets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "sampling_strategy",
            sa.String(length=32),
            nullable=False,
            server_default="random_stratified",
        ),
        sa.Column("sampling_seed", sa.String(length=128), nullable=False),
        sa.Column(
            "sampling_version",
            sa.String(length=32),
            nullable=False,
            server_default="p6-sampler-v1",
        ),
        sa.Column("sampling_config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("sampling_manifest_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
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
    )
    op.create_index("idx_review_queues_project_run", "review_queues", ["project_id", "run_id"])

    op.create_table(
        "review_queue_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "queue_id",
            sa.String(length=36),
            sa.ForeignKey("review_queues.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
            "case_execution_id",
            sa.String(length=36),
            sa.ForeignKey("case_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "evaluation_job_id",
            sa.String(length=36),
            sa.ForeignKey("evaluation_jobs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("case_key", sa.String(length=200), nullable=False),
        sa.Column("conversation_key", sa.String(length=200), nullable=False),
        sa.Column("stratum_key", sa.String(length=120), nullable=False, server_default="general"),
        sa.Column(
            "sample_kind",
            sa.String(length=32),
            nullable=False,
            server_default="random_stratified",
        ),
        sa.Column("selection_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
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
        sa.UniqueConstraint("queue_id", "case_execution_id", name="uq_review_queue_item_case"),
    )
    op.create_index(
        "idx_review_queue_items_queue", "review_queue_items", ["queue_id", "selection_order"]
    )

    op.create_table(
        "human_reviews",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "queue_item_id",
            sa.String(length=36),
            sa.ForeignKey("review_queue_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
            "case_execution_id",
            sa.String(length=36),
            sa.ForeignKey("case_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reviewer_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reviewer_name", sa.String(length=200), nullable=False),
        sa.Column(
            "review_kind", sa.String(length=32), nullable=False, server_default="blind_initial"
        ),
        sa.Column(
            "is_original_blind", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("human_verdict", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("ai_verdict_at_submit", sa.String(length=32), nullable=True),
        sa.Column("ai_reason_at_submit", sa.Text(), nullable=True),
        sa.Column("ai_score_at_submit", sa.Float(), nullable=True),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("idx_human_reviews_item", "human_reviews", ["queue_item_id", "submitted_at"])
    # L04: Null-safe partial unique index for original blind review per reviewer & item
    op.create_index(
        "uq_human_reviews_original_blind",
        "human_reviews",
        ["queue_item_id", "reviewer_user_id"],
        unique=True,
        postgresql_where=sa.text("is_original_blind IS TRUE"),
        sqlite_where=sa.text("is_original_blind = 1"),
    )
    op.create_index(
        "uq_human_reviews_idempotency",
        "human_reviews",
        ["queue_item_id", "reviewer_user_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    raise NotImplementedError("Phase 6 migration 0010 is forward-only.")
