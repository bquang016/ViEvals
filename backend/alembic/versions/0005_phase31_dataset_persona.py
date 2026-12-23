"""Phase 3.1: Add default_persona_id to dataset_versions (R04, P31-AC07).

Forward-only migration 0005 (preserves all Phase 1, 2, and 3 tables and rows).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_phase31_dataset_persona"
down_revision = "0004_phase3_datasets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dataset_versions",
        sa.Column(
            "default_persona_id",
            sa.String(length=36),
            sa.ForeignKey("personas.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("dataset_versions", "default_persona_id")
