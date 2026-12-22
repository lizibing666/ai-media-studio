"""One material requirement belonging to a shot."""

from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKeyConstraint, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.common import TimestampMixin, UUIDPrimaryKeyMixin


class ShotMaterialRequirement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "shot_material_requirements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shot_id", "project_id", "workspace_id"],
            ["script_shots.id", "script_shots.project_id", "script_shots.workspace_id"],
            name="fk_shot_requirements_shot_project_workspace",
            ondelete="CASCADE",
        ),
        UniqueConstraint("shot_id", name="uq_shot_requirements_shot"),
        CheckConstraint("name <> ''", name="ck_shot_requirements_name"),
        CheckConstraint(
            "material_type IN ('image')",
            name="ck_shot_requirements_type",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    shot_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    visual_description: Mapped[str] = mapped_column(Text, nullable=False)
    image_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    material_type: Mapped[str] = mapped_column(Text, nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
