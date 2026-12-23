"""add video production jobs

Revision ID: f3a81c6d2e90
Revises: e7c2b19a4f31
Create Date: 2026-12-23 03:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f3a81c6d2e90"
down_revision: Union[str, Sequence[str], None] = "e7c2b19a4f31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "video_production_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("script_artifact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("breakdown_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("shot_count", sa.Integer(), nullable=False),
        sa.Column("required_shot_count", sa.Integer(), nullable=False),
        sa.Column("accepted_shot_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('blocked', 'ready', 'cancelled')",
            name="ck_video_production_jobs_status",
        ),
        sa.CheckConstraint("title <> ''", name="ck_video_production_jobs_title"),
        sa.CheckConstraint("shot_count >= 0", name="ck_video_production_jobs_shot_count"),
        sa.CheckConstraint(
            "required_shot_count >= 0 AND required_shot_count <= shot_count",
            name="ck_video_production_jobs_required_count",
        ),
        sa.CheckConstraint(
            "accepted_shot_count >= 0 AND accepted_shot_count <= required_shot_count",
            name="ck_video_production_jobs_accepted_count",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_video_production_jobs_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_video_production_jobs_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["video_task_id", "project_id", "workspace_id"],
            ["video_tasks.id", "video_tasks.project_id", "video_tasks.workspace_id"],
            name="fk_video_production_jobs_task_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["script_artifact_id", "project_id", "workspace_id"],
            ["artifact_versions.id", "artifact_versions.project_id", "artifact_versions.workspace_id"],
            name="fk_video_production_jobs_script_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["breakdown_id", "project_id", "workspace_id"],
            ["shot_breakdowns.id", "shot_breakdowns.project_id", "shot_breakdowns.workspace_id"],
            name="fk_video_production_jobs_breakdown_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_video_production_jobs_id_project_workspace",
        ),
        sa.UniqueConstraint("video_task_id", name="uq_video_production_jobs_video_task"),
    )
    op.create_index(
        "uq_video_production_jobs_active_idea",
        "video_production_jobs",
        ["content_idea_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('blocked', 'ready')"),
    )
    op.create_index(
        "ix_video_production_jobs_workspace_project_created",
        "video_production_jobs",
        ["workspace_id", "project_id", "created_at"],
        postgresql_ops={"created_at": "DESC"},
    )


def downgrade() -> None:
    op.drop_index("ix_video_production_jobs_workspace_project_created", table_name="video_production_jobs")
    op.drop_index("uq_video_production_jobs_active_idea", table_name="video_production_jobs")
    op.drop_table("video_production_jobs")
