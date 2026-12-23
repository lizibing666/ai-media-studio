"""Voice generation routes. Workspace comes from the local studio."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Workspace
from app.schemas.voice_generation import (
    ProductionVoiceoverResponse,
    VoiceGenerateRequest,
    VoiceGenerationTaskResponse,
    VoiceRetryRequest,
)
from app.services.shot_breakdown import ShotNotFoundError
from app.services.video_production import (
    VideoProductionCancelledError,
    VideoProductionNotFoundError,
)
from app.services.voice_adapter import VoiceNotConfiguredError
from app.services.voice_generation import (
    VoiceGenerationConfirmRequiredError,
    VoiceGenerationLockTimeoutError,
    VoiceGenerationNotFoundError,
    VoiceGenerationRetryBlockedError,
    VoiceGenerationRetryLimitError,
    VoiceNarrationInvalidError,
    generate_job_voiceovers,
    get_shot_voice,
    get_voice_task,
    list_job_voiceovers,
    retry_voice,
    start_shot_voice,
)
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["voice-generations"])


def _detail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _raise(exc: Exception) -> None:
    mapping: dict[type[Exception], tuple[int, str, str]] = {
        ShotNotFoundError: (404, "shot_not_found", "Shot was not found."),
        VoiceGenerationNotFoundError: (
            404,
            "voice_generation_not_found",
            "Voice generation task was not found.",
        ),
        VideoProductionNotFoundError: (
            404,
            "video_production_not_found",
            "Video production job was not found.",
        ),
        VoiceNotConfiguredError: (503, "voice_not_configured", "Voice adapter is not configured."),
        VoiceGenerationRetryBlockedError: (
            409,
            "voice_generation_retry_blocked",
            "The previous provider result is unknown. Confirm before calling the provider again.",
        ),
        VoiceGenerationRetryLimitError: (
            409,
            "voice_generation_retry_limit",
            "This voice generation task has reached the retry limit.",
        ),
        VoiceGenerationConfirmRequiredError: (
            409,
            "voice_generation_confirm_required",
            "Confirm before generating another voiceover for this shot.",
        ),
        VoiceNarrationInvalidError: (
            422,
            "voice_narration_invalid",
            "Shot narration is empty or too long for voice generation.",
        ),
        VideoProductionCancelledError: (
            409,
            "video_production_cancelled",
            "A cancelled production job cannot generate voiceovers.",
        ),
        WorkflowProjectNotFoundError: (404, "project_not_found", "Project was not found."),
        WorkflowIdeaNotFoundError: (404, "content_idea_not_found", "Content idea was not found."),
        WorkflowProjectArchivedError: (422, "project_archived", "Archived projects cannot be edited."),
        WorkflowIdeaArchivedError: (422, "content_idea_archived", "Archived ideas cannot be edited."),
        VoiceGenerationLockTimeoutError: (409, "lock_timeout", "The row lock timed out."),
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


@router.post(
    "/shots/{shot_id}/voice-generations",
    response_model=VoiceGenerationTaskResponse,
)
def start_shot_voice_route(
    shot_id: UUID,
    payload: VoiceGenerateRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> VoiceGenerationTaskResponse:
    body = payload or VoiceGenerateRequest()
    try:
        return start_shot_voice(
            session,
            workspace.id,
            shot_id,
            body,
            settings=get_settings(),
        )
    except Exception as exc:
        _raise(exc)
        raise


@router.get(
    "/shots/{shot_id}/voice-generations",
    response_model=VoiceGenerationTaskResponse,
)
def read_shot_voice_route(
    shot_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VoiceGenerationTaskResponse:
    try:
        return get_shot_voice(session, workspace.id, shot_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.get(
    "/voice-generations/{task_id}",
    response_model=VoiceGenerationTaskResponse,
)
def read_voice_task_route(
    task_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> VoiceGenerationTaskResponse:
    try:
        return get_voice_task(session, workspace.id, task_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post(
    "/voice-generations/{task_id}/retry",
    response_model=VoiceGenerationTaskResponse,
)
def retry_voice_route(
    task_id: UUID,
    payload: VoiceRetryRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> VoiceGenerationTaskResponse:
    body = payload or VoiceRetryRequest()
    try:
        return retry_voice(
            session,
            workspace.id,
            task_id,
            body,
            settings=get_settings(),
        )
    except Exception as exc:
        _raise(exc)
        raise


@router.get(
    "/video-productions/{job_id}/voiceovers",
    response_model=ProductionVoiceoverResponse,
)
def read_job_voiceovers_route(
    job_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ProductionVoiceoverResponse:
    try:
        return list_job_voiceovers(session, workspace.id, job_id, settings=get_settings())
    except Exception as exc:
        _raise(exc)
        raise


@router.post(
    "/video-productions/{job_id}/voiceovers",
    response_model=ProductionVoiceoverResponse,
)
def generate_job_voiceovers_route(
    job_id: UUID,
    payload: VoiceGenerateRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ProductionVoiceoverResponse:
    body = payload or VoiceGenerateRequest()
    try:
        return generate_job_voiceovers(
            session,
            workspace.id,
            job_id,
            body,
            settings=get_settings(),
        )
    except Exception as exc:
        _raise(exc)
        raise
