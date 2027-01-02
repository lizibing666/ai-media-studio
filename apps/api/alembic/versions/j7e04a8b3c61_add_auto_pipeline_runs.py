"""add auto_pipeline_runs"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "j7e04a8b3c61"
down_revision = "i6d93f7a2b58"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auto_pipeline_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_idea_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="queued"),
        sa.Column("stage", sa.Text(), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("detail", sa.Text(), nullable=False, server_default=""),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("video_production_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ai_input_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("ai_output_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("image_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tts_chars", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cost_ai_cny", sa.Float(), nullable=False, server_default="0"),
        sa.Column("cost_image_cny", sa.Float(), nullable=False, server_default="0"),
        sa.Column("cost_tts_cny", sa.Float(), nullable=False, server_default="0"),
        sa.Column("cost_total_cny", sa.Float(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name="fk_auto_pipeline_runs_workspace", ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_auto_pipeline_runs_status",
        ),
        sa.CheckConstraint(
            "stage IN ('queued', 'script', 'image', 'voice', 'compose', 'package', 'done', 'failed')",
            name="ck_auto_pipeline_runs_stage",
        ),
        sa.CheckConstraint(
            "progress >= 0 AND progress <= 100",
            name="ck_auto_pipeline_runs_progress",
        ),
    )
    op.create_index(
        "ix_auto_pipeline_runs_workspace_status_created",
        "auto_pipeline_runs",
        ["workspace_id", "status", sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_auto_pipeline_runs_workspace_status_created",
        table_name="auto_pipeline_runs",
    )
    op.drop_table("auto_pipeline_runs")
