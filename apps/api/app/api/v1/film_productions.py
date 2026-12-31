"""Subtitle, compose, and assemble routes for a video production job."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Workspace
from app.schemas.film_production import FilmAssembleResponse, SubtitleTrackResponse, VideoComposeResponse
from app.services.film_production import (
    FilmComposeFailedError,
    FilmLockTimeoutError,
    FilmMaterialsIncompleteError,
    FilmQcFailedError,
    FilmVoiceIncompleteError,
    SubtitleTrackNotFoundError,
    VideoComposeNotFoundError,
    assemble_film,
    compose_film,
    generate_subtitles,
    get_compose_job,
    get_subtitle_track,
)
from app.services.video_production import VideoProductionCancelledError, VideoProductionNotFoundError
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["film-productions"])


def _detail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _raise(exc: Exception) -> None:
    mapping: dict[type[Exception], tuple[int, str, str]] = {
        VideoProductionNotFoundError: (404, "video_production_not_found", "Video production job was not found."),
        SubtitleTrackNotFoundError: (404, "subtitle_track_not_found", "Subtitle track was not found."),
        VideoComposeNotFoundError: (404, "video_compose_not_found", "Compose job was not found."),
        VideoProductionCancelledError: (409, "video_production_cancelled", "A cancelled production job cannot continue."),
        FilmMaterialsIncompleteError: (422, "film_materials_incomplete", "Accepted shot images are required before composing."),
        FilmVoiceIncompleteError: (422, "film_voice_incomplete", "Each shot needs a current voiceover before composing."),
        FilmComposeFailedError: (500, "film_compose_failed", "FFmpeg compose failed."),
        FilmQcFailedError: (422, "film_qc_failed", "The composed film did not pass quality checks."),
        WorkflowIdeaNotFoundError: (404, "content_idea_not_found", "Content idea was not found."),
        WorkflowProjectNotFoundError: (404, "project_not_found", "Project was not found."),
        WorkflowIdeaArchivedError: (422, "content_idea_archived", "Archived ideas cannot be edited."),
        WorkflowProjectArchivedError: (422, "project_archived", "Archived projects cannot be edited."),
        FilmLockTimeoutError: (409, "lock_timeout", "The row lock timed out."),
    }
    for error_type, (status, code, message) in mapping.items():
        if isinstance(exc, error_type):
            raise _detail(status, code, message) from None
    raise exc


async def reject_body_workspace_id(request: Request) -> None:
    body = await request.body()
    if not body:
        return
    try:
        payload = json.loads(body)
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_body_encoding", "message": "Request body is not valid UTF-8."},
        ) from None
    except json.JSONDecodeError:
        return
    if isinstance(payload, dict) and "workspace_id" in payload:
        raise _detail(422, "workspace_id_not_allowed", "workspace_id is taken from the local workspace.")


@router.get("/video-productions/{job_id}/subtitles", response_model=SubtitleTrackResponse)
def read_subtitles_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> SubtitleTrackResponse:
    try:
        return get_subtitle_track(session, workspace.id, job_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post("/video-productions/{job_id}/subtitles", response_model=SubtitleTrackResponse)
def generate_subtitles_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> SubtitleTrackResponse:
    try:
        return generate_subtitles(session, workspace.id, job_id, settings=get_settings())
    except Exception as exc:
        _raise(exc)
        raise


@router.get("/video-productions/{job_id}/compose", response_model=VideoComposeResponse)
def read_compose_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VideoComposeResponse:
    try:
        return get_compose_job(session, workspace.id, job_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post("/video-productions/{job_id}/compose", response_model=VideoComposeResponse)
def compose_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> VideoComposeResponse:
    try:
        return compose_film(session, workspace.id, job_id, settings=get_settings())
    except Exception as exc:
        _raise(exc)
        raise


@router.post("/video-productions/{job_id}/assemble", response_model=FilmAssembleResponse)
def assemble_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> FilmAssembleResponse:
    try:
        return assemble_film(session, workspace.id, job_id, settings=get_settings())
    except Exception as exc:
        _raise(exc)
        raise
