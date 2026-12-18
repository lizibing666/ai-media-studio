"""Stable topic inside one project. Not a workflow run or a script version."""

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Text, UniqueConstraint, desc
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class ContentIdea(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "content_ideas"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_content_ideas_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_content_ideas_id_workspace"),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_content_ideas_id_project_workspace",
        ),
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="ck_content_ideas_status",
        ),
        Index(
            "ix_content_ideas_workspace_project_status_created",
            "workspace_id",
            "project_id",
            "status",
            desc("created_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    brief: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
