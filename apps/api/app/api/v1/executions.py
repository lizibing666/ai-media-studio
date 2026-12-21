"""Execution routes. Workspace comes from the local studio, not the client."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.db.session import get_db
from app.models import Workspace
from app.schemas.execution import (
    EXECUTION_STATUSES,
    ExecutionCreate,
    ExecutionListResponse,
    ExecutionResponse,
    ExecutionTransition,
)
from app.services.executions import (
    ExecutionAlreadyActiveError,
    ExecutionAttemptConflictError,
    ExecutionErrorFieldsError,
    ExecutionNotFoundError,
    ExecutionStatusTerminalError,
    ExecutionStatusTransitionError,
    ExecutionTriggerInvalidError,
    create_execution,
    get_execution,
    list_executions,
    transition_execution,
)
from app.services.projects import ProjectNotFoundError
from app.services.video_tasks import (
    ProjectArchivedError,
    TaskNotFoundError,
    TaskStatusTransitionError,
)

router = APIRouter(tags=["executions"])


def _task_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "task_not_found", "message": "Task not found."},
    )


def _execution_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "execution_not_found", "message": "Execution not found."},
    )


def _project_archived() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "project_archived", "message": "Archived projects cannot accept executions."},
    )


def _task_transition_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "task_status_transition_invalid",
            "message": "Task cannot accept this execution change.",
        },
    )


def _trigger_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "execution_trigger_invalid",
            "message": "Retry requires a failed or succeeded task.",
        },
    )


def _status_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "execution_status_invalid", "message": "Execution status is not allowed."},
    )


def _transition_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "execution_status_transition_invalid",
            "message": "Execution cannot move to that status.",
        },
    )


def _terminal() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "execution_status_terminal",
            "message": "A finished execution cannot change status.",
        },
    )


def _already_active() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": "execution_already_active",
            "message": "This task already has an active execution.",
        },
    )


def _attempt_conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": "execution_attempt_conflict",
            "message": "Execution attempt number already exists.",
        },
    )


def _error_fields() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "execution_error_fields_invalid",
            "message": "Error fields are only allowed when execution status is failed.",
        },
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


@router.post(
    "/tasks/{task_id}/executions",
    response_model=ExecutionResponse,
    status_code=201,
)
def create_execution_route(
    task_id: UUID,
    payload: ExecutionCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ExecutionResponse:
    try:
        execution = create_execution(session, workspace.id, task_id, payload)
    except TaskNotFoundError:
        raise _task_not_found() from None
    except ProjectNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"code": "project_not_found", "message": "Project not found."},
        ) from None
    except ProjectArchivedError:
        raise _project_archived() from None
    except ExecutionTriggerInvalidError:
        raise _trigger_invalid() from None
    except TaskStatusTransitionError:
        raise _task_transition_invalid() from None
    except ExecutionAlreadyActiveError:
        raise _already_active() from None
    except ExecutionAttemptConflictError:
        raise _attempt_conflict() from None
    return ExecutionResponse.model_validate(execution)


@router.get("/tasks/{task_id}/executions", response_model=ExecutionListResponse)
def list_executions_route(
    task_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = None,
) -> ExecutionListResponse:
    if status is not None and status not in EXECUTION_STATUSES:
        raise _status_invalid()
    try:
        rows, total = list_executions(
            session,
            workspace.id,
            task_id,
            page=page,
            page_size=page_size,
            status=status,
        )
    except TaskNotFoundError:
        raise _task_not_found() from None
    return ExecutionListResponse(
        items=[ExecutionResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/executions/{execution_id}", response_model=ExecutionResponse)
def get_execution_route(
    execution_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
) -> ExecutionResponse:
    try:
        execution = get_execution(session, workspace.id, execution_id)
    except ExecutionNotFoundError:
        raise _execution_not_found() from None
    return ExecutionResponse.model_validate(execution)


@router.post("/executions/{execution_id}/transition", response_model=ExecutionResponse)
def transition_execution_route(
    execution_id: UUID,
    payload: ExecutionTransition,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ExecutionResponse:
    try:
        execution = transition_execution(session, workspace.id, execution_id, payload)
    except ExecutionNotFoundError:
        raise _execution_not_found() from None
    except TaskNotFoundError:
        raise _task_not_found() from None
    except ExecutionErrorFieldsError:
        raise _error_fields() from None
    except ExecutionStatusTerminalError:
        raise _terminal() from None
    except ExecutionStatusTransitionError:
        raise _transition_invalid() from None
    except TaskStatusTransitionError:
        raise _task_transition_invalid() from None
    except ExecutionAlreadyActiveError:
        raise _already_active() from None
    except ExecutionAttemptConflictError:
        raise _attempt_conflict() from None
    return ExecutionResponse.model_validate(execution)
