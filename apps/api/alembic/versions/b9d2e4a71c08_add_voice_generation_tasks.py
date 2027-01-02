"""add voice generation tasks and audio mime types

Revision ID: b9d2e4a71c08
Revises: f3a81c6d2e90
Create Date: 2026-12-23 04:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b9d2e4a71c08"
down_revision: Union[str, Sequence[str], None] = "f3a81c6d2e90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_MIME = (
    "mime_type IS NULL OR mime_type IN "
    "('image/png', 'image/jpeg', 'image/webp', 'image/gif')"
)
_NEW_MIME = (
    "mime_type IS NULL OR mime_type IN "
    "('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'audio/mpeg', 'audio/wav')"
)


_NORMALIZE_MIME = """
UPDATE assets SET mime_type = CASE lower(trim(split_part(mime_type, ';', 1)))
    WHEN 'image/jpg' THEN 'image/jpeg'
    WHEN 'image/pjpeg' THEN 'image/jpeg'
    WHEN 'audio/mp3' THEN 'audio/mpeg'
    WHEN 'audio/x-mpeg' THEN 'audio/mpeg'
    WHEN 'audio/x-wav' THEN 'audio/wav'
    WHEN 'audio/wave' THEN 'audio/wav'
    WHEN 'audio/vnd.wave' THEN 'audio/wav'
    WHEN 'video/x-mp4' THEN 'video/mp4'
    ELSE lower(trim(split_part(mime_type, ';', 1)))
END
WHERE mime_type IS NOT NULL
"""

def upgrade() -> None:
    op.execute("ALTER TABLE assets DROP CONSTRAINT IF EXISTS ck_assets_mime_type")
    op.execute(_NORMALIZE_MIME)
    # Dirty rows from local experiments must not block the constraint:
    # unknown mime types become NULL, rows themselves are kept.
    op.execute(
        "UPDATE assets SET mime_type = NULL WHERE mime_type IS NOT NULL "
        "AND mime_type NOT IN ('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'audio/mpeg', 'audio/wav')"
    )
    op.create_check_constraint("ck_assets_mime_type", "assets", _NEW_MIME)
    op.create_table(
        "voice_generation_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("shot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("production_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("narration", sa.Text(), nullable=False),
        sa.Column("speaker", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("provider_call_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_voice_generation_tasks_status",
        ),
        sa.CheckConstraint("narration <> ''", name="ck_voice_generation_tasks_narration"),
        sa.CheckConstraint("speaker <> ''", name="ck_voice_generation_tasks_speaker"),
        sa.CheckConstraint(
            "retry_count >= 0 AND retry_count <= 3",
            name="ck_voice_generation_tasks_retry",
        ),
        sa.CheckConstraint("provider_call_count >= 0", name="ck_voice_generation_tasks_calls"),
        sa.ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_voice_generation_tasks_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_voice_generation_tasks_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shot_id", "project_id", "workspace_id"],
            ["script_shots.id", "script_shots.project_id", "script_shots.workspace_id"],
            name="fk_voice_generation_tasks_shot_project_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_voice_generation_tasks_asset_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["production_job_id", "project_id", "workspace_id"],
            [
                "video_production_jobs.id",
                "video_production_jobs.project_id",
                "video_production_jobs.workspace_id",
            ],
            name="fk_voice_generation_tasks_job_project_workspace",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_voice_generation_tasks_id_project_workspace",
        ),
    )
    op.create_index(
        "uq_voice_generation_tasks_active_shot",
        "voice_generation_tasks",
        ["shot_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index(
        "uq_voice_generation_tasks_idempotency",
        "voice_generation_tasks",
        ["workspace_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_voice_generation_tasks_workspace_shot_created",
        "voice_generation_tasks",
        ["workspace_id", "shot_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_voice_generation_tasks_workspace_shot_created", table_name="voice_generation_tasks")
    op.drop_index("uq_voice_generation_tasks_idempotency", table_name="voice_generation_tasks")
    op.drop_index("uq_voice_generation_tasks_active_shot", table_name="voice_generation_tasks")
    op.drop_table("voice_generation_tasks")
    op.execute("ALTER TABLE assets DROP CONSTRAINT IF EXISTS ck_assets_mime_type")
    op.execute(_NORMALIZE_MIME)
    # Dirty rows from local experiments must not block the constraint:
    # unknown mime types become NULL, rows themselves are kept.
    op.execute(
        "UPDATE assets SET mime_type = NULL WHERE mime_type IS NOT NULL "
        "AND mime_type NOT IN ('image/png', 'image/jpeg', 'image/webp', 'image/gif')"
    )

    op.create_check_constraint("ck_assets_mime_type", "assets", _OLD_MIME)
