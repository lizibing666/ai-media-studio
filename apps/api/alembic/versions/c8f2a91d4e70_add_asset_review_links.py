"""add asset idea links and shot image artifacts

Revision ID: c8f2a91d4e70
Revises: b7e4c1a90d25
Create Date: 2026-12-22 15:10:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c8f2a91d4e70"
down_revision: Union[str, Sequence[str], None] = "b7e4c1a90d25"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_TYPES = (
    "artifact_type IN ("
    "'topic_brief', 'research_report', 'script', 'storyboard', 'voiceover_script'"
    ")"
)
_NEW_TYPES = (
    "artifact_type IN ("
    "'topic_brief', 'research_report', 'script', 'storyboard', "
    "'voiceover_script', 'shot_image'"
    ")"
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
    op.add_column(
        "assets",
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("assets", sa.Column("shot_key", sa.Text(), nullable=True))
    op.add_column("assets", sa.Column("mime_type", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_assets_idea_project_workspace",
        "assets",
        "content_ideas",
        ["content_idea_id", "project_id", "workspace_id"],
        ["id", "project_id", "workspace_id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_assets_shot_key",
        "assets",
        "shot_key IS NULL OR shot_key ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$'",
    )
    op.execute(_NORMALIZE_MIME)
    # Dirty rows from local experiments must not block the constraint:
    # unknown mime types become NULL, rows themselves are kept.
    op.execute(
        "UPDATE assets SET mime_type = NULL WHERE mime_type IS NOT NULL "
        "AND mime_type NOT IN ('image/png', 'image/jpeg', 'image/webp', 'image/gif')"
    )
    op.create_check_constraint(
        "ck_assets_mime_type",
        "assets",
        "mime_type IS NULL OR mime_type IN "
        "('image/png', 'image/jpeg', 'image/webp', 'image/gif')",
    )
    op.create_index(
        "ix_assets_workspace_project_idea",
        "assets",
        ["workspace_id", "project_id", "content_idea_id"],
    )
    op.drop_constraint("ck_artifact_versions_type", "artifact_versions", type_="check")
    op.create_check_constraint(
        "ck_artifact_versions_type",
        "artifact_versions",
        _NEW_TYPES,
    )


def downgrade() -> None:
    op.drop_constraint("ck_artifact_versions_type", "artifact_versions", type_="check")
    op.create_check_constraint(
        "ck_artifact_versions_type",
        "artifact_versions",
        _OLD_TYPES,
    )
    op.drop_index("ix_assets_workspace_project_idea", table_name="assets")
    op.drop_constraint("ck_assets_mime_type", "assets", type_="check")
    op.drop_constraint("ck_assets_shot_key", "assets", type_="check")
    op.drop_constraint("fk_assets_idea_project_workspace", "assets", type_="foreignkey")
    op.drop_column("assets", "mime_type")
    op.drop_column("assets", "shot_key")
    op.drop_column("assets", "content_idea_id")
