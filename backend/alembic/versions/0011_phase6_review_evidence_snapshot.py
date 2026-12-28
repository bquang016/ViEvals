"""Phase 6 forward-only migration: persist frozen trace evidence snapshot & hash on human_reviews.

Revision ID: 0011_phase6_review_evidence_snapshot
Revises: 0010_phase6_human_review_calibration
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_phase6_evidence_snap"
down_revision = "0010_phase6_human_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "human_reviews",
        sa.Column(
            "evidence_snapshot_json",
            sa.Text(),
            nullable=False,
            server_default="[]",
        ),
    )
    op.add_column(
        "human_reviews",
        sa.Column(
            "evidence_snapshot_hash",
            sa.String(length=64),
            nullable=True,
        ),
    )


def downgrade() -> None:
    raise NotImplementedError("Phase 6 migration 0011 is forward-only.")
