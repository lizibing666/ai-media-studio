"""Workflow definition routes. Workspace comes from the local studio, not the client."""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.db.session import get_db
from app.models import Workspace
from app.schemas.workflow_definition import (
    EmptyCommand,
    WorkflowDefinitionCreate,
    WorkflowDefinitionDetailResponse,
    WorkflowDefinitionListResponse,
    WorkflowDefinitionResponse,
    WorkflowDefinitionUpdate,
    WorkflowStepResponse,
    WorkflowStepsReplace,
)
from app.services.workflow_definitions import (
    WorkflowDefinitionDetail,
    WorkflowDefinitionEmptyError,
    WorkflowDefinitionInUseError,
    WorkflowDefinitionInvalidError,
    WorkflowDefinitionLockTimeoutError,
    WorkflowDefinitionNotDraftError,
    WorkflowDefinitionPublishedConflictError,
    WorkflowDefinitionStatusError,
    WorkflowDefinitionUpdateEmptyError,
    WorkflowDefinitionVersionConflictError,
    WorkflowStepConflictError,
    WorkflowStepInvalidError,
    archive_workflow_definition,
    create_workflow_definition,
    create_workflow_definition_version,
    get_workflow_definition,
    list_workflow_definitions,
    publish_workflow_definition,
    replace_workflow_steps,
    update_workflow_definition,
)
from app.services.workflow_locks import WorkflowDefinitionNotFoundError

router = APIRouter(prefix="/workflow-definitions", tags=["workflow-definitions"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={
            "code": "workflow_definition_not_found",
            "message": "Workflow definition not found.",
        },
    )


def _not_draft() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_not_draft",
            "message": "Only draft workflow definitions can be edited.",
        },
    )


def _status_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_status_invalid",
            "message": "Workflow definition status does not allow this change.",
        },
    )


def _empty() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_empty",
            "message": "A workflow definition must contain at least one step.",
        },
    )


def _invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_invalid",
            "message": "Workflow definition fields are not valid.",
        },
    )


def _in_use() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_in_use",
            "message": "A referenced workflow definition cannot be edited.",
        },
    )


def _update_empty() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workflow_definition_update_empty",
            "message": "At least one of title or description is required.",
        },
    )


def _version_conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": "workflow_definition_version_conflict",
            "message": "Workflow definition version already exists.",
        },
    )


def _published_conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": "workflow_definition_published_conflict",
            "message": "This slug already has a published version.",
        },
    )


def _step_invalid() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "workflow_step_invalid", "message": "Workflow steps are not valid."},
    )


def _step_conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": "workflow_step_conflict", "message": "Workflow steps conflict."},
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


def _detail_response(detail: WorkflowDefinitionDetail) -> WorkflowDefinitionDetailResponse:
    body = WorkflowDefinitionResponse.model_validate(detail.definition).model_dump()
    return WorkflowDefinitionDetailResponse(
        **body,
        steps=[WorkflowStepResponse.model_validate(step) for step in detail.steps],
    )


@router.post("", response_model=WorkflowDefinitionResponse, status_code=201)
def create_workflow_definition_route(
    payload: WorkflowDefinitionCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> WorkflowDefinitionResponse:
    try:
        definition = create_workflow_definition(session, workspace.id, payload)
    except WorkflowDefinitionInvalidError:
        raise _invalid() from None
    except WorkflowDefinitionVersionConflictError:
        raise _version_conflict() from None
    except WorkflowDefinitionLockTimeoutError:
        raise _lock_timeout() from None
    return WorkflowDefinitionResponse.model_validate(definition)


@router.get("", response_model=WorkflowDefinitionListResponse)
def list_workflow_definitions_route(
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    slug: str | None = Query(default=None, max_length=80),
    status: Literal["draft", "published", "archived"] | None = None,
) -> WorkflowDefinitionListResponse:
    try:
        rows, total = list_workflow_definitions(
            session,
            workspace.id,
            page=page,
            page_size=page_size,
            slug=slug,
            status=status,
        )
    except WorkflowDefinitionStatusError:
        raise _status_invalid() from None
    return WorkflowDefinitionListResponse(
        items=[WorkflowDefinitionResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{definition_id}", response_model=WorkflowDefinitionDetailResponse)
def get_workflow_definition_route(
    definition_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> WorkflowDefinitionDetailResponse:
    try:
        detail = get_workflow_definition(session, workspace.id, definition_id)
    except WorkflowDefinitionNotFoundError:
        raise _not_found() from None
    return _detail_response(detail)


@router.patch("/{definition_id}", response_model=WorkflowDefinitionResponse)
def update_workflow_definition_route(
    definition_id: UUID,
    payload: WorkflowDefinitionUpdate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> WorkflowDefinitionResponse:
    try:
        definition = update_workflow_definition(session, workspace.id, definition_id, payload)
    except WorkflowDefinitionNotFoundError:
        raise _not_found() from None
    except WorkflowDefinitionNotDraftError:
        raise _not_draft() from None
    except WorkflowDefinitionInUseError:
        raise _in_use() from None
    except WorkflowDefinitionUpdateEmptyError:
        raise _update_empty() from None
    except WorkflowDefinitionLockTimeoutError:
        raise _lock_timeout() from None
    return WorkflowDefinitionResponse.model_validate(definition)


@router.put("/{definition_id}/steps", response_model=WorkflowDefinitionDetailResponse)
def replace_workflow_steps_route(
    definition_id: UUID,
    payload: WorkflowStepsReplace,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> WorkflowDefinitionDetailResponse:
    try:
        detail = replace_workflow_steps(session, workspace.id, definition_id, payload)
    except WorkflowDefinitionNotFoundError:
        raise _not_found() from None
    except WorkflowDefinitionNotDraftError:
        raise _not_draft() from None
    except WorkflowDefinitionInUseError:
        raise _in_use() from None
    except WorkflowStepInvalidError:
        raise _step_invalid() from None
    except WorkflowStepConflictError:
        raise _step_conflict() from None
    except WorkflowDefinitionLockTimeoutError:
        raise _lock_timeout() from None
    return _detail_response(detail)


@router.post("/{definition_id}/publish", response_model=WorkflowDefinitionResponse)
def publish_workflow_definition_route(
    definition_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
    __: EmptyCommand | None = None,
) -> WorkflowDefinitionResponse:
    try:
        definition = publish_workflow_definition(session, workspace.id, definition_id)
    except WorkflowDefinitionNotFoundError:
        raise _not_found() from None
    except WorkflowDefinitionEmptyError:
        raise _empty() from None
    except WorkflowDefinitionStatusError:
        raise _status_invalid() from None
    except WorkflowDefinitionPublishedConflictError:
        raise _published_conflict() from None
    except WorkflowDefinitionLockTimeoutError:
        raise _lock_timeout() from None
    return WorkflowDefinitionResponse.model_validate(definition)


@router.post("/{definition_id}/archive", response_model=WorkflowDefinitionResponse)
def archive_workflow_definition_route(
    definition_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
    __: EmptyCommand | None = None,
) -> WorkflowDefinitionResponse:
    try:
        definition = archive_workflow_definition(session, workspace.id, definition_id)
    except WorkflowDefinitionNotFoundError:
        raise _not_found() from None
    except WorkflowDefinitionStatusError:
        raise _status_invalid() from None
    except WorkflowDefinitionLockTimeoutError:
        raise _lock_timeout() from None
    return WorkflowDefinitionResponse.model_validate(definition)


@router.post(
    "/{definition_id}/new-version",
    response_model=WorkflowDefinitionDetailResponse,
    status_code=201,
)
def create_workflow_definition_version_route(
    definition_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
    __: EmptyCommand | None = None,
) -> WorkflowDefinitionDetailResponse:
    try:
        detail = create_workflow_definition_version(session, workspace.id, definition_id)
    except WorkflowDefinitionNotFoundError:
        raise _not_found() from None
    except WorkflowDefinitionVersionConflictError:
        raise _version_conflict() from None
    except WorkflowStepConflictError:
        raise _step_conflict() from None
    except WorkflowDefinitionLockTimeoutError:
        raise _lock_timeout() from None
    return _detail_response(detail)
