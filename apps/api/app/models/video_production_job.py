"""One video production job for an accepted script and its shots."""

from uuid import UUID

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class VideoProductionJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_production_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_video_production_jobs_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_video_production_jobs_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["video_task_id", "project_id", "workspace_id"],
            ["video_tasks.id", "video_tasks.project_id", "video_tasks.workspace_id"],
            name="fk_video_production_jobs_task_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["script_artifact_id", "project_id", "workspace_id"],
            ["artifact_versions.id", "artifact_versions.project_id", "artifact_versions.workspace_id"],
            name="fk_video_production_jobs_script_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["breakdown_id", "project_id", "workspace_id"],
            ["shot_breakdowns.id", "shot_breakdowns.project_id", "shot_breakdowns.workspace_id"],
            name="fk_video_production_jobs_breakdown_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["composed_asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_video_production_jobs_composed_asset",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_video_production_jobs_id_project_workspace",
        ),
        UniqueConstraint("video_task_id", name="uq_video_production_jobs_video_task"),
        CheckConstraint(
            "status IN ('blocked', 'ready', 'composing', 'done', 'failed', 'cancelled')",
            name="ck_video_production_jobs_status",
        ),
        CheckConstraint("title <> ''", name="ck_video_production_jobs_title"),
        CheckConstraint("shot_count >= 0", name="ck_video_production_jobs_shot_count"),
        CheckConstraint(
            "required_shot_count >= 0 AND required_shot_count <= shot_count",
            name="ck_video_production_jobs_required_count",
        ),
        CheckConstraint(
            "accepted_shot_count >= 0 AND accepted_shot_count <= required_shot_count",
            name="ck_video_production_jobs_accepted_count",
        ),
        Index(
            "uq_video_production_jobs_active_idea",
            "content_idea_id",
            unique=True,
            postgresql_where=text("status IN ('blocked', 'ready', 'composing')"),
        ),
        Index(
            "ix_video_production_jobs_workspace_project_created",
            "workspace_id",
            "project_id",
            desc("created_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    video_task_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    script_artifact_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    breakdown_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    shot_count: Mapped[int] = mapped_column(Integer, nullable=False)
    required_shot_count: Mapped[int] = mapped_column(Integer, nullable=False)
    accepted_shot_count: Mapped[int] = mapped_column(Integer, nullable=False)
    composed_asset_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    composition_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    composed_duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    composed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
