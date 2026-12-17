"""Task execution request and response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ExecutionStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]
ExecutionTrigger = Literal["manual", "n8n", "retry"]
EXECUTION_STATUSES = frozenset({"pending", "running", "succeeded", "failed", "cancelled"})


def _reject_null(value: str | None) -> str:
    if value is None:
        raise ValueError("null is not allowed")
    return value


class ExecutionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger: ExecutionTrigger
    prompt_key: str | None = None
    prompt_sha256: str | None = None
    external_ref: str | None = Field(default=None, max_length=200)

    @field_validator("prompt_key")
    @classmethod
    def prompt_key_path(cls, value: str | None) -> str:
        value = _reject_null(value)
        parts = value.split("/")
        if (
            value == ""
            or value.startswith("/")
            or "\\" in value
            or any(part == ".." for part in parts)
        ):
            raise ValueError("prompt_key must be a relative path")
        return value

    @field_validator("prompt_sha256")
    @classmethod
    def prompt_sha256_hex(cls, value: str | None) -> str:
        value = _reject_null(value)
        if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            raise ValueError("prompt_sha256 must be 64 lowercase hex characters")
        return value

    @field_validator("external_ref")
    @classmethod
    def external_ref_present(cls, value: str | None) -> str:
        return _reject_null(value)


class ExecutionTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ExecutionStatus
    error_code: str | None = Field(default=None, max_length=80)
    error_message: str | None = Field(default=None, max_length=2000)

    @field_validator("error_code", "error_message")
    @classmethod
    def error_fields_present(cls, value: str | None) -> str:
        return _reject_null(value)


class ExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    video_task_id: UUID
    attempt_number: int
    status: ExecutionStatus
    trigger: ExecutionTrigger
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    error_code: str | None
    error_message: str | None
    prompt_key: str | None
    prompt_sha256: str | None
    external_ref: str | None
    created_at: datetime
    updated_at: datetime


class ExecutionListResponse(BaseModel):
    items: list[ExecutionResponse]
    total: int
    page: int
    page_size: int
