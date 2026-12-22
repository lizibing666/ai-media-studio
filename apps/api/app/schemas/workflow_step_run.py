"""Step-run commands and the execution console read model."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.schemas.artifact_version import ArtifactVersionCreate, ArtifactVersionResponse

StepRunStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]
StepRunTrigger = Literal["manual", "retry", "automated"]
StepPhase = Literal["claim", "start", "finish", "blocked", "done", "waiting", "closed"]


class StepRunClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=200)
    workflow_step_id: UUID | None = None


class StepRunRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=200)


class StepRunRecover(BaseModel):
    """Manual recovery body. Only these two fields are allowed."""

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=200)
    confirm_not_running: StrictBool

    @field_validator("confirm_not_running")
    @classmethod
    def _require_true(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("confirm_not_running must be true")
        return value


class LeaseProofBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generation: int = Field(ge=1)
    token: str = Field(min_length=1, max_length=200)


class StepRunFail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_code: str = Field(min_length=1, max_length=80)
    error_message: str = Field(min_length=1, max_length=4000)
    lease: LeaseProofBody | None = None


class StepRunSucceed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact: ArtifactVersionCreate | None = None
    lease: LeaseProofBody | None = None


class StepRunHeartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generation: int = Field(ge=1)
    token: str = Field(min_length=1, max_length=200)


class LeaseGrantResponse(BaseModel):
    generation: int
    token: str
    expires_at: datetime
    deadline_at: datetime
    heartbeat_interval_seconds: int


class StepRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    workflow_instance_id: UUID
    workflow_definition_id: UUID
    workflow_step_id: UUID
    attempt_number: int
    idempotency_key: str
    status: StepRunStatus
    trigger: StepRunTrigger
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    error_code: str | None
    error_message: str | None
    lease_required: bool = False
    lease_generation: int = 0
    lease_expires_at: datetime | None = None
    heartbeat_at: datetime | None = None
    deadline_at: datetime | None = None
    lease: LeaseGrantResponse | None = None


class AttemptView(BaseModel):
    id: UUID
    attempt_number: int
    status: StepRunStatus
    trigger: StepRunTrigger
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    error_code: str | None
    error_message: str | None
    lease_required: bool = False
    lease_generation: int = 0
    lease_expires_at: datetime | None = None
    heartbeat_at: datetime | None = None
    deadline_at: datetime | None = None
    result: ArtifactVersionResponse | None = None


class StepExecutionView(BaseModel):
    id: UUID
    position: int
    step_key: str
    title: str
    role: str
    phase: StepPhase
    latest_status: StepRunStatus | None
    attempts: list[AttemptView]


class ExecutionResponse(BaseModel):
    instance_id: UUID
    instance_status: Literal["draft", "running", "succeeded", "failed", "cancelled"]
    project_id: UUID
    project_title: str
    content_idea_id: UUID
    idea_title: str
    definition_id: UUID
    definition_title: str
    definition_slug: str
    definition_version: int
    progress_completed: int
    progress_total: int
    current_step_id: UUID | None
    steps: list[StepExecutionView]


class WorkspaceInstanceItem(BaseModel):
    id: UUID
    status: Literal["draft", "running", "succeeded", "failed", "cancelled"]
    project_id: UUID
    project_title: str
    content_idea_id: UUID
    idea_title: str
    definition_id: UUID
    definition_title: str
    definition_slug: str
    definition_version: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime


class WorkspaceInstanceListResponse(BaseModel):
    items: list[WorkspaceInstanceItem]
    total: int
    page: int
    page_size: int
