"""Allocate the next immutable artifact version under the idea row lock.

Callers that already hold the project and idea locks may call this inside
``workflow_write``. This module is the only place that chooses ``version`` and
``parent_version_id``.
"""

import hashlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import ArtifactVersion
from app.schemas.artifact_version import ArtifactVersionCreate
from app.services.workflow_locks import lock_content_idea, lock_project, workflow_write

_LOGICAL = "uq_artifact_versions_logical"
_LOCK_TIMEOUT = "55P03"


class ArtifactChecksumError(Exception):
    pass


class ArtifactVersionConflictError(Exception):
    pass


class ArtifactLockTimeoutError(Exception):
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
