"""One FFmpeg compose attempt for a production job."""

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class VideoComposeJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_compose_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_video_compose_jobs_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_video_compose_jobs_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["production_job_id", "project_id", "workspace_id"],
            [
                "video_production_jobs.id",
                "video_production_jobs.project_id",
                "video_production_jobs.workspace_id",
            ],
            name="fk_video_compose_jobs_job_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["subtitle_track_id", "project_id", "workspace_id"],
            ["subtitle_tracks.id", "subtitle_tracks.project_id", "subtitle_tracks.workspace_id"],
            name="fk_video_compose_jobs_subtitle_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["output_asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_video_compose_jobs_output_project_workspace",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_video_compose_jobs_id_project_workspace",
        ),
        UniqueConstraint("production_job_id", name="uq_video_compose_jobs_production_job"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_video_compose_jobs_status",
        ),
        CheckConstraint(
            "visual_style IN ('documentary_motion', 'tech_3d', 'character_2d3d')",
            name="ck_video_compose_jobs_visual_style",
        ),
        CheckConstraint(
            "qc_status IN ('pending', 'passed', 'failed')",
            name="ck_video_compose_jobs_qc_status",
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_video_compose_jobs_duration",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    production_job_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    subtitle_track_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    output_asset_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    visual_style: Mapped[str] = mapped_column(Text, nullable=False)
    qc_status: Mapped[str] = mapped_column(Text, nullable=False)
    qc_report: Mapped[str] = mapped_column(Text, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
