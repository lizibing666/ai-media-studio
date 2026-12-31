"""Video production job routes. Workspace comes from the local studio."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.db.session import get_db
from app.models import Workspace
from app.schemas.video_production import (
    VideoProductionComposeRequest,
    VideoProductionCompositionResponse,
    VideoProductionCreate,
    VideoProductionJobListResponse,
    VideoProductionJobResponse,
    VideoProductionReadinessResponse,
)
from app.services.projects import ProjectNotFoundError
from app.services.video_production import (
    CompositionBgmInvalidError,
    CompositionInProgressError,
    CompositionNotReadyError,
    ScriptNotAcceptedError,
    ShotBreakdownRequiredError,
    VideoProductionCancelledError,
    VideoProductionLockTimeoutError,
    VideoProductionNotFoundError,
    VideoProductionTitleInvalidError,
    cancel_production_job,
    compose_production_job,
    create_production_job,
    get_composition,
    get_production_job,
    inspect_readiness,
    list_production_jobs,
    refresh_production_job,
)
from app.services.video_tasks import ProjectArchivedError, TaskNotFoundError, TaskStatusTransitionError
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["video-productions"])
_STATUSES = frozenset({"blocked", "ready", "composing", "done", "failed", "cancelled"})


def _detail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _raise(exc: Exception) -> None:
    if isinstance(exc, CompositionNotReadyError):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "composition_not_ready",
                "message": "Shot images and voiceovers must be complete before composing.",
                "blockers": exc.blockers,
            },
        ) from None
    mapping: dict[type[Exception], tuple[int, str, str]] = {
        WorkflowIdeaNotFoundError: (404, "content_idea_not_found", "Content idea was not found."),
        WorkflowProjectNotFoundError: (404, "project_not_found", "Project was not found."),
        ProjectNotFoundError: (404, "project_not_found", "Project was not found."),
        VideoProductionNotFoundError: (
            404,
            "video_production_not_found",
            "Video production job was not found.",
        ),
        ScriptNotAcceptedError: (
            422,
            "script_not_accepted",
            "Only an accepted script can start a video production job.",
        ),
        ShotBreakdownRequiredError: (
            422,
            "shot_breakdown_required",
            "Break the accepted script into shots before creating a production job.",
        ),
        VideoProductionTitleInvalidError: (
            422,
            "video_production_title_invalid",
            "Production job title cannot be empty.",
        ),
        VideoProductionCancelledError: (
            409,
            "video_production_cancelled",
            "A cancelled production job cannot be refreshed.",
        ),
        WorkflowIdeaArchivedError: (422, "content_idea_archived", "Archived ideas cannot be edited."),
        WorkflowProjectArchivedError: (422, "project_archived", "Archived projects cannot be edited."),
        ProjectArchivedError: (422, "project_archived", "Archived projects cannot accept tasks."),
        TaskNotFoundError: (404, "task_not_found", "Task not found."),
        TaskStatusTransitionError: (
            422,
            "task_status_transition_invalid",
            "Task cannot move from its current status to cancelled.",
        ),
        VideoProductionLockTimeoutError: (409, "lock_timeout", "The row lock timed out."),
        CompositionInProgressError: (
            409,
            "composition_in_progress",
            "This production job is already composing.",
        ),
        CompositionBgmInvalidError: (
            422,
            "composition_bgm_invalid",
            "Background music asset is not an active audio asset in this project.",
        ),
    }
    for error_type, (status, code, message) in mapping.items():
        if isinstance(exc, error_type):
            raise _detail(status, code, message) from None
    raise exc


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
        raise _detail(422, "workspace_id_not_allowed", "workspace_id is taken from the local workspace.")


@router.get(
    "/content-ideas/{idea_id}/video-production-readiness",
    response_model=VideoProductionReadinessResponse,
)
def read_readiness_route(
    idea_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VideoProductionReadinessResponse:
    try:
        return inspect_readiness(session, workspace.id, idea_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post(
    "/content-ideas/{idea_id}/video-productions",
    response_model=VideoProductionJobResponse,
    status_code=201,
)
def create_production_route(
    idea_id: UUID,
    payload: VideoProductionCreate | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> VideoProductionJobResponse:
    body = payload or VideoProductionCreate()
    try:
        return create_production_job(session, workspace.id, idea_id, body)
    except Exception as exc:
        _raise(exc)
        raise


@router.get(
    "/projects/{project_id}/video-productions",
    response_model=VideoProductionJobListResponse,
)
def list_productions_route(
    project_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = None,
    content_idea_id: UUID | None = None,
) -> VideoProductionJobListResponse:
    if status is not None and status not in _STATUSES:
        raise _detail(422, "video_production_status_invalid", "Production job status is not allowed.")
    try:
        rows, total = list_production_jobs(
            session,
            workspace.id,
            project_id,
            page=page,
            page_size=page_size,
            status=status,
            content_idea_id=content_idea_id,
        )
    except Exception as exc:
        _raise(exc)
        raise
    return VideoProductionJobListResponse(items=rows, total=total, page=page, page_size=page_size)


@router.get(
    "/video-productions/{job_id}",
    response_model=VideoProductionJobResponse,
)
def read_production_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VideoProductionJobResponse:
    try:
        return get_production_job(session, workspace.id, job_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post(
    "/video-productions/{job_id}/refresh",
    response_model=VideoProductionJobResponse,
)
def refresh_production_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> VideoProductionJobResponse:
    try:
        return refresh_production_job(session, workspace.id, job_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post(
    "/video-productions/{job_id}/cancel",
    response_model=VideoProductionJobResponse,
)
def cancel_production_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> VideoProductionJobResponse:
    try:
        return cancel_production_job(session, workspace.id, job_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post(
    "/video-productions/{job_id}/compose",
    response_model=VideoProductionJobResponse,
)
def compose_production_route(
    job_id: UUID,
    payload: VideoProductionComposeRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> VideoProductionJobResponse:
    body = payload or VideoProductionComposeRequest()
    try:
        return compose_production_job(session, workspace.id, job_id, body)
    except Exception as exc:
        _raise(exc)
        raise


@router.get(
    "/video-productions/{job_id}/composition",
    response_model=VideoProductionCompositionResponse,
)
def read_composition_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VideoProductionCompositionResponse:
    try:
        return get_composition(session, workspace.id, job_id)
    except Exception as exc:
        _raise(exc)
        raise
