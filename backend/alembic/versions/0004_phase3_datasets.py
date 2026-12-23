"""Phase 3: Datasets, Cases, Turns, Docs, Rules, Personas, Fixtures, Suites & Import Previews.

Forward-only migration 0004 (preserves all Phase 1 & Phase 2 tables and rows).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_phase3_datasets"
down_revision = "0003_provider_state_generation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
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
    op.create_index("ix_documents_project_id", "documents", ["project_id"])
    op.create_index("ix_documents_status", "documents", ["status"])

    op.create_table(
        "document_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("version_label", sa.String(length=64), nullable=False),
        sa.Column(
            "artifact_ref_id",
            sa.String(length=36),
            sa.ForeignKey("artifact_refs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("content_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("document_id", "version_number", name="uq_doc_ver_num"),
    )
    op.create_index("ix_document_versions_document_id", "document_versions", ["document_id"])
    op.create_index("ix_document_versions_checksum", "document_versions", ["checksum"])

    op.create_table(
        "rule_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "document_version_id",
            sa.String(length=36),
            sa.ForeignKey("document_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_code", sa.String(length=100), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("severity", sa.String(length=32), nullable=False, server_default="major"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id", "rule_code", "version_number", name="uq_rule_ver_code_num"
        ),
    )
    op.create_index("ix_rule_versions_project_id", "rule_versions", ["project_id"])
    op.create_index(
        "ix_rule_versions_document_version_id", "rule_versions", ["document_version_id"]
    )
    op.create_index("ix_rule_versions_rule_code", "rule_versions", ["rule_code"])

    op.create_table(
        "personas",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("persona_key", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("attributes_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id", "persona_key", "version_number", name="uq_persona_key_ver"
        ),
    )
    op.create_index("ix_personas_project_id", "personas", ["project_id"])
    op.create_index("ix_personas_persona_key", "personas", ["persona_key"])

    op.create_table(
        "fixtures",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("fixture_key", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("setup_spec_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("teardown_spec_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("manual_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "capabilities_json",
            sa.Text(),
            nullable=False,
            server_default='{"supports_automated_setup":false,"manual_required":true,"hook_execution_phase":"phase4_deferred"}',
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id", "fixture_key", "version_number", name="uq_fixture_key_ver"
        ),
    )
    op.create_index("ix_fixtures_project_id", "fixtures", ["project_id"])
    op.create_index("ix_fixtures_fixture_key", "fixtures", ["fixture_key"])

    op.create_table(
        "datasets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("current_draft_version_id", sa.String(length=36), nullable=True),
        sa.Column("latest_published_version_id", sa.String(length=36), nullable=True),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_datasets_project_id", "datasets", ["project_id"])
    op.create_index("ix_datasets_status", "datasets", ["status"])

    op.create_table(
        "dataset_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "dataset_id",
            sa.String(length=36),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("is_immutable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("draft_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("variables_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("frozen_refs_json", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("parent_version_id", sa.String(length=36), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("dataset_id", "version_number", name="uq_dataset_ver_num"),
    )
    op.create_index("ix_dataset_versions_dataset_id", "dataset_versions", ["dataset_id"])
    op.create_index("ix_dataset_versions_status", "dataset_versions", ["status"])
    op.create_index("ix_dataset_versions_content_hash", "dataset_versions", ["content_hash"])

    op.create_table(
        "test_cases",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(length=36),
            sa.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("external_case_key", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("business_domain", sa.String(length=120), nullable=False, server_default=""),
        sa.Column(
            "persona_id",
            sa.String(length=36),
            sa.ForeignKey("personas.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "fixture_id",
            sa.String(length=36),
            sa.ForeignKey("fixtures.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("variables_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("case_expected_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("dataset_version_id", "external_case_key", name="uq_case_ver_ext_key"),
    )
    op.create_index("ix_test_cases_dataset_version_id", "test_cases", ["dataset_version_id"])
    op.create_index("ix_test_cases_lifecycle_status", "test_cases", ["lifecycle_status"])
    op.create_index("ix_test_cases_input_fingerprint", "test_cases", ["input_fingerprint"])

    op.create_table(
        "test_turns",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "test_case_id",
            sa.String(length=36),
            sa.ForeignKey("test_cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column("input_type", sa.String(length=16), nullable=False, server_default="text"),
        sa.Column("input_payload_json", sa.Text(), nullable=False, server_default='{"text":""}'),
        sa.Column("expected_behavior", sa.Text(), nullable=False, server_default=""),
        sa.Column("expected_output_json", sa.Text(), nullable=True),
        sa.Column("structured_assertions_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("preconditions_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("rule_version_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("test_case_id", "turn_index", name="uq_turn_case_index"),
    )
    op.create_index("ix_test_turns_test_case_id", "test_turns", ["test_case_id"])

    op.create_table(
        "test_case_rule_links",
        sa.Column(
            "test_case_id",
            sa.String(length=36),
            sa.ForeignKey("test_cases.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "rule_version_id",
            sa.String(length=36),
            sa.ForeignKey("rule_versions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )

    op.create_table(
        "dataset_import_previews",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id",
            sa.String(length=36),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dataset_version_id",
            sa.String(length=36),
            sa.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expected_draft_revision", sa.Integer(), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("mapping_hash", sa.String(length=64), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("valid_cases_json", sa.Text(), nullable=False),
        sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_dataset_import_previews_token_hash",
        "dataset_import_previews",
        ["token_hash"],
        unique=True,
    )

    op.create_table(
        "suites",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("suite_type", sa.String(length=32), nullable=False, server_default="custom"),
        sa.Column("filter_query_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("explicit_case_ids_json", sa.Text(), nullable=False, server_default="[]"),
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
    op.create_index("ix_suites_project_id", "suites", ["project_id"])
    op.create_index("ix_suites_status", "suites", ["status"])


def downgrade() -> None:
    op.drop_table("suites")
    op.drop_table("dataset_import_previews")
    op.drop_table("test_case_rule_links")
    op.drop_table("test_turns")
    op.drop_table("test_cases")
    op.drop_table("dataset_versions")
    op.drop_table("datasets")
    op.drop_table("fixtures")
    op.drop_table("personas")
    op.drop_table("rule_versions")
    op.drop_table("document_versions")
    op.drop_table("documents")
