"""Link between a shot and an existing project asset."""

from uuid import UUID

from sqlalchemy import ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class ShotAssetLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "shot_asset_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shot_id", "project_id", "workspace_id"],
            ["script_shots.id", "script_shots.project_id", "script_shots.workspace_id"],
            name="fk_shot_asset_links_shot_project_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["asset_id", "project_id", "workspace_id"],
            ["assets.id", "assets.project_id", "assets.workspace_id"],
            name="fk_shot_asset_links_asset_project_workspace",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["content_idea_id", "project_id", "workspace_id"],
            ["content_ideas.id", "content_ideas.project_id", "content_ideas.workspace_id"],
            name="fk_shot_asset_links_idea_project_workspace",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("shot_id", "asset_id", name="uq_shot_asset_links_pair"),
        UniqueConstraint("asset_id", name="uq_shot_asset_links_asset"),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    content_idea_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    shot_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
