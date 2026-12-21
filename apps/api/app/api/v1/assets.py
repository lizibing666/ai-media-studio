"""Asset routes. Workspace comes from the local studio, not the client."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.db.session import get_db
from app.models import Workspace
from app.schemas.asset import (
    ASSET_KINDS,
    ASSET_STATUSES,
    AssetCreate,
    AssetListResponse,
    AssetResponse,
    AssetTaskLink,
    AssetUpdate,
)
from app.services.assets import (
    AssetArchivedError,
    AssetExecutionBindingError,
    AssetKindInvalidError,
    AssetNotFoundError,
    AssetOriginInvalidError,
    AssetPathConflictError,
    AssetPathInvalidError,
    AssetProjectMismatchError,
    AssetTaskConflictError,
    AssetUpdateEmptyError,
    AssetVersionConflictError,
    TaskArchivedError,
    archive_asset,
    create_asset,
    get_asset,
    link_asset,
    list_project_assets,
    list_task_assets,
    unlink_asset,
    update_asset,
)
from app.services.projects import ProjectNotFoundError
from app.services.video_tasks import ProjectArchivedError, TaskNotFoundError

router = APIRouter(tags=["assets"])

_SERVICE_ERRORS = (
    ProjectNotFoundError,
    TaskNotFoundError,
    AssetNotFoundError,
    ProjectArchivedError,
    TaskArchivedError,
    AssetArchivedError,
    AssetProjectMismatchError,
    AssetExecutionBindingError,
    AssetOriginInvalidError,
    AssetKindInvalidError,
    AssetPathInvalidError,
    AssetUpdateEmptyError,
    AssetTaskConflictError,
    AssetPathConflictError,
    AssetVersionConflictError,
)


def _detail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _project_not_found() -> HTTPException:
    return _detail(404, "project_not_found", "Project not found.")


def _task_not_found() -> HTTPException:
    return _detail(404, "task_not_found", "Task not found.")


def _asset_not_found() -> HTTPException:
    return _detail(404, "asset_not_found", "Asset not found.")


def _project_archived() -> HTTPException:
    return _detail(422, "project_archived", "Archived projects cannot accept assets.")


def _task_archived() -> HTTPException:
    return _detail(422, "task_archived", "Archived tasks cannot accept assets.")


def _asset_archived() -> HTTPException:
    return _detail(422, "asset_archived", "Archived assets cannot be changed.")


def _project_mismatch() -> HTTPException:
    return _detail(422, "asset_project_mismatch", "Task and asset belong to different projects.")


def _execution_binding() -> HTTPException:
    return _detail(
        422,
        "asset_execution_binding",
        "An execution product cannot be detached from its task.",
    )


def _origin_invalid() -> HTTPException:
    return _detail(422, "asset_origin_invalid", "Asset origin must be manual.")


def _kind_invalid() -> HTTPException:
    return _detail(422, "asset_kind_invalid", "Asset kind is invalid.")


def _path_invalid() -> HTTPException:
    return _detail(422, "asset_path_invalid", "Asset storage path is invalid.")


def _update_empty() -> HTTPException:
    return _detail(422, "asset_update_empty", "At least one asset field is required.")


def _status_invalid() -> HTTPException:
    return _detail(422, "asset_status_invalid", "Asset status is invalid.")


def _task_conflict() -> HTTPException:
    return _detail(409, "asset_task_conflict", "Asset is already linked to another task.")


def _path_conflict() -> HTTPException:
    return _detail(409, "asset_path_conflict", "Asset storage path already exists.")


def _version_conflict() -> HTTPException:
    return _detail(409, "asset_version_conflict", "Asset version already exists.")


def _workspace_id_not_allowed() -> HTTPException:
    return _detail(
        422,
        "workspace_id_not_allowed",
        "workspace_id is taken from the local workspace.",
    )


def _raise_service(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        raise _project_not_found() from None
    if isinstance(exc, TaskNotFoundError):
        raise _task_not_found() from None
    if isinstance(exc, AssetNotFoundError):
        raise _asset_not_found() from None
    if isinstance(exc, ProjectArchivedError):
        raise _project_archived() from None
    if isinstance(exc, TaskArchivedError):
        raise _task_archived() from None
    if isinstance(exc, AssetArchivedError):
        raise _asset_archived() from None
    if isinstance(exc, AssetProjectMismatchError):
        raise _project_mismatch() from None
    if isinstance(exc, AssetExecutionBindingError):
        raise _execution_binding() from None
    if isinstance(exc, AssetOriginInvalidError):
        raise _origin_invalid() from None
    if isinstance(exc, AssetKindInvalidError):
        raise _kind_invalid() from None
    if isinstance(exc, AssetPathInvalidError):
        raise _path_invalid() from None
    if isinstance(exc, AssetUpdateEmptyError):
        raise _update_empty() from None
    if isinstance(exc, AssetTaskConflictError):
        raise _task_conflict() from None
    if isinstance(exc, AssetPathConflictError):
        raise _path_conflict() from None
    if isinstance(exc, AssetVersionConflictError):
        raise _version_conflict() from None
    raise exc


def _check_filters(kind: str | None, status: str | None) -> None:
    if kind is not None and kind not in ASSET_KINDS:
        raise _kind_invalid()
    if status is not None and status not in ASSET_STATUSES:
        raise _status_invalid()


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
    "/projects/{project_id}/assets",
    response_model=AssetResponse,
    status_code=201,
)
def create_asset_route(
    project_id: UUID,
    payload: AssetCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> AssetResponse:
    try:
        asset = create_asset(session, workspace.id, project_id, payload)
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return AssetResponse.model_validate(asset)


@router.get("/projects/{project_id}/assets", response_model=AssetListResponse)
def list_project_assets_route(
    project_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    __: None = Depends(reject_client_workspace_id),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    kind: str | None = None,
    status: str | None = None,
    video_task_id: UUID | None = None,
) -> AssetListResponse:
    _check_filters(kind, status)
    try:
        rows, total = list_project_assets(
            session,
            workspace.id,
            project_id,
            page=page,
            page_size=page_size,
            kind=kind,
            status=status,
            video_task_id=video_task_id,
        )
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return _list_response(rows, total, page, page_size)


@router.get("/tasks/{task_id}/assets", response_model=AssetListResponse)
def list_task_assets_route(
    task_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    __: None = Depends(reject_client_workspace_id),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    kind: str | None = None,
    status: str | None = None,
    video_task_id: UUID | None = None,
) -> AssetListResponse:
    _check_filters(kind, status)
    try:
        rows, total = list_task_assets(
            session,
            workspace.id,
            task_id,
            page=page,
            page_size=page_size,
            kind=kind,
            status=status,
            video_task_id=video_task_id,
        )
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return _list_response(rows, total, page, page_size)


@router.get("/assets/{asset_id}", response_model=AssetResponse)
def get_asset_route(
    asset_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
) -> AssetResponse:
    try:
        asset = get_asset(session, workspace.id, asset_id)
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return AssetResponse.model_validate(asset)


@router.patch("/assets/{asset_id}", response_model=AssetResponse)
def update_asset_route(
    asset_id: UUID,
    payload: AssetUpdate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> AssetResponse:
    try:
        asset = update_asset(session, workspace.id, asset_id, payload.changes())
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return AssetResponse.model_validate(asset)


@router.post("/assets/{asset_id}/archive", response_model=AssetResponse)
def archive_asset_route(
    asset_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> AssetResponse:
    try:
        asset = archive_asset(session, workspace.id, asset_id)
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return AssetResponse.model_validate(asset)


@router.post("/assets/{asset_id}/task", response_model=AssetResponse)
def link_asset_route(
    asset_id: UUID,
    payload: AssetTaskLink,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> AssetResponse:
    try:
        asset = link_asset(session, workspace.id, asset_id, payload.video_task_id)
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return AssetResponse.model_validate(asset)


@router.delete("/assets/{asset_id}/task", response_model=AssetResponse)
def unlink_asset_route(
    asset_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> AssetResponse:
    try:
        asset = unlink_asset(session, workspace.id, asset_id)
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return AssetResponse.model_validate(asset)


def _list_response(
    rows: list[object],
    total: int,
    page: int,
    page_size: int,
) -> AssetListResponse:
    return AssetListResponse(
        items=[AssetResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
