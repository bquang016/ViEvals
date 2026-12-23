"""Phase 4.0 QA/QC Workbook Format & Integration Preparation tables (forward-only).

Revision ID: 0006_phase40_integration_prep
Revises: 0005_phase31_dataset_persona
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_phase40_integration_prep"
down_revision = "0005_phase31_dataset_persona"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "import_profiles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("profile_key", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id", "profile_key", "version_number", name="uq_import_profile_key_ver"
        ),
    )
    op.create_index("ix_import_profiles_project_id", "import_profiles", ["project_id"])
    op.create_index("ix_import_profiles_profile_key", "import_profiles", ["profile_key"])

    op.create_table(
        "metadata_schema_profiles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("schema_key", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("schema_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id", "schema_key", "version_number", name="uq_metadata_schema_key_ver"
        ),
    )
    op.create_index(
        "ix_metadata_schema_profiles_project_id", "metadata_schema_profiles", ["project_id"]
    )
    op.create_index(
        "ix_metadata_schema_profiles_schema_key", "metadata_schema_profiles", ["schema_key"]
    )

    op.create_table(
        "target_payload_mappings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "target_id",
            sa.String(length=36),
            sa.ForeignKey("targets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("mapping_key", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("adapter_type", sa.String(length=32), nullable=False, server_default="rest"),
        sa.Column("mapping_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id", "mapping_key", "version_number", name="uq_payload_mapping_key_ver"
        ),
    )
    op.create_index(
        "ix_target_payload_mappings_project_id", "target_payload_mappings", ["project_id"]
    )
    op.create_index(
        "ix_target_payload_mappings_mapping_key", "target_payload_mappings", ["mapping_key"]
    )

    op.create_table(
        "dataset_integration_configs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(length=36),
            sa.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "import_profile_id",
            sa.String(length=36),
            sa.ForeignKey("import_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "metadata_schema_id",
            sa.String(length=36),
            sa.ForeignKey("metadata_schema_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "payload_mapping_id",
            sa.String(length=36),
            sa.ForeignKey("target_payload_mappings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_artifact_ref_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_filename", sa.String(length=255), nullable=False, server_default=""),
        sa.Column(
            "source_checksum_sha256", sa.String(length=64), nullable=False, server_default=""
        ),
        sa.Column("selected_sheet", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("header_row", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("blocking_issue_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("compiled_preview_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("frozen_snapshot_json", sa.Text(), nullable=True),
        sa.Column("is_immutable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("dataset_version_id", name="uq_dataset_integration_ver"),
    )
    op.create_index(
        "ix_dataset_integration_configs_dataset_version_id",
        "dataset_integration_configs",
        ["dataset_version_id"],
    )


def downgrade() -> None:
    op.drop_table("dataset_integration_configs")
    op.drop_table("target_payload_mappings")
    op.drop_table("metadata_schema_profiles")
    op.drop_table("import_profiles")
