"""Content idea routes. Workspace comes from the local studio, not the client."""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.db.session import get_db
from app.models import Workspace
from app.core.config import get_settings
from app.schemas.artifact_version import ArtifactVersionResponse
from app.schemas.content_idea import (
    ContentIdeaCreate,
    ContentIdeaListResponse,
    ContentIdeaResponse,
    ContentIdeaUpdate,
)
from app.schemas.script_generation import ScriptGenerateRequest
from app.services.ai_adapter import (
    AiNotConfiguredError,
    AiProviderError,
    AiResponseInvalidError,
)
from app.services.artifact_versions import (
    ArtifactChecksumError,
    ArtifactLockTimeoutError,
    ArtifactVersionConflictError,
)
from app.services.content_ideas import (
    ContentIdeaLockTimeoutError,
    ContentIdeaStatusInvalidError,
    ContentIdeaUpdateEmptyError,
    archive_content_idea,
    create_content_idea,
    get_content_idea,
    list_content_ideas,
    update_content_idea,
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
from app.services.script_generation import ScriptTooLongError, generate_script
from app.services.projects import ProjectNotFoundError
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["content-ideas"])


def _project_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "project_not_found", "message": "Project not found."},
    )


def _idea_not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "content_idea_not_found", "message": "Content idea not found."},
    )


def _project_archived() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "project_archived",
            "message": "Archived projects cannot accept content idea changes.",
        },
    )


def _idea_archived() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "content_idea_archived",
            "message": "Archived content ideas cannot be changed.",
        },
    )


def _status_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "content_idea_status_invalid", "message": "Content idea status is not allowed."},
    )


def _update_empty() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "content_idea_update_empty",
            "message": "At least one of title or brief is required.",
        },
    )


def _lock_timeout() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": "lock_timeout", "message": "The row lock timed out."},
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
    "/projects/{project_id}/content-ideas",
    response_model=ContentIdeaResponse,
    status_code=201,
)
def create_content_idea_route(
    project_id: UUID,
    payload: ContentIdeaCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ContentIdeaResponse:
    try:
        idea = create_content_idea(session, workspace.id, project_id, payload)
    except ContentIdeaStatusInvalidError:
        raise _status_invalid() from None
    except (ProjectNotFoundError, WorkflowProjectNotFoundError):
        raise _project_not_found() from None
    except WorkflowProjectArchivedError:
        raise _project_archived() from None
    except ContentIdeaLockTimeoutError:
        raise _lock_timeout() from None
    return ContentIdeaResponse.model_validate(idea)


@router.get(
    "/projects/{project_id}/content-ideas",
    response_model=ContentIdeaListResponse,
)
def list_content_ideas_route(
    project_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Literal["draft", "active", "archived"] | None = None,
) -> ContentIdeaListResponse:
    try:
        rows, total = list_content_ideas(
            session,
            workspace.id,
            project_id,
            page=page,
            page_size=page_size,
            status=status,
        )
    except ContentIdeaStatusInvalidError:
        raise _status_invalid() from None
    except ProjectNotFoundError:
        raise _project_not_found() from None
    return ContentIdeaListResponse(
        items=[ContentIdeaResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/content-ideas/{idea_id}", response_model=ContentIdeaResponse)
def get_content_idea_route(
    idea_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ContentIdeaResponse:
    try:
        idea = get_content_idea(session, workspace.id, idea_id)
    except WorkflowIdeaNotFoundError:
        raise _idea_not_found() from None
    return ContentIdeaResponse.model_validate(idea)


@router.patch("/content-ideas/{idea_id}", response_model=ContentIdeaResponse)
def update_content_idea_route(
    idea_id: UUID,
    payload: ContentIdeaUpdate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ContentIdeaResponse:
    try:
        idea = update_content_idea(session, workspace.id, idea_id, payload)
    except WorkflowIdeaNotFoundError:
        raise _idea_not_found() from None
    except (ProjectNotFoundError, WorkflowProjectNotFoundError):
        raise _project_not_found() from None
    except WorkflowProjectArchivedError:
        raise _project_archived() from None
    except WorkflowIdeaArchivedError:
        raise _idea_archived() from None
    except ContentIdeaUpdateEmptyError:
        raise _update_empty() from None
    except ContentIdeaLockTimeoutError:
        raise _lock_timeout() from None
    return ContentIdeaResponse.model_validate(idea)


@router.post(
    "/content-ideas/{idea_id}/scripts/generate",
    response_model=ArtifactVersionResponse,
    status_code=201,
)
def generate_script_route(
    idea_id: UUID,
    request: Request,
    payload: ScriptGenerateRequest | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ArtifactVersionResponse:
    body = payload or ScriptGenerateRequest()
    root_fd = getattr(request.app.state, "prompt_root_fd", None)
    if not isinstance(root_fd, int) or isinstance(root_fd, bool) or root_fd < 0:
        raise HTTPException(
            status_code=503,
            detail={"code": "prompt_root_unavailable", "message": "Prompt root is unavailable."},
        )
    try:
        artifact = generate_script(
            session,
            workspace.id,
            idea_id,
            body,
            settings=get_settings(),
            prompt_root_fd=root_fd,
        )
    except WorkflowIdeaNotFoundError:
        raise _idea_not_found() from None
    except (ProjectNotFoundError, WorkflowProjectNotFoundError):
        raise _project_not_found() from None
    except WorkflowProjectArchivedError:
        raise _project_archived() from None
    except WorkflowIdeaArchivedError:
        raise _idea_archived() from None
    except AiNotConfiguredError:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_not_configured",
                "message": "AI adapter is not configured.",
            },
        ) from None
    except (AiProviderError, AiResponseInvalidError) as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": exc.code, "message": "The model provider did not return a script."},
        ) from None
    except ScriptTooLongError:
        raise HTTPException(
            status_code=502,
            detail={"code": "script_too_long", "message": "The generated script exceeds the body limit."},
        ) from None
    except PromptNotFoundError:
        raise HTTPException(
            status_code=503,
            detail={"code": "prompt_not_found", "message": "Script prompt file was not found."},
        ) from None
    except (
        PromptPathInvalidError,
        PromptSymlinkError,
        PromptFileTypeError,
        PromptEncodingError,
        PromptTooLargeError,
        PromptRootError,
        PromptAccessError,
    ):
        raise HTTPException(
            status_code=503,
            detail={"code": "prompt_unavailable", "message": "Script prompt file is unavailable."},
        ) from None
    except ArtifactChecksumError:
        raise HTTPException(
            status_code=422,
            detail={"code": "artifact_checksum_mismatch", "message": "Artifact checksum does not match the body."},
        ) from None
    except ArtifactVersionConflictError:
        raise HTTPException(
            status_code=409,
            detail={"code": "artifact_version_conflict", "message": "Artifact version conflict."},
        ) from None
    except (ArtifactLockTimeoutError, ContentIdeaLockTimeoutError):
        raise _lock_timeout() from None
    return ArtifactVersionResponse.model_validate(artifact)


@router.post("/content-ideas/{idea_id}/archive", response_model=ContentIdeaResponse)
def archive_content_idea_route(
    idea_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ContentIdeaResponse:
    try:
        idea = archive_content_idea(session, workspace.id, idea_id)
    except WorkflowIdeaNotFoundError:
        raise _idea_not_found() from None
    except (ProjectNotFoundError, WorkflowProjectNotFoundError):
        raise _project_not_found() from None
    except WorkflowProjectArchivedError:
        raise _project_archived() from None
    except WorkflowIdeaArchivedError:
        raise _idea_archived() from None
    except ContentIdeaLockTimeoutError:
        raise _lock_timeout() from None
    return ContentIdeaResponse.model_validate(idea)
