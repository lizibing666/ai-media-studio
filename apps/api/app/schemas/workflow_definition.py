"""Workflow definition request and response models."""

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.prompt_files import PROMPT_KEY_PATTERN

WorkflowDefinitionStatus = Literal["draft", "published", "archived"]
StepRole = Literal["media", "research", "planner", "writer", "reviewer"]
ExecutorKind = Literal["manual", "agent", "system"]
SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
_STEP_KEY_FORBIDDEN = re.compile(r"[/\\]")


class WorkflowDefinitionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(pattern=SLUG_PATTERN, min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)


class WorkflowDefinitionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)

    @field_validator("title")
    @classmethod
    def reject_null_title(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("null is not allowed")
        return value

    def changes(self) -> dict[str, object]:
        return self.model_dump(exclude_unset=True)


class WorkflowStepInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: int = Field(ge=1, le=1000)
    step_key: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    role: StepRole
    executor_kind: ExecutorKind = "manual"
    prompt_key: str | None = Field(default=None, max_length=512)

    @field_validator("step_key")
    @classmethod
    def step_key_has_no_slash(cls, value: str) -> str:
        if _STEP_KEY_FORBIDDEN.search(value):
            raise ValueError("step_key cannot contain a slash")
        return value

    @field_validator("prompt_key")
    @classmethod
    def prompt_key_matches_check(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if PROMPT_KEY_PATTERN.fullmatch(value) is None:
            raise ValueError("prompt_key is not a prompts path")
        return value


class WorkflowStepsReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[WorkflowStepInput]

    @model_validator(mode="after")
    def fields_are_unique(self) -> "WorkflowStepsReplace":
        positions = [step.position for step in self.steps]
        if len(positions) != len(set(positions)):
            raise ValueError("position must be unique")
        keys = [step.step_key for step in self.steps]
        if len(keys) != len(set(keys)):
            raise ValueError("step_key must be unique")
        return self


class EmptyCommand(BaseModel):
    """A command body that accepts no client fields."""

    model_config = ConfigDict(extra="forbid")


class WorkflowStepResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    workflow_definition_id: UUID
    position: int
    step_key: str
    title: str
    role: StepRole
    executor_kind: ExecutorKind
    prompt_key: str | None
    created_at: datetime
    updated_at: datetime


class WorkflowDefinitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    slug: str
    version: int
    title: str
    description: str | None
    status: WorkflowDefinitionStatus
    created_at: datetime
    updated_at: datetime


class WorkflowDefinitionDetailResponse(WorkflowDefinitionResponse):
    steps: list[WorkflowStepResponse]


class WorkflowDefinitionListResponse(BaseModel):
    items: list[WorkflowDefinitionResponse]
    total: int
    page: int
    page_size: int
