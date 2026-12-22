"""Image generation routes. Workspace comes from the local studio."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Workspace
from app.schemas.image_generation import (
    ImageGenerateRequest,
    ImageGenerationTaskResponse,
    ImageRetryRequest,
)
from app.services.image_adapter import ImageNotConfiguredError
from app.services.image_generation import (
    ImageGenerationConfirmRequiredError,
    ImageGenerationNotFoundError,
    ImageGenerationRetryBlockedError,
    ImageGenerationRetryLimitError,
    get_generation_task,
    get_shot_generation,
    retry_generation,
    start_shot_generation,
)
from app.services.shot_breakdown import ShotNotFoundError
from app.services.workflow_locks import (
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["image-generations"])


def _detail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _raise(exc: Exception) -> None:
    mapping: dict[type[Exception], tuple[int, str, str]] = {
        ShotNotFoundError: (404, "shot_not_found", "Shot was not found."),
        ImageGenerationNotFoundError: (
            404,
            "image_generation_not_found",
            "Image generation task was not found.",
        ),
        ImageNotConfiguredError: (503, "image_not_configured", "Image adapter is not configured."),
        ImageGenerationRetryBlockedError: (
            409,
            "image_generation_retry_blocked",
            "The previous provider result is unknown. Confirm before calling the provider again.",
        ),
        ImageGenerationRetryLimitError: (
            409,
            "image_generation_retry_limit",
            "This image generation task has reached the retry limit.",
        ),
        ImageGenerationConfirmRequiredError: (
            409,
            "image_generation_confirm_required",
            "Confirm before generating another image for this shot.",
        ),
        WorkflowProjectNotFoundError: (404, "project_not_found", "Project was not found."),
        WorkflowProjectArchivedError: (422, "project_archived", "Archived projects cannot be edited."),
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
    "/shots/{shot_id}/image-generations",
    response_model=ImageGenerationTaskResponse,
)
def start_shot_generation_route(
    shot_id: UUID,
    payload: ImageGenerateRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ImageGenerationTaskResponse:
    body = payload or ImageGenerateRequest()
    try:
        return start_shot_generation(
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
    "/shots/{shot_id}/image-generations",
    response_model=ImageGenerationTaskResponse,
)
def read_shot_generation_route(
    shot_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ImageGenerationTaskResponse:
    try:
        return get_shot_generation(session, workspace.id, shot_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.get(
    "/image-generations/{task_id}",
    response_model=ImageGenerationTaskResponse,
)
def read_generation_task_route(
    task_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ImageGenerationTaskResponse:
    try:
        return get_generation_task(session, workspace.id, task_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post(
    "/image-generations/{task_id}/retry",
    response_model=ImageGenerationTaskResponse,
)
def retry_generation_route(
    task_id: UUID,
    payload: ImageRetryRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ImageGenerationTaskResponse:
    body = payload or ImageRetryRequest()
    try:
        return retry_generation(
            session,
            workspace.id,
            task_id,
            body,
            settings=get_settings(),
        )
    except Exception as exc:
        _raise(exc)
        raise
