"""Project commands scoped to one workspace."""

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Project
from app.schemas.project import ProjectCreate, ProjectUpdate


class ProjectNotFoundError(Exception):
    pass


class ProjectSlugConflictError(Exception):
    pass


class ProjectUpdateEmptyError(Exception):
    pass


_SLUG_CONSTRAINT = "uq_projects_workspace_slug"


def _like_pattern(keyword: str) -> str:
    escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _constraint_name(exc: IntegrityError) -> str | None:
    if exc.orig is None:
        return None
    diag = getattr(exc.driver_exception, "diag", None)
    name = getattr(diag, "constraint_name", None)
    if isinstance(name, str) and name:
        return name
    return None


def _flush_project(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        constraint_name = _constraint_name(exc)
        session.rollback()
        if constraint_name == _SLUG_CONSTRAINT:
            raise ProjectSlugConflictError from exc
        raise


def get_project(session: Session, workspace_id: UUID, project_id: UUID) -> Project:
    project = session.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.workspace_id == workspace_id,
        )
    )
    if project is None:
        raise ProjectNotFoundError
    return project


def lock_project(session: Session, workspace_id: UUID, project_id: UUID) -> Project:
    project = session.scalar(
        select(Project)
        .where(
            Project.id == project_id,
            Project.workspace_id == workspace_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None:
        raise ProjectNotFoundError
    return project


def create_project(session: Session, workspace_id: UUID, payload: ProjectCreate) -> Project:
    project = Project(
        workspace_id=workspace_id,
        slug=payload.slug,
        title=payload.title,
        summary=payload.summary,
        status=payload.status,
    )
    session.add(project)
    _flush_project(session)
    return project


def list_projects(
    session: Session,
    workspace_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
    keyword: str | None,
) -> tuple[list[Project], int]:
    filters = [Project.workspace_id == workspace_id]
    if status is None:
        filters.append(Project.status != "archived")
    else:
        filters.append(Project.status == status)
    if keyword:
        pattern = _like_pattern(keyword.strip())
        if pattern != "%%":
            filters.append(
                or_(
                    Project.slug.ilike(pattern, escape="\\"),
                    Project.title.ilike(pattern, escape="\\"),
                )
            )
    total = session.scalar(select(func.count()).select_from(Project).where(*filters)) or 0
    rows = session.scalars(
        select(Project)
        .where(*filters)
        .order_by(Project.created_at.desc(), Project.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def update_project(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    payload: ProjectUpdate,
) -> Project:
    changes = payload.changes()
    if not changes:
        raise ProjectUpdateEmptyError
    project = get_project(session, workspace_id, project_id)
    for field, value in changes.items():
        setattr(project, field, value)
    _flush_project(session)
    return project


def archive_project(session: Session, workspace_id: UUID, project_id: UUID) -> Project:
    project = lock_project(session, workspace_id, project_id)
    if project.status == "archived":
        return project
    project.status = "archived"
    session.flush()
    return project
