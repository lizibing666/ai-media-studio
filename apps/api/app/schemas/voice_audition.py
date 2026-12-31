"""Audition payloads. Secrets never leave the server."""

from pydantic import BaseModel, ConfigDict, Field


class VoiceAuditionOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=80)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


class VoiceAuditionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_kind: str | None = Field(default="knowledge", max_length=32)
    overrides: dict[str, VoiceAuditionOverride] | None = None


class VoiceAuditionScoreItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pronunciation: int | None = Field(default=None, ge=1, le=5)
    naturalness: int | None = Field(default=None, ge=1, le=5)
    rhythm: int | None = Field(default=None, ge=1, le=5)
    emotion: int | None = Field(default=None, ge=1, le=5)
    stability: int | None = Field(default=None, ge=1, le=5)


class VoiceAuditionScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scores: dict[str, VoiceAuditionScoreItem]
