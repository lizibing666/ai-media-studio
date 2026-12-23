"""Video production job request and response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ProductionStatus = Literal["blocked", "ready", "cancelled"]
RequirementStatus = Literal["missing", "linked", "submitted", "accepted", "rejected"]
ReadinessBlocker = Literal[
    "script_not_accepted",
    "shot_breakdown_required",
    "shot_images_incomplete",
    "project_archived",
    "content_idea_archived",
]


class VideoProductionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)


class VideoProductionShotResponse(BaseModel):
    id: UUID
    sequence_no: int
    shot_key: str
    narration: str
    duration_seconds: int
    required: bool
    requirement_status: RequirementStatus
    accepted_asset_id: UUID | None


class VideoProductionReadinessResponse(BaseModel):
    content_idea_id: UUID
    project_id: UUID
    script_artifact_id: UUID | None
    breakdown_id: UUID | None
    can_create: bool
    status: Literal["blocked", "ready"]
    blockers: list[ReadinessBlocker]
    shot_count: int
    required_shot_count: int
    accepted_shot_count: int
    shots: list[VideoProductionShotResponse]


class VideoProductionJobResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    project_id: UUID
    content_idea_id: UUID
    video_task_id: UUID
    script_artifact_id: UUID
    breakdown_id: UUID
    title: str
    status: ProductionStatus
    shot_count: int
    required_shot_count: int
    accepted_shot_count: int
    shots: list[VideoProductionShotResponse]
    created_at: datetime
    updated_at: datetime


class VideoProductionJobListResponse(BaseModel):
    items: list[VideoProductionJobResponse]
    total: int
    page: int
    page_size: int
