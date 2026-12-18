"""Artifact version payloads. Version and parent are assigned by the service."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ArtifactType = Literal[
    "topic_brief",
    "research_report",
    "script",
    "storyboard",
    "voiceover_script",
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
    version: int
    artifact_type: ArtifactType
    artifact_key: str
    title: str
    content_format: ContentFormat | None
    body: str | None
    status: Literal["draft", "submitted", "accepted", "rejected"]
