"""Artifact version payloads. Version and parent are assigned by the service."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ArtifactType = Literal[
    "topic_brief",
    "research_report",
    "script",
    "storyboard",
    "voiceover_script",
    "shot_image",
]
ContentFormat = Literal["markdown", "plain_text", "json"]


class ArtifactVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_type: ArtifactType
    artifact_key: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    content_format: ContentFormat
    body: str = Field(min_length=1, max_length=20000)
    content_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def key_has_no_slash(self) -> "ArtifactVersionCreate":
        if "/" in self.artifact_key or "\\" in self.artifact_key:
            raise ValueError("artifact_key cannot contain a slash")
        return self


class ArtifactVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    content_idea_id: UUID
    producing_step_run_id: UUID | None
    parent_version_id: UUID | None
    version: int
    artifact_type: ArtifactType
    artifact_key: str
    title: str
    content_format: ContentFormat | None
    body: str | None
    asset_id: UUID | None = None
    status: Literal["draft", "submitted", "accepted", "rejected"]
    created_at: datetime
    updated_at: datetime


class ArtifactVersionListResponse(BaseModel):
    items: list[ArtifactVersionResponse]
    total: int
    page: int
    page_size: int


class ReviewQueueItem(BaseModel):
    id: UUID
    project_id: UUID
    project_title: str
    content_idea_id: UUID
    idea_title: str
    version: int
    artifact_type: ArtifactType
    artifact_key: str
    title: str
    asset_id: UUID | None = None
    status: Literal["submitted"]
    created_at: datetime
    updated_at: datetime


class ReviewQueueListResponse(BaseModel):
    items: list[ReviewQueueItem]
    total: int
    page: int
    page_size: int


class StrictEmpty(BaseModel):
    """Reject client-supplied server fields on commands that take no payload."""

    model_config = ConfigDict(extra="forbid")
