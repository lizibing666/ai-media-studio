"""add video composition state and mp4 assets

Revision ID: g4b91d2c7a10
Revises: b9d2e4a71c08
Create Date: 2026-12-31 17:10:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "g4b91d2c7a10"
down_revision: Union[str, Sequence[str], None] = "b9d2e4a71c08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_STATUS = "status IN ('blocked', 'ready', 'cancelled')"
_NEW_STATUS = (
    "status IN ('blocked', 'ready', 'composing', 'done', 'failed', 'cancelled')"
)
_OLD_MIME = (
    "mime_type IS NULL OR mime_type IN "
    "('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'audio/mpeg', 'audio/wav')"
)
_NEW_MIME = (
    "mime_type IS NULL OR mime_type IN "
    "('image/png', 'image/jpeg', 'image/webp', 'image/gif', "
    "'audio/mpeg', 'audio/wav', 'video/mp4')"
)


def upgrade() -> None:
    op.add_column(
        "video_production_jobs",
        sa.Column("composed_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "video_production_jobs",
        sa.Column("composition_error", sa.Text(), nullable=True),
    )
    op.add_column(
        "video_production_jobs",
        sa.Column("composed_duration_ms", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "video_production_jobs",
        sa.Column("composed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_video_production_jobs_composed_asset",
        "video_production_jobs",
        "assets",
        ["composed_asset_id", "project_id", "workspace_id"],
        ["id", "project_id", "workspace_id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "ck_video_production_jobs_status", "video_production_jobs", type_="check"
    )
    op.create_check_constraint(
        "ck_video_production_jobs_status", "video_production_jobs", _NEW_STATUS
    )
    op.drop_index(
        "uq_video_production_jobs_active_idea", table_name="video_production_jobs"
    )
    op.create_index(
        "uq_video_production_jobs_active_idea",
        "video_production_jobs",
        ["content_idea_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('blocked', 'ready', 'composing')"),
    )
    op.drop_constraint("ck_assets_mime_type", "assets", type_="check")
    op.create_check_constraint("ck_assets_mime_type", "assets", _NEW_MIME)


def downgrade() -> None:
    op.execute("UPDATE assets SET mime_type = NULL WHERE mime_type = 'video/mp4'")
    op.drop_constraint("ck_assets_mime_type", "assets", type_="check")
    op.create_check_constraint("ck_assets_mime_type", "assets", _OLD_MIME)
    op.execute(
        "UPDATE video_production_jobs SET status = 'ready' "
        "WHERE status IN ('composing', 'done', 'failed')"
    )
    op.drop_index(
        "uq_video_production_jobs_active_idea", table_name="video_production_jobs"
    )
    op.create_index(
        "uq_video_production_jobs_active_idea",
        "video_production_jobs",
        ["content_idea_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('blocked', 'ready')"),
    )
    op.drop_constraint(
        "ck_video_production_jobs_status", "video_production_jobs", type_="check"
    )
    op.create_check_constraint(
        "ck_video_production_jobs_status", "video_production_jobs", _OLD_STATUS
    )
    op.drop_constraint(
        "fk_video_production_jobs_composed_asset",
        "video_production_jobs",
        type_="foreignkey",
    )
    op.drop_column("video_production_jobs", "composed_at")
    op.drop_column("video_production_jobs", "composed_duration_ms")
    op.drop_column("video_production_jobs", "composition_error")
    op.drop_column("video_production_jobs", "composed_asset_id")
