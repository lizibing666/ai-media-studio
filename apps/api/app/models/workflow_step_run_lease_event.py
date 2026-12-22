"""Append-only lease audit event for one workflow step run."""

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
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import UUIDPrimaryKeyMixin


class WorkflowStepRunLeaseEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "workflow_step_run_lease_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_workflow_step_run_lease_events_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        ForeignKeyConstraint(
            ["workflow_step_run_id", "workspace_id"],
            ["workflow_step_runs.id", "workflow_step_runs.workspace_id"],
            name="fk_workflow_step_run_lease_events_run_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        UniqueConstraint(
            "workflow_step_run_id",
            "lease_generation",
            "event",
            name="uq_workflow_step_run_lease_events_once",
        ),
        CheckConstraint(
            "lease_generation >= 1",
            name="ck_workflow_step_run_lease_events_generation",
        ),
        CheckConstraint(
            "event IN ('issued', 'expired', 'deadline_exceeded', 'released')",
            name="ck_workflow_step_run_lease_events_event",
        ),
        CheckConstraint(
            "actor IN ('manual', 'agent', 'system', 'reaper')",
            name="ck_workflow_step_run_lease_events_actor",
        ),
        CheckConstraint(
            """
            (event = 'issued' AND actor IN ('manual', 'agent', 'system'))
            OR (event IN ('expired', 'deadline_exceeded') AND actor = 'reaper')
            OR (event = 'released' AND actor IN ('manual', 'agent', 'system', 'reaper'))
            """,
            name="ck_workflow_step_run_lease_events_pair",
        ),
        CheckConstraint(
            "jsonb_typeof(detail) = 'object' AND octet_length(detail::text) <= 2048",
            name="ck_workflow_step_run_lease_events_detail",
        ),
        Index(
            "ix_workflow_step_run_lease_events_run_time",
            "workspace_id",
            "workflow_step_run_id",
            "occurred_at",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    workflow_step_run_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    lease_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    event: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("clock_timestamp()"),
    )
    detail: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
