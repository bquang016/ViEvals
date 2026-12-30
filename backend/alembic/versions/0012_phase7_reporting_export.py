"""Phase 7 forward-only migration: report_templates and report_exports tables.

Revision ID: 0012_phase7_reporting_export
Revises: 0011_phase6_evidence_snap
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_phase7_reporting_export"
down_revision = "0011_phase6_evidence_snap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_templates",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("template_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("config_hash", sa.String(length=64), nullable=False, server_default=""),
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
    op.create_index(
        "idx_report_templates_project",
        "report_templates",
        ["project_id", "is_archived", "updated_at"],
    )
    op.create_index(
        "uq_report_templates_project_default",
        "report_templates",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("is_default = true AND is_archived = false"),
        sqlite_where=sa.text("is_default = 1 AND is_archived = 0"),
    )

    op.create_table(
        "report_exports",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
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
            "template_id",
            sa.String(length=36),
            sa.ForeignKey("report_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("template_name", sa.String(length=200), nullable=False),
        sa.Column("template_hash", sa.String(length=64), nullable=False),
        sa.Column("frozen_template_json", sa.Text(), nullable=False),
        sa.Column("filters_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("source_manifest_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("source_manifest_hash", sa.String(length=64), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False, server_default="xlsx"),
        sa.Column("row_granularity", sa.String(length=16), nullable=False, server_default="turn"),
        sa.Column(
            "verdict_source",
            sa.String(length=32),
            nullable=False,
            server_default="qc_override_or_ai",
        ),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("column_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "artifact_ref_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("file_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blind_mode_applied", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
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
    )
    op.create_index(
        "idx_report_exports_run",
        "report_exports",
        ["run_id", "created_at"],
    )
    op.create_index(
        "idx_report_exports_project",
        "report_exports",
        ["project_id", "created_at"],
    )
    op.create_index(
        "idx_report_exports_artifact",
        "report_exports",
        ["artifact_ref_id"],
    )


def downgrade() -> None:
    raise NotImplementedError("Phase 7 migration 0012 is forward-only.")
