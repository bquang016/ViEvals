"""Phase 7.3 Review Decoupling & Independent Export forward-only migration.

- Allows HumanReview.queue_item_id to be NULL for direct QC reviews on ordinary runs (R06).
- Adds report_context ('ordinary' | 'independent') and review_queue_id to report_exports (R11-R14).

Revision ID: 0013_phase73_review_decoupling
Revises: 0012_phase7_reporting_export
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013_phase73_review_decoupling"
down_revision = "0012_phase7_reporting_export"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("human_reviews") as batch_op:
        batch_op.alter_column(
            "queue_item_id",
            existing_type=sa.String(length=36),
            nullable=True,
        )

    op.add_column(
        "report_exports",
        sa.Column(
            "report_context",
            sa.String(length=32),
            nullable=False,
            server_default="ordinary",
        ),
    )
    op.add_column(
        "report_exports",
        sa.Column(
            "review_queue_id",
            sa.String(length=36),
            sa.ForeignKey("review_queues.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "idx_report_exports_queue",
        "report_exports",
        ["review_queue_id", "created_at"],
    )


def downgrade() -> None:
    raise NotImplementedError("Phase 7.3 migration 0013 is forward-only.")
