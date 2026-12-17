"""Video task request and response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

VideoTaskStatus = Literal["draft", "queued", "running", "succeeded", "failed", "cancelled"]
AssigneeRole = Literal["media", "research", "planner", "writer", "reviewer"]
TASK_STATUSES = frozenset({"draft", "queued", "running", "succeeded", "failed", "cancelled"})


class VideoTaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    assignee_role: AssigneeRole = "media"
    status: str = "draft"


class VideoTaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    assignee_role: AssigneeRole | None = None

    @field_validator("title", "assignee_role")
    @classmethod
    def reject_null(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("null is not allowed")
        return value

    def changes(self) -> dict[str, object]:
        return self.model_dump(exclude_unset=True)


class VideoTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    project_id: UUID
    title: str
    assignee_role: str
    status: VideoTaskStatus
    status_changed_at: datetime
    created_at: datetime
    updated_at: datetime


class VideoTaskListResponse(BaseModel):
    items: list[VideoTaskResponse]
    total: int
    page: int
    page_size: int
