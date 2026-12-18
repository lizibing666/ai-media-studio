"""Manual step claims, starts, results, and execution reads.

Steps advance in ``position`` order. This module does not recover timeouts,
cancel runs, schedule retries, or call a model. A manual retry inserts a new
attempt only after the latest attempt of the current step has failed.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import (
    ArtifactVersion,
    ContentIdea,
    Project,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStep,
    WorkflowStepRun,
)
from app.schemas.workflow_step_run import (
    StepRunClaim,
    StepRunFail,
    StepRunRetry,
    StepRunSucceed,
)
from app.services.artifact_versions import create_artifact_version
from app.services.workflow_definitions import list_workflow_steps
from app.services.workflow_locks import (
    WorkflowInstanceNotFoundError,
    lock_content_idea,
    lock_instance_chain,
    lock_project,
    lock_step_runs,
    lock_workflow_definition,
    workflow_write,
)

_ACTIVE = frozenset({"pending", "running"})
_TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
_CLOSED_INSTANCE = frozenset({"succeeded", "cancelled"})
_LOCK_TIMEOUT = "55P03"
_ACTIVE_INDEX = "uq_workflow_step_runs_one_active"
_ATTEMPT_CONSTRAINT = "uq_workflow_step_runs_attempt"
_IDEMPOTENCY_CONSTRAINT = "uq_workflow_step_runs_idempotency"
_SECRET = re.compile(r"(?i)(api[_-]?key|secret|bearer\s+|sk-|begin )")


class StepRunNotFoundError(Exception):
    pass


class StepRunNotClaimableError(Exception):
    pass


class StepRunNotReadyError(Exception):
    pass


class StepRunActiveError(Exception):
    pass


class StepRunTransitionError(Exception):
    pass


class StepRunMessageError(Exception):
    pass


class StepRunConflictError(Exception):
    pass


class WorkflowInstanceClosedError(Exception):
    pass


class StepRunLockTimeoutError(Exception):
    pass


@dataclass(frozen=True)
class AttemptRecord:
    run: WorkflowStepRun
    result: ArtifactVersion | None


@dataclass(frozen=True)
class StepExecution:
    step: WorkflowStep
    phase: str
    latest_status: str | None
    attempts: list[AttemptRecord]


@dataclass(frozen=True)
class ExecutionView:
    instance: WorkflowInstance
    project_title: str
    idea_title: str
    definition: WorkflowDefinition
    progress_completed: int
    progress_total: int
    current_step_id: UUID | None
    steps: list[StepExecution]


@dataclass(frozen=True)
class WorkspaceInstanceRow:
    instance: WorkflowInstance
    project_title: str
    idea_title: str
    definition: WorkflowDefinition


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
    for candidate in (_ACTIVE_INDEX, _ATTEMPT_CONSTRAINT, _IDEMPOTENCY_CONSTRAINT):
        if candidate in text:
            return candidate
    return None


def _write(session: Session, action):
    try:
        with workflow_write(session):
            try:
                return action()
            except IntegrityError as exc:
                if _constraint_name(exc) in {
                    _ACTIVE_INDEX,
                    _ATTEMPT_CONSTRAINT,
                    _IDEMPOTENCY_CONSTRAINT,
                }:
                    raise StepRunConflictError from exc
                raise
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise StepRunLockTimeoutError from exc
        raise


def _runs(session: Session, workspace_id: UUID, instance_id: UUID) -> list[WorkflowStepRun]:
    return list(
        session.scalars(
            select(WorkflowStepRun)
            .where(
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.workflow_instance_id == instance_id,
            )
            .order_by(WorkflowStepRun.workflow_step_id.asc(), WorkflowStepRun.attempt_number.asc())
        ).all()
    )


def _latest_map(runs: list[WorkflowStepRun]) -> dict[UUID, WorkflowStepRun]:
    latest: dict[UUID, WorkflowStepRun] = {}
    for run in runs:
        current = latest.get(run.workflow_step_id)
        if current is None or run.attempt_number >= current.attempt_number:
            latest[run.workflow_step_id] = run
    return latest


def _open_step(
    steps: list[WorkflowStep],
    latest: dict[UUID, WorkflowStepRun],
) -> WorkflowStep | None:
    for step in steps:
        run = latest.get(step.id)
        if run is None or run.status != "succeeded":
            return step
    return None


def _lock_execution(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> tuple[Project, ContentIdea, WorkflowDefinition, WorkflowInstance, list[WorkflowStep]]:
    found = session.execute(
        select(
            WorkflowInstance.project_id,
            WorkflowInstance.content_idea_id,
            WorkflowInstance.workflow_definition_id,
        ).where(
            WorkflowInstance.id == instance_id,
            WorkflowInstance.workspace_id == workspace_id,
        )
    ).first()
    if found is None:
        raise WorkflowInstanceNotFoundError
    project = lock_project(session, workspace_id, found.project_id)
    idea = lock_content_idea(session, workspace_id, project.id, found.content_idea_id)
    definition = lock_workflow_definition(
        session,
        workspace_id,
        found.workflow_definition_id,
    )
    project, idea, instance = lock_instance_chain(session, workspace_id, instance_id)
    if (
        instance.project_id != project.id
        or instance.content_idea_id != idea.id
        or instance.workflow_definition_id != definition.id
    ):
        raise WorkflowInstanceNotFoundError
    steps = list_workflow_steps(session, workspace_id, definition.id)
    run_ids = list(
        session.scalars(
            select(WorkflowStepRun.id)
            .where(
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.workflow_instance_id == instance.id,
            )
            .order_by(WorkflowStepRun.id.asc())
        ).all()
    )
    if run_ids:
        lock_step_runs(session, workspace_id, instance.id, run_ids)
    return project, idea, definition, instance, steps


def _duration_ms(started: datetime, finished: datetime) -> int:
    millis = int((finished - started).total_seconds() * 1000)
    return max(millis, 0)


def _mark_instance_running(session: Session, instance: WorkflowInstance, when: datetime) -> None:
    if instance.status != "draft":
        return
    result = session.execute(
        update(WorkflowInstance)
        .where(
            WorkflowInstance.id == instance.id,
            WorkflowInstance.status == "draft",
        )
        .values(status="running", started_at=when, updated_at=func.now())
    )
    if result.rowcount != 1:
        raise WorkflowInstanceClosedError
    session.refresh(instance)


def _aggregate(
    session: Session,
    instance: WorkflowInstance,
    steps: list[WorkflowStep],
    when: datetime,
) -> None:
    if instance.status in _CLOSED_INSTANCE:
        return
    latest = _latest_map(_runs(session, instance.workspace_id, instance.id))
    if any(run.status in _ACTIVE for run in latest.values()):
        return
    if any(run.status == "failed" for run in latest.values()):
        if instance.status != "running":
            return
        result = session.execute(
            update(WorkflowInstance)
            .where(
                WorkflowInstance.id == instance.id,
                WorkflowInstance.status == "running",
            )
            .values(status="failed", finished_at=when, updated_at=func.now())
        )
        if result.rowcount == 1:
            session.refresh(instance)
        return
    if steps and all(
        (found := latest.get(step.id)) is not None and found.status == "succeeded" for step in steps
    ):
        if instance.status != "running":
            return
        result = session.execute(
            update(WorkflowInstance)
            .where(
                WorkflowInstance.id == instance.id,
                WorkflowInstance.status == "running",
            )
            .values(status="succeeded", finished_at=when, updated_at=func.now())
        )
        if result.rowcount == 1:
            session.refresh(instance)


def _reject_secret(message: str) -> None:
    if _SECRET.search(message):
        raise StepRunMessageError


def claim_step_run(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    payload: StepRunClaim,
) -> WorkflowStepRun:
    def _action() -> WorkflowStepRun:
        _project, _idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        latest = _latest_map(_runs(session, workspace_id, instance.id))
        current = _open_step(steps, latest)
        if current is None:
            raise StepRunNotClaimableError
        if payload.workflow_step_id is not None and payload.workflow_step_id != current.id:
            raise StepRunNotReadyError
        existing = latest.get(current.id)
        if existing is not None and existing.status in _ACTIVE:
            if existing.idempotency_key == payload.idempotency_key:
                return existing
            raise StepRunActiveError
        if existing is not None and existing.status in {"failed", "cancelled", "succeeded"}:
            raise StepRunNotClaimableError
        when = datetime.now(UTC)
        run = WorkflowStepRun(
            workspace_id=workspace_id,
            workflow_instance_id=instance.id,
            workflow_definition_id=instance.workflow_definition_id,
            workflow_step_id=current.id,
            attempt_number=1 if existing is None else existing.attempt_number + 1,
            idempotency_key=payload.idempotency_key,
            status="pending",
            trigger="manual",
        )
        session.add(run)
        session.flush()
        _mark_instance_running(session, instance, when)
        return run

    return _write(session, _action)


def start_step_run(session: Session, workspace_id: UUID, run_id: UUID) -> WorkflowStepRun:
    instance_id = _instance_id(session, workspace_id, run_id)

    def _action() -> WorkflowStepRun:
        _project, _idea, _definition, instance, _steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        when = datetime.now(UTC)
        result = session.execute(
            update(WorkflowStepRun)
            .where(
                WorkflowStepRun.id == run.id,
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.status == "pending",
            )
            .values(status="running", started_at=when, updated_at=func.now())
        )
        if result.rowcount != 1:
            raise StepRunTransitionError
        session.refresh(run)
        return run

    return _write(session, _action)


def succeed_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    payload: StepRunSucceed,
) -> WorkflowStepRun:
    instance_id = _instance_id(session, workspace_id, run_id)

    def _action() -> WorkflowStepRun:
        project, idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        if run.status != "running" or run.started_at is None:
            raise StepRunTransitionError
        when = datetime.now(UTC)
        if when < run.started_at:
            when = run.started_at
        result = session.execute(
            update(WorkflowStepRun)
            .where(
                WorkflowStepRun.id == run.id,
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.status == "running",
            )
            .values(
                status="succeeded",
                finished_at=when,
                duration_ms=_duration_ms(run.started_at, when),
                updated_at=func.now(),
            )
        )
        if result.rowcount != 1:
            raise StepRunTransitionError
        session.refresh(run)
        if payload.artifact is not None:
            create_artifact_version(
                session,
                workspace_id,
                project_id=project.id,
                content_idea_id=idea.id,
                workflow_instance_id=instance.id,
                producing_step_run_id=run.id,
                payload=payload.artifact,
            )
        _aggregate(session, instance, steps, when)
        return run

    return _write(session, _action)


def fail_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    payload: StepRunFail,
) -> WorkflowStepRun:
    _reject_secret(payload.error_message)
    instance_id = _instance_id(session, workspace_id, run_id)

    def _action() -> WorkflowStepRun:
        _project, _idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        if run.status != "running" or run.started_at is None:
            raise StepRunTransitionError
        when = datetime.now(UTC)
        if when < run.started_at:
            when = run.started_at
        result = session.execute(
            update(WorkflowStepRun)
            .where(
                WorkflowStepRun.id == run.id,
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.status == "running",
            )
            .values(
                status="failed",
                finished_at=when,
                duration_ms=_duration_ms(run.started_at, when),
                error_code=payload.error_code,
                error_message=payload.error_message,
                updated_at=func.now(),
            )
        )
        if result.rowcount != 1:
            raise StepRunTransitionError
        session.refresh(run)
        _aggregate(session, instance, steps, when)
        return run

    return _write(session, _action)


def retry_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    payload: StepRunRetry,
) -> WorkflowStepRun:
    """Insert one new manual attempt. This is not a scheduler."""

    instance_id = _instance_id(session, workspace_id, run_id)

    def _action() -> WorkflowStepRun:
        _project, _idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        latest = _latest_map(_runs(session, workspace_id, instance.id))
        current = latest.get(run.workflow_step_id)
        if current is None or current.id != run.id or current.status != "failed":
            raise StepRunTransitionError
        open_step = _open_step(steps, latest)
        if open_step is None or open_step.id != run.workflow_step_id:
            raise StepRunNotReadyError
        created = WorkflowStepRun(
            workspace_id=workspace_id,
            workflow_instance_id=instance.id,
            workflow_definition_id=instance.workflow_definition_id,
            workflow_step_id=run.workflow_step_id,
            attempt_number=current.attempt_number + 1,
            idempotency_key=payload.idempotency_key,
            status="pending",
            trigger="retry",
        )
        session.add(created)
        session.flush()
        if instance.status == "failed":
            result = session.execute(
                update(WorkflowInstance)
                .where(
                    WorkflowInstance.id == instance.id,
                    WorkflowInstance.status == "failed",
                    WorkflowInstance.started_at.is_not(None),
                )
                .values(status="running", finished_at=None, updated_at=func.now())
            )
            if result.rowcount != 1:
                raise StepRunTransitionError
            session.refresh(instance)
        return created

    return _write(session, _action)


def get_execution(session: Session, workspace_id: UUID, instance_id: UUID) -> ExecutionView:
    located = session.execute(
        select(WorkflowInstance, Project.title, ContentIdea.title, WorkflowDefinition)
        .join(
            Project,
            (Project.id == WorkflowInstance.project_id)
            & (Project.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            ContentIdea,
            (ContentIdea.id == WorkflowInstance.content_idea_id)
            & (ContentIdea.project_id == WorkflowInstance.project_id)
            & (ContentIdea.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            WorkflowDefinition,
            (WorkflowDefinition.id == WorkflowInstance.workflow_definition_id)
            & (WorkflowDefinition.workspace_id == WorkflowInstance.workspace_id),
        )
        .where(
            WorkflowInstance.id == instance_id,
            WorkflowInstance.workspace_id == workspace_id,
        )
    ).first()
    if located is None:
        raise WorkflowInstanceNotFoundError
    instance, project_title, idea_title, definition = located
    steps = list_workflow_steps(session, workspace_id, definition.id)
    runs = _runs(session, workspace_id, instance.id)
    artifacts = _results_by_run(session, workspace_id, [run.id for run in runs])
    latest = _latest_map(runs)
    current = None if instance.status in _CLOSED_INSTANCE else _open_step(steps, latest)
    grouped: dict[UUID, list[WorkflowStepRun]] = {}
    for run in runs:
        grouped.setdefault(run.workflow_step_id, []).append(run)
    views: list[StepExecution] = []
    completed = 0
    for step in steps:
        step_runs = grouped.get(step.id, [])
        latest_run = latest.get(step.id)
        if latest_run is not None and latest_run.status == "succeeded":
            completed += 1
        views.append(
            StepExecution(
                step=step,
                phase=_phase(instance.status, step.id, current, latest_run),
                latest_status=None if latest_run is None else latest_run.status,
                attempts=[
                    AttemptRecord(run=run, result=artifacts.get(run.id)) for run in step_runs
                ],
            )
        )
    return ExecutionView(
        instance=instance,
        project_title=project_title,
        idea_title=idea_title,
        definition=definition,
        progress_completed=completed,
        progress_total=len(steps),
        current_step_id=None if current is None else current.id,
        steps=views,
    )


def list_workspace_instances(
    session: Session,
    workspace_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
) -> tuple[list[WorkspaceInstanceRow], int]:
    filters = [WorkflowInstance.workspace_id == workspace_id]
    if status is not None:
        filters.append(WorkflowInstance.status == status)
    total = session.scalar(
        select(func.count()).select_from(WorkflowInstance).where(*filters)
    ) or 0
    rows = session.execute(
        select(WorkflowInstance, Project.title, ContentIdea.title, WorkflowDefinition)
        .join(
            Project,
            (Project.id == WorkflowInstance.project_id)
            & (Project.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            ContentIdea,
            (ContentIdea.id == WorkflowInstance.content_idea_id)
            & (ContentIdea.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            WorkflowDefinition,
            (WorkflowDefinition.id == WorkflowInstance.workflow_definition_id)
            & (WorkflowDefinition.workspace_id == WorkflowInstance.workspace_id),
        )
        .where(*filters)
        .order_by(WorkflowInstance.created_at.desc(), WorkflowInstance.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [
        WorkspaceInstanceRow(
            instance=instance,
            project_title=project_title,
            idea_title=idea_title,
            definition=definition,
        )
        for instance, project_title, idea_title, definition in rows
    ], total


def _phase(
    instance_status: str,
    step_id: UUID,
    current: WorkflowStep | None,
    latest: WorkflowStepRun | None,
) -> str:
    if instance_status in _CLOSED_INSTANCE and (latest is None or latest.status == "succeeded"):
        return "closed" if latest is None else "done"
    if latest is not None and latest.status == "succeeded":
        return "done"
    if current is None or step_id != current.id:
        return "waiting"
    if latest is None:
        return "claim"
    if latest.status == "pending":
        return "start"
    if latest.status == "running":
        return "finish"
    if latest.status == "failed":
        return "blocked"
    return "waiting"


def _results_by_run(
    session: Session,
    workspace_id: UUID,
    run_ids: list[UUID],
) -> dict[UUID, ArtifactVersion]:
    if not run_ids:
        return {}
    rows = session.scalars(
        select(ArtifactVersion)
        .where(
            ArtifactVersion.workspace_id == workspace_id,
            ArtifactVersion.producing_step_run_id.in_(run_ids),
        )
        .order_by(ArtifactVersion.version.asc())
    ).all()
    found: dict[UUID, ArtifactVersion] = {}
    for row in rows:
        if row.producing_step_run_id is not None:
            found[row.producing_step_run_id] = row
    return found


def _instance_id(session: Session, workspace_id: UUID, run_id: UUID) -> UUID:
    instance_id = session.scalar(
        select(WorkflowStepRun.workflow_instance_id).where(
            WorkflowStepRun.id == run_id,
            WorkflowStepRun.workspace_id == workspace_id,
        )
    )
    if instance_id is None:
        raise StepRunNotFoundError
    return instance_id


def _locked_run(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    run_id: UUID,
) -> WorkflowStepRun:
    locked = lock_step_runs(session, workspace_id, instance_id, [run_id])
    if len(locked) != 1 or locked[0].id != run_id:
        raise StepRunNotFoundError
    return locked[0]
