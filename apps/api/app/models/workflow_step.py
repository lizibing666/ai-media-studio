"""One ordered step of a workflow definition version."""

from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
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
from app.models.content_checks import PROMPT_KEY_CHECK, STEP_KEY_CHECK


class WorkflowStep(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflow_steps"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workflow_definition_id", "workspace_id"],
            ["workflow_definitions.id", "workflow_definitions.workspace_id"],
            name="fk_workflow_steps_definition_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint(
            "workspace_id",
            "workflow_definition_id",
            "position",
            name="uq_workflow_steps_definition_position",
        ),
        UniqueConstraint(
            "workspace_id",
            "workflow_definition_id",
            "step_key",
            name="uq_workflow_steps_definition_key",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_workflow_steps_id_workspace"),
        UniqueConstraint(
            "id",
            "workflow_definition_id",
            "workspace_id",
            name="uq_workflow_steps_id_definition_workspace",
        ),
        CheckConstraint("position >= 1", name="ck_workflow_steps_position"),
        CheckConstraint(
            "role IN ('media', 'research', 'planner', 'writer', 'reviewer')",
            name="ck_workflow_steps_role",
        ),
        CheckConstraint(
            "executor_kind IN ('manual', 'agent', 'system')",
            name="ck_workflow_steps_executor",
        ),
        CheckConstraint(STEP_KEY_CHECK, name="ck_workflow_steps_step_key"),
        CheckConstraint(PROMPT_KEY_CHECK, name="ck_workflow_steps_prompt_key"),
        Index(
            "ix_workflow_steps_definition_position",
            "workspace_id",
            "workflow_definition_id",
            "position",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_definition_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    step_key: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    executor_kind: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="manual",
        server_default=text("'manual'"),
    )
    prompt_key: Mapped[str | None] = mapped_column(Text, nullable=True)
