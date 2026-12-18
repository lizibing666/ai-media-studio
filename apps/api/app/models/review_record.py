"""One appended review decision for a specific artifact version."""

from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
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
from app.models.content_checks import REVIEW_SOURCE_SHAPE_CHECK


class ReviewRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "review_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["artifact_version_id", "project_id", "workspace_id"],
            [
                "artifact_versions.id",
                "artifact_versions.project_id",
                "artifact_versions.workspace_id",
            ],
            name="fk_review_records_version_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["workflow_instance_id", "project_id", "workspace_id"],
            [
                "workflow_instances.id",
                "workflow_instances.project_id",
                "workflow_instances.workspace_id",
            ],
            name="fk_review_records_instance_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["source_step_run_id", "workflow_instance_id", "workspace_id"],
            [
                "workflow_step_runs.id",
                "workflow_step_runs.workflow_instance_id",
                "workflow_step_runs.workspace_id",
            ],
            name="fk_review_records_step_run_instance_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_review_records_id_workspace"),
        CheckConstraint(
            "decision IN ('approve', 'request_changes')",
            name="ck_review_records_decision",
        ),
        CheckConstraint(
            "reviewer_kind IN ('human', 'ai', 'system')",
            name="ck_review_records_kind",
        ),
        CheckConstraint(
            "reviewer_role IN ('media', 'research', 'planner', 'writer', 'reviewer')",
            name="ck_review_records_role",
        ),
        CheckConstraint(
            "decision <> 'request_changes' OR (comment IS NOT NULL AND comment <> '')",
            name="ck_review_records_comment",
        ),
        CheckConstraint(
            "reviewer_kind <> 'ai' OR source_step_run_id IS NOT NULL",
            name="ck_review_records_ai_source",
        ),
        CheckConstraint(REVIEW_SOURCE_SHAPE_CHECK, name="ck_review_records_source_shape"),
        Index(
            "ix_review_records_version_created",
            "workspace_id",
            "artifact_version_id",
            desc("created_at"),
        ),
        Index(
            "ix_review_records_kind_created",
            "workspace_id",
            "reviewer_kind",
            desc("created_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    artifact_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_instance_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_kind: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_role: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_step_run_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
