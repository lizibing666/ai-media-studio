"""add shot breakdown and material requirement tables

Revision ID: d4a91c70e2b8
Revises: c8f2a91d4e70
Create Date: 2026-12-22 16:10:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d4a91c70e2b8"
down_revision: Union[str, Sequence[str], None] = "c8f2a91d4e70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "shot_breakdowns",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("script_artifact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("shot_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('ready')", name="ck_shot_breakdowns_status"),
        sa.CheckConstraint("shot_count >= 0", name="ck_shot_breakdowns_shot_count"),
        sa.ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_shot_breakdowns_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_shot_breakdowns_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["script_artifact_id", "project_id", "workspace_id"],
            ["artifact_versions.id", "artifact_versions.project_id", "artifact_versions.workspace_id"],
            name="fk_shot_breakdowns_script_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "script_artifact_id", name="uq_shot_breakdowns_script"),
        sa.UniqueConstraint("id", "project_id", "workspace_id", name="uq_shot_breakdowns_id_project_workspace"),
    )
    op.create_table(
        "script_shots",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("breakdown_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence_no", sa.Integer(), nullable=False),
        sa.Column("shot_key", sa.Text(), nullable=False),
        sa.Column("narration", sa.Text(), nullable=False),
        sa.Column("visual_description", sa.Text(), nullable=False),
        sa.Column("scene_description", sa.Text(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("shot_type", sa.Text(), nullable=True),
        sa.Column("image_prompt", sa.Text(), nullable=False),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("human_edited", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("sequence_no >= 1", name="ck_script_shots_sequence"),
        sa.CheckConstraint(
            "shot_key ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$'",
            name="ck_script_shots_key",
        ),
        sa.CheckConstraint(
            "duration_seconds >= 1 AND duration_seconds <= 120",
            name="ck_script_shots_duration",
        ),
        sa.CheckConstraint("origin IN ('ai', 'manual')", name="ck_script_shots_origin"),
        sa.CheckConstraint("narration <> ''", name="ck_script_shots_narration"),
        sa.CheckConstraint("visual_description <> ''", name="ck_script_shots_visual"),
        sa.CheckConstraint("scene_description <> ''", name="ck_script_shots_scene"),
        sa.CheckConstraint("image_prompt <> ''", name="ck_script_shots_prompt"),
        sa.ForeignKeyConstraint(
            ["breakdown_id", "project_id", "workspace_id"],
            ["shot_breakdowns.id", "shot_breakdowns.project_id", "shot_breakdowns.workspace_id"],
            name="fk_script_shots_breakdown_project_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_script_shots_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("breakdown_id", "sequence_no", name="uq_script_shots_breakdown_sequence"),
        sa.UniqueConstraint("breakdown_id", "shot_key", name="uq_script_shots_breakdown_key"),
        sa.UniqueConstraint("id", "project_id", "workspace_id", name="uq_script_shots_id_project_workspace"),
    )
    op.create_table(
        "shot_material_requirements",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("shot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("visual_description", sa.Text(), nullable=False),
        sa.Column("image_prompt", sa.Text(), nullable=False),
        sa.Column("material_type", sa.Text(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("name <> ''", name="ck_shot_requirements_name"),
        sa.CheckConstraint("material_type IN ('image')", name="ck_shot_requirements_type"),
        sa.ForeignKeyConstraint(
            ["shot_id", "project_id", "workspace_id"],
            ["script_shots.id", "script_shots.project_id", "script_shots.workspace_id"],
            name="fk_shot_requirements_shot_project_workspace",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shot_id", name="uq_shot_requirements_shot"),
    )
    op.create_table(
        "shot_asset_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("shot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["shot_id", "project_id", "workspace_id"],
            ["script_shots.id", "script_shots.project_id", "script_shots.workspace_id"],
            name="fk_shot_asset_links_shot_project_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_shot_asset_links_asset_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_shot_asset_links_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shot_id", "asset_id", name="uq_shot_asset_links_pair"),
        sa.UniqueConstraint("asset_id", name="uq_shot_asset_links_asset"),
    )


def downgrade() -> None:
    op.drop_table("shot_asset_links")
    op.drop_table("shot_material_requirements")
    op.drop_table("script_shots")
    op.drop_table("shot_breakdowns")
