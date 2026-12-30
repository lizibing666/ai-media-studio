"""add subtitle tracks, compose jobs, and film mime types

Revision ID: c4a8e21d90b3
Revises: b9d2e4a71c08
Create Date: 2026-12-30 15:40:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c4a8e21d90b3"
down_revision: Union[str, Sequence[str], None] = "b9d2e4a71c08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_MIME = (
    "mime_type IS NULL OR mime_type IN "
    "('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'audio/mpeg', 'audio/wav')"
)
_NEW_MIME = (
    "mime_type IS NULL OR mime_type IN "
    "('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'audio/mpeg', 'audio/wav', "
    "'application/x-subrip', 'video/mp4')"
)


def upgrade() -> None:
    op.drop_constraint("ck_assets_mime_type", "assets", type_="check")
    op.create_check_constraint("ck_assets_mime_type", "assets", _NEW_MIME)
    op.create_table(
        "subtitle_tracks",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("production_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("cue_count", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('ready', 'failed')", name="ck_subtitle_tracks_status"),
        sa.CheckConstraint("cue_count >= 0", name="ck_subtitle_tracks_cue_count"),
        sa.CheckConstraint("language <> ''", name="ck_subtitle_tracks_language"),
        sa.ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_subtitle_tracks_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_subtitle_tracks_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["production_job_id", "project_id", "workspace_id"],
            ["video_production_jobs.id", "video_production_jobs.project_id", "video_production_jobs.workspace_id"],
            name="fk_subtitle_tracks_job_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_subtitle_tracks_asset_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "project_id", "workspace_id", name="uq_subtitle_tracks_id_project_workspace"),
        sa.UniqueConstraint("production_job_id", name="uq_subtitle_tracks_production_job"),
    )
    op.create_table(
        "video_compose_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("production_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subtitle_track_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("output_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("visual_style", sa.Text(), nullable=False),
        sa.Column("qc_status", sa.Text(), nullable=False),
        sa.Column("qc_report", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_video_compose_jobs_status",
        ),
        sa.CheckConstraint(
            "visual_style IN ('documentary_motion', 'tech_3d', 'character_2d3d')",
            name="ck_video_compose_jobs_visual_style",
        ),
        sa.CheckConstraint("qc_status IN ('pending', 'passed', 'failed')", name="ck_video_compose_jobs_qc_status"),
        sa.CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_video_compose_jobs_duration"),
        sa.ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_video_compose_jobs_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_video_compose_jobs_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["production_job_id", "project_id", "workspace_id"],
            ["video_production_jobs.id", "video_production_jobs.project_id", "video_production_jobs.workspace_id"],
            name="fk_video_compose_jobs_job_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["subtitle_track_id", "project_id", "workspace_id"],
            ["subtitle_tracks.id", "subtitle_tracks.project_id", "subtitle_tracks.workspace_id"],
            name="fk_video_compose_jobs_subtitle_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["output_asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_video_compose_jobs_output_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "project_id", "workspace_id", name="uq_video_compose_jobs_id_project_workspace"),
        sa.UniqueConstraint("production_job_id", name="uq_video_compose_jobs_production_job"),
    )


def downgrade() -> None:
    op.drop_table("video_compose_jobs")
    op.drop_table("subtitle_tracks")
    op.execute(
        "UPDATE assets SET mime_type = NULL WHERE mime_type IN ('application/x-subrip', 'video/mp4')"
    )
    op.drop_constraint("ck_assets_mime_type", "assets", type_="check")
    op.create_check_constraint("ck_assets_mime_type", "assets", _OLD_MIME)
