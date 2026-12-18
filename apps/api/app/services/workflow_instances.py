"""Create and read workflow instances pinned to one published template version.

This module does not claim, start, retry, or cancel step runs. An instance
stores ``workflow_definition_id`` for the exact definition row. Steps stay on
that definition; there is no separate snapshot table.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import ContentIdea, WorkflowDefinition, WorkflowInstance, WorkflowStep, WorkflowStepRun
from app.schemas.workflow_instance import WorkflowInstanceCreate
from app.services.workflow_definitions import WorkflowDefinitionEmptyError, list_workflow_steps
from app.services.workflow_locks import (
    WorkflowDefinitionNotFoundError,
    WorkflowIdeaNotFoundError,
    WorkflowInstanceNotFoundError,
    lock_content_idea,
    lock_project,
    lock_workflow_definition,
    lock_workflow_instance,
    workflow_write,
)

_STATUSES = frozenset({"draft", "running", "succeeded", "failed", "cancelled"})
_LOCK_TIMEOUT = "55P03"


class WorkflowInstanceStatusInvalidError(Exception):
    pass


class WorkflowDefinitionNotPublishedError(Exception):
    pass


class WorkflowInstanceLockTimeoutError(Exception):
    pass


@dataclass(frozen=True)
class WorkflowInstanceDetail:
    instance: WorkflowInstance
    definition_slug: str
    definition_version: int
    definition_status: str
    steps: list[WorkflowStep]
    latest_step_runs: list[WorkflowStepRun]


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
            raise WorkflowInstanceLockTimeoutError from exc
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


def _latest_step_runs(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    steps: list[WorkflowStep],
) -> list[WorkflowStepRun]:
    latest = (
        select(
            WorkflowStepRun.workflow_step_id.label("step_id"),
            func.max(WorkflowStepRun.attempt_number).label("attempt_number"),
        )
        .where(
            WorkflowStepRun.workspace_id == workspace_id,
            WorkflowStepRun.workflow_instance_id == instance_id,
        )
        .group_by(WorkflowStepRun.workflow_step_id)
        .subquery()
    )
    runs = list(
        session.scalars(
            select(WorkflowStepRun)
            .join(
                latest,
                and_(
                    WorkflowStepRun.workflow_step_id == latest.c.step_id,
                    WorkflowStepRun.attempt_number == latest.c.attempt_number,
                    WorkflowStepRun.workspace_id == workspace_id,
                    WorkflowStepRun.workflow_instance_id == instance_id,
                ),
            )
        ).all()
    )
    by_step = {run.workflow_step_id: run for run in runs}
    return [by_step[step.id] for step in steps if step.id in by_step]


def _detail(
    session: Session,
    workspace_id: UUID,
    instance: WorkflowInstance,
) -> WorkflowInstanceDetail:
    definition = session.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.id == instance.workflow_definition_id,
            WorkflowDefinition.workspace_id == workspace_id,
        )
    )
    if definition is None or definition.id != instance.workflow_definition_id:
        raise WorkflowDefinitionNotFoundError
    steps = list_workflow_steps(session, workspace_id, definition.id)
    return WorkflowInstanceDetail(
        instance=instance,
        definition_slug=definition.slug,
        definition_version=definition.version,
        definition_status=definition.status,
        steps=steps,
        latest_step_runs=_latest_step_runs(session, workspace_id, instance.id, steps),
    )


def create_workflow_instance(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
    payload: WorkflowInstanceCreate,
) -> WorkflowInstanceDetail:
    project_id = _project_id(session, workspace_id, idea_id)

    def _action() -> WorkflowInstanceDetail:
        project = lock_project(session, workspace_id, project_id)
        idea = lock_content_idea(session, workspace_id, project.id, idea_id)
        definition = lock_workflow_definition(
            session,
            workspace_id,
            payload.workflow_definition_id,
        )
        if definition.status != "published":
            raise WorkflowDefinitionNotPublishedError
        steps = list_workflow_steps(session, workspace_id, definition.id)
        if not steps:
            raise WorkflowDefinitionEmptyError
        instance = WorkflowInstance(
            workspace_id=workspace_id,
            project_id=idea.project_id,
            content_idea_id=idea.id,
            workflow_definition_id=definition.id,
            status="draft",
        )
        session.add(instance)
        session.flush()
        lock_workflow_instance(session, workspace_id, instance.id)
        if instance.project_id != project.id or instance.content_idea_id != idea.id:
            raise WorkflowInstanceNotFoundError
        if instance.workflow_definition_id != definition.id:
            raise WorkflowDefinitionNotFoundError
        return _detail(session, workspace_id, instance)

    return _write(session, _action)


def get_workflow_instance(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> WorkflowInstanceDetail:
    instance = session.scalar(
        select(WorkflowInstance).where(
            WorkflowInstance.id == instance_id,
            WorkflowInstance.workspace_id == workspace_id,
        )
    )
    if instance is None:
        raise WorkflowInstanceNotFoundError
    return _detail(session, workspace_id, instance)


def list_workflow_instances(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
) -> tuple[list[WorkflowInstance], int]:
    if status is not None and status not in _STATUSES:
        raise WorkflowInstanceStatusInvalidError
    _project_id(session, workspace_id, idea_id)
    filters = [
        WorkflowInstance.workspace_id == workspace_id,
        WorkflowInstance.content_idea_id == idea_id,
    ]
    if status is not None:
        filters.append(WorkflowInstance.status == status)
    total = session.scalar(
        select(func.count()).select_from(WorkflowInstance).where(*filters)
    ) or 0
    rows = session.scalars(
        select(WorkflowInstance)
        .where(*filters)
        .order_by(WorkflowInstance.created_at.desc(), WorkflowInstance.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total
