"""add published_at to publish_packages"""
from alembic import op
import sqlalchemy as sa

revision = "i6d93f7a2b58"
down_revision = "h5c82e6b3f19"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("publish_packages",
                  sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("publish_packages", "published_at")
