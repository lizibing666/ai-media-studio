"""Content idea commands scoped to the current workspace."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import ContentIdea
from app.schemas.content_idea import ContentIdeaCreate, ContentIdeaUpdate
from app.services.projects import get_project
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
    lock_content_idea,
    lock_project,
    workflow_write,
)

_CREATABLE = frozenset({"draft", "active"})
_STATUSES = frozenset({"draft", "active", "archived"})
_LOCK_TIMEOUT = "55P03"


class ContentIdeaUpdateEmptyError(Exception):
    pass


class ContentIdeaStatusInvalidError(Exception):
    pass


class ContentIdeaLockTimeoutError(Exception):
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


def _write(session: Session, action):
    try:
        with workflow_write(session):
            return action()
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise ContentIdeaLockTimeoutError from exc
        raise


def _project_id(session: Session, workspace_id: UUID, idea_id: UUID) -> UUID:
    project_id = session.scalar(
        select(ContentIdea.project_id).where(
            ContentIdea.id == idea_id,
            ContentIdea.workspace_id == workspace_id,
        )
    )
    if project_id is None:
        raise WorkflowIdeaNotFoundError
    return project_id


def create_content_idea(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    payload: ContentIdeaCreate,
) -> ContentIdea:
    if payload.status not in _CREATABLE:
        raise ContentIdeaStatusInvalidError

    def _action() -> ContentIdea:
        project = lock_project(session, workspace_id, project_id)
        idea = ContentIdea(
            workspace_id=workspace_id,
            project_id=project.id,
            title=payload.title,
            brief=payload.brief,
            status=payload.status,
        )
        session.add(idea)
        session.flush()
        return idea

    return _write(session, _action)


def get_content_idea(session: Session, workspace_id: UUID, idea_id: UUID) -> ContentIdea:
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == idea_id,
            ContentIdea.workspace_id == workspace_id,
        )
    )
    if idea is None:
        raise WorkflowIdeaNotFoundError
    return idea


def list_content_ideas(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
) -> tuple[list[ContentIdea], int]:
    if status is not None and status not in _STATUSES:
        raise ContentIdeaStatusInvalidError
    get_project(session, workspace_id, project_id)
    filters = [
        ContentIdea.workspace_id == workspace_id,
        ContentIdea.project_id == project_id,
    ]
    if status is None:
        filters.append(ContentIdea.status != "archived")
    else:
        filters.append(ContentIdea.status == status)
    total = session.scalar(select(func.count()).select_from(ContentIdea).where(*filters)) or 0
    rows = session.scalars(
        select(ContentIdea)
        .where(*filters)
        .order_by(ContentIdea.created_at.desc(), ContentIdea.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def update_content_idea(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
    payload: ContentIdeaUpdate,
) -> ContentIdea:
    changes = {key: value for key, value in payload.changes().items() if key in {"title", "brief"}}
    if not changes:
        raise ContentIdeaUpdateEmptyError
    project_id = _project_id(session, workspace_id, idea_id)

    def _action() -> ContentIdea:
        lock_project(session, workspace_id, project_id)
        idea = lock_content_idea(session, workspace_id, project_id, idea_id)
        if "title" in changes:
            idea.title = changes["title"]
        if "brief" in changes:
            idea.brief = changes["brief"]
        session.flush()
        return idea

    return _write(session, _action)


def archive_content_idea(session: Session, workspace_id: UUID, idea_id: UUID) -> ContentIdea:
    project_id = _project_id(session, workspace_id, idea_id)

    def _action() -> ContentIdea:
        lock_project(session, workspace_id, project_id)
        try:
            idea = lock_content_idea(session, workspace_id, project_id, idea_id)
        except WorkflowIdeaArchivedError:
            current = session.get(ContentIdea, idea_id)
            if (
                current is None
                or current.workspace_id != workspace_id
                or current.project_id != project_id
            ):
                raise WorkflowIdeaNotFoundError from None
            return current
        idea.status = "archived"
        session.flush()
        return idea

    return _write(session, _action)


__all__ = [
    "ContentIdeaLockTimeoutError",
    "ContentIdeaStatusInvalidError",
    "ContentIdeaUpdateEmptyError",
    "WorkflowIdeaArchivedError",
    "WorkflowIdeaNotFoundError",
    "WorkflowProjectArchivedError",
    "WorkflowProjectNotFoundError",
    "archive_content_idea",
    "create_content_idea",
    "get_content_idea",
    "list_content_ideas",
    "update_content_idea",
]
