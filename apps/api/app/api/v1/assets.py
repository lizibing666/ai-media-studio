"""Asset routes. Workspace comes from the local studio, not the client."""

import json
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.db.session import get_db
from app.models import Workspace
from app.schemas.asset import (
    ASSET_KINDS,
    ASSET_STATUSES,
    AssetCreate,
    AssetIdeaLink,
    AssetListResponse,
    AssetResponse,
    AssetTaskLink,
    AssetUpdate,
)
from app.schemas.artifact_version import StrictEmpty
from app.services.artifact_versions import (
    ArtifactLockTimeoutError,
    ArtifactVersionConflictError,
    create_shot_image_artifact,
    submit_artifact_version,
)
from app.services.asset_files import (
    AssetFileInvalidError,
    AssetFileMissingError,
    AssetFileTooLargeError,
    delete_image_file,
    max_upload_bytes,
    relative_image_path,
    resolve_asset_file,
    validate_image_upload,
    write_image_file,
)
from app.services.assets import (
    AssetArchivedError,
    AssetExecutionBindingError,
    AssetFileRequiredError,
    AssetIdeaInvalidError,
    AssetKindInvalidError,
    AssetNotFoundError,
    AssetOriginInvalidError,
    AssetPathConflictError,
    AssetPathInvalidError,
    AssetProjectMismatchError,
    AssetReviewBlockedError,
    AssetScriptRequiredError,
    AssetShotInvalidError,
    AssetTaskConflictError,
    AssetUpdateEmptyError,
    AssetVersionConflictError,
    TaskArchivedError,
    archive_asset,
    create_asset,
    create_uploaded_asset,
    get_asset,
    get_storage_root,
    link_asset,
    link_asset_idea,
    list_project_assets,
    list_task_assets,
    present_asset,
    require_reviewable_asset,
    unlink_asset,
    update_asset,
)
from app.services.projects import ProjectNotFoundError
from app.services.video_tasks import ProjectArchivedError, TaskNotFoundError
from app.services.workflow_locks import WorkflowIdeaArchivedError, WorkflowIdeaNotFoundError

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
    AssetIdeaInvalidError,
    AssetShotInvalidError,
    AssetReviewBlockedError,
    AssetScriptRequiredError,
    AssetFileRequiredError,
    AssetFileInvalidError,
    AssetFileTooLargeError,
    AssetFileMissingError,
    ArtifactVersionConflictError,
    ArtifactLockTimeoutError,
    WorkflowIdeaNotFoundError,
    WorkflowIdeaArchivedError,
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


def _idea_invalid() -> HTTPException:
    return _detail(422, "asset_idea_invalid", "Asset must belong to an active idea in the same project.")


def _shot_invalid() -> HTTPException:
    return _detail(422, "asset_shot_invalid", "Shot key is invalid.")


def _review_blocked() -> HTTPException:
    return _detail(409, "asset_review_blocked", "This asset already has an open or accepted review.")


def _script_required() -> HTTPException:
    return _detail(422, "asset_script_required", "An accepted script is required before image review.")


def _file_required() -> HTTPException:
    return _detail(422, "asset_file_required", "The stored image file is missing.")


def _file_invalid() -> HTTPException:
    return _detail(422, "asset_file_invalid", "Upload must be a PNG, JPEG, WebP, or GIF image.")


def _file_too_large() -> HTTPException:
    return _detail(422, "asset_file_too_large", "Image exceeds the upload size limit.")


def _file_missing() -> HTTPException:
    return _detail(404, "asset_file_missing", "Asset file not found.")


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
    if isinstance(exc, (AssetIdeaInvalidError, WorkflowIdeaNotFoundError, WorkflowIdeaArchivedError)):
        raise _idea_invalid() from None
    if isinstance(exc, AssetShotInvalidError):
        raise _shot_invalid() from None
    if isinstance(exc, AssetReviewBlockedError):
        raise _review_blocked() from None
    if isinstance(exc, AssetScriptRequiredError):
        raise _script_required() from None
    if isinstance(exc, AssetFileRequiredError):
        raise _file_required() from None
    if isinstance(exc, AssetFileInvalidError):
        raise _file_invalid() from None
    if isinstance(exc, AssetFileTooLargeError):
        raise _file_too_large() from None
    if isinstance(exc, AssetFileMissingError):
        raise _file_missing() from None
    if isinstance(exc, ArtifactVersionConflictError):
        raise _detail(409, "artifact_version_conflict", "Artifact version conflict.") from None
    if isinstance(exc, ArtifactLockTimeoutError):
        raise _detail(409, "lock_timeout", "The row lock timed out.") from None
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
    return present_asset(session, asset)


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
    content_idea_id: UUID | None = None,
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
            content_idea_id=content_idea_id,
        )
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return _list_response(session, rows, total, page, page_size)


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
    return _list_response(session, rows, total, page, page_size)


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
    return present_asset(session, asset)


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
    return present_asset(session, asset)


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
    return present_asset(session, asset)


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
    return present_asset(session, asset)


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
    return present_asset(session, asset)


def _list_response(
    session: Session,
    rows: list[object],
    total: int,
    page: int,
    page_size: int,
) -> AssetListResponse:
    return AssetListResponse(
        items=[present_asset(session, row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def _logical_name(value: str) -> str:
    name = value.strip()
    if (
        not name
        or len(name) > 200
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
        or "/" in name
        or "\\" in name
    ):
        raise HTTPException(
            status_code=422,
            detail={"code": "validation_error", "message": "logical_name is invalid"},
        )
    return name


async def _read_upload(upload: UploadFile) -> bytes:
    limit = max_upload_bytes()
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise AssetFileTooLargeError
        chunks.append(chunk)
    return b"".join(chunks)


def _optional_uuid(value: str | None) -> UUID | None:
    if value is None or value.strip() == "":
        return None
    try:
        return UUID(value)
    except ValueError:
        raise AssetIdeaInvalidError from None


@router.post(
    "/projects/{project_id}/assets/upload",
    response_model=AssetResponse,
    status_code=201,
)
async def upload_asset_route(
    project_id: UUID,
    request: Request,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    file: UploadFile = File(...),
    logical_name: str = Form(...),
    kind: str = Form(default="material"),
    content_idea_id: str | None = Form(default=None),
    shot_key: str | None = Form(default=None),
    workspace_id: str | None = Form(default=None),
) -> AssetResponse:
    del request
    if workspace_id is not None:
        raise _workspace_id_not_allowed()
    stored = None
    try:
        payload = await _read_upload(file)
        mime, extension, digest = validate_image_upload(
            filename=file.filename,
            content_type=file.content_type,
            payload=payload,
        )
        asset_id = uuid4()
        relative = relative_image_path(workspace.id, project_id, asset_id, extension)
        stored = write_image_file(
            get_storage_root(),
            relative,
            workspace.id,
            project_id,
            payload,
        )
        asset = create_uploaded_asset(
            session,
            workspace.id,
            project_id,
            asset_id=asset_id,
            kind=kind,
            logical_name=_logical_name(logical_name),
            storage_path=relative,
            byte_size=len(payload),
            image_format=extension,
            mime_type=mime,
            checksum_sha256=digest,
            content_idea_id=_optional_uuid(content_idea_id),
            shot_key=shot_key,
        )
    except HTTPException:
        if stored is not None:
            delete_image_file(stored)
        raise
    except _SERVICE_ERRORS as exc:
        if stored is not None:
            delete_image_file(stored)
        _raise_service(exc)
        raise
    except Exception:
        if stored is not None:
            delete_image_file(stored)
        raise
    return present_asset(session, asset)


@router.get("/assets/{asset_id}/file")
def read_asset_file_route(
    asset_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
) -> FileResponse:
    try:
        asset = get_asset(session, workspace.id, asset_id)
        path = resolve_asset_file(asset.storage_path, asset.workspace_id, asset.project_id)
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    media = asset.mime_type or "application/octet-stream"
    return FileResponse(
        path,
        media_type=media,
        filename=f"{asset.logical_name}.{asset.format}",
        content_disposition_type="inline",
        headers={
            "Cache-Control": "private, max-age=60",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/assets/{asset_id}/idea", response_model=AssetResponse)
def link_asset_idea_route(
    asset_id: UUID,
    payload: AssetIdeaLink,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> AssetResponse:
    try:
        asset = link_asset_idea(
            session,
            workspace.id,
            asset_id,
            payload.content_idea_id,
            payload.shot_key,
        )
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return present_asset(session, asset)


@router.post("/assets/{asset_id}/submit-review", response_model=AssetResponse)
def submit_asset_review_route(
    asset_id: UUID,
    payload: StrictEmpty | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> AssetResponse:
    del payload
    try:
        asset = require_reviewable_asset(session, workspace.id, asset_id)
        if asset.content_idea_id is None:
            raise AssetIdeaInvalidError
        artifact = create_shot_image_artifact(
            session,
            workspace.id,
            project_id=asset.project_id,
            content_idea_id=asset.content_idea_id,
            asset_id=asset.id,
            title=asset.logical_name,
        )
        submit_artifact_version(session, workspace.id, artifact.id)
        session.refresh(asset)
    except _SERVICE_ERRORS as exc:
        _raise_service(exc)
        raise
    return present_asset(session, asset)
