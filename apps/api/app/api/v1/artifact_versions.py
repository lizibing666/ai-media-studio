"""Artifact version and human review routes."""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.db.session import get_db
from app.models import Workspace
from app.schemas.artifact_version import (
    ArtifactVersionCreate,
    ArtifactVersionListResponse,
    ArtifactVersionResponse,
    ReviewQueueItem,
    ReviewQueueListResponse,
    StrictEmpty,
)
from app.schemas.review_record import ReviewCreate, ReviewListResponse, ReviewResponse
from app.services.artifact_versions import (
    ArtifactChecksumError,
    ArtifactLockTimeoutError,
    ArtifactNotDraftError,
    ArtifactNotFoundError,
    ArtifactVersionConflictError,
    create_idea_artifact_version,
    get_artifact_version,
    list_artifact_versions,
    list_workspace_review_queue,
    submit_artifact_version,
)
from app.services.review_records import (
    ReviewLockTimeoutError,
    ReviewNotApplicableError,
    create_review,
    list_reviews,
)
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

router = APIRouter(tags=["artifact-versions"])

ArtifactTypeQuery = Literal[
    "topic_brief",
    "research_report",
    "script",
    "storyboard",
    "voiceover_script",
    "shot_image",
]


def _not_found(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": code, "message": message})


def _invalid(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": code, "message": message})


def _conflict(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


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


def _map(exc: Exception) -> HTTPException:
    if isinstance(exc, ArtifactNotFoundError):
        return _not_found("artifact_version_not_found", "Artifact version not found.")
    if isinstance(exc, (WorkflowIdeaNotFoundError, WorkflowProjectNotFoundError)):
        return _not_found("content_idea_not_found", "Content idea not found.")
    if isinstance(exc, WorkflowProjectArchivedError):
        return _invalid("project_archived", "Archived projects cannot accept artifact changes.")
    if isinstance(exc, WorkflowIdeaArchivedError):
        return _invalid("content_idea_archived", "Archived content ideas cannot accept artifact changes.")
    if isinstance(exc, ArtifactNotDraftError):
        return _invalid("artifact_not_draft", "Only a draft artifact can be submitted.")
    if isinstance(exc, ReviewNotApplicableError):
        return _invalid("artifact_not_submitted", "Only a submitted artifact can apply a review.")
    if isinstance(exc, ArtifactChecksumError):
        return _invalid("artifact_checksum_mismatch", "Artifact checksum does not match the body.")
    if isinstance(exc, ArtifactVersionConflictError):
        return _conflict("artifact_version_conflict", "Artifact version conflict.")
    if isinstance(exc, (ArtifactLockTimeoutError, ReviewLockTimeoutError)):
        return _conflict("lock_timeout", "The row lock timed out.")
    raise exc


@router.post(
    "/content-ideas/{idea_id}/artifact-versions",
    response_model=ArtifactVersionResponse,
    status_code=201,
)
def create_artifact_route(
    idea_id: UUID,
    payload: ArtifactVersionCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ArtifactVersionResponse:
    try:
        artifact = create_idea_artifact_version(session, workspace.id, idea_id, payload)
    except Exception as exc:
        raise _map(exc) from None
    return ArtifactVersionResponse.model_validate(artifact)


@router.get(
    "/content-ideas/{idea_id}/artifact-versions",
    response_model=ArtifactVersionListResponse,
)
def list_artifacts_route(
    idea_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    artifact_type: ArtifactTypeQuery | None = None,
    artifact_key: str | None = Query(default=None, min_length=1, max_length=80),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ArtifactVersionListResponse:
    try:
        rows, total = list_artifact_versions(
            session,
            workspace.id,
            idea_id,
            artifact_type=artifact_type,
            artifact_key=artifact_key,
            page=page,
            page_size=page_size,
        )
    except WorkflowIdeaNotFoundError:
        raise _not_found("content_idea_not_found", "Content idea not found.") from None
    return ArtifactVersionListResponse(
        items=[ArtifactVersionResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/artifact-versions", response_model=ReviewQueueListResponse)
def list_review_queue_route(
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Literal["submitted"] = Query(default="submitted"),
) -> ReviewQueueListResponse:
    del status
    rows, total = list_workspace_review_queue(
        session,
        workspace.id,
        page=page,
        page_size=page_size,
    )
    return ReviewQueueListResponse(
        items=[
            ReviewQueueItem(
                id=artifact.id,
                project_id=artifact.project_id,
                project_title=project_title,
                content_idea_id=artifact.content_idea_id,
                idea_title=idea_title,
                version=artifact.version,
                artifact_type=artifact.artifact_type,
                artifact_key=artifact.artifact_key,
                title=artifact.title,
                asset_id=artifact.asset_id,
                status="submitted",
                created_at=artifact.created_at,
                updated_at=artifact.updated_at,
            )
            for artifact, project_title, idea_title in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/artifact-versions/{artifact_id}", response_model=ArtifactVersionResponse)
def get_artifact_route(
    artifact_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ArtifactVersionResponse:
    try:
        artifact = get_artifact_version(session, workspace.id, artifact_id)
    except ArtifactNotFoundError:
        raise _not_found("artifact_version_not_found", "Artifact version not found.") from None
    return ArtifactVersionResponse.model_validate(artifact)


@router.post("/artifact-versions/{artifact_id}/submit", response_model=ArtifactVersionResponse)
def submit_artifact_route(
    artifact_id: UUID,
    payload: StrictEmpty | None = None,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ArtifactVersionResponse:
    del payload
    try:
        artifact = submit_artifact_version(session, workspace.id, artifact_id)
    except Exception as exc:
        raise _map(exc) from None
    return ArtifactVersionResponse.model_validate(artifact)


@router.post(
    "/artifact-versions/{artifact_id}/reviews",
    response_model=ReviewResponse,
    status_code=201,
)
def create_review_route(
    artifact_id: UUID,
    payload: ReviewCreate,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> ReviewResponse:
    try:
        record = create_review(session, workspace.id, artifact_id, payload)
    except Exception as exc:
        raise _map(exc) from None
    return ReviewResponse.model_validate(record)


@router.get("/artifact-versions/{artifact_id}/reviews", response_model=ReviewListResponse)
def list_reviews_route(
    artifact_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ReviewListResponse:
    try:
        rows = list_reviews(session, workspace.id, artifact_id)
    except ArtifactNotFoundError:
        raise _not_found("artifact_version_not_found", "Artifact version not found.") from None
    return ReviewListResponse(items=[ReviewResponse.model_validate(row) for row in rows])
