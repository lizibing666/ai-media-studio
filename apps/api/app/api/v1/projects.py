"""Project routes. Workspace comes from the local studio, not the client."""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.db.session import get_db
from app.models import Workspace
from app.schemas.project import (
    ProjectCreate,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdate,
)
from app.services.projects import (
    ProjectNotFoundError,
    ProjectSlugConflictError,
    ProjectUpdateEmptyError,
    archive_project,
    create_project,
    get_project,
    list_projects,
    update_project,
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
        raise HTTPException(
            status_code=422,
            detail={"code": "workspace_id_not_allowed", "message": "workspace_id is taken from the local workspace."},
        )


router = APIRouter(prefix="/projects", tags=["projects"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "project_not_found", "message": "Project not found."},
    )


def _conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": "project_slug_conflict",
            "message": "Project slug already exists in this workspace.",
        },
    )


@router.post("", response_model=ProjectResponse, status_code=201)
def create_project_route(
    payload: ProjectCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ProjectResponse:
    try:
        project = create_project(session, workspace.id, payload)
    except ProjectSlugConflictError:
        raise _conflict() from None
    return ProjectResponse.model_validate(project)


@router.get("", response_model=ProjectListResponse)
def list_projects_route(
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Literal["draft", "active", "archived"] | None = None,
    keyword: str | None = Query(default=None, max_length=200),
) -> ProjectListResponse:
    rows, total = list_projects(
        session,
        workspace.id,
        page=page,
        page_size=page_size,
        status=status,
        keyword=keyword,
    )
    return ProjectListResponse(
        items=[ProjectResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project_route(
    project_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ProjectResponse:
    try:
        project = get_project(session, workspace.id, project_id)
    except ProjectNotFoundError:
        raise _not_found() from None
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project_route(
    project_id: UUID,
    payload: ProjectUpdate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ProjectResponse:
    try:
        project = update_project(session, workspace.id, project_id, payload)
    except ProjectNotFoundError:
        raise _not_found() from None
    except ProjectSlugConflictError:
        raise _conflict() from None
    except ProjectUpdateEmptyError:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "project_update_empty",
                "message": "At least one of slug, title, or summary is required.",
            },
        ) from None
    return ProjectResponse.model_validate(project)


@router.post("/{project_id}/archive", response_model=ProjectResponse)
def archive_project_route(
    project_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ProjectResponse:
    try:
        project = archive_project(session, workspace.id, project_id)
    except ProjectNotFoundError:
        raise _not_found() from None
    return ProjectResponse.model_validate(project)
