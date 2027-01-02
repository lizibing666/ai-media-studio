"""Operations tables: trends, metrics, publish packages, auto pipeline runs."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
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


class TrendCandidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "trend_candidates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name="fk_trend_candidates_workspace", ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "workspace_id", "source", "title", name="uq_trend_candidates_source_title"
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_trend_candidates_status",
        ),
        Index(
            "ix_trend_candidates_workspace_status_score",
            "workspace_id", "status", desc("score"), desc("created_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    heat: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    matched_keywords: Mapped[str] = mapped_column(Text, nullable=False, default="")
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PlatformMetric(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "platform_metrics"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name="fk_platform_metrics_workspace", ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "workspace_id", "platform", "metric_date", "content_title",
            name="uq_platform_metrics_day_title",
        ),
        CheckConstraint(
            "platform IN ('douyin', 'xiaohongshu')",
            name="ck_platform_metrics_platform",
        ),
        CheckConstraint(
            "source IN ('manual', 'import', 'adapter')",
            name="ck_platform_metrics_source",
        ),
        Index(
            "ix_platform_metrics_workspace_platform_date",
            "workspace_id", "platform", desc("metric_date"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    platform: Mapped[str] = mapped_column(Text, nullable=False)
    metric_date: Mapped[date] = mapped_column(Date, nullable=False)
    content_title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    views: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    followers_gained: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="manual")


class PublishPackage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "publish_packages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name="fk_publish_packages_workspace", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["video_production_job_id", "project_id", "workspace_id"],
            [
                "video_production_jobs.id",
                "video_production_jobs.project_id",
                "video_production_jobs.workspace_id",
            ],
            name="fk_publish_packages_job",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "platform IN ('douyin', 'xiaohongshu', 'both')",
            name="ck_publish_packages_platform",
        ),
        Index(
            "ix_publish_packages_workspace_created",
            "workspace_id", desc("created_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    video_production_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False
    )
    platform: Mapped[str] = mapped_column(Text, nullable=False, default="both")
    title: Mapped[str] = mapped_column(Text, nullable=False)
    caption: Mapped[str] = mapped_column(Text, nullable=False, default="")
    topics: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ai_declaration: Mapped[str] = mapped_column(Text, nullable=False, default="")
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AutoPipelineRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One fully automatic production run triggered by topic approval."""

    __tablename__ = "auto_pipeline_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name="fk_auto_pipeline_runs_workspace", ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_auto_pipeline_runs_status",
        ),
        CheckConstraint(
            "stage IN ('queued', 'script', 'image', 'voice', 'compose', 'package', 'done', 'failed')",
            name="ck_auto_pipeline_runs_stage",
        ),
        CheckConstraint(
            "progress >= 0 AND progress <= 100",
            name="ck_auto_pipeline_runs_progress",
        ),
        Index(
            "ix_auto_pipeline_runs_workspace_status_created",
            "workspace_id", "status", desc("created_at"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="queued")
    stage: Mapped[str] = mapped_column(Text, nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_production_job_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True
    )
    ai_input_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ai_output_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tts_chars: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    cost_ai_cny: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    cost_image_cny: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    cost_tts_cny: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    cost_total_cny: Mapped[float] = mapped_column(Float, nullable=False, default=0)
