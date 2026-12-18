"""Workflow instance request and response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.workflow_definition import WorkflowDefinitionStatus, WorkflowStepResponse

WorkflowInstanceStatus = Literal["draft", "running", "succeeded", "failed", "cancelled"]
StepRunStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]
StepRunTrigger = Literal["manual", "retry", "automated"]


class WorkflowInstanceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_definition_id: UUID


class WorkflowStepRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workflow_step_id: UUID
    attempt_number: int
    status: StepRunStatus
    trigger: StepRunTrigger
    started_at: datetime | None
    finished_at: datetime | None


class WorkflowInstanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    project_id: UUID
    content_idea_id: UUID
    workflow_definition_id: UUID
    status: WorkflowInstanceStatus
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class WorkflowInstanceDetailResponse(WorkflowInstanceResponse):
    definition_slug: str
    definition_version: int
    definition_status: WorkflowDefinitionStatus
    steps: list[WorkflowStepResponse]
    latest_step_runs: list[WorkflowStepRunSummary]


class WorkflowInstanceListResponse(BaseModel):
    items: list[WorkflowInstanceResponse]
    total: int
    page: int
    page_size: int
