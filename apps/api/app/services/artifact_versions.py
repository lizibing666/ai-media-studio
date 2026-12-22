"""Allocate the next immutable artifact version under the idea row lock.

Callers that already hold the project and idea locks may call this inside
``workflow_write``. This module is the only place that chooses ``version`` and
``parent_version_id``.
"""

import hashlib
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import ArtifactVersion, ContentIdea, Project
from app.schemas.artifact_version import ArtifactVersionCreate
from app.services.workflow_locks import (
    WorkflowIdeaNotFoundError,
    lock_content_idea,
    lock_project,
    workflow_write,
)

_LOGICAL = "uq_artifact_versions_logical"
_LOCK_TIMEOUT = "55P03"


class ArtifactChecksumError(Exception):
    pass


class ArtifactVersionConflictError(Exception):
    pass


class ArtifactLockTimeoutError(Exception):
    pass


class ArtifactNotFoundError(Exception):
    pass


class ArtifactNotDraftError(Exception):
    pass


def _sqlstate(exc: BaseException) -> str | None:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        origin = getattr(current, "orig", None)
        if isinstance(origin, BaseException):
            state = getattr(origin, "sqlstate", None)
            if isinstance(state, str):
                return state
            current = origin
            continue
        state = getattr(current, "sqlstate", None)
        if isinstance(state, str):
            return state
        current = current.__cause__ or current.__context__
    return None


def _constraint_name(exc: IntegrityError) -> str | None:
    origin = getattr(exc, "orig", None)
    diag = getattr(origin, "diag", None)
    name = getattr(diag, "constraint_name", None)
    if isinstance(name, str) and name:
        return name
    text = str(origin or "")
    if _LOGICAL in text:
        return _LOGICAL
    return None


def create_artifact_version(
    session: Session,
    workspace_id: UUID,
    *,
    project_id: UUID,
    content_idea_id: UUID,
    workflow_instance_id: UUID | None,
    producing_step_run_id: UUID | None,
    payload: ArtifactVersionCreate,
) -> ArtifactVersion:
    """Insert the next version of one logical artifact.

    The service assigns ``version`` and ``parent_version_id``. A supplied
    checksum must match the body. Content columns are not updated after insert.
    """

    if payload.content_sha256 is not None:
        digest = hashlib.sha256(payload.body.encode("utf-8")).hexdigest()
        if digest != payload.content_sha256:
            raise ArtifactChecksumError

    def _action() -> ArtifactVersion:
        lock_project(session, workspace_id, project_id)
        lock_content_idea(session, workspace_id, project_id, content_idea_id)
        current = session.execute(
            select(ArtifactVersion.id, ArtifactVersion.version)
            .where(
                ArtifactVersion.workspace_id == workspace_id,
                ArtifactVersion.content_idea_id == content_idea_id,
                ArtifactVersion.artifact_type == payload.artifact_type,
                ArtifactVersion.artifact_key == payload.artifact_key,
            )
            .order_by(ArtifactVersion.version.desc())
            .limit(1)
        ).first()
        version = 1 if current is None else int(current.version) + 1
        parent_id = None if current is None else current.id
        artifact = ArtifactVersion(
            workspace_id=workspace_id,
            project_id=project_id,
            content_idea_id=content_idea_id,
            workflow_instance_id=workflow_instance_id,
            producing_step_run_id=producing_step_run_id,
            artifact_type=payload.artifact_type,
            artifact_key=payload.artifact_key,
            version=version,
            title=payload.title,
            content_format=payload.content_format,
            body=payload.body,
            content_sha256=payload.content_sha256,
            parent_version_id=parent_id,
            status="draft",
        )
        session.add(artifact)
        try:
            session.flush()
        except IntegrityError as exc:
            if _constraint_name(exc) == _LOGICAL:
                raise ArtifactVersionConflictError from exc
            raise
        return artifact

    try:
        with workflow_write(session):
            return _action()
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise ArtifactLockTimeoutError from exc
        raise


def create_shot_image_artifact(
    session: Session,
    workspace_id: UUID,
    *,
    project_id: UUID,
    content_idea_id: UUID,
    asset_id: UUID,
    title: str,
) -> ArtifactVersion:
    """Insert the next shot-image version bound to one stored asset."""

    artifact_key = f"asset-{asset_id}"

    def _action() -> ArtifactVersion:
        lock_project(session, workspace_id, project_id)
        lock_content_idea(session, workspace_id, project_id, content_idea_id)
        current = session.execute(
            select(ArtifactVersion.id, ArtifactVersion.version)
            .where(
                ArtifactVersion.workspace_id == workspace_id,
                ArtifactVersion.content_idea_id == content_idea_id,
                ArtifactVersion.artifact_type == "shot_image",
                ArtifactVersion.artifact_key == artifact_key,
            )
            .order_by(ArtifactVersion.version.desc())
            .limit(1)
        ).first()
        version = 1 if current is None else int(current.version) + 1
        parent_id = None if current is None else current.id
        artifact = ArtifactVersion(
            workspace_id=workspace_id,
            project_id=project_id,
            content_idea_id=content_idea_id,
            workflow_instance_id=None,
            producing_step_run_id=None,
            artifact_type="shot_image",
            artifact_key=artifact_key,
            version=version,
            title=title,
            content_format=None,
            body=None,
            content_sha256=None,
            asset_id=asset_id,
            parent_version_id=parent_id,
            status="draft",
        )
        session.add(artifact)
        try:
            session.flush()
        except IntegrityError as exc:
            if _constraint_name(exc) == _LOGICAL:
                raise ArtifactVersionConflictError from exc
            raise
        return artifact

    try:
        with workflow_write(session):
            return _action()
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise ArtifactLockTimeoutError from exc
        raise


def create_idea_artifact_version(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
    payload: ArtifactVersionCreate,
) -> ArtifactVersion:
    """Create the next version for an idea. The instance and step are empty."""

    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == idea_id,
            ContentIdea.workspace_id == workspace_id,
        )
    )
    if idea is None:
        raise WorkflowIdeaNotFoundError
    return create_artifact_version(
        session,
        workspace_id,
        project_id=idea.project_id,
        content_idea_id=idea.id,
        workflow_instance_id=None,
        producing_step_run_id=None,
        payload=payload,
    )


def get_artifact_version(
    session: Session,
    workspace_id: UUID,
    artifact_id: UUID,
) -> ArtifactVersion:
    artifact = session.scalar(
        select(ArtifactVersion).where(
            ArtifactVersion.id == artifact_id,
            ArtifactVersion.workspace_id == workspace_id,
        )
    )
    if artifact is None:
        raise ArtifactNotFoundError
    return artifact


def list_artifact_versions(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
    *,
    artifact_type: str | None,
    artifact_key: str | None,
    page: int,
    page_size: int,
) -> tuple[list[ArtifactVersion], int]:
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == idea_id,
            ContentIdea.workspace_id == workspace_id,
        )
    )
    if idea is None:
        raise WorkflowIdeaNotFoundError
    filters = [
        ArtifactVersion.workspace_id == workspace_id,
        ArtifactVersion.content_idea_id == idea.id,
        ArtifactVersion.project_id == idea.project_id,
    ]
    if artifact_type is not None:
        filters.append(ArtifactVersion.artifact_type == artifact_type)
    if artifact_key is not None:
        filters.append(ArtifactVersion.artifact_key == artifact_key)
    total = session.scalar(select(func.count()).select_from(ArtifactVersion).where(*filters)) or 0
    rows = list(
        session.scalars(
            select(ArtifactVersion)
            .where(*filters)
            .order_by(
                ArtifactVersion.artifact_type.asc(),
                ArtifactVersion.artifact_key.asc(),
                ArtifactVersion.version.asc(),
                ArtifactVersion.id.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return rows, int(total)


def list_workspace_review_queue(
    session: Session,
    workspace_id: UUID,
    *,
    page: int,
    page_size: int,
) -> tuple[list[tuple[ArtifactVersion, str, str]], int]:
    """Submitted artifacts across the local workspace, newest submission first."""

    filters = [
        ArtifactVersion.workspace_id == workspace_id,
        ArtifactVersion.status == "submitted",
    ]
    total = session.scalar(select(func.count()).select_from(ArtifactVersion).where(*filters)) or 0
    rows = session.execute(
        select(ArtifactVersion, Project.title, ContentIdea.title)
        .join(
            Project,
            (Project.id == ArtifactVersion.project_id)
            & (Project.workspace_id == ArtifactVersion.workspace_id),
        )
        .join(
            ContentIdea,
            (ContentIdea.id == ArtifactVersion.content_idea_id)
            & (ContentIdea.workspace_id == ArtifactVersion.workspace_id),
        )
        .where(*filters)
        .order_by(ArtifactVersion.updated_at.desc(), ArtifactVersion.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [(row[0], row[1], row[2]) for row in rows], int(total)


def submit_artifact_version(
    session: Session,
    workspace_id: UUID,
    artifact_id: UUID,
) -> ArtifactVersion:
    """Move one draft to submitted. Content columns stay unchanged."""

    def _action() -> ArtifactVersion:
        found = session.execute(
            select(ArtifactVersion.project_id, ArtifactVersion.content_idea_id).where(
                ArtifactVersion.id == artifact_id,
                ArtifactVersion.workspace_id == workspace_id,
            )
        ).first()
        if found is None:
            raise ArtifactNotFoundError
        lock_project(session, workspace_id, found.project_id)
        lock_content_idea(session, workspace_id, found.project_id, found.content_idea_id)
        result = session.execute(
            update(ArtifactVersion)
            .where(
                ArtifactVersion.id == artifact_id,
                ArtifactVersion.workspace_id == workspace_id,
                ArtifactVersion.status == "draft",
            )
            .values(status="submitted", updated_at=func.now())
        )
        if result.rowcount != 1:
            raise ArtifactNotDraftError
        artifact = session.get(ArtifactVersion, artifact_id)
        if artifact is None:
            raise ArtifactNotFoundError
        session.refresh(artifact)
        return artifact

    try:
        with workflow_write(session):
            return _action()
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise ArtifactLockTimeoutError from exc
        raise
