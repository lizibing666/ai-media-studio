"""add image generation tasks and generate asset origin

Revision ID: e7c2b19a4f31
Revises: d4a91c70e2b8
Create Date: 2026-12-22 17:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e7c2b19a4f31"
down_revision: Union[str, Sequence[str], None] = "d4a91c70e2b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_ORIGIN = "origin IN ('upload', 'ffmpeg', 'manual', 'import')"
_NEW_ORIGIN = "origin IN ('upload', 'ffmpeg', 'manual', 'import', 'generate')"


def upgrade() -> None:
    op.drop_constraint("ck_assets_origin", "assets", type_="check")
    op.create_check_constraint("ck_assets_origin", "assets", _NEW_ORIGIN)
    op.create_table(
        "image_generation_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("shot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("image_count", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("provider_result_url", sa.Text(), nullable=True),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("provider_call_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("download_attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_image_generation_tasks_status",
        ),
        sa.CheckConstraint("image_count = 1", name="ck_image_generation_tasks_count"),
        sa.CheckConstraint("prompt <> ''", name="ck_image_generation_tasks_prompt"),
        sa.CheckConstraint(
            "retry_count >= 0 AND retry_count <= 3",
            name="ck_image_generation_tasks_retry",
        ),
        sa.CheckConstraint("provider_call_count >= 0", name="ck_image_generation_tasks_calls"),
        sa.CheckConstraint("download_attempt_count >= 0", name="ck_image_generation_tasks_downloads"),
        sa.ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_image_generation_tasks_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_image_generation_tasks_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shot_id", "project_id", "workspace_id"],
            ["script_shots.id", "script_shots.project_id", "script_shots.workspace_id"],
            name="fk_image_generation_tasks_shot_project_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_image_generation_tasks_asset_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_image_generation_tasks_id_project_workspace",
        ),
    )
    op.create_index(
        "uq_image_generation_tasks_active_shot",
        "image_generation_tasks",
        ["shot_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index(
        "uq_image_generation_tasks_idempotency",
        "image_generation_tasks",
        ["workspace_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_image_generation_tasks_workspace_shot_created",
        "image_generation_tasks",
        ["workspace_id", "shot_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_image_generation_tasks_workspace_shot_created", table_name="image_generation_tasks")
    op.drop_index("uq_image_generation_tasks_idempotency", table_name="image_generation_tasks")
    op.drop_index("uq_image_generation_tasks_active_shot", table_name="image_generation_tasks")
    op.drop_table("image_generation_tasks")
    op.execute(sa.text("UPDATE assets SET origin = 'upload' WHERE origin = 'generate'"))
    op.drop_constraint("ck_assets_origin", "assets", type_="check")
    op.create_check_constraint("ck_assets_origin", "assets", _OLD_ORIGIN)
