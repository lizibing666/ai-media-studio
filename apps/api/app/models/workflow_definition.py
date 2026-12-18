"""One version of a workflow template inside a workspace."""

from uuid import UUID

from sqlalchemy import (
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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class WorkflowDefinition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflow_definitions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_workflow_definitions_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint(
            "workspace_id",
            "slug",
            "version",
            name="uq_workflow_definitions_workspace_slug_version",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_workflow_definitions_id_workspace"),
        CheckConstraint("version >= 1", name="ck_workflow_definitions_version"),
        CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_workflow_definitions_status",
        ),
        CheckConstraint(
            "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'",
            name="ck_workflow_definitions_slug",
        ),
        Index(
            "uq_workflow_definitions_one_published",
            "workspace_id",
            "slug",
            unique=True,
            postgresql_where=text("status = 'published'"),
        ),
        Index(
            "ix_workflow_definitions_workspace_slug_version",
            "workspace_id",
            "slug",
            desc("version"),
        ),
        Index(
            "ix_workflow_definitions_workspace_status",
            "workspace_id",
            "status",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
