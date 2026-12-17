"""Video task commands scoped to one workspace."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import VideoTask
from app.schemas.video_task import VideoTaskCreate, VideoTaskUpdate
from app.services.projects import ProjectNotFoundError, get_project, lock_project

_CANCELLABLE = frozenset({"draft", "queued", "running", "failed"})


class TaskNotFoundError(Exception):
    pass


class ProjectArchivedError(Exception):
    pass


class TaskUpdateEmptyError(Exception):
    pass


class TaskStatusInvalidError(Exception):
    pass


class TaskStatusTransitionError(Exception):
    pass


def _like_pattern(keyword: str) -> str:
    escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _flush_task(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise


def get_task(session: Session, workspace_id: UUID, task_id: UUID) -> VideoTask:
    task = session.scalar(
        select(VideoTask).where(
            VideoTask.id == task_id,
            VideoTask.workspace_id == workspace_id,
        )
    )
    if task is None:
        raise TaskNotFoundError
    return task


def lock_task(session: Session, workspace_id: UUID, task_id: UUID) -> VideoTask:
    task = session.scalar(
        select(VideoTask)
        .where(
            VideoTask.id == task_id,
            VideoTask.workspace_id == workspace_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise TaskNotFoundError
    return task


def create_task(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    payload: VideoTaskCreate,
) -> VideoTask:
    if payload.status != "draft":
        raise TaskStatusInvalidError
    project = get_project(session, workspace_id, project_id)
    if project.status == "archived":
        raise ProjectArchivedError
    task = VideoTask(
        workspace_id=workspace_id,
        project_id=project.id,
        title=payload.title,
        assignee_role=payload.assignee_role,
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    session.add(task)
    _flush_task(session)
    return task


def list_tasks(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
    keyword: str | None,
) -> tuple[list[VideoTask], int]:
    get_project(session, workspace_id, project_id)
    filters = [
        VideoTask.workspace_id == workspace_id,
        VideoTask.project_id == project_id,
    ]
    if status is None:
        filters.append(VideoTask.status != "cancelled")
    else:
        filters.append(VideoTask.status == status)
    if keyword:
        pattern = _like_pattern(keyword.strip())
        if pattern != "%%":
            filters.append(VideoTask.title.ilike(pattern, escape="\\"))
    total = session.scalar(select(func.count()).select_from(VideoTask).where(*filters)) or 0
    rows = session.scalars(
        select(VideoTask)
        .where(*filters)
        .order_by(VideoTask.created_at.desc(), VideoTask.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def update_task(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    payload: VideoTaskUpdate,
) -> VideoTask:
    changes = payload.changes()
    if not changes:
        raise TaskUpdateEmptyError
    task = get_task(session, workspace_id, task_id)
    for field in ("title", "assignee_role"):
        if field in changes:
            setattr(task, field, changes[field])
    _flush_task(session)
    return task


def archive_task(session: Session, workspace_id: UUID, task_id: UUID) -> VideoTask:
    project_id = session.scalar(
        select(VideoTask.project_id).where(
            VideoTask.id == task_id,
            VideoTask.workspace_id == workspace_id,
        )
    )
    if project_id is None:
        raise TaskNotFoundError
    try:
        project = lock_project(session, workspace_id, project_id)
    except ProjectNotFoundError:
        raise TaskNotFoundError from None
    task = lock_task(session, workspace_id, task_id)
    if task.project_id != project.id or project.workspace_id != workspace_id:
        raise TaskNotFoundError
    if task.status == "cancelled":
        return task
    if task.status not in _CANCELLABLE:
        raise TaskStatusTransitionError
    task.status = "cancelled"
    task.status_changed_at = datetime.now(UTC)
    _flush_task(session)
    return task
