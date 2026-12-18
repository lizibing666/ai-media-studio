"""One attempt of one step inside a workflow instance."""

from datetime import datetime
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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.content_checks import PROMPT_KEY_CHECK, STEP_RUN_TIME_CHECK


class WorkflowStepRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflow_step_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workflow_instance_id", "workflow_definition_id", "workspace_id"],
            [
                "workflow_instances.id",
                "workflow_instances.workflow_definition_id",
                "workflow_instances.workspace_id",
            ],
            name="fk_workflow_step_runs_instance_definition_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["workflow_step_id", "workflow_definition_id", "workspace_id"],
            [
                "workflow_steps.id",
                "workflow_steps.workflow_definition_id",
                "workflow_steps.workspace_id",
            ],
            name="fk_workflow_step_runs_step_definition_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint(
            "workspace_id",
            "workflow_instance_id",
            "workflow_step_id",
            "attempt_number",
            name="uq_workflow_step_runs_attempt",
        ),
        UniqueConstraint(
            "workspace_id",
            "workflow_instance_id",
            "workflow_step_id",
            "idempotency_key",
            name="uq_workflow_step_runs_idempotency",
        ),
        UniqueConstraint("id", "workspace_id", name="uq_workflow_step_runs_id_workspace"),
        UniqueConstraint(
            "id",
            "workflow_instance_id",
            "workspace_id",
            name="uq_workflow_step_runs_id_instance_workspace",
        ),
        CheckConstraint("attempt_number >= 1", name="ck_workflow_step_runs_attempt"),
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_workflow_step_runs_status",
        ),
        CheckConstraint(
            "trigger IN ('manual', 'retry', 'automated')",
            name="ck_workflow_step_runs_trigger",
        ),
        CheckConstraint("idempotency_key <> ''", name="ck_workflow_step_runs_idempotency_key"),
        CheckConstraint(
            "prompt_sha256 IS NULL OR prompt_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_workflow_step_runs_prompt_sha256",
        ),
        CheckConstraint(PROMPT_KEY_CHECK, name="ck_workflow_step_runs_prompt_key"),
        CheckConstraint(STEP_RUN_TIME_CHECK, name="ck_workflow_step_runs_times"),
        Index(
            "uq_workflow_step_runs_one_active",
            "workspace_id",
            "workflow_instance_id",
            "workflow_step_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running')"),
        ),
        Index(
            "ix_workflow_step_runs_instance_created",
            "workspace_id",
            "workflow_instance_id",
            desc("created_at"),
        ),
        Index(
            "ix_workflow_step_runs_workspace_status_started",
            "workspace_id",
            "status",
            desc("started_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_instance_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_definition_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_step_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    trigger: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    external_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
