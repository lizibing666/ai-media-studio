"""Content idea request and response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ContentIdeaStatus = Literal["draft", "active", "archived"]
CreatableContentIdeaStatus = Literal["draft", "active"]


class ContentIdeaCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    brief: str | None = Field(default=None, max_length=4000)
    status: CreatableContentIdeaStatus = "draft"


class ContentIdeaUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    brief: str | None = Field(default=None, max_length=4000)

    @field_validator("title")
    @classmethod
    def reject_null_title(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("null is not allowed")
        return value

    def changes(self) -> dict[str, object]:
        return self.model_dump(exclude_unset=True)


class ContentIdeaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    project_id: UUID
    title: str
    brief: str | None
    status: ContentIdeaStatus
    created_at: datetime
    updated_at: datetime


class ContentIdeaListResponse(BaseModel):
    items: list[ContentIdeaResponse]
    total: int
    page: int
    page_size: int
