"""Phase 7.3 forward-only migration: unique idempotency index for Direct QC reviews (B03).

Revision ID: 0014_phase73_direct_qc_concurrency
Revises: 0013_phase73_review_decoupling
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0014_phase73_direct_qc_idem"
down_revision = "0013_phase73_review_decoupling"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_human_reviews_direct_qc_idem",
        "human_reviews",
        ["case_execution_id", "reviewer_user_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("review_kind = 'direct_qc' AND idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("review_kind = 'direct_qc' AND idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    raise NotImplementedError("Phase 7.3 migration 0014 is forward-only.")
