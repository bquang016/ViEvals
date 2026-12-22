"""Add monotonic state_generation OCC column to provider_profiles (OC01/IA09)."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_provider_state_generation"
down_revision = "0002_phase2_ptp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "provider_profiles",
        sa.Column(
            "state_generation",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
    )


def downgrade() -> None:
    op.drop_column("provider_profiles", "state_generation")
