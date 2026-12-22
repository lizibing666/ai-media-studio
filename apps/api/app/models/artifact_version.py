"""One immutable snapshot of a logical artifact. Immutability is a 6D-3B service rule."""

from uuid import UUID

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    desc,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.content_checks import ARTIFACT_KEY_CHECK


class ArtifactVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "artifact_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_artifact_versions_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_artifact_versions_idea_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["workflow_instance_id", "content_idea_id", "project_id", "workspace_id"],
            [
                "workflow_instances.id",
                "workflow_instances.content_idea_id",
                "workflow_instances.project_id",
                "workflow_instances.workspace_id",
            ],
            name="fk_artifact_versions_instance_idea_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["producing_step_run_id", "workflow_instance_id", "workspace_id"],
            [
                "workflow_step_runs.id",
                "workflow_step_runs.workflow_instance_id",
                "workflow_step_runs.workspace_id",
            ],
            name="fk_artifact_versions_step_run_instance_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_artifact_versions_asset_project_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            [
                "parent_version_id",
                "content_idea_id",
                "artifact_type",
                "artifact_key",
                "workspace_id",
            ],
            [
                "artifact_versions.id",
                "artifact_versions.content_idea_id",
                "artifact_versions.artifact_type",
                "artifact_versions.artifact_key",
                "artifact_versions.workspace_id",
            ],
            name="fk_artifact_versions_parent_logical_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint(
            "workspace_id",
            "content_idea_id",
            "artifact_type",
            "artifact_key",
            "version",
            name="uq_artifact_versions_logical",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_artifact_versions_id_workspace"),
        UniqueConstraint(
            "id",
            "content_idea_id",
            "artifact_type",
            "artifact_key",
            "workspace_id",
            name="uq_artifact_versions_id_logical_workspace",
        ),
        UniqueConstraint(
            "id",
            "project_id",
            "workspace_id",
            name="uq_artifact_versions_id_project_workspace",
        ),
        CheckConstraint(
            "producing_step_run_id IS NULL OR workflow_instance_id IS NOT NULL",
            name="ck_artifact_versions_source",
        ),
        CheckConstraint(
            "(body IS NOT NULL AND content_format IS NOT NULL) OR asset_id IS NOT NULL",
            name="ck_artifact_versions_payload",
        ),
        CheckConstraint(
            "content_format IS NULL OR content_format IN ('markdown', 'plain_text', 'json')",
            name="ck_artifact_versions_format",
        ),
        CheckConstraint(
            "artifact_type IN ("
            "'topic_brief', 'research_report', 'script', 'storyboard', "
            "'voiceover_script', 'shot_image'"
            ")",
            name="ck_artifact_versions_type",
        ),
        CheckConstraint(ARTIFACT_KEY_CHECK, name="ck_artifact_versions_key"),
        CheckConstraint("version >= 1", name="ck_artifact_versions_version"),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'accepted', 'rejected')",
            name="ck_artifact_versions_status",
        ),
        CheckConstraint(
            "content_sha256 IS NULL OR content_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_artifact_versions_sha256",
        ),
        CheckConstraint(
            "parent_version_id IS NULL OR parent_version_id <> id",
            name="ck_artifact_versions_parent_not_self",
        ),
        Index(
            "ix_artifact_versions_logical_version",
            "workspace_id",
            "content_idea_id",
            "artifact_type",
            "artifact_key",
            desc("version"),
        ),
        Index(
            "ix_artifact_versions_workspace_status_updated",
            "workspace_id",
            "status",
            desc("updated_at"),
        ),
        Index(
            "ix_artifact_versions_workspace_project_created",
            "workspace_id",
            "project_id",
            desc("created_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_instance_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    producing_step_run_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    artifact_type: Mapped[str] = mapped_column(Text, nullable=False)
    artifact_key: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content_format: Mapped[str | None] = mapped_column(Text, nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    asset_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    parent_version_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
