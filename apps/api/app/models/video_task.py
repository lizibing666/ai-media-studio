"""Video task belonging to one project and the same workspace."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.asset import Asset
    from app.models.project import Project
    from app.models.task_execution import TaskExecution


class VideoTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "video_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_video_tasks_project_workspace",
            match="SIMPLE",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_video_tasks_id_workspace"),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_video_tasks_id_project_workspace",
        ),
        CheckConstraint(
            "status IN ('draft', 'queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_video_tasks_status",
        ),
        CheckConstraint(
            "assignee_role IN ('media', 'research', 'planner', 'writer', 'reviewer')",
            name="ck_video_tasks_assignee_role",
        ),
        Index("ix_video_tasks_workspace_status", "workspace_id", "status"),
        Index("ix_video_tasks_project_created_at", "project_id", desc("created_at")),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    assignee_role: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="media",
        server_default=text("'media'"),
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    project: Mapped[Project] = relationship(back_populates="video_tasks")
    executions: Mapped[list[TaskExecution]] = relationship(back_populates="video_task")
    assets: Mapped[list[Asset]] = relationship(
        back_populates="video_task",
        overlaps="assets,project,task_execution",
    )
