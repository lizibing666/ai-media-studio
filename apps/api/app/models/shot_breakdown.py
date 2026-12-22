"""Shot breakdown produced from one accepted script."""

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class ShotBreakdown(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "shot_breakdowns"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_shot_breakdowns_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_shot_breakdowns_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["script_artifact_id", "project_id", "workspace_id"],
            ["artifact_versions.id", "artifact_versions.project_id", "artifact_versions.workspace_id"],
            name="fk_shot_breakdowns_script_project_workspace",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "workspace_id",
            "script_artifact_id",
            name="uq_shot_breakdowns_script",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_shot_breakdowns_id_project_workspace",
        ),
        CheckConstraint(
            "status IN ('ready')",
            name="ck_shot_breakdowns_status",
        ),
        CheckConstraint("shot_count >= 0", name="ck_shot_breakdowns_shot_count"),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    script_artifact_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    shot_count: Mapped[int] = mapped_column(Integer, nullable=False)
