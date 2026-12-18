"""Append-only human reviews bound to one artifact version.

``apply=true`` changes ``submitted`` to ``accepted`` or ``rejected`` in the
same transaction as the review insert. ``apply=false`` only inserts the row.
This module does not update an existing review or any artifact content column.
"""

from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import ArtifactVersion, ReviewRecord
from app.schemas.review_record import ReviewCreate
from app.services.artifact_versions import ArtifactNotFoundError
from app.services.workflow_locks import lock_content_idea, lock_project, workflow_write

_LOCK_TIMEOUT = "55P03"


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


class ReviewNotApplicableError(Exception):
    pass


class ReviewLockTimeoutError(Exception):
    pass


def list_reviews(
    session: Session,
    workspace_id: UUID,
    artifact_id: UUID,
) -> list[ReviewRecord]:
    artifact = session.scalar(
        select(ArtifactVersion.id).where(
            ArtifactVersion.id == artifact_id,
            ArtifactVersion.workspace_id == workspace_id,
        )
    )
    if artifact is None:
        raise ArtifactNotFoundError
    return list(
        session.scalars(
            select(ReviewRecord)
            .where(
                ReviewRecord.workspace_id == workspace_id,
                ReviewRecord.artifact_version_id == artifact_id,
            )
            .order_by(ReviewRecord.created_at.asc(), ReviewRecord.id.asc())
        ).all()
    )


def create_review(
    session: Session,
    workspace_id: UUID,
    artifact_id: UUID,
    payload: ReviewCreate,
) -> ReviewRecord:
    def _action() -> ReviewRecord:
        found = session.execute(
            select(
                ArtifactVersion.project_id,
                ArtifactVersion.content_idea_id,
            ).where(
                ArtifactVersion.id == artifact_id,
                ArtifactVersion.workspace_id == workspace_id,
            )
        ).first()
        if found is None:
            raise ArtifactNotFoundError
        lock_project(session, workspace_id, found.project_id)
        lock_content_idea(session, workspace_id, found.project_id, found.content_idea_id)
        if payload.apply:
            new_status = "accepted" if payload.decision == "approve" else "rejected"
            result = session.execute(
                update(ArtifactVersion)
                .where(
                    ArtifactVersion.id == artifact_id,
                    ArtifactVersion.workspace_id == workspace_id,
                    ArtifactVersion.project_id == found.project_id,
                    ArtifactVersion.status == "submitted",
                )
                .values(status=new_status, updated_at=func.now())
            )
            if result.rowcount != 1:
                raise ReviewNotApplicableError
        record = ReviewRecord(
            workspace_id=workspace_id,
            project_id=found.project_id,
            artifact_version_id=artifact_id,
            workflow_instance_id=None,
            source_step_run_id=None,
            decision=payload.decision,
            comment=payload.comment,
            reviewer_kind="human",
            reviewer_role=payload.reviewer_role,
            reviewer_ref="local",
        )
        session.add(record)
        session.flush()
        return record

    try:
        with workflow_write(session):
            return _action()
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise ReviewLockTimeoutError from exc
        raise
