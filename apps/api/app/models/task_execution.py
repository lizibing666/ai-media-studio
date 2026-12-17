"""One attempt of a video task."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CHAR,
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.asset import Asset
    from app.models.video_task import VideoTask

EXECUTION_TIME_CHECK = """
(duration_ms IS NULL OR duration_ms >= 0)
AND (
    started_at IS NULL
    OR finished_at IS NULL
    OR finished_at >= started_at
)
AND (
    (
        status = 'pending'
        AND started_at IS NULL
        AND finished_at IS NULL
        AND duration_ms IS NULL
    )
    OR (
        status = 'running'
        AND started_at IS NOT NULL
        AND finished_at IS NULL
        AND duration_ms IS NULL
    )
    OR (
        status IN ('succeeded', 'failed')
        AND started_at IS NOT NULL
        AND finished_at IS NOT NULL
        AND duration_ms IS NOT NULL
    )
    OR (
        status = 'cancelled'
        AND finished_at IS NOT NULL
        AND (
            (started_at IS NULL AND duration_ms IS NULL)
            OR (started_at IS NOT NULL AND duration_ms IS NOT NULL)
        )
    )
)
"""


class TaskExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "task_executions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["video_task_id", "workspace_id"],
            ["video_tasks.id", "video_tasks.workspace_id"],
            name="fk_task_executions_video_task_workspace",
            match="SIMPLE",
        ),
        UniqueConstraint(
            "video_task_id",
            "attempt_number",
            name="uq_task_executions_video_task_attempt",
        ),
        UniqueConstraint(
            "id",
            "video_task_id",
            "workspace_id",
            name="uq_task_executions_id_video_task_workspace",
        ),
        CheckConstraint("attempt_number > 0", name="ck_task_executions_attempt_number"),
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_task_executions_status",
        ),
        CheckConstraint(
            "trigger IN ('manual', 'n8n', 'retry')",
            name="ck_task_executions_trigger",
        ),
        CheckConstraint(EXECUTION_TIME_CHECK, name="ck_task_executions_times"),
        Index(
            "uq_task_executions_one_active",
            "workspace_id",
            "video_task_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running')"),
        ),
        Index(
            "ix_task_executions_workspace_status_started",
            "workspace_id",
            "status",
            desc("started_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    video_task_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    trigger: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    external_ref: Mapped[str | None] = mapped_column(Text, nullable=True)

    video_task: Mapped[VideoTask] = relationship(back_populates="executions")
    assets: Mapped[list[Asset]] = relationship(
        back_populates="task_execution",
        overlaps="assets,project,video_task",
    )
