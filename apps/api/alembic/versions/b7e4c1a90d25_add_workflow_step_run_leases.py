"""add workflow step run leases

Revision ID: b7e4c1a90d25
Revises: 9c4e7b2a1d60
Create Date: 2026-12-21 18:10:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b7e4c1a90d25"
down_revision: Union[str, Sequence[str], None] = "9c4e7b2a1d60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEASE_STATE_CHECK = """
(
    status = 'running'
    AND lease_required
    AND lease_generation >= 1
    AND lease_token_hash IS NOT NULL
    AND lease_expires_at IS NOT NULL
    AND heartbeat_at IS NOT NULL
    AND deadline_at IS NOT NULL
    AND lease_expires_at <= deadline_at
)
OR (
    status = 'running'
    AND NOT lease_required
    AND lease_generation = 0
    AND lease_token_hash IS NULL
    AND lease_expires_at IS NULL
    AND heartbeat_at IS NULL
    AND deadline_at IS NULL
)
OR (
    status = 'pending'
    AND lease_generation = 0
    AND lease_token_hash IS NULL
    AND lease_expires_at IS NULL
    AND heartbeat_at IS NULL
    AND deadline_at IS NULL
)
OR (
    status IN ('succeeded', 'failed', 'cancelled')
    AND lease_token_hash IS NULL
    AND lease_expires_at IS NULL
    AND heartbeat_at IS NULL
    AND deadline_at IS NULL
    AND (
        (NOT lease_required AND lease_generation = 0)
        OR (lease_required AND lease_generation = 0 AND status = 'cancelled')
        OR (lease_required AND lease_generation >= 1)
    )
)
"""


def upgrade() -> None:
    op.add_column(
        "workflow_step_runs",
        sa.Column("lease_generation", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column("workflow_step_runs", sa.Column("lease_token_hash", sa.CHAR(length=64), nullable=True))
    op.add_column(
        "workflow_step_runs",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workflow_step_runs",
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workflow_step_runs",
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workflow_step_runs",
        sa.Column("lease_required", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_check_constraint(
        "ck_workflow_step_runs_lease_generation",
        "workflow_step_runs",
        "lease_generation >= 0",
    )
    op.create_check_constraint(
        "ck_workflow_step_runs_lease_token",
        "workflow_step_runs",
        "lease_token_hash IS NULL OR lease_token_hash ~ '^[0-9a-f]{64}$'",
    )
    op.create_check_constraint(
        "ck_workflow_step_runs_lease_state",
        "workflow_step_runs",
        LEASE_STATE_CHECK,
    )
    op.create_index(
        "ix_workflow_step_runs_lease_expiry",
        "workflow_step_runs",
        ["lease_expires_at", "id"],
        unique=False,
        postgresql_where=sa.text("status = 'running' AND lease_required"),
    )
    op.create_index(
        "ix_workflow_step_runs_deadline",
        "workflow_step_runs",
        ["deadline_at", "id"],
        unique=False,
        postgresql_where=sa.text("status = 'running' AND lease_required"),
    )
    op.create_table(
        "workflow_step_run_lease_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("workflow_step_run_id", sa.UUID(), nullable=False),
        sa.Column("lease_generation", sa.Integer(), nullable=False),
        sa.Column("event", sa.Text(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "lease_generation >= 1",
            name="ck_workflow_step_run_lease_events_generation",
        ),
        sa.CheckConstraint(
            "event IN ('issued', 'expired', 'deadline_exceeded', 'released')",
            name="ck_workflow_step_run_lease_events_event",
        ),
        sa.CheckConstraint(
            "actor IN ('manual', 'agent', 'system', 'reaper')",
            name="ck_workflow_step_run_lease_events_actor",
        ),
        sa.CheckConstraint(
            """
            (event = 'issued' AND actor IN ('manual', 'agent', 'system'))
            OR (event IN ('expired', 'deadline_exceeded') AND actor = 'reaper')
            OR (event = 'released' AND actor IN ('manual', 'agent', 'system', 'reaper'))
            """,
            name="ck_workflow_step_run_lease_events_pair",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(detail) = 'object' AND octet_length(detail::text) <= 2048",
            name="ck_workflow_step_run_lease_events_detail",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_workflow_step_run_lease_events_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_step_run_id", "workspace_id"],
            ["workflow_step_runs.id", "workflow_step_runs.workspace_id"],
            name="fk_workflow_step_run_lease_events_run_workspace",
            ondelete="RESTRICT",
            match="SIMPLE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workflow_step_run_id",
            "lease_generation",
            "event",
            name="uq_workflow_step_run_lease_events_once",
        ),
    )
    op.create_index(
        "ix_workflow_step_run_lease_events_run_time",
        "workflow_step_run_lease_events",
        ["workspace_id", "workflow_step_run_id", "occurred_at"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    active = bind.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM workflow_step_runs
                WHERE lease_required
                  AND status IN ('pending', 'running')
            )
            """
        )
    ).scalar()
    if active:
        raise RuntimeError(
            "refusing to downgrade while lease-required attempts are pending or running"
        )
    op.drop_index(
        "ix_workflow_step_run_lease_events_run_time",
        table_name="workflow_step_run_lease_events",
    )
    op.drop_table("workflow_step_run_lease_events")
    op.drop_index(
        "ix_workflow_step_runs_deadline",
        table_name="workflow_step_runs",
        postgresql_where=sa.text("status = 'running' AND lease_required"),
    )
    op.drop_index(
        "ix_workflow_step_runs_lease_expiry",
        table_name="workflow_step_runs",
        postgresql_where=sa.text("status = 'running' AND lease_required"),
    )
    op.drop_constraint("ck_workflow_step_runs_lease_state", "workflow_step_runs", type_="check")
    op.drop_constraint("ck_workflow_step_runs_lease_token", "workflow_step_runs", type_="check")
    op.drop_constraint("ck_workflow_step_runs_lease_generation", "workflow_step_runs", type_="check")
    op.drop_column("workflow_step_runs", "lease_required")
    op.drop_column("workflow_step_runs", "deadline_at")
    op.drop_column("workflow_step_runs", "heartbeat_at")
    op.drop_column("workflow_step_runs", "lease_expires_at")
    op.drop_column("workflow_step_runs", "lease_token_hash")
    op.drop_column("workflow_step_runs", "lease_generation")
