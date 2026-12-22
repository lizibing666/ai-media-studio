"""Asset request and response models."""

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ASSET_KINDS = frozenset({"project_file", "audio", "video", "cover", "material"})
ASSET_STATUSES = frozenset({"active", "archived"})
_FORMAT = re.compile(r"[A-Za-z0-9]{1,32}")


def _checksum(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise ValueError("checksum_sha256 must be 64 lowercase hex characters")
    return value


def _duration(value: int | None) -> int | None:
    if value is None:
        return None
    if value < 0:
        raise ValueError("duration_ms must be greater than or equal to 0")
    return value


def _format_token(value: str | None) -> str:
    if value is None or _FORMAT.fullmatch(value) is None:
        raise ValueError("format is invalid")
    return value


def _logical_name(value: str) -> str:
    if (
        any(ord(char) < 32 or ord(char) == 127 for char in value)
        or "/" in value
        or "\\" in value
    ):
        raise ValueError("logical_name is invalid")
    return value


class AssetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    logical_name: str = Field(min_length=1, max_length=200)
    storage_path: str
    byte_size: int = Field(ge=0)
    format: str
    checksum_sha256: str | None = None
    duration_ms: int | None = None
    video_task_id: UUID | None = None

    @field_validator("logical_name")
    @classmethod
    def logical_name_text(cls, value: str) -> str:
        return _logical_name(value)

    @field_validator("format")
    @classmethod
    def format_text(cls, value: str) -> str:
        return _format_token(value)

    @field_validator("checksum_sha256")
    @classmethod
    def checksum_text(cls, value: str | None) -> str | None:
        return _checksum(value)

    @field_validator("duration_ms")
    @classmethod
    def duration_value(cls, value: int | None) -> int | None:
        return _duration(value)


class AssetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: str | None = None
    byte_size: int | None = None
    checksum_sha256: str | None = None
    duration_ms: int | None = None

    @field_validator("format")
    @classmethod
    def format_text(cls, value: str | None) -> str:
        return _format_token(value)

    @field_validator("byte_size")
    @classmethod
    def size_present(cls, value: int | None) -> int:
        if value is None:
            raise ValueError("null is not allowed")
        if value < 0:
            raise ValueError("byte_size must be greater than or equal to 0")
        return value

    @field_validator("checksum_sha256")
    @classmethod
    def checksum_text(cls, value: str | None) -> str | None:
        return _checksum(value)

    @field_validator("duration_ms")
    @classmethod
    def duration_value(cls, value: int | None) -> int | None:
        return _duration(value)

    def changes(self) -> dict[str, object]:
        return self.model_dump(exclude_unset=True)


class AssetTaskLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_task_id: UUID


class AssetIdeaLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_idea_id: UUID
    shot_key: str | None = Field(default=None, max_length=80)

    @field_validator("shot_key")
    @classmethod
    def shot_key_token(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", value) is None:
            raise ValueError("shot_key is invalid")
        return value


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    project_id: UUID
    video_task_id: UUID | None
    task_execution_id: UUID | None
    kind: str
    logical_name: str
    version: int
    storage_path: str
    byte_size: int
    format: str
    origin: str
    status: str
    checksum_sha256: str | None
    duration_ms: int | None
    content_idea_id: UUID | None = None
    shot_key: str | None = None
    mime_type: str | None = None
    preview_available: bool = False
    review_status: str | None = None
    review_artifact_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class AssetListResponse(BaseModel):
    items: list[AssetResponse]
    total: int
    page: int
    page_size: int
