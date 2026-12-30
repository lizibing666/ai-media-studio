"""One subtitle track generated from a production job's shot narrations."""

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class SubtitleTrack(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "subtitle_tracks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_subtitle_tracks_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_subtitle_tracks_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["production_job_id", "project_id", "workspace_id"],
            [
                "video_production_jobs.id",
                "video_production_jobs.project_id",
                "video_production_jobs.workspace_id",
            ],
            name="fk_subtitle_tracks_job_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_subtitle_tracks_asset_project_workspace",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_subtitle_tracks_id_project_workspace",
        ),
        UniqueConstraint("production_job_id", name="uq_subtitle_tracks_production_job"),
        CheckConstraint(
            "status IN ('ready', 'failed')",
            name="ck_subtitle_tracks_status",
        ),
        CheckConstraint("cue_count >= 0", name="ck_subtitle_tracks_cue_count"),
        CheckConstraint("language <> ''", name="ck_subtitle_tracks_language"),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    production_job_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    cue_count: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
