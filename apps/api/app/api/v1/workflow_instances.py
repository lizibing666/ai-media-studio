"""Workflow instance routes.

The workspace instance list is served here. Step claim and result routes live
in the step-run router.
"""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.db.session import get_db
from app.models import Workspace
from app.schemas.workflow_definition import WorkflowStepResponse
from app.schemas.workflow_instance import (
    WorkflowInstanceCreate,
    WorkflowInstanceDetailResponse,
    WorkflowInstanceListResponse,
    WorkflowInstanceResponse,
    WorkflowStepRunSummary,
)
from app.schemas.workflow_step_run import (
    WorkspaceInstanceItem,
    WorkspaceInstanceListResponse,
)
from app.services.workflow_definitions import WorkflowDefinitionEmptyError
from app.services.workflow_instances import (
    WorkflowDefinitionNotPublishedError,
    WorkflowInstanceDetail,
    WorkflowInstanceLockTimeoutError,
    WorkflowInstanceStatusInvalidError,
    create_workflow_instance,
    get_workflow_instance,
    list_workflow_instances,
)
from app.services.workflow_step_runs import list_workspace_instances
from app.services.workflow_locks import (
    WorkflowDefinitionNotFoundError,
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowInstanceNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["workflow-instances"])


def _project_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "project_not_found", "message": "Project not found."},
    )


def _idea_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "content_idea_not_found", "message": "Content idea not found."},
    )


def _definition_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={
            "code": "workflow_definition_not_found",
            "message": "Workflow definition not found.",
        },
    )


def _instance_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={
            "code": "workflow_instance_not_found",
            "message": "Workflow instance not found.",
        },
    )


def _project_archived() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "project_archived",
            "message": "Archived projects cannot accept workflow instances.",
        },
    )


def _idea_archived() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "content_idea_archived",
            "message": "Archived content ideas cannot accept workflow instances.",
        },
    )


def _not_published() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_not_published",
            "message": "Workflow instances can only be created from a published definition.",
        },
    )


def _empty() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_empty",
            "message": "A workflow definition must contain at least one step.",
        },
    )


def _status_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_instance_status_invalid",
            "message": "Workflow instance status is not allowed.",
        },
    )


def _lock_timeout() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": "lock_timeout", "message": "The row lock timed out."},
    )


def _workspace_id_not_allowed() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workspace_id_not_allowed",
            "message": "workspace_id is taken from the local workspace.",
        },
    )


def _invalid_body_encoding() -> HTTPException:
    return HTTPException(
        status_code=400,
        detail={"code": "invalid_body_encoding", "message": "Request body is not valid UTF-8."},
    )


async def reject_body_workspace_id(request: Request) -> None:
    body = await request.body()
    if not body:
        return
    try:
        payload = json.loads(body)
    except UnicodeDecodeError:
        raise _invalid_body_encoding() from None
    except json.JSONDecodeError:
        return
    if isinstance(payload, dict) and "workspace_id" in payload:
        raise _workspace_id_not_allowed()


def _detail_response(detail: WorkflowInstanceDetail) -> WorkflowInstanceDetailResponse:
    body = WorkflowInstanceResponse.model_validate(detail.instance).model_dump()
    return WorkflowInstanceDetailResponse(
        **body,
        definition_slug=detail.definition_slug,
        definition_version=detail.definition_version,
        definition_status=detail.definition_status,
        steps=[WorkflowStepResponse.model_validate(step) for step in detail.steps],
        latest_step_runs=[
            WorkflowStepRunSummary.model_validate(run) for run in detail.latest_step_runs
        ],
    )


@router.post(
    "/content-ideas/{idea_id}/workflow-instances",
    response_model=WorkflowInstanceDetailResponse,
    status_code=201,
)
def create_workflow_instance_route(
    idea_id: UUID,
    payload: WorkflowInstanceCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> WorkflowInstanceDetailResponse:
    try:
        detail = create_workflow_instance(session, workspace.id, idea_id, payload)
    except WorkflowIdeaNotFoundError:
        raise _idea_not_found() from None
    except WorkflowProjectNotFoundError:
        raise _project_not_found() from None
    except WorkflowDefinitionNotFoundError:
        raise _definition_not_found() from None
    except WorkflowProjectArchivedError:
        raise _project_archived() from None
    except WorkflowIdeaArchivedError:
        raise _idea_archived() from None
    except WorkflowDefinitionNotPublishedError:
        raise _not_published() from None
    except WorkflowDefinitionEmptyError:
        raise _empty() from None
    except WorkflowInstanceLockTimeoutError:
        raise _lock_timeout() from None
    return _detail_response(detail)


@router.get(
    "/content-ideas/{idea_id}/workflow-instances",
    response_model=WorkflowInstanceListResponse,
)
def list_workflow_instances_route(
    idea_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Literal["draft", "running", "succeeded", "failed", "cancelled"] | None = None,
) -> WorkflowInstanceListResponse:
    try:
        rows, total = list_workflow_instances(
            session,
            workspace.id,
            idea_id,
            page=page,
            page_size=page_size,
            status=status,
        )
    except WorkflowIdeaNotFoundError:
        raise _idea_not_found() from None
    except WorkflowInstanceStatusInvalidError:
        raise _status_invalid() from None
    return WorkflowInstanceListResponse(
        items=[WorkflowInstanceResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/workflow-instances", response_model=WorkspaceInstanceListResponse)
def list_workspace_instances_route(
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Literal["draft", "running", "succeeded", "failed", "cancelled"] | None = None,
) -> WorkspaceInstanceListResponse:
    rows, total = list_workspace_instances(
        session,
        workspace.id,
        page=page,
        page_size=page_size,
        status=status,
    )
    return WorkspaceInstanceListResponse(
        items=[
            WorkspaceInstanceItem(
                id=row.instance.id,
                status=row.instance.status,
                project_id=row.instance.project_id,
                project_title=row.project_title,
                content_idea_id=row.instance.content_idea_id,
                idea_title=row.idea_title,
                definition_id=row.definition.id,
                definition_title=row.definition.title,
                definition_slug=row.definition.slug,
                definition_version=row.definition.version,
                created_at=row.instance.created_at,
                started_at=row.instance.started_at,
                finished_at=row.instance.finished_at,
                updated_at=row.instance.updated_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/workflow-instances/{instance_id}",
    response_model=WorkflowInstanceDetailResponse,
)
def get_workflow_instance_route(
    instance_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> WorkflowInstanceDetailResponse:
    try:
        detail = get_workflow_instance(session, workspace.id, instance_id)
    except WorkflowInstanceNotFoundError:
        raise _instance_not_found() from None
    except WorkflowDefinitionNotFoundError:
        raise _definition_not_found() from None
    return _detail_response(detail)
