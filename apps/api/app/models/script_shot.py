"""One shot inside a script breakdown."""

from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class ScriptShot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "script_shots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["breakdown_id", "project_id", "workspace_id"],
            ["shot_breakdowns.id", "shot_breakdowns.project_id", "shot_breakdowns.workspace_id"],
            name="fk_script_shots_breakdown_project_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_script_shots_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "breakdown_id",
            "sequence_no",
            name="uq_script_shots_breakdown_sequence",
        ),
        UniqueConstraint(
            "breakdown_id",
            "shot_key",
            name="uq_script_shots_breakdown_key",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_script_shots_id_project_workspace",
        ),
        CheckConstraint("sequence_no >= 1", name="ck_script_shots_sequence"),
        CheckConstraint(
            "shot_key ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$'",
            name="ck_script_shots_key",
        ),
        CheckConstraint(
            "duration_seconds >= 1 AND duration_seconds <= 120",
            name="ck_script_shots_duration",
        ),
        CheckConstraint(
            "origin IN ('ai', 'manual')",
            name="ck_script_shots_origin",
        ),
        CheckConstraint("narration <> ''", name="ck_script_shots_narration"),
        CheckConstraint("visual_description <> ''", name="ck_script_shots_visual"),
        CheckConstraint("scene_description <> ''", name="ck_script_shots_scene"),
        CheckConstraint("image_prompt <> ''", name="ck_script_shots_prompt"),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    breakdown_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    shot_key: Mapped[str] = mapped_column(Text, nullable=False)
    narration: Mapped[str] = mapped_column(Text, nullable=False)
    visual_description: Mapped[str] = mapped_column(Text, nullable=False)
    scene_description: Mapped[str] = mapped_column(Text, nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    shot_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    human_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
