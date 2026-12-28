"""Phase 4.1 Execution Engine, Outbox, Fencing, Budget Ledger & Durable Events (forward-only).

Revision ID: 0007_phase41_execution_engine
Revises: 0006_phase40_integration_prep
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_phase41_execution_engine"
down_revision = "0006_phase40_integration_prep"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "preflight_tokens",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("config_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("preflight_result_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_by_run_id", sa.String(length=36), nullable=True),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_preflight_tokens_project_id", "preflight_tokens", ["project_id"])
    op.create_index("ix_preflight_tokens_fingerprint", "preflight_tokens", ["config_fingerprint"])

    op.create_table(
        "runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "parent_run_id",
            sa.String(length=36),
            sa.ForeignKey("runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("run_mode", sa.String(length=16), nullable=False, server_default="mock"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column(
            "dataset_version_id",
            sa.String(length=36),
            sa.ForeignKey("dataset_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "target_version_id",
            sa.String(length=36),
            sa.ForeignKey("target_versions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "suite_id",
            sa.String(length=36),
            sa.ForeignKey("suites.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("config_snapshot_json", sa.Text(), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("offline_provenance_json", sa.Text(), nullable=True),
        sa.Column("judge_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("unknown_cost_opt_in", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("concurrency_limit", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("request_timeout_sec", sa.Float(), nullable=False, server_default="30"),
        sa.Column("max_safe_retries", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("lease_duration_sec", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("lease_heartbeat_sec", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("repeats", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_turns", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_turns", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_turns", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blocked_turns", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("uncertain_turns", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cancelled_turns", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_event_seq", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_runs_project_id", "runs", ["project_id"])
    op.create_index("ix_runs_status", "runs", ["status"])
    op.create_index("ix_runs_parent_run_id", "runs", ["parent_run_id"])

    op.create_table(
        "run_budget_ledgers",
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "cost_classification",
            sa.String(length=32),
            nullable=False,
            server_default="synthetic_zero",
        ),
        sa.Column("execution_budget_cap_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("evaluation_budget_cap_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("total_budget_cap_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("max_requests", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("max_concurrency", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("active_concurrency", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("peak_concurrency", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reserved_execution_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("actual_execution_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("reserved_evaluation_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("actual_evaluation_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("uncertain_reserved_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("reserved_requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unknown_cost_requests_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "case_executions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "test_case_id",
            sa.String(length=36),
            sa.ForeignKey("test_cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("external_case_key", sa.String(length=200), nullable=False),
        sa.Column("conversation_key", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("repeat_index", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column(
            "reset_policy_applied",
            sa.String(length=64),
            nullable=False,
            server_default="isolated_new",
        ),
        sa.Column(
            "fixture_status", sa.String(length=32), nullable=False, server_default="not_required"
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "run_id", "test_case_id", "repeat_index", name="uq_case_exec_run_case_repeat"
        ),
        sa.UniqueConstraint("session_id", name="uq_case_exec_session_id"),
    )
    op.create_index("idx_case_exec_run_status", "case_executions", ["run_id", "status"])

    op.create_table(
        "turn_executions",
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
            "test_turn_id",
            sa.String(length=36),
            sa.ForeignKey("test_turns.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_owner", sa.String(length=128), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_epoch", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("stale_job_flag", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "session_continuity_status",
            sa.String(length=32),
            nullable=False,
            server_default="unknown",
        ),
        sa.Column("resolved_input_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("request_metadata_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("response_preview", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "parse_status", sa.String(length=32), nullable=False, server_default="not_applicable"
        ),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("response_size_bytes", sa.Integer(), nullable=True),
        sa.Column("usage_metadata_json", sa.Text(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column(
            "cost_classification",
            sa.String(length=32),
            nullable=False,
            server_default="synthetic_zero",
        ),
        sa.Column(
            "raw_request_artifact_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "raw_response_artifact_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("trace_ref_id", sa.String(length=128), nullable=True),
        sa.Column(
            "trace_status", sa.String(length=32), nullable=False, server_default="not_configured"
        ),
        sa.Column("external_verdict_raw", sa.String(length=128), nullable=True),
        sa.Column("external_verdict_provenance", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("blocked_reason", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_execution_id", "turn_index", name="uq_turn_exec_case_turn"),
        sa.UniqueConstraint("idempotency_key", name="uq_turn_exec_idempotency_key"),
    )
    op.create_index("idx_turn_exec_lease", "turn_executions", ["status", "lease_expires_at"])
    op.create_index("idx_turn_exec_run_status", "turn_executions", ["run_id", "status"])

    op.create_table(
        "turn_attempts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "turn_execution_id",
            sa.String(length=36),
            sa.ForeignKey("turn_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("lease_epoch", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("worker_id", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("request_correlation_id", sa.String(length=64), nullable=False),
        sa.Column("target_version_id", sa.String(length=36), nullable=True),
        sa.Column("session_id", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("response_size_bytes", sa.Integer(), nullable=True),
        sa.Column(
            "parse_status", sa.String(length=32), nullable=False, server_default="not_applicable"
        ),
        sa.Column(
            "raw_request_artifact_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "raw_response_artifact_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("usage_metadata_json", sa.Text(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("turn_execution_id", "attempt_no", name="uq_turn_attempt_no"),
    )
    op.create_index("ix_turn_attempts_turn_exec_id", "turn_attempts", ["turn_execution_id"])

    op.create_table(
        "outbox_events",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "queue_name", sa.String(length=64), nullable=False, server_default="execution_jobs"
        ),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("publish_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.UniqueConstraint("dedupe_key", name="uq_outbox_dedupe_key"),
    )
    op.create_index("idx_outbox_unpublished", "outbox_events", ["published_at", "id"])
    op.create_index("ix_outbox_events_run_id", "outbox_events", ["run_id"])

    op.create_table(
        "run_events",
        sa.Column(
            "event_seq",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("run_event_seq", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "run_event_seq", name="uq_run_events_run_seq"),
    )
    op.create_index("idx_run_events_run_seq", "run_events", ["run_id", "run_event_seq"])


def downgrade() -> None:
    op.drop_table("run_events")
    op.drop_table("outbox_events")
    op.drop_table("turn_attempts")
    op.drop_table("turn_executions")
    op.drop_table("case_executions")
    op.drop_table("run_budget_ledgers")
    op.drop_table("runs")
    op.drop_table("preflight_tokens")
