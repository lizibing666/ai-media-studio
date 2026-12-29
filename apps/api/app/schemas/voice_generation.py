"""Voice generation status and task payloads. Keys never leave the server."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VoiceStatusResponse(BaseModel):
    configured: bool
    provider: str
    model: str
    speaker: str


class VoiceGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, max_length=80)
    confirm_regenerate: bool = False


class VoiceRetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_unknown_result: bool = False


class VoiceGenerationTaskResponse(BaseModel):
    id: UUID
    shot_id: UUID
    project_id: UUID
    content_idea_id: UUID
    production_job_id: UUID | None
    status: str
    narration: str
    speaker: str
    provider: str
    model: str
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


class ProductionVoiceShotResponse(BaseModel):
    shot_id: UUID
    sequence_no: int
    shot_key: str
    narration: str
    status: str
    asset_id: UUID | None
    task_id: UUID | None
    error_code: str | None
    error_message: str | None
    can_retry: bool
    retry_requires_confirmation: bool


class ProductionVoiceoverResponse(BaseModel):
    job_id: UUID
    configured: bool
    shot_count: int
    ready_count: int
    shots: list[ProductionVoiceShotResponse]
