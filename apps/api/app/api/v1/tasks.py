"""Video task routes. Workspace comes from the local studio, not the client."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.db.session import get_db
from app.models import Workspace
from app.schemas.video_task import (
    TASK_STATUSES,
    VideoTaskCreate,
    VideoTaskListResponse,
    VideoTaskResponse,
    VideoTaskUpdate,
)
from app.services.projects import ProjectNotFoundError
from app.services.video_tasks import (
    ProjectArchivedError,
    TaskNotFoundError,
    TaskStatusInvalidError,
    TaskStatusTransitionError,
    TaskUpdateEmptyError,
    archive_task,
    create_task,
    get_task,
    list_tasks,
    update_task,
)

router = APIRouter(tags=["tasks"])


def _project_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "project_not_found", "message": "Project not found."},
    )


def _task_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "task_not_found", "message": "Task not found."},
    )


def _project_archived() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "project_archived", "message": "Archived projects cannot accept tasks."},
    )


def _status_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "task_status_invalid", "message": "Task status is not allowed."},
    )


def _transition_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "task_status_transition_invalid",
            "message": "Task cannot move from its current status to cancelled.",
        },
    )


def _update_empty() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "task_update_empty",
            "message": "At least one of title or assignee_role is required.",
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
    "/projects/{project_id}/tasks",
    response_model=VideoTaskResponse,
    status_code=201,
)
def create_task_route(
    project_id: UUID,
    payload: VideoTaskCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> VideoTaskResponse:
    try:
        task = create_task(session, workspace.id, project_id, payload)
    except TaskStatusInvalidError:
        raise _status_invalid() from None
    except ProjectNotFoundError:
        raise _project_not_found() from None
    except ProjectArchivedError:
        raise _project_archived() from None
    return VideoTaskResponse.model_validate(task)


@router.get("/projects/{project_id}/tasks", response_model=VideoTaskListResponse)
def list_tasks_route(
    project_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = None,
    keyword: str | None = Query(default=None, max_length=200),
) -> VideoTaskListResponse:
    if status is not None and status not in TASK_STATUSES:
        raise _status_invalid()
    try:
        rows, total = list_tasks(
            session,
            workspace.id,
            project_id,
            page=page,
            page_size=page_size,
            status=status,
            keyword=keyword,
        )
    except ProjectNotFoundError:
        raise _project_not_found() from None
    return VideoTaskListResponse(
        items=[VideoTaskResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/tasks/{task_id}", response_model=VideoTaskResponse)
def get_task_route(
    task_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VideoTaskResponse:
    try:
        task = get_task(session, workspace.id, task_id)
    except TaskNotFoundError:
        raise _task_not_found() from None
    return VideoTaskResponse.model_validate(task)


@router.patch("/tasks/{task_id}", response_model=VideoTaskResponse)
def update_task_route(
    task_id: UUID,
    payload: VideoTaskUpdate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VideoTaskResponse:
    try:
        task = update_task(session, workspace.id, task_id, payload)
    except TaskNotFoundError:
        raise _task_not_found() from None
    except TaskUpdateEmptyError:
        raise _update_empty() from None
    return VideoTaskResponse.model_validate(task)


@router.post("/tasks/{task_id}/archive", response_model=VideoTaskResponse)
def archive_task_route(
    task_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> VideoTaskResponse:
    try:
        task = archive_task(session, workspace.id, task_id)
    except TaskNotFoundError:
        raise _task_not_found() from None
    except TaskStatusTransitionError:
        raise _transition_invalid() from None
    return VideoTaskResponse.model_validate(task)
