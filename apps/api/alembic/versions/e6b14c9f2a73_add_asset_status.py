"""add asset status

Revision ID: e6b14c9f2a73
Revises: a2b4954af564
Create Date: 2026-12-17 17:05:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e6b14c9f2a73"
down_revision: Union[str, Sequence[str], None] = "a2b4954af564"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "assets",
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
    )
    op.create_check_constraint(
        "ck_assets_status",
        "assets",
        "status IN ('active', 'archived')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_assets_status", "assets", type_="check")
    op.drop_column("assets", "status")
