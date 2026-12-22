"""Shot breakdown request and response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ShotBreakdownRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    regenerate: bool = False
    confirm_replace: bool = False


class ShotCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    narration: str = Field(min_length=1, max_length=2000)
    visual_description: str = Field(min_length=1, max_length=2000)
    scene_description: str = Field(min_length=1, max_length=2000)
    duration_seconds: int = Field(ge=1, le=120)
    shot_type: str | None = Field(default=None, max_length=40)
    image_prompt: str = Field(min_length=1, max_length=2000)
    material_name: str | None = Field(default=None, max_length=200)


class ShotUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    narration: str | None = Field(default=None, min_length=1, max_length=2000)
    visual_description: str | None = Field(default=None, min_length=1, max_length=2000)
    scene_description: str | None = Field(default=None, min_length=1, max_length=2000)
    duration_seconds: int | None = Field(default=None, ge=1, le=120)
    shot_type: str | None = Field(default=None, max_length=40)
    image_prompt: str | None = Field(default=None, min_length=1, max_length=2000)
    material_name: str | None = Field(default=None, min_length=1, max_length=200)


class ShotReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shot_ids: list[UUID] = Field(min_length=1)


class ShotAssetLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID


class AiShotDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence_no: int = Field(ge=1, le=24)
    narration: str = Field(min_length=1, max_length=2000)
    visual_description: str = Field(min_length=1, max_length=2000)
    scene_description: str = Field(min_length=1, max_length=2000)
    duration_seconds: int = Field(ge=1, le=120)
    shot_type: str | None = Field(default=None, max_length=40)
    material_name: str = Field(min_length=1, max_length=200)
    image_prompt: str = Field(min_length=1, max_length=2000)

    @field_validator(
        "narration",
        "visual_description",
        "scene_description",
        "material_name",
        "image_prompt",
        "shot_type",
    )
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text or None


class AiShotBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shots: list[AiShotDraft] = Field(min_length=1, max_length=24)


class LinkedAssetSummary(BaseModel):
    id: UUID
    logical_name: str
    preview_available: bool
    review_status: str | None
    shot_key: str | None


class ShotRequirementResponse(BaseModel):
    id: UUID
    name: str
    visual_description: str
    image_prompt: str
    material_type: Literal["image"]
    required: bool
    status: Literal["missing", "linked", "submitted", "accepted", "rejected"]
    linked_assets: list[LinkedAssetSummary]


class ShotResponse(BaseModel):
    id: UUID
    breakdown_id: UUID
    project_id: UUID
    content_idea_id: UUID
    sequence_no: int
    shot_key: str
    narration: str
    visual_description: str
    scene_description: str
    duration_seconds: int
    shot_type: str | None
    image_prompt: str
    origin: Literal["ai", "manual"]
    human_edited: bool
    requirement: ShotRequirementResponse
    created_at: datetime
    updated_at: datetime


class ShotBreakdownResponse(BaseModel):
    id: UUID
    project_id: UUID
    content_idea_id: UUID
    script_artifact_id: UUID
    status: Literal["ready"]
    shot_count: int
    protected: bool
    shots: list[ShotResponse]
    created_at: datetime
    updated_at: datetime


class AssetShotLinkResponse(BaseModel):
    shot_id: UUID
    breakdown_id: UUID
    script_artifact_id: UUID
    shot_key: str
    sequence_no: int
    project_id: UUID
    content_idea_id: UUID
