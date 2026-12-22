"""Shot breakdown routes. Workspace comes from the local studio."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace, reject_client_workspace_id
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Workspace
from app.schemas.shot_breakdown import (
    AssetShotLinkResponse,
    ShotAssetLinkRequest,
    ShotBreakdownRequest,
    ShotBreakdownResponse,
    ShotCreateRequest,
    ShotReorderRequest,
    ShotResponse,
    ShotUpdateRequest,
)
from app.services.ai_adapter import (
    AiNotConfiguredError,
    AiProviderError,
    AiResponseInvalidError,
)
from app.services.prompt_files import (
    PromptAccessError,
    PromptEncodingError,
    PromptFileTypeError,
    PromptNotFoundError,
    PromptPathInvalidError,
    PromptRootError,
    PromptSymlinkError,
    PromptTooLargeError,
)
from app.services.shot_breakdown import (
    ScriptNotAcceptedError,
    ShotAssetMismatchError,
    ShotBreakdownNotFoundError,
    ShotBreakdownProtectedError,
    ShotLinkedError,
    ShotNotFoundError,
    ShotReorderInvalidError,
    ShotUpdateEmptyError,
    add_shot,
    create_or_replace_breakdown,
    delete_shot,
    get_breakdown_for_script,
    link_shot_asset,
    list_asset_shots,
    reorder_shots,
    unlink_shot_asset,
    update_shot,
)
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["shots"])


def _detail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _raise(exc: Exception) -> None:
    mapping: dict[type[Exception], tuple[int, str, str]] = {
        ShotBreakdownNotFoundError: (404, "shot_breakdown_not_found", "Shot breakdown was not found."),
        ShotNotFoundError: (404, "shot_not_found", "Shot was not found."),
        ScriptNotAcceptedError: (422, "script_not_accepted", "Only an accepted script can be broken into shots."),
        ShotBreakdownProtectedError: (
            409,
            "shot_breakdown_protected",
            "Existing edits or linked assets cannot be replaced without confirmation.",
        ),
        ShotLinkedError: (409, "shot_has_linked_assets", "Unlink assets before deleting this shot."),
        ShotAssetMismatchError: (422, "shot_asset_mismatch", "Asset does not belong to this shot."),
        ShotReorderInvalidError: (422, "shot_reorder_invalid", "Shot order is invalid."),
        ShotUpdateEmptyError: (422, "shot_update_empty", "Shot update is empty."),
        WorkflowIdeaNotFoundError: (404, "content_idea_not_found", "Content idea was not found."),
        WorkflowProjectNotFoundError: (404, "project_not_found", "Project was not found."),
        WorkflowIdeaArchivedError: (422, "content_idea_archived", "Archived ideas cannot be edited."),
        WorkflowProjectArchivedError: (422, "project_archived", "Archived projects cannot be edited."),
        AiNotConfiguredError: (503, "ai_not_configured", "AI adapter is not configured."),
        AiProviderError: (502, "ai_provider_error", "AI provider request failed."),
        AiResponseInvalidError: (502, "ai_response_invalid", "AI response is invalid."),
        PromptRootError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
        PromptNotFoundError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
        PromptAccessError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
        PromptEncodingError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
        PromptFileTypeError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
        PromptPathInvalidError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
        PromptSymlinkError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
        PromptTooLargeError: (503, "prompt_root_unavailable", "Prompt root is unavailable."),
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


def _prompt_fd(request: Request) -> int:
    root_fd = getattr(request.app.state, "prompt_root_fd", None)
    if not isinstance(root_fd, int) or isinstance(root_fd, bool) or root_fd < 0:
        raise _detail(503, "prompt_root_unavailable", "Prompt root is unavailable.")
    return root_fd


@router.get(
    "/artifact-versions/{artifact_id}/shot-breakdown",
    response_model=ShotBreakdownResponse,
)
def read_shot_breakdown_route(
    artifact_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ShotBreakdownResponse:
    try:
        breakdown = get_breakdown_for_script(session, workspace.id, artifact_id)
    except Exception as exc:
        _raise(exc)
        raise
    if breakdown is None:
        raise _detail(404, "shot_breakdown_not_found", "Shot breakdown was not found.")
    return breakdown


@router.post(
    "/artifact-versions/{artifact_id}/shot-breakdown",
    response_model=ShotBreakdownResponse,
)
def create_shot_breakdown_route(
    artifact_id: UUID,
    request: Request,
    payload: ShotBreakdownRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ShotBreakdownResponse:
    body = payload or ShotBreakdownRequest()
    try:
        return create_or_replace_breakdown(
            session,
            workspace.id,
            artifact_id,
            body,
            settings=get_settings(),
            prompt_root_fd=_prompt_fd(request),
        )
    except Exception as exc:
        _raise(exc)
        raise


@router.post("/shot-breakdowns/{breakdown_id}/shots", response_model=ShotBreakdownResponse)
def add_shot_route(
    breakdown_id: UUID,
    payload: ShotCreateRequest,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ShotBreakdownResponse:
    try:
        return add_shot(session, workspace.id, breakdown_id, payload)
    except Exception as exc:
        _raise(exc)
        raise


@router.post("/shot-breakdowns/{breakdown_id}/reorder", response_model=ShotBreakdownResponse)
def reorder_shots_route(
    breakdown_id: UUID,
    payload: ShotReorderRequest,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ShotBreakdownResponse:
    try:
        return reorder_shots(session, workspace.id, breakdown_id, payload.shot_ids)
    except Exception as exc:
        _raise(exc)
        raise


@router.patch("/shots/{shot_id}", response_model=ShotResponse)
def update_shot_route(
    shot_id: UUID,
    payload: ShotUpdateRequest,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ShotResponse:
    try:
        return update_shot(session, workspace.id, shot_id, payload)
    except Exception as exc:
        _raise(exc)
        raise


@router.delete("/shots/{shot_id}", response_model=ShotBreakdownResponse)
def delete_shot_route(
    shot_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ShotBreakdownResponse:
    try:
        return delete_shot(session, workspace.id, shot_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.post("/shots/{shot_id}/assets", response_model=ShotResponse)
def link_shot_asset_route(
    shot_id: UUID,
    payload: ShotAssetLinkRequest,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ShotResponse:
    try:
        return link_shot_asset(session, workspace.id, shot_id, payload)
    except Exception as exc:
        _raise(exc)
        raise


@router.delete("/shots/{shot_id}/assets/{asset_id}", response_model=ShotResponse)
def unlink_shot_asset_route(
    shot_id: UUID,
    asset_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_client_workspace_id),
    __: None = Depends(reject_body_workspace_id),
) -> ShotResponse:
    try:
        return unlink_shot_asset(session, workspace.id, shot_id, asset_id)
    except Exception as exc:
        _raise(exc)
        raise


@router.get("/assets/{asset_id}/shots", response_model=list[AssetShotLinkResponse])
def list_asset_shots_route(
    asset_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> list[AssetShotLinkResponse]:
    return list_asset_shots(session, workspace.id, asset_id)
