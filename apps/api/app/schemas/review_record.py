"""Human review payloads. The server assigns the reviewer identity."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ReviewDecision = Literal["approve", "request_changes"]
ReviewerRole = Literal["media", "research", "planner", "writer", "reviewer"]


class ReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    comment: str | None = Field(default=None, max_length=4000)
    apply: bool
    reviewer_role: ReviewerRole

    @model_validator(mode="after")
    def request_changes_needs_comment(self) -> "ReviewCreate":
        if self.comment is not None and not self.comment.strip():
            self.comment = None
        if self.decision == "request_changes" and not self.comment:
            raise ValueError("request_changes requires a comment")
        return self


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    artifact_version_id: UUID
    decision: ReviewDecision
    comment: str | None
    reviewer_kind: Literal["human", "ai", "system"]
    reviewer_role: ReviewerRole
    reviewer_ref: str | None
    created_at: datetime


class ReviewListResponse(BaseModel):
    items: list[ReviewResponse]
