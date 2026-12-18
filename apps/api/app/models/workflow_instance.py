"""One workflow run for one content idea and one exact template version."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    desc,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.content_checks import INSTANCE_TIME_CHECK


class WorkflowInstance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflow_instances"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_workflow_instances_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_workflow_instances_idea_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["workflow_definition_id", "workspace_id"],
            ["workflow_definitions.id", "workflow_definitions.workspace_id"],
            name="fk_workflow_instances_definition_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_workflow_instances_id_workspace"),
        UniqueConstraint(
            "id",
            "workflow_definition_id",
            "workspace_id",
            name="uq_workflow_instances_id_definition_workspace",
        ),
        UniqueConstraint(
            "id",
            "content_idea_id",
            "project_id",
            "workspace_id",
            name="uq_workflow_instances_id_idea_project_workspace",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_workflow_instances_id_project_workspace",
        ),
        CheckConstraint(
            "status IN ('draft', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_workflow_instances_status",
        ),
        CheckConstraint(INSTANCE_TIME_CHECK, name="ck_workflow_instances_times"),
        Index(
            "ix_workflow_instances_workspace_project_status_created",
            "workspace_id",
            "project_id",
            "status",
            desc("created_at"),
        ),
        Index(
            "ix_workflow_instances_workspace_idea_status",
            "workspace_id",
            "content_idea_id",
            "status",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_definition_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
