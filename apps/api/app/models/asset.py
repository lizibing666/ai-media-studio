"""Asset metadata. File bytes stay under storage/."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CHAR,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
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
    from app.models.project import Project
    from app.models.task_execution import TaskExecution
    from app.models.video_task import VideoTask

STORAGE_PATH_CHECK = """
storage_path <> ''
AND storage_path !~ '^/'
AND strpos(storage_path, chr(92)) = 0
AND storage_path !~ '(^|/)\\.\\.(/|$)'
"""


class Asset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "assets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_assets_project_workspace",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_assets_idea_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["video_task_id", "project_id", "workspace_id"],
            ["video_tasks.id", "video_tasks.project_id", "video_tasks.workspace_id"],
            name="fk_assets_video_task_project_workspace",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["task_execution_id", "video_task_id", "workspace_id"],
            [
                "task_executions.id",
                "task_executions.video_task_id",
                "task_executions.workspace_id",
            ],
            name="fk_assets_execution_task_workspace",
            match="SIMPLE",
        ),
        UniqueConstraint(
            "workspace_id",
            "storage_path",
            name="uq_assets_workspace_storage_path",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_assets_id_project_workspace",
        ),
        CheckConstraint(
            "task_execution_id IS NULL OR video_task_id IS NOT NULL",
            name="ck_assets_execution_requires_task",
        ),
        CheckConstraint(STORAGE_PATH_CHECK, name="ck_assets_storage_path"),
        CheckConstraint(
            "kind IN ('project_file', 'audio', 'video', 'cover', 'material')",
            name="ck_assets_kind",
        ),
        CheckConstraint(
            "origin IN ('upload', 'ffmpeg', 'manual', 'import', 'generate')",
            name="ck_assets_origin",
        ),
        CheckConstraint("version >= 1", name="ck_assets_version"),
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="ck_assets_status",
        ),
        CheckConstraint("byte_size >= 0", name="ck_assets_byte_size"),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_assets_duration_ms",
        ),
        CheckConstraint(
            "shot_key IS NULL OR shot_key ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$'",
            name="ck_assets_shot_key",
        ),
        CheckConstraint(
            "mime_type IS NULL OR mime_type IN "
            "('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'audio/mpeg', 'audio/wav', "
            "'application/x-subrip', 'video/mp4')",
            name="ck_assets_mime_type",
        ),
        Index(
            "uq_assets_task_logical_version",
            "video_task_id",
            "kind",
            "logical_name",
            "version",
            unique=True,
            postgresql_where=text("video_task_id IS NOT NULL"),
        ),
        Index(
            "uq_assets_project_logical_version",
            "project_id",
            "kind",
            "logical_name",
            "version",
            unique=True,
            postgresql_where=text("video_task_id IS NULL"),
        ),
        Index(
            "ix_assets_workspace_project_created_at",
            "workspace_id",
            "project_id",
            desc("created_at"),
        ),
        Index(
            "ix_assets_workspace_project_idea",
            "workspace_id",
            "project_id",
            "content_idea_id",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    video_task_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    task_execution_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        nullable=True,
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    logical_name: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    format: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="active",
        server_default=text("'active'"),
    )
    checksum_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    content_idea_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    shot_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    mime_type: Mapped[str | None] = mapped_column(Text, nullable=True)

    project: Mapped[Project] = relationship(
        back_populates="assets",
        foreign_keys="[Asset.project_id, Asset.workspace_id]",
        overlaps="assets,video_task,task_execution",
    )
    video_task: Mapped[VideoTask | None] = relationship(
        back_populates="assets",
        foreign_keys="[Asset.video_task_id, Asset.project_id, Asset.workspace_id]",
        overlaps="assets,project,task_execution",
    )
    task_execution: Mapped[TaskExecution | None] = relationship(
        back_populates="assets",
        foreign_keys="[Asset.task_execution_id, Asset.video_task_id, Asset.workspace_id]",
        overlaps="assets,project,video_task",
    )
