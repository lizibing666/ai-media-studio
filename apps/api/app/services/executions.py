"""Task execution commands scoped to one workspace."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import TaskExecution, VideoTask
from app.schemas.execution import ExecutionCreate, ExecutionTransition
from app.services.projects import get_project
from app.services.video_tasks import (
    ProjectArchivedError,
    TaskStatusTransitionError,
    get_task,
    lock_task,
)

_TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
_ACTIVE = frozenset({"pending", "running"})
_STARTABLE = frozenset({"draft", "failed", "succeeded"})
_TASK_FOR_TRANSITION = {
    ("pending", "running"): ("queued", "running"),
    ("pending", "cancelled"): ("queued", "cancelled"),
    ("running", "succeeded"): ("running", "succeeded"),
    ("running", "failed"): ("running", "failed"),
    ("running", "cancelled"): ("running", "cancelled"),
}
_ACTIVE_CONSTRAINT = "uq_task_executions_one_active"
_ATTEMPT_CONSTRAINT = "uq_task_executions_video_task_attempt"


class ExecutionNotFoundError(Exception):
    pass


class ExecutionTriggerInvalidError(Exception):
    pass


class ExecutionStatusTransitionError(Exception):
    pass


class ExecutionStatusTerminalError(Exception):
    pass


class ExecutionAlreadyActiveError(Exception):
    pass


class ExecutionAttemptConflictError(Exception):
    pass


class ExecutionErrorFieldsError(Exception):
    pass


def _driver_exception(exc: IntegrityError) -> BaseException | None:
    orig = getattr(exc, "orig", None)
    if not isinstance(orig, BaseException):
        return None
    getter = getattr(type(orig), "driver_exception", None)
    if isinstance(getter, property) and getter.fget is not None:
        try:
            nested = getter.fget(orig)
        except Exception:
            nested = None
        if isinstance(nested, BaseException):
            return nested
    return orig


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(_driver_exception(exc), "diag", None)
    name = getattr(diag, "constraint_name", None)
    if isinstance(name, str) and name:
        return name
    return None


def _rollback(session: Session) -> None:
    if session.in_transaction():
        session.rollback()


def _flush_execution(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        constraint_name = _constraint_name(exc)
        _rollback(session)
        if constraint_name == _ACTIVE_CONSTRAINT:
            raise ExecutionAlreadyActiveError from exc
        if constraint_name == _ATTEMPT_CONSTRAINT:
            raise ExecutionAttemptConflictError from exc
        raise
    except Exception:
        _rollback(session)
        raise


def _lock_execution(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    execution_id: UUID,
) -> TaskExecution:
    execution = session.scalar(
        select(TaskExecution)
        .where(
            TaskExecution.id == execution_id,
            TaskExecution.workspace_id == workspace_id,
            TaskExecution.video_task_id == task_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if execution is None:
        raise ExecutionNotFoundError
    return execution


def _execution_task_id(session: Session, workspace_id: UUID, execution_id: UUID) -> UUID:
    task_id = session.scalar(
        select(TaskExecution.video_task_id).where(
            TaskExecution.id == execution_id,
            TaskExecution.workspace_id == workspace_id,
        )
    )
    if task_id is None:
        raise ExecutionNotFoundError
    return task_id


def _lock_active_executions(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
) -> list[TaskExecution]:
    return list(
        session.scalars(
            select(TaskExecution)
            .where(
                TaskExecution.workspace_id == workspace_id,
                TaskExecution.video_task_id == task_id,
                TaskExecution.status.in_(tuple(_ACTIVE)),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
    )


def _set_task_status(task: VideoTask, new_status: str, now: datetime) -> None:
    if task.status != new_status:
        task.status = new_status
        task.status_changed_at = now


def _finish_running(execution: TaskExecution, now: datetime) -> None:
    started = execution.started_at
    if started is None:
        raise ExecutionStatusTransitionError
    finished = now if now >= started else started
    execution.finished_at = finished
    execution.duration_ms = int((finished - started).total_seconds() * 1000)


def get_execution(session: Session, workspace_id: UUID, execution_id: UUID) -> TaskExecution:
    execution = session.scalar(
        select(TaskExecution).where(
            TaskExecution.id == execution_id,
            TaskExecution.workspace_id == workspace_id,
        )
    )
    if execution is None:
        raise ExecutionNotFoundError
    return execution


def list_executions(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
) -> tuple[list[TaskExecution], int]:
    get_task(session, workspace_id, task_id)
    filters = [
        TaskExecution.workspace_id == workspace_id,
        TaskExecution.video_task_id == task_id,
    ]
    if status is not None:
        filters.append(TaskExecution.status == status)
    total = session.scalar(select(func.count()).select_from(TaskExecution).where(*filters)) or 0
    rows = session.scalars(
        select(TaskExecution)
        .where(*filters)
        .order_by(TaskExecution.attempt_number.desc(), TaskExecution.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def create_execution(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    payload: ExecutionCreate,
) -> TaskExecution:
    task = lock_task(session, workspace_id, task_id)
    project = get_project(session, workspace_id, task.project_id)
    if project.status == "archived":
        raise ProjectArchivedError
    if task.status not in _STARTABLE:
        raise TaskStatusTransitionError
    if payload.trigger == "retry" and task.status == "draft":
        raise ExecutionTriggerInvalidError
    if _lock_active_executions(session, workspace_id, task.id):
        raise ExecutionAlreadyActiveError
    current = session.scalar(
        select(func.max(TaskExecution.attempt_number)).where(
            TaskExecution.video_task_id == task.id
        )
    )
    execution = TaskExecution(
        workspace_id=task.workspace_id,
        video_task_id=task.id,
        attempt_number=(current or 0) + 1,
        status="pending",
        trigger=payload.trigger,
        prompt_key=payload.prompt_key,
        prompt_sha256=payload.prompt_sha256,
        external_ref=payload.external_ref,
    )
    session.add(execution)
    _set_task_status(task, "queued", datetime.now(UTC))
    _flush_execution(session)
    return execution


def transition_execution(
    session: Session,
    workspace_id: UUID,
    execution_id: UUID,
    payload: ExecutionTransition,
) -> TaskExecution:
    task_id = _execution_task_id(session, workspace_id, execution_id)
    task = lock_task(session, workspace_id, task_id)
    execution = _lock_execution(session, workspace_id, task.id, execution_id)
    if execution.status in _TERMINAL:
        raise ExecutionStatusTerminalError
    if payload.status != "failed" and (
        payload.error_code is not None or payload.error_message is not None
    ):
        raise ExecutionErrorFieldsError
    pair = (execution.status, payload.status)
    expected = _TASK_FOR_TRANSITION.get(pair)
    if expected is None:
        raise ExecutionStatusTransitionError
    expected_task, next_task = expected
    if task.status != expected_task:
        raise TaskStatusTransitionError
    now = datetime.now(UTC)
    if pair == ("pending", "running"):
        execution.status = "running"
        execution.started_at = now
        execution.finished_at = None
        execution.duration_ms = None
    elif pair == ("pending", "cancelled"):
        execution.status = "cancelled"
        execution.finished_at = now
        execution.started_at = None
        execution.duration_ms = None
    else:
        execution.status = payload.status
        _finish_running(execution, now)
        if payload.status == "failed":
            execution.error_code = payload.error_code
            execution.error_message = payload.error_message
    _set_task_status(task, next_task, now)
    _flush_execution(session)
    return execution
