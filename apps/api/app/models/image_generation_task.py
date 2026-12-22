"""One paid image generation attempt for a shot."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class ImageGenerationTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "image_generation_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_image_generation_tasks_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_image_generation_tasks_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["shot_id", "project_id", "workspace_id"],
            ["script_shots.id", "script_shots.project_id", "script_shots.workspace_id"],
            name="fk_image_generation_tasks_shot_project_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_image_generation_tasks_asset_project_workspace",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_image_generation_tasks_id_project_workspace",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_image_generation_tasks_status",
        ),
        CheckConstraint("image_count = 1", name="ck_image_generation_tasks_count"),
        CheckConstraint("prompt <> ''", name="ck_image_generation_tasks_prompt"),
        CheckConstraint(
            "retry_count >= 0 AND retry_count <= 3",
            name="ck_image_generation_tasks_retry",
        ),
        CheckConstraint(
            "provider_call_count >= 0",
            name="ck_image_generation_tasks_calls",
        ),
        CheckConstraint(
            "download_attempt_count >= 0",
            name="ck_image_generation_tasks_downloads",
        ),
        Index(
            "uq_image_generation_tasks_active_shot",
            "shot_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index(
            "uq_image_generation_tasks_idempotency",
            "workspace_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "ix_image_generation_tasks_workspace_shot_created",
            "workspace_id",
            "shot_id",
            "created_at",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    shot_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    idempotency_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_result_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    asset_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    provider_call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    download_attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
