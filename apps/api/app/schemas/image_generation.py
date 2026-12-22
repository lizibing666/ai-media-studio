"""Image generation status and task payloads. Keys and provider URLs never leave the server."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ImageStatusResponse(BaseModel):
    configured: bool
    provider: str
    model: str


class ImageGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, max_length=80)
    confirm_regenerate: bool = False


class ImageRetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_unknown_result: bool = False


class ImageGenerationTaskResponse(BaseModel):
    id: UUID
    shot_id: UUID
    project_id: UUID
    content_idea_id: UUID
    status: str
    prompt: str
    provider: str
    model: str
    image_count: int
    asset_id: UUID | None
    error_code: str | None
    error_message: str | None
    retry_count: int
    provider_call_count: int
    can_retry: bool
    retry_requires_confirmation: bool
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime
