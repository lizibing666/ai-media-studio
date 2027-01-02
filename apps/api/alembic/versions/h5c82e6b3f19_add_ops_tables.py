"""add ops tables: trend candidates, platform metrics, publish packages

Revision ID: h5c82e6b3f19
Revises: g4b91d2c7a10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "h5c82e6b3f19"
down_revision: Union[str, Sequence[str], None] = "g4b91d2c7a10"
branch_labels = None
depends_on = None


def _base_columns():
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "trend_candidates",
        *_base_columns(),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("heat", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("matched_keywords", sa.Text(), nullable=False, server_default=""),
        sa.Column("score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"],
                                name="fk_trend_candidates_workspace", ondelete="RESTRICT"),
        sa.UniqueConstraint("workspace_id", "source", "title",
                            name="uq_trend_candidates_source_title"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')",
                           name="ck_trend_candidates_status"),
    )
    op.create_index("ix_trend_candidates_workspace_status_score", "trend_candidates",
                    ["workspace_id", "status", sa.text("score DESC"),
                     sa.text("created_at DESC")])
    op.create_table(
        "platform_metrics",
        *_base_columns(),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("metric_date", sa.Date(), nullable=False),
        sa.Column("content_title", sa.Text(), nullable=False, server_default=""),
        sa.Column("views", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("likes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("comments", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("shares", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("followers_gained", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source", sa.Text(), nullable=False, server_default="manual"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"],
                                name="fk_platform_metrics_workspace", ondelete="RESTRICT"),
        sa.UniqueConstraint("workspace_id", "platform", "metric_date", "content_title",
                            name="uq_platform_metrics_day_title"),
        sa.CheckConstraint("platform IN ('douyin', 'xiaohongshu')",
                           name="ck_platform_metrics_platform"),
        sa.CheckConstraint("source IN ('manual', 'import', 'adapter')",
                           name="ck_platform_metrics_source"),
    )
    op.create_index("ix_platform_metrics_workspace_platform_date", "platform_metrics",
                    ["workspace_id", "platform", sa.text("metric_date DESC")])
    op.create_table(
        "publish_packages",
        *_base_columns(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_production_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("platform", sa.Text(), nullable=False, server_default="both"),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False, server_default=""),
        sa.Column("topics", sa.Text(), nullable=False, server_default=""),
        sa.Column("cover_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("ai_declaration", sa.Text(), nullable=False, server_default=""),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"],
                                name="fk_publish_packages_workspace", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["video_production_job_id", "project_id", "workspace_id"],
            ["video_production_jobs.id", "video_production_jobs.project_id",
             "video_production_jobs.workspace_id"],
            name="fk_publish_packages_job", ondelete="RESTRICT"),
        sa.CheckConstraint("platform IN ('douyin', 'xiaohongshu', 'both')",
                           name="ck_publish_packages_platform"),
    )
    op.create_index("ix_publish_packages_workspace_created", "publish_packages",
                    ["workspace_id", sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_table("publish_packages")
    op.drop_table("platform_metrics")
    op.drop_table("trend_candidates")
